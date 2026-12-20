"""X6, X7 and X9. Audit receipt-clock episodes and rerun the August headlines offline.

Run from the repository root with .venv/bin/python -I tools/signal_lab/episodes.py.
Nominal timestamps refer to source labels unless noted. A minute mask is an
exclusion sensitivity, never evidence that the two clocks were synchronized.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from tools.signal_lab.stress import (
    ANY,
    EVIDENCE,
    HOUR,
    INDEX,
    WORK,
    ROOT,
    bands,
    complete_path,
    contrast,
    draws,
    estimates,
    farthest,
    json_write,
    rounded,
    stress_paths,
)
from tools.speed_bump import lead_lag_rigor as rigor
from tools.speed_bump.hy_lead_lag import book_top
from tools.speed_bump.tape import integer_columns, SECOND, load_markets

MINUTE = SECOND * 60
RAW = Path("data/local/speed-bump/raw")
SUMMARY = Path("reports/timebase/pmdata-aug2026/summary.json")
MINUTES = Path("data/local/timebase/pmdata-aug2026/minutes.csv")
EDGES = Path("reports/timebase/pmdata-aug2026/edges.json")
RUNS = {
    "main": (ROOT, "spot-2026-08-14_2026-08-21"),
    "replication": (ROOT / "replication-aug08-13", "spot-2026-08-08_2026-08-13"),
    "perp": (ROOT / "perp", "um-2026-08-14_2026-08-21"),
}
SHIFT = np.arange(-300, 301, 5)
DRAWS = 2000


def at(s):
    return int(pd.Timestamp(s, tz="UTC").value // 1000)


def spans(rows):
    return [(at(row["start"]), at(row["end"]) + MINUTE) for row in rows]


def second_spans(edges, bridge=5 * MINUTE):
    """X9: C4's stretches to the second.

    Join each low stretch with the interval from the last Polymarket trade before it to the
    first trade after it, round outward to whole seconds, and merge spans under five minutes apart.
    """
    rows = sorted(
        (
            min(at(v["start"]), at(v["last_trade_before"])),
            max(at(v["end"]), at(v["first_trade_after"])) + SECOND,
        )
        for day in edges["days"].values()
        for v in day["low_spans"]
    )
    merged = []
    for start, end in rows:
        if merged and start - merged[-1][1] < bridge:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def affected(t, intervals, left=0, right=SECOND):
    """Intersect closed event windows and left-closed, right-open calendar intervals."""
    t = np.asarray(t)
    result = np.zeros(len(t), dtype=bool)
    for start, end in intervals:
        result |= (t + right >= start) & (t - left < end)
    return result


def incidence(minutes):
    """Reconstruct C1's grouping using independent minute masks."""
    s = minutes.n_pm_change
    usual = s.rolling(361, center=True, min_periods=60).median()
    low = s[s < 0.1 * usual].index.to_numpy()

    # C1 bridges separations <= 5 minutes between flags (up to four intervening minutes).
    def grouped(idx, separation):
        return [
            (int(v[0]) * MINUTE, int(v[-1] + 1) * MINUTE)
            for v in np.split(idx, np.flatnonzero(np.diff(idx) > separation) + 1)
            if len(v)
        ]

    runs = grouped(low, 5)
    broad = grouped(low, 30)
    s = minutes.floor_raw_pm_change
    excursions = s[
        (s - s.rolling(361, center=True, min_periods=60).median()).abs() > 10
    ].index.to_numpy()
    return grouped(low, 1), runs, broad, grouped(excursions, 20)


def linked(a, b, origin, intervals, left=0, right=SECOND):
    """Drop controls with an affected parent, never redraw or reassign them."""
    bad = affected(a, intervals, left, right)
    direct = affected(b, intervals, left, right)
    linked = np.isin(origin, a[bad])
    return bad, direct, linked


def count_rows(a, b, intervals, left=0):
    bad, direct, parent = linked(
        a.index.to_numpy(), b.index.to_numpy(), b.source_shock_us.to_numpy(), intervals, left
    )

    def counts(rows, exclude):
        return {
            "intersect": int(exclude.sum()),
            "known": int(rows.response_250ms[exclude].count()),
            "hits": int(rows.response_250ms[exclude].sum()),
            "anchors_inside": int(affected(rows.index, intervals, right=0).sum()),
        }

    return {
        "shock": counts(a, bad),
        "control": counts(b, direct),
        "additional_linked": int((parent & ~direct).sum()),
    }


def summarize(rows):
    # Separate the binary estimand from the time-to-first-hit estimand.
    return {
        "drawn": len(rows),
        "known": int(rows.response_250ms.count()),
        "hits": int(rows.response_250ms.sum()),
        "baseline_eligible": int((rows.baseline_status == "eligible").sum()),
    }


def hit_km(a, b):
    """Same source-stamp eligibility, risk sets and hour resampling as the historical report."""
    ha, hb = a.index.to_numpy() // HOUR, b.index.to_numpy() // HOUR
    hours = np.unique(np.r_[ha, hb])
    w = draws(len(hours), DRAWS)

    def rates(x, blocks):
        y = x.response_250ms.to_numpy()
        return estimates(y[np.isfinite(y), None], blocks[np.isfinite(y)], hours, w)[:, 0]

    diff = 100 * (rates(a, ha) - rates(b, hb))
    eligible = a[a.baseline_status == "eligible"]
    event = eligible.first_response_lag_us.notna().to_numpy()
    durations = np.where(
        event, eligible.first_response_lag_us, np.maximum(0, eligible.last_observed_rel_us)
    )
    slot = np.searchsorted(hours, eligible.index.to_numpy() // HOUR)
    cdf = rigor.km_cdf(
        durations, event, rigor.KM_GRID_MS * 1000, np.vstack((np.ones(len(hours)), w)), slot
    )
    medians = rigor.crossing(cdf, rigor.KM_GRID_MS)

    def report(x):
        return rounded(np.r_[x[0], np.nanquantile(x[1:], [0.025, 0.975])])

    return {
        "shock": summarize(a),
        "control": summarize(b),
        "hour_blocks": len(hours),
        "excess_pp": report(diff),
        "km_ms": report(medians),
        "finite_km_draws": int(np.isfinite(medians[1:]).sum()),
    }


def paths(archive, kind, rows):
    """Independent post-minus-pre contrasts on the complete 1 ms support, at every shift in ANY."""
    t, sign, seq, offset, mid, starts, ends = (
        archive[kind + "_" + x]
        for x in ("us", "direction", "rel_us", "offsets", "mid_cents", "market_start", "market_end")
    )
    if not np.array_equal(t, rows.index) or not np.array_equal(sign, rows.shock_direction):
        raise ValueError("Unexpected ordering of path inputs")
    full = np.full((len(t), len(ANY)), np.nan)
    before, after = np.ceil(-ANY).astype(int) + INDEX - 1, np.floor(-ANY).astype(int) + INDEX + 250
    for i, when in enumerate(t):
        l, r = offset[i : i + 2]
        path, _ = complete_path(seq[l:r], mid[l:r], starts[i] - when, ends[i] - when)
        if path is not None:
            full[i] = sign[i] * (
                (path[after] - path[before]) - (path[after - 500] - path[before - 500])
            )
    return full


def matched(a, b, sa, sb, intervals):
    t = a.index.to_numpy()
    origin = b.source_shock_us.to_numpy()
    removed, direct, parent = linked(t, b.index.to_numpy(), origin, intervals, 801000, 1050000)
    idx = a.index.get_indexer(origin)
    if np.any(idx < 0) or np.any(a.shock_direction.to_numpy()[idx] != b.shock_direction.to_numpy()):
        raise ValueError("Detached placebo")
    use = ~direct & ~parent & np.isfinite(sb[:, 0]) & np.isfinite(sa[idx, 0])
    counts = np.bincount(idx[use], minlength=len(t))
    keep = (counts > 0) & ~removed & np.isfinite(sa[:, 0])
    totals = np.zeros_like(sa)
    np.add.at(totals, idx[use], sb[use])
    every = sa[keep] - totals[keep] / counts[keep, None]
    y = every[:, ::10]  # the 5 ms steps in SHIFT
    hours = t[keep] // HOUR
    blocks = np.unique(hours)
    point = contrast(y[:, abs(SHIFT) <= 100], hours, DRAWS)
    steps = stress_paths(y, "shock")[:, : len(SHIFT) + 61]  # fixed and random errors
    broad = estimates(np.c_[steps, farthest(every)], hours, blocks, draws(len(blocks), DRAWS))
    joint, _ = bands(broad)
    adverse = joint[-61:]
    failed = np.flatnonzero(adverse[:, 1] <= 0)
    return {
        "sets": len(y),
        "controls": int(use.sum()),
        "hours": len(blocks),
        "contrast_cents": point["zero"],
        "worst_lower_100_cents": round(point["weakest_lower"], 6),
        "first_adverse_lower_nonpositive_ms": int(failed[0] * 5) if len(failed) else None,
    }


def pair_check(a, clocks):
    """Hold the observed PM messages fixed when inspecting the receipt interval."""
    d = a.dropna(subset=["baseline_receipt_us", "first_response_receipt_us"])
    rx = d.first_response_receipt_us - d.baseline_receipt_us
    src = d.first_response_source_us - d.baseline_source_us
    in_clock = affected(d.baseline_receipt_us, clocks, right=0) | affected(
        d.first_response_receipt_us, clocks, right=0
    )

    def counts(keep):
        values = (rx[keep] - src[keep]) / 1000
        return {
            "pairs": len(values),
            "receipt_reversals": int((rx[keep] < 0).sum()),
            "median_ms": round(float(values.median()), 6) if len(values) else None,
            "p95_ms": round(float(values.quantile(0.95)), 6) if len(values) else None,
        }

    return {
        "affected": counts(in_clock),
        "other": counts(~in_clock),
        "all": counts(np.ones(len(d), dtype=bool)),
    }


def reruns(name, rows, groups, before=None):
    """`before` maps a group to how far before the trigger its exclusion window starts (µs)."""
    a, b = rows
    folder, slug = RUNS[name]
    with np.load(WORK / f"windows-{slug}.npz", allow_pickle=False) as archive:
        sa, sb = paths(archive, "shock", a), paths(archive, "placebo", b)
    result = {}
    for key, intervals in groups.items():
        left = (before or {}).get(key, 0)
        bad, direct, parent = linked(
            a.index.to_numpy(), b.index.to_numpy(), b.source_shock_us.to_numpy(), intervals, left
        )
        result[key] = {
            **count_rows(a, b, intervals, left),
            "window_ms": [-left // 1000, SECOND // 1000],
            "kept": hit_km(a[~bad], b[~direct & ~parent]),
            "matched": matched(a, b, sa, sb, intervals),
        }
    baseline = json.loads((folder / "analysis/rigor-summary.json").read_text())
    check = result["all"]
    expected = baseline["response_by_horizon"]["250"]
    reference = 100 * np.array([expected["excess"], *expected["excess_ci_95"]])
    km = baseline["kaplan_meier_from_trigger"]["real"]
    if not np.allclose(reference, check["kept"]["excess_pp"], atol=1e-6, rtol=0):
        raise ValueError("Original excess or interval changed")
    if check["kept"]["km_ms"] != [km["median_ms"], *km["median_ci_95"]]:
        raise ValueError("Original KM result changed")
    if name != "perp":
        prior = json.loads((EVIDENCE / "stress.json").read_text())[name]
        paired = prior["checks"]["paired"]
        if not np.allclose(check["matched"]["contrast_cents"], paired["zero"], atol=1e-6, rtol=0):
            raise ValueError("Original matched contrast changed")
        if (
            check["matched"]["first_adverse_lower_nonpositive_ms"]
            != prior["paired_stress"]["breaks"]["adverse"]["no_positive_lower"]
        ):
            raise ValueError("Stress threshold did not reproduce")
    return result


def read_rows(folder):
    a = pd.read_csv(folder / "events.csv.gz", low_memory=False)
    a = a[a.polymarket_shift_ms == 0].set_index("shock_us").sort_index()
    b = pd.read_csv(folder / "placebo.csv.gz", low_memory=False).set_index("placebo_us").sort_index()
    return a, b


def group_indices(t, rx):
    """Return indices into the original file for four last-message conventions."""
    if not len(t):
        return {}
    order = np.lexsort((rx, t))
    ts = t[order]
    change = np.flatnonzero(np.diff(ts)) + 1
    start = np.r_[0, change]
    end = np.r_[change, len(ts)] - 1
    first = np.minimum.reduceat(order, start)
    last = np.maximum.reduceat(order, start)
    # A record with the same two stamps can remain ambiguous even after sorting by receipt.
    r = rx[order]
    stacked = np.r_[True, (r[1:] != r[:-1]) | (ts[1:] != ts[:-1])]
    earliest_of_latest = np.maximum.accumulate(np.where(stacked, np.arange(len(ts)), 0))[end]
    return {
        "stamp": ts[start],
        "n": end - start + 1,
        "last_receipt": order[end],
        "first_receipt": order[start],
        "last_file": last,
        "first_file": first,
        "first_at_last_receipt": order[earliest_of_latest],
    }


def same(a, b):
    return (a == b) | (~np.isfinite(a) & ~np.isfinite(b))


def with_silence(t, mid):
    if not len(t):
        return t, mid
    insert = np.r_[np.flatnonzero(np.diff(t) > 2 * SECOND), len(t) - 1]
    return np.insert(t, insert + 1, t[insert] + 2 * SECOND), np.insert(mid, insert + 1, np.nan)


def tape(table, market, bounds):
    """Rebuild published tops at tied timestamps, never reconstruct depth from a single row."""
    table = integer_columns(table, ("timestamp", "local_timestamp"))
    kind = pc.cast(table["event_type"], pa.string())
    snap = pc.equal(kind, "book").to_numpy(zero_copy_only=False)
    update = pc.equal(kind, "price_change").to_numpy(zero_copy_only=False)
    t = table["timestamp"].to_numpy()
    rx = table["local_timestamp"].to_numpy()
    keep = (t >= market.start) & (t < market.end) & (snap | update)
    t, rx = t[keep], rx[keep]
    bid = np.where(snap, book_top(table, "bid"), table["best_bid"].to_numpy())[keep]
    ask = np.where(snap, book_top(table, "ask"), table["best_ask"].to_numpy())[keep]
    mid = np.where((bid > 0) & (ask > bid) & (ask < 1), np.round((bid + ask) * 50, 3), np.nan)
    ids = group_indices(t, rx)
    times = ids["stamp"]
    inside = affected(times, bounds, right=0)
    original = ids["last_receipt"]
    changes = {}
    scenarios = {}
    for name in ("last_receipt", "last_file", "first_receipt", "first_at_last_receipt"):
        alt = np.where(inside, ids[name], original)
        changes[name] = int((~same(mid[original], mid[alt])).sum())
        scenarios[name] = with_silence(times, mid[alt])
    return scenarios, dict(
        groups=int(inside.sum()),
        source_ties=int(((ids["n"] > 1) & inside).sum()),
        last_receipt_ties=int(((ids["first_at_last_receipt"] != original) & inside).sum()),
        receipt_reordered=int(((ids["last_file"] != original) & inside).sum()),
        **{k + "_mid_changes": v for k, v in changes.items() if k != "last_receipt"},
    )


def tie_check(interval, rows, markets):
    """Alternative tie choices only in one clock episode. Compare each anchored window."""
    left, right = interval
    selected = {m.slug: m for m in markets if m.start < right and m.end > left}
    subsets = {}
    for sample, (a, b) in rows.items():
        for name, d in (("shock", a), ("control", b)):
            chosen = d[affected(d.index, [interval], 2 * SECOND, SECOND)]
            if not chosen.empty:
                subsets[(sample, name)] = chosen
    day = str(pd.Timestamp(left, unit="us").date())
    # A single read skips irrelevant row groups using the archived slug statistics.
    table = pq.read_table(
        RAW / f"l2-{day}.parquet",
        filters=[("market_slug", "in", sorted(selected))],
        columns=[
            "market_slug",
            "timestamp",
            "local_timestamp",
            "event_type",
            "best_bid",
            "best_ask",
            "ask_prices",
            "ask_sizes",
            "bid_prices",
            "bid_sizes",
        ],
    )
    counts = {}
    results = {}
    for slug, m in selected.items():
        subset = table.filter(pc.equal(table["market_slug"], slug))
        if not len(subset):
            raise ValueError("Missing market")
        choices, stats = tape(subset, m, [interval])
        for k, v in stats.items():
            counts[k] = counts.get(k, 0) + v
        for (sample, kind), d in subsets.items():
            segment = d[d.market_slug == slug]
            if segment.empty:
                continue
            for rule, (t, mid) in choices.items():
                slot = (
                    results.setdefault(sample, {})
                    .setdefault(kind, {})
                    .setdefault(
                        rule,
                        {
                            "n": 0,
                            "changed_hits_or_status": 0,
                            "changed_first_hit_by_1s": 0,
                            "changed_median_inputs": 0,
                        },
                    )
                )
                for row in segment.itertuples():
                    ts = row.Index
                    window = t - ts, mid, m.start - ts, m.end - ts
                    r = rigor.remeasure(
                        window, 0, row.polymarket_baseline_tick_cents, row.shock_direction
                    )
                    label = rigor.label(r, 250000)
                    elapsed = np.nan if r is None or r[0] is None else r[0]
                    changed = not same(label, row.response_250ms)
                    timing = not same(elapsed, row.first_response_lag_us)
                    survival = (
                        (r is None) != (row.baseline_status != "eligible")
                        or timing
                        or (
                            r is not None
                            and r[0] is None
                            and max(0, r[2]) != max(0, row.last_observed_rel_us)
                        )
                    )
                    if rule == "last_receipt" and (changed or timing or survival):
                        raise ValueError(f"Original quote labels did not reproduce at {ts}")
                    slot["n"] += 1
                    slot["changed_hits_or_status"] += int(changed)
                    slot["changed_first_hit_by_1s"] += int(timing)
                    slot["changed_median_inputs"] += int(survival)
    for (sample, kind), d in subsets.items():
        if results[sample][kind]["last_receipt"]["n"] != len(d):
            raise ValueError("A border market was omitted")
    return {"groups": counts, "labels": results}


def raw_minutes(interval, minutes):
    """Cross-check C1's count and unsmoothed 1% floor directly against the price-change feed."""
    left, right = interval
    day = str(pd.Timestamp(left, unit="us").date())
    table = pq.read_table(
        RAW / f"l2-{day}.parquet",
        columns=["local_timestamp", "timestamp"],
        filters=[
            ("local_timestamp", ">=", pd.Timestamp(left, unit="us").to_pydatetime()),
            ("local_timestamp", "<", pd.Timestamp(right, unit="us").to_pydatetime()),
            ("event_type", "==", "price_change"),
        ],
    )
    table = integer_columns(table, ("timestamp", "local_timestamp"))
    r = table["local_timestamp"].to_numpy()
    v = table["timestamp"].to_numpy()
    if not len(r) or np.any(r < left) or np.any(r >= right):
        raise ValueError("Invalid raw time cut")
    order = np.lexsort((v, r))
    r, v = r[order], v[order]
    pair = np.r_[True, (np.diff(r) != 0) | (np.diff(v) != 0)]
    r, v = r[pair], v[pair]
    start = left // MINUTE
    n = (right - left) // MINUTE
    slots = r // MINUTE - start
    counts = np.bincount(slots, minlength=n)
    target = minutes.loc[start : start + n - 1]
    if not np.array_equal(counts, target.n_pm_change):
        raise ValueError("Receipt-minute counts disagree")
    diffs = r - v
    boundaries = np.r_[0, np.cumsum(counts)]
    floor = np.full(n, np.nan)
    min_count = json.loads(SUMMARY.read_text())["inputs"]["min_count"]
    for j in np.flatnonzero(counts >= min_count):
        i = int(0.01 * (counts[j] - 1))
        floor[j] = np.partition(diffs[boundaries[j] : boundaries[j + 1]], i)[i] / 1000
    if not np.allclose(floor, target.floor_raw_pm_change, equal_nan=True, atol=1e-9, rtol=0):
        raise ValueError("Receipt-minus-stamp floors disagree")
    return {
        "minutes": int(n),
        "distinct_pairs": len(r),
        "rows": len(table),
        "usable_floors": int(np.isfinite(floor).sum()),
    }


def incident(interval, rows, low):
    start, end = interval

    def display(t):
        return pd.Timestamp(t, unit="us").strftime("%Y-%m-%d %H:%M")

    minutes = np.arange(start, end, MINUTE, dtype=np.int64)
    return {
        "start": display(start),
        "end": display(end - MINUTE),
        "minutes": len(minutes),
        "low_minutes": int(affected(minutes, low, right=0).sum()),
        "samples": {key: count_rows(a, b, [interval]) for key, (a, b) in rows.items()},
    }


def second_incident(interval, rows, low):
    """X9 spans: exact second bounds (end exclusive) and the two-sided trigger window."""
    start, end = interval

    def display(t):
        return pd.Timestamp(t, unit="us").strftime("%Y-%m-%d %H:%M:%S")

    return {
        "start": display(start),
        "end": display(end),
        "seconds": int((end - start) // SECOND),
        "low_minutes": int(
            affected(np.arange(start // MINUTE, -(-end // MINUTE)) * MINUTE, low, right=0).sum()
        ),
        "samples": {key: count_rows(a, b, [interval], SECOND) for key, (a, b) in rows.items()},
    }


def dose_audit(rows, markets, clocks):
    """Check if each retrospective valuation would pass an opening-receipt cutoff.

    This sensitivity compares timestamps on different clocks, solely as recorded.
    Keep the historical valuation model fixed, including its use of Binance spot
    for all three samples. It never feeds the receipt-only forecasting exercise.
    """
    from tools.speed_bump.tape import load_oracle, load_reference
    from tools.speed_bump.study import anchor_prices, fair_value

    indexed = {m.slug: m for m in markets}
    records = {k: [] for k in rows}
    days = sorted(set().union(*(set(a.day_utc) for a, b in rows.values())))
    for day in days:
        oracle = load_oracle(RAW, day)
        ref = load_reference(RAW, day)
        mapping = {}
        for name, (a, _) in rows.items():
            for row in a[a.day_utc == day].itertuples():
                m = indexed[row.market_slug]
                if m.slug not in mapping:
                    mapping[m.slug] = anchor_prices(m, oracle, ref)
                strike, ready, basis, _ = mapping[m.slug]
                ts = row.Index
                q0 = fair_value(ref, m, ts - 100000, strike, basis)
                q1 = fair_value(ref, m, ts, strike, basis)
                if q0 is None or q1 is None:
                    continue
                bin_name = rigor.dose_bin(
                    row.shock_direction * (q1 - q0) / (row.polymarket_baseline_tick_cents / 100)
                )
                records[name].append((ts, ready, bin_name, row.response_250ms))
    result = {}
    for name, vals in records.items():
        baseline = json.loads((RUNS[name][0] / "analysis/rigor-summary.json").read_text())
        model = baseline["dose_response_at_250ms"]
        d = pd.DataFrame(vals, columns=["ts", "ready", "bin", "hit"])
        before = d.ready < d.ts - 100000
        gate = d.ready < d.ts
        bins = {}
        for key, cell in model.items():
            all_rows = d.bin == key
            group = d.loc[all_rows, "hit"]
            if (len(group), group.count(), group.sum()) != (
                cell["shocks"],
                cell["real"]["scored"],
                cell["real"]["hits"],
            ):
                raise ValueError("Retrospective dose labels changed")
            filtered = d.loc[all_rows & before, "hit"]
            bins[key] = {
                "n": len(group),
                "rate": round(float(group.mean()), 6),
                "kept": len(filtered),
                "scored": int(filtered.count()),
                "hits": int(filtered.sum()),
                "kept_rate": round(float(filtered.mean()), 6),
            }
        clock = affected(d.ready, clocks, right=0)
        result[name] = {
            "finite": len(d),
            "unready_at_trigger": int((~gate).sum()),
            "unready_at_lookback": int((~before).sum()),
            "opening_ready_in_clock_episode": int(clock.sum()),
            "unready_at_lookback_and_in_clock_episode": int((clock & ~before).sum()),
            "bins": bins,
        }
    return result


def main():
    pm = json.loads(SUMMARY.read_text())
    minutes = pd.read_csv(MINUTES, index_col="minute")
    low, runs, broad, clocks = incidence(minutes)
    if runs != spans(pm["episodes"]["capture_drops"]) or clocks != spans(
        pm["episodes"]["floor_excursions"]
    ):
        raise ValueError("C1 episodes and minute reconstruction disagree")
    if (len(runs), len(broad), len(clocks)) != (7, 3, 2):
        raise ValueError("Unexpected episode list")
    edges = json.loads(EDGES.read_text())
    second = second_spans(edges)
    if len(second) != 4:
        raise ValueError("Unexpected second-level span list")
    rows = {name: read_rows(folder) for name, (folder, _) in RUNS.items()}
    groups = {
        "all": [],
        "low": low,
        "runs": runs,
        "broad": broad,
        "clocks": clocks,
        "combined": runs + clocks,
        "broad_and_clocks": broad + clocks,
    }
    # X9: the same minute spans with a two-sided window, then C4's second-level spans.
    two_sided = {
        "runs_two_sided": runs,
        "broad_two_sided": broad,
        "clocks_two_sided": clocks,
        "combined_two_sided": runs + clocks,
        "broad_and_clocks_two_sided": broad + clocks,
        "second": second,
        "second_and_clocks": second + clocks,
    }
    incidents = {
        k: [incident(i, rows, low) for i in groups[k]] for k in ("low", "runs", "broad", "clocks")
    }
    diagnostic = {key: sum(x["minutes"] for x in group) for key, group in incidents.items()}
    incidents["second"] = [second_incident(i, rows, low) for i in second]
    diagnostic["second_seconds"] = sum(x["seconds"] for x in incidents["second"])
    diagnostic["zero_minutes"] = int(minutes.n_pm_change.eq(0).sum())
    diagnostic["represented_minutes"] = len(minutes)
    diagnostic["combined"] = int(
        affected(minutes.index.to_numpy() * MINUTE, runs + clocks, right=0).sum()
    )
    diagnostic["broad_and_clocks"] = int(
        affected(minutes.index.to_numpy() * MINUTE, broad + clocks, right=0).sum()
    )
    print("Minute groups", diagnostic, flush=True)
    checks = []
    for interval in broad + clocks:
        checks.append(raw_minutes(interval, minutes))
    # The reported price-change shift at the switch uses a centered outlier screen.
    # Recheck with unsmoothed observations and verify the raw counts for all 12 hours.
    pivot = at("2026-08-17 11:00")
    checks.append(raw_minutes((pivot - 6 * HOUR, pivot + 6 * HOUR), minutes))
    tests = pm["events"]["taker_delay_50ms"]["tests"]
    changes = {}
    for h in (1, 6):
        key = f"{h}h"
        series = minutes.floor_raw_pm_change
        central = pivot // MINUTE
        diff = (
            series.loc[central : central + 60 * h - 1].median()
            - series.loc[central - 60 * h : central - 1].median()
        )
        changes[key] = {
            "raw_ms": round(float(diff), 5),
            "filtered_ms": tests[key]["pm_change"]["change"],
        }
    diagnostic["price_change_floor_shift"] = changes
    diagnostic["trade_minus_change_ms"] = pm["gaps_ms"]["pm_trade_minus_pm_change"]
    print("Raw verification passed", checks, flush=True)
    markets = load_markets(RAW)
    for episode, source, interval in zip(
        incidents["clocks"], pm["episodes"]["floor_excursions"], clocks, strict=True
    ):
        episode["deviation_ms"] = source["deviation"]
        episode["ties"] = tie_check(interval, rows, markets)
        print("Tie check", episode["start"], episode["ties"]["groups"], flush=True)
    result = {
        "schema": "episodes-v1",
        "source": "PMData receipt minutes, UTC, inclusive final minute",
        "minutes": diagnostic,
        "incidents": incidents,
        "raw_check": checks,
        "seed": 421,
        "draws": DRAWS,
        "samples": {},
        "receipt_pairs": {},
        "sha256": {
            f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in (SUMMARY, MINUTES, EDGES)
        },
        "x9": {
            "source": "reports/timebase/pmdata-aug2026/edges.json; spans end-exclusive, whole seconds",
            "window_ms": [-1000, 1000],
            "spans": [
                [pd.Timestamp(x, unit="us").isoformat(), pd.Timestamp(y, unit="us").isoformat()]
                for x, y in second
            ],
        },
    }
    for name, pair in rows.items():
        result["samples"][name] = reruns(
            name, pair, {**groups, **two_sided}, {k: SECOND for k in two_sided}
        )
        result["receipt_pairs"][name] = pair_check(pair[0], clocks)
        print(
            name,
            "seven runs and two clock episodes removed",
            result["samples"][name]["combined"],
            flush=True,
        )
    result["dose_audit"] = dose_audit(rows, markets, clocks)
    json_write(EVIDENCE / "episodes.json", result)


if __name__ == "__main__":
    main()
