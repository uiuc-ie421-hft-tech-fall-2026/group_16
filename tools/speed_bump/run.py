"""Run the Python speed-bump study, freeze a cancel rule, and replay held-out sessions."""

from argparse import ArgumentParser
from bisect import bisect_left
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

from tools.fetch_speed_bump_data import days
from .replay import DEFAULT_LATENCIES, FILL_MODES, decisions, paired_fill_cost, run_replay
from .study import OFFSETS, asof, anchor_prices, calibration, fair_value, move_observation, summarize
from .tape import CUTOFF, SECOND, book_states, iso, load_markets, load_oracle, load_reference, parquet_by_market, trades

HOLDOUT = "2026-08-20"
THRESHOLD_BPS = 1.5
PASSIVE_TICKS = (1, 2, 3)
WINNERS = ("midpoint", "spot", "jump", "stale")


def dump(path, value):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def spaced(items, count):
    if count <= 0:
        return []
    if len(items) <= count:
        return list(items)
    return [items[int((i + 0.5) * len(items) / count)] for i in range(count)]


def progress_metrics(result):
    return {
        "pnl": float(result.pnl), "shares": float(result.traded),
        "spread_capture": float(result.spread_capture), "markout_dollars_1s": float(result.signed_markout),
        "markout_shares": float(result.markout_qty), "side_seconds": result.side_seconds,
        "peak_inventory": float(result.peak_inventory), "cancels": result.cancels,
        "rejected_places": result.rejected_places, "uncertain": result.uncertain,
    }


def evaluate(market, states, prints, frames, ticks):
    rows = []
    fixed = [(p, None) for p in WINNERS if p != "stale"]
    candidates = fixed + [("stale", tick) for tick in ticks]
    for latency in DEFAULT_LATENCIES:
        for mode in FILL_MODES:
            base = None
            for policy, stale in candidates:
                result = run_replay(market, states, prints, frames, policy, latency, mode, stale or 2)
                if policy == "jump":
                    base = result
                row = {"market": market.slug, "start_us": market.start, "day": iso(market.start)[:10],
                       "policy": policy, "stale_ticks": stale, "cancel_ms": latency, "fill_mode": mode}
                if policy == "stale":
                    harmful, favorable = paired_fill_cost(base, result)
                    row.update(harmful_shares_avoided=harmful, favorable_shares_missed=favorable)
                rows.append(row | progress_metrics(result))
    return rows


def collect_case(root, day, slug, jump, stale_tick):
    market = next(m for m in load_markets(root) if m.slug == slug)
    raw = parquet_by_market(root, "l2", day, {slug})[slug]
    trade_rows = parquet_by_market(root, "trades", day, {slug}).get(slug, [])
    states, _ = book_states(market, raw)
    public_trades = trades(market, trade_rows)
    oracle, reference = load_oracle(root, day), load_reference(root, day)
    strike, ready, basis, final = anchor_prices(market, oracle, reference)
    all_jumps = list(reference.jumps(THRESHOLD_BPS))
    timestamps = [j.ts for j in all_jumps]
    inside = all_jumps[bisect_left(timestamps, market.start):bisect_left(timestamps, market.end)]
    frames = decisions(market, reference, inside, strike, ready, basis)
    outputs = {name: run_replay(market, states, public_trades, frames, name, 100, "touch", stale_tick, trace=True)
               for name in ("jump", "stale")}
    if jump is None:
        jump = inside[0].ts if inside else market.start + 60 * SECOND
    begin, end = max(market.start, jump - 2 * SECOND), min(market.end, jump + 6 * SECOND)
    state_times = [s.ts for s in states]
    carry = asof(states, state_times, begin, strict=True)
    selected = ([carry] if carry else []) + [s for s in states if begin <= s.ts <= end]
    packed = {
        "market": slug, "start_us": market.start, "end_us": market.end, "settled_up": market.winner,
        "strike": str(strike), "oracle_close": str(final), "jump_us": jump, "window_start_us": begin,
        "window_end_us": end, "reference": [
            [t, reference.at(t), fair_value(reference, market, t, strike, basis)]
            for t in range(begin, end + 1, 50_000)
        ],
    }
    packed["states"] = [
        [s.ts, s.trusted, [[float(p), float(q)] for p, q in s.bids], [[float(p), float(q)] for p, q in s.asks]]
        for i, s in enumerate(selected) if i == 0 or
        (s.ts - begin) // 20_000 != (selected[i - 1].ts - begin) // 20_000
    ]
    packed["prints"] = [[t.ts, float(t.price), float(t.size), t.direction]
                        for t in public_trades if begin <= t.ts <= end]
    packed["policies"] = {
        name: {"metrics": progress_metrics(result),
               "events": [event for event in result.trace if begin <= event["ts_us"] <= end]}
        for name, result in outputs.items()}
    packed["stale_ticks"] = stale_tick
    return packed, (market, states, public_trades, frames, outputs)


def run_day(config):
    root, day, replay_count, study_count, ticks = config
    ref = load_reference(root, day)
    oracle = load_oracle(root, day)
    universe = [m for m in load_markets(root) if iso(m.start)[:10] == day]
    jumps = list(ref.jumps(THRESHOLD_BPS))
    jump_times = [j.ts for j in jumps]

    def in_market(m):
        return jumps[bisect_left(jump_times, m.start):bisect_left(jump_times, m.end)]

    eligible = [m for m in universe if m.start >= ref.start + 120 * SECOND and m.end < ref.start + 86400 * SECOND]
    # The replay sample is chosen by wall clock independently of price, fills or shocks.
    replay = {m.slug for m in spaced(eligible, replay_count)}
    study = {m.slug for m in spaced([m for m in eligible if in_market(m)], study_count)}
    if day == "2026-08-17":
        near_cutoff = {m.slug for m in eligible if m.start in (CUTOFF - 5 * 60 * SECOND, CUTOFF)}
        study.update(near_cutoff)
    sample = replay | study
    book_rows = parquet_by_market(root, "l2", day, sample)
    trade_rows = parquet_by_market(root, "trades", day, sample)
    coverage = Counter({"markets_in_catalogue": len(universe), "all_reference_jumps": len(jumps),
                        "replay_markets_requested": len(replay), "study_markets_requested": len(study)})
    for m in universe:
        strike, _, _, final = anchor_prices(m, oracle, ref)
        if strike is not None and final is not None and m.winner is not None:
            coverage["oracle_comparisons"] += 1
            coverage["oracle_matches"] += int(final >= strike) == m.winner
    execution, event_rows, samples, cases = [], [], [], []
    for m in eligible:
        raw = book_rows.pop(m.slug, [])
        if m.slug not in sample or not raw:
            continue
        states, counts = book_states(m, raw)
        coverage.update(counts)
        if not states:
            continue
        public_trades = trades(m, trade_rows.pop(m.slug, []))
        coverage.update({"trade_rows_retained": len(public_trades), "markets_reconstructed": 1})
        shock = in_market(m)
        state_times = [s.ts for s in states]
        strike, ready, basis, final = anchor_prices(m, oracle, ref)
        for j in shock if m.slug in study else ():
            coverage["analyzed_shocks_before_exclusions"] += 1
            for offset in OFFSETS:
                observed = move_observation(m, states, public_trades, j, offset)
                if observed:
                    if offset == 0 and ready is not None and j.ts > ready:
                        p = fair_value(ref, m, j.ts, strike, basis)
                        state = asof(states, state_times, j.ts, strict=True)
                        if p is not None and state and state.mid is not None:
                            gap = (p - float(state.asks[0][0]) if j.direction > 0
                                   else float(state.bids[0][0]) - p)
                            observed["stale_ticks"] = gap / float(state.tick)
                    event_rows.append(observed)
        if m.slug not in replay or m.winner is None:
            continue
        if strike is None or final is None or int(final >= strike) != m.winner or not basis:
            coverage["replay_settlement_exclusions"] += 1
            continue
        frames = decisions(m, ref, shock, strike, ready, basis)
        when = m.start + 150 * SECOND
        fair = fair_value(ref, m, when, strike, basis)
        state = asof(states, state_times, when, strict=True)
        if fair is not None and state and state.mid is not None:
            samples.append([m.winner, fair, float(state.mid)])
        execution.extend(evaluate(m, states, public_trades, frames, ticks))
        if shock:
            cases.extend({"market": m.slug, "day": day, "jump_us": j.ts} for j in shock
                         if m.start + 5 * SECOND <= j.ts < m.end - 30 * SECOND)
    return {"day": day, "audit": dict(coverage), "events": event_rows,
            "execution": execution, "case_candidates": cases, "calibration": samples}


def select_threshold(rows):
    scores = []
    for tick in PASSIVE_TICKS:
        by_mode = []
        for mode in FILL_MODES:
            subset = [r for r in rows if r["fill_mode"] == mode and r["cancel_ms"] == 100
                      and r["policy"] in ("jump", "stale") and r["stale_ticks"] in (None, tick)]
            indexed = {(r["market"], r["policy"]): r for r in subset}
            pairs = [(baseline, indexed[(market, "stale")])
                     for (market, policy), baseline in indexed.items()
                     if policy == "jump" and (market, "stale") in indexed
                     and not (baseline["uncertain"] or indexed[(market, "stale")]["uncertain"])]
            if not pairs or not sum(a["side_seconds"] for a, _ in pairs):
                continue
            net = mean(b["pnl"] - a["pnl"] for a, b in pairs)
            coverage = sum(b["side_seconds"] for _, b in pairs) / sum(a["side_seconds"] for a, _ in pairs)
            by_mode.append({"fill_mode": mode, "pairs": len(pairs), "mean_difference": net,
                            "quoted_time_ratio": coverage})
        if len(by_mode) == len(FILL_MODES) and min(m["quoted_time_ratio"] for m in by_mode) >= 0.8:
            scores.append((min(m["mean_difference"] for m in by_mode), -tick, by_mode))
    if not scores:
        return {"stale_ticks": 2, "selection": "predeclared default; development comparison lacked eligible pairs"}
    score, negative_tick, modes = max(scores, key=lambda row: row[:2])
    return {"stale_ticks": -negative_tick, "worst_mean_delta": score,
            "selection": "lowest development gain across both fill scenarios at 100 ms, maximized across thresholds",
            "mode_scores": modes}


def performance(rows, stale_tick):
    output = []
    for latency in DEFAULT_LATENCIES:
        for mode in FILL_MODES:
            subset = [r for r in rows if r["fill_mode"] == mode and r["cancel_ms"] == latency
                      and r["stale_ticks"] in (None, stale_tick)]
            groups = {}
            for row in subset:
                groups.setdefault(row["market"], {})[row["policy"]] = row
            matched = [g for g in groups.values() if set(g) == set(WINNERS) and not any(r["uncertain"] for r in g.values())]
            for policy in WINNERS:
                by_policy = [g[policy] for g in matched]
                pnl = sum(r["pnl"] for r in by_policy)
                mark_qty = sum(r["markout_shares"] for r in by_policy)
                output.append({
                    "policy": policy, "cancel_ms": latency, "fill_mode": mode, "markets": len(matched),
                    "excluded_markets": len(groups) - len(matched), "net_settlement_pnl": pnl,
                    "mean_pnl": pnl / len(matched) if matched else None,
                    "traded_shares": sum(r["shares"] for r in by_policy),
                    "spread_capture": sum(r["spread_capture"] for r in by_policy),
                    "sum_signed_fill_markout_1s": sum(r["markout_dollars_1s"] for r in by_policy),
                    "mean_signed_markout_1s": sum(r["markout_dollars_1s"] for r in by_policy) / mark_qty if mark_qty else None,
                    "quote_side_seconds": sum(r["side_seconds"] for r in by_policy),
                    "maximum_abs_inventory": max((r["peak_inventory"] for r in by_policy), default=None),
                    "harmful_shares_avoided": sum(r.get("harmful_shares_avoided", 0) for r in by_policy),
                    "favorable_shares_missed": sum(r.get("favorable_shares_missed", 0) for r in by_policy),
                    "cancels": sum(r["cancels"] for r in by_policy),
                })
    return output


def export_reference(out, full):
    market, states, prints, frames, results = full
    with gzip.open(out / "reference-tape.csv.gz", "wt", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["ts_us", "local_ts_us", "kind", "side", "price", "size", "details"])
        records = []
        for s in states:
            depth = {side: [[str(p), str(q)] for p, q in values]
                     for side, values in (("bids", s.bids), ("asks", s.asks))}
            records.append((s.ts, s.received, "book", "", "", "",
                            json.dumps(depth | {"trusted": s.trusted, "tick": str(s.tick)}, separators=(",", ":"))))
        for t in prints:
            records.append((t.ts, t.received, "trade", t.direction, str(t.price), str(t.size), ""))
        for d in frames:
            records.append((d.ts, "", "decision", d.shock, d.fair, "", "timer" if d.regular else "shock"))
        rank = {"trade": 0, "decision": 1, "book": 2}
        writer.writerows(sorted(records, key=lambda r: (r[0], rank[r[2]])))
    tape = out / "reference-tape.csv.gz"
    hash_sum = sha256(tape.read_bytes()).hexdigest()
    dump(out / "reference-expected.json", {"schema": 1, "market": market.slug, "start_us": market.start,
         "end_us": market.end, "winner": market.winner, "tape_sha256": hash_sum,
         "order_delay_ms": 100, "fill_scenario": "touch",
         "policies": {name: {"metrics": progress_metrics(result), "events": result.trace}
                      for name, result in results.items()}})


def run_group(root, out, dates, replay_n, study_n, ticks, workers):
    jobs = [(root, date, replay_n, study_n, ticks) for date in dates]
    values = []
    with ProcessPoolExecutor(max_workers=workers) as executor:
        for row in executor.map(run_day, jobs):
            dump(out / f"day-{row['day']}.json", row)
            print(f"{row['day']}: {row['audit'].get('markets_reconstructed', 0)} reconstructed markets, "
                  f"{len(row['events'])} shock/clock observations", flush=True)
            values.append(row)
    return values


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--raw", type=Path, default=Path("data/local/speed-bump/raw"))
    parser.add_argument("--out", type=Path, default=Path("data/local/speed-bump/run"))
    parser.add_argument("--replay-markets", type=int, default=8)
    parser.add_argument("--study-markets", type=int, default=12)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--skip-reference", action="store_true")
    args = parser.parse_args()
    dates = list(days(args.start, args.end))
    args.out.mkdir(parents=True, exist_ok=True)
    dev = run_group(args.raw, args.out, [d for d in dates if d < HOLDOUT], args.replay_markets,
                    args.study_markets, PASSIVE_TICKS, args.workers)
    executed_dev = [r for day in dev for r in day["execution"]]
    freeze = select_threshold(executed_dev) | {"development_dates": [d["day"] for d in dev],
                                              "holdout_begins_utc": HOLDOUT}
    dump(args.out / "frozen-rule.json", freeze)
    tick = freeze["stale_ticks"]
    test = run_group(args.raw, args.out, [d for d in dates if d >= HOLDOUT], args.replay_markets,
                     args.study_markets, (tick,), args.workers)
    rows = dev + test
    audit = Counter()
    for day in rows:
        audit.update(day["audit"])
    report = {
        "schema": 1, "dates": dates, "cutoff_utc": iso(CUTOFF), "threshold_bps": THRESHOLD_BPS,
        "market_sample": {"replay_per_day": args.replay_markets, "study_per_day": args.study_markets},
        "audit": dict(audit), "daily_audit": {d["day"]: d["audit"] for d in rows}, "rule": freeze,
        "study": summarize([r for d in rows for r in d["events"]]),
        "calibration": {"development": calibration([r for d in dev for r in d["calibration"]]),
                        "held_out": calibration([r for d in test for r in d["calibration"]])},
        "development": performance(executed_dev, tick),
        "held_out": performance([r for d in test for r in d["execution"]], tick),
    }
    candidates = [c for d in test + dev for c in d["case_candidates"]]
    if not args.skip_reference and candidates:
        candidate = candidates[0]
        screen = test if test else dev
        # Select the first market with a difference in classified fills, then its first shock.
        relevant = {r["market"] for d in screen for r in d["execution"]
                    if r["policy"] == "stale" and r["stale_ticks"] == tick and r["cancel_ms"] == 100
                    and r["fill_mode"] == "touch" and not r["uncertain"]
                    and r["harmful_shares_avoided"] + r["favorable_shares_missed"] > 0}
        candidate = next((c for c in candidates if c["market"] in relevant), candidate)
        print(f"Preparing reference tape: {candidate['market']}", flush=True)
        case, full = collect_case(args.raw, candidate["day"], candidate["market"], candidate["jump_us"], tick)
        dump(args.out / "reference-clip.json", case)
        export_reference(args.out, full)
        report["reference"] = candidate
    dump(args.out / "summary.json", report)
    print(f"Results saved under {args.out}", flush=True)


if __name__ == "__main__":
    main()
