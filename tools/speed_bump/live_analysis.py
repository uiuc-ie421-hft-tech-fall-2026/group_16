"""Analyse one live recorder run on two clock bases (analysis plan S11).

Venue basis: Binance trade time T and Polymarket's message timestamp, the clocks the August archive uses.
Receipt basis: this laptop's receipt time for both feeds, read from one monotonic clock and anchored to UTC
at the first message, so a wall-clock adjustment during the run cannot move it.

A receipt time minus a venue stamp mixes network delay, software queueing and the offset between two clocks.
It is reported as that difference and never as latency. The frozen detector and response rule are applied
unchanged on each basis. With a run of a few hours, intervals resample 5-minute contracts instead of UTC hours.

The monotonic clock stops while macOS sleeps, so the receipt clock is valid only until the first sleep. Records
after the first jump of more than 1 s in wall minus monotonic time are dropped, and only complete 5-minute
contracts inside the remaining span are analysed.
"""

from argparse import ArgumentParser
from array import array
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import json
import re
from pathlib import Path
from types import SimpleNamespace

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator, PercentFormatter
import numpy as np

from .hy_lead_lag import LAGS_MS, hy_by_hour, intervals, realized_by_hour, summarize_pair
from .lead_lag import GAP, placebo_draws
from .lead_lag_results import BLUE, MUTED, NAVY, ORANGE, setup_axes, subtitle
from .lead_lag_rigor import GREY, HORIZONS_MS, Resampler, excess, finite, km_group, km_report, label, remeasure
from .run import THRESHOLD_BPS
from .tape import SECOND, build_reference

MS = 1000
TENOR = 300 * SECOND
BLOCK = TENOR
MATCH = 500 * MS
PRICE = 10_000                     # prices are held as integers in units of 0.0001
BASES = {"venue": "venue clocks: Binance trade time T and Polymarket message timestamp",
         "receipt": "this laptop's receipt clock for both feeds"}
QUANTILES = (1, 5, 25, 50, 75, 95, 99)
DEFAULT_TICK_CENTS = 1.0
ECDF_LEVELS = np.round(np.arange(.5, 100, .5), 1)
CHANGELOG_150MS = (datetime(2026, 9, 4, 14, tzinfo=timezone.utc), datetime(2026, 12, 18, 15, tzinfo=timezone.utc))
SLEEP_JUMP = SECOND                # wall minus monotonic time moving this much means the laptop slept


def units(value):
    return -1 if value in (None, "") else int(round(float(value) * PRICE))


class Run:
    """Columns parsed from the gzipped JSON lines of one recorder run."""

    def __init__(self, folder):
        meta_path = folder / "meta.json"
        self.meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        files = self.meta.get("files") or sorted(p.name for p in folder.glob("capture-*.jsonl.gz"))
        self.contracts = {c["up_token"]: c for c in self.meta.get("contracts", [])}
        self.recover = not self.contracts          # an interrupted run has no meta.json
        self.seen = {}
        self.binance = {key: array("q") for key in ("T", "E", "receipt", "wall")}
        self.price = array("d")
        self.quotes = defaultdict(lambda: {key: array("q") for key in ("venue", "receipt", "seq", "bid", "ask")})
        self.ticks = defaultdict(list)
        self.counts = Counter()
        self.anchor, seq = None, 0
        self.sleep, last_good = None, None
        for name in files:
            with gzip.open(folder / name, "rt", encoding="utf-8") as stream:
                for line in stream:
                    record = json.loads(line)
                    if self.anchor is None:
                        self.anchor = (record["receive_utc_us"], record["receive_monotonic_ns"])
                    receipt = self.anchor[0] + (record["receive_monotonic_ns"] - self.anchor[1]) // 1000
                    if self.sleep is not None or abs(record["receive_utc_us"] - receipt) > SLEEP_JUMP:
                        if self.sleep is None:
                            self.sleep = {"first_record_after_wake_utc_us": record["receive_utc_us"]}
                        self.counts["records_after_first_sleep"] += 1
                        continue
                    last_good = receipt if last_good is None else max(last_good, receipt)
                    message = record["message"]
                    if record["source"] == "binance":
                        if isinstance(message, dict) and message.get("e") == "aggTrade":
                            self.binance["T"].append(int(message["T"]) * MS)
                            self.binance["E"].append(int(message["E"]) * MS)
                            self.binance["receipt"].append(receipt)
                            self.binance["wall"].append(record["receive_utc_us"])
                            self.price.append(float(message["p"]))
                        continue
                    for event in message if isinstance(message, list) else [message]:
                        if isinstance(event, dict) and "timestamp" in event:
                            seq += 1
                            self.read_event(event, int(event["timestamp"]) * MS, receipt, seq,
                                            record.get("contracts", []))
        if self.recover:
            self.resolve_up_tokens()
        if self.sleep is not None:
            self.sleep["last_receipt_before_sleep_utc_us"] = last_good
        # Complete contracts only: from the first boundary after the first message to the last one before the
        # end of the continuous receipt clock.
        self.window = (-(-self.anchor[0] // TENOR) * TENOR, last_good // TENOR * TENOR)

    def track(self, token, slugs):
        """Keep the Up token's rows. Messages also carry the Down token, so a run without meta.json keeps
        every token seen with a single contract and resolves which one is Up after reading."""
        if token in self.contracts:
            return True
        if self.recover and token and len(slugs) == 1:
            self.seen.setdefault(token, slugs[0])
            return True
        return False

    def resolve_up_tokens(self):
        from .live_recorder import contract          # public Gamma lookup, as the recorder does
        for slug in sorted(set(self.seen.values())):
            info = contract(int(slug.rsplit("-", 1)[1]))
            if self.seen.get(info["up_token"]) == slug:
                self.contracts[info["up_token"]] = info

    def add(self, token, venue, receipt, seq, bid, ask):
        columns = self.quotes[token]
        for key, value in (("venue", venue), ("receipt", receipt), ("seq", seq), ("bid", bid), ("ask", ask)):
            columns[key].append(value)

    def read_event(self, event, venue, receipt, seq, slugs):
        kind = event.get("event_type")
        self.counts[f"polymarket_{kind}"] += 1
        if kind == "book" and self.track(event.get("asset_id"), slugs):
            token = event["asset_id"]
            bids = [units(level["price"]) for level in event.get("bids", []) if float(level["size"]) > 0]
            asks = [units(level["price"]) for level in event.get("asks", []) if float(level["size"]) > 0]
            self.add(token, venue, receipt, seq, max(bids, default=-1), min(asks, default=-1))
            if event.get("tick_size"):
                self.ticks[token].append((venue, receipt, float(event["tick_size"]) * 100))
        elif kind == "price_change":
            last = {}
            for change in event.get("price_changes", []):
                if self.track(change.get("asset_id"), slugs):
                    last[change["asset_id"]] = change
            for token, change in last.items():
                self.add(token, venue, receipt, seq, units(change.get("best_bid")), units(change.get("best_ask")))
        elif kind == "tick_size_change" and self.track(event.get("asset_id"), slugs):
            self.ticks[event["asset_id"]].append((venue, receipt, float(event["new_tick_size"]) * 100))

    def markets(self):
        out = {}
        for token, info in self.contracts.items():
            start = int(info["start"]) * SECOND
            if not self.window[0] <= start <= self.window[1] - TENOR:
                continue
            out[info["slug"]] = SimpleNamespace(slug=info["slug"], token=token, start=start, end=start + TENOR,
                                                taker_delay=info.get("taker_delay"))
        return out

    def binance_tape(self, basis):
        times = np.frombuffer(self.binance["T" if basis == "venue" else "receipt"], dtype=np.int64)
        order = np.argsort(times, kind="stable")
        return times[order], np.frombuffer(self.price, dtype=np.float64)[order]

    def quote_series(self, market, basis):
        """Published-touch midpoint in cents (NaN when invalid), last row per timestamp, from the open."""
        columns = self.quotes.get(market.token)
        if columns is None or not len(columns["seq"]):
            return None
        t = np.frombuffer(columns[basis], dtype=np.int64)
        order = np.lexsort((np.frombuffer(columns["seq"], dtype=np.int64), t))
        t = t[order]
        bid = np.frombuffer(columns["bid"], dtype=np.int64)[order]
        ask = np.frombuffer(columns["ask"], dtype=np.int64)[order]
        keep = np.r_[t[1:] != t[:-1], True] & (t >= market.start)
        t, bid, ask = t[keep], bid[keep], ask[keep]
        valid = (bid > 0) & (bid < ask) & (ask < PRICE)
        return t, np.where(valid, (bid + ask) / 200.0, np.nan)   # (bid + ask) / 2 in 0.0001 units -> cents

    def tick_cents(self, market, basis, ts):
        """Tick in force strictly before ts, as lead_lag.tick_at() does; 1 cent by default."""
        k = 0 if basis == "venue" else 1
        before = sorted((row[k], row[2]) for row in self.ticks.get(market.token, []) if row[k] < ts)
        return before[-1][1] if before else DEFAULT_TICK_CENTS


def with_silence(t, mid):
    """Insert the frozen rule's silence marks: GAP after any quote followed by a gap longer than GAP."""
    gaps = np.flatnonzero(np.diff(t) > GAP)
    marks = np.r_[t[gaps] + GAP, t[-1:] + GAP]
    times, mids = np.r_[t, marks], np.r_[mid, np.full(len(marks), np.nan)]
    order = np.argsort(times, kind="stable")
    return times[order], mids[order]


def score(series, market, ts, tick, direction):
    t, mid = series
    return remeasure((t - ts, mid, market.start - ts, market.end - ts), 0, tick, direction)


def event_study(run, basis, day):
    times, prices = run.binance_tape(basis)
    reference = build_reference(times, prices, times[0] // SECOND * SECOND, (times[-1] // SECOND + 1) * SECOND)
    detected = list(reference.jumps(THRESHOLD_BPS))
    shocks = [jump for jump in detected if run.window[0] <= jump.ts < run.window[1]]
    markets = run.markets()
    series = {}
    for slug, market in markets.items():
        raw = run.quote_series(market, basis)
        if raw is not None and len(raw[0]):
            series[slug] = with_silence(*raw)
    covered = sorted((markets[slug].start, slug) for slug in series)
    starts = np.asarray([s for s, _ in covered], dtype=np.int64)

    def market_at(ts):
        i = int(np.searchsorted(starts, ts, side="right")) - 1
        return markets[covered[i][1]] if i >= 0 and ts < markets[covered[i][1]].end else None

    real, real_results, jobs = [], [], defaultdict(list)
    for jump in shocks:
        market = market_at(jump.ts)
        result = None
        if market is not None:
            result = score(series[market.slug], market, jump.ts, run.tick_cents(market, basis, jump.ts),
                           jump.direction)
            jobs[market.slug].append((jump, None))
        real.append(SimpleNamespace(hour=jump.ts // BLOCK, ts=jump.ts, direction=jump.direction, bps=jump.bps,
                                    slug=market.slug if market else None))
        real_results.append(result)
    draws = placebo_draws(day, {slug: (markets[slug], jobs[slug]) for slug in jobs},
                          [(jump, None) for jump in detected]) if jobs else []
    placebo = [SimpleNamespace(hour=ts // BLOCK, ts=ts) for _, ts, _ in draws]
    placebo_results = [score(series[m.slug], m, ts, run.tick_cents(m, basis, ts), source.direction)
                       for m, ts, source in draws]
    return SimpleNamespace(real=real, real_results=real_results, placebo=placebo,
                           placebo_results=placebo_results, series=series, markets=markets)


def study_summary(study):
    resampler = Resampler([e.hour for e in study.real + study.placebo])
    eligible = sum(r is not None for r in study.real_results)
    out = {"shocks": len(study.real), "eligible_shocks": eligible, "placebo_times": len(study.placebo),
           "eligible_placebo_times": sum(r is not None for r in study.placebo_results),
           "contracts_with_shocks": len({e.slug for e in study.real if e.slug})}
    if not eligible or not out["eligible_placebo_times"]:
        return out
    out["response_by_horizon"] = {
        str(h): excess(resampler.share(study.real, [label(r, h * MS) for r in study.real_results]),
                       resampler.share(study.placebo, [label(r, h * MS) for r in study.placebo_results]))
        for h in HORIZONS_MS}
    km = km_report(km_group(resampler, study.real, study.real_results),
                   km_group(resampler, study.placebo, study.placebo_results))
    out["km"] = {name: {k: v for k, v in km[name].items() if k not in ("cumulative_response", "ci_low", "ci_high")}
                 for name in ("real", "placebo")} | {"excess_at_ms": km["excess_at_ms"]}
    out["km_curve"] = {"grid_ms": km["grid_ms"], "real": km["real"]["cumulative_response"],
                       "placebo": km["placebo"]["cumulative_response"]}
    return out


def match(first, second):
    """One-to-one same-sign pairs within ±500 ms, closest first."""
    times = np.asarray([e.ts for e in second], dtype=np.int64)
    candidates = []
    for i, event in enumerate(first):
        lo = int(np.searchsorted(times, event.ts - MATCH, side="left"))
        hi = int(np.searchsorted(times, event.ts + MATCH, side="right"))
        candidates += [(abs(int(times[j]) - event.ts), i, j) for j in range(lo, hi)
                       if second[j].direction == event.direction]
    pairs, used_first, used_second = [], set(), set()
    for _, i, j in sorted(candidates):
        if i not in used_first and j not in used_second:
            pairs.append((i, j))
            used_first.add(i)
            used_second.add(j)
    return sorted(pairs)


def spread(values_ms):
    values = np.asarray(values_ms, dtype=float)
    if not len(values):
        return None
    return {"n": int(len(values)), "min": float(values.min()),
            **{f"p{q}": float(np.percentile(values, q)) for q in QUANTILES}}


def hy_basis(run, study, basis):
    tx, px = run.binance_tape(basis)
    lx = np.log(px)
    parts = []
    for slug, (t, mid) in study.series.items():
        market = study.markets[slug]
        keep = np.isfinite(t) & (t >= market.start) & (t < market.end)
        if keep.sum() > 1:
            parts.append(intervals(t[keep], mid[keep]))
    a, b, dy, seg_start, seg_end = (np.concatenate([p[i] for p in parts]) for i in range(5))
    blocks, cov = hy_by_hour(tx, lx, a, b, dy, LAGS_MS * MS, block=BLOCK)
    rx_blocks, rx = realized_by_hour(tx, lx, seg_start, seg_end, block=BLOCK)
    uy, slot = np.unique(b // BLOCK, return_inverse=True)
    ry = np.bincount(slot, weights=dy ** 2, minlength=len(uy))
    part = {"cov": dict(zip(blocks.tolist(), cov.tolist())), "rv_lead": dict(zip(rx_blocks.tolist(), rx.tolist())),
            "rv_lag": dict(zip(uy.tolist(), ry.tolist()))}
    return summarize_pair([part]) | {"polymarket_midpoint_changes": int(len(dy)), "binance_trades": int(len(tx)),
                                     "blocks": "5-minute contracts"}


def signed(value, digits=0):
    text = f"{abs(value):,.{digits}f}"
    return ("−" if value < 0 else "+") + text


def clock_note(check):
    """'+2 ms ± 26 ms' from an sntp line such as '+0.002375 +/- 0.025538 time.apple.com 17.253.20.45'."""
    found = re.match(r"\s*([+-]?[\d.]+)\s*\+/-\s*([\d.]+)", (check or {}).get("output", ""))
    return f"{signed(float(found[1]) * 1000)} ms ± {float(found[2]) * 1000:.0f} ms" if found else "unavailable"


def taker_delay(start_us):
    """The crypto taker delay in force per Polymarket's changelog: 150 ms from Sept 4 until the planned Dec 18 change."""
    when = datetime.fromtimestamp(start_us / SECOND, timezone.utc)
    return "150 ms" if CHANGELOG_150MS[0] <= when < CHANGELOG_150MS[1] else None


def figure_line(summary):
    low, high = summary["analysis_window_utc"]
    parts = ["Public Binance spot and Polymarket BTC 5-minute feeds on one laptop in Champaign, Illinois",
             f"{low[:10]}, {low[11:16]}–{high[11:16]} UTC", f"{summary['contracts']} complete contracts"]
    if summary.get("taker_delay_from_changelog"):
        parts.append(f"taker delay {summary['taker_delay_from_changelog']}")
    return "  |  ".join(parts)


def plot(file, summary, august):
    stamps = summary["stamp_differences_ms"]
    fig, axes = plt.subplots(1, 2, figsize=(13.2, 5.6))
    fig.subplots_adjust(left=.07, right=.975, top=.76, bottom=.24, wspace=.22)
    subtitle(fig, "In December, Polymarket quotes still follow Binance, but more slowly", figure_line(summary))

    ax = axes[0]
    setup_axes(ax, "Share of messages")
    levels = np.asarray(stamps["ecdf"]["levels"]) / 100
    for key, color, name in (("binance_receipt_minus_trade_time", BLUE, "Binance: receipt − trade time T"),
                             ("polymarket_receipt_minus_timestamp", ORANGE,
                              "Polymarket: receipt − message timestamp")):
        q = stamps[key]
        ax.plot(stamps["ecdf"][key], levels, color=color, lw=2.2,
                label=f"{name}\nmedian {q['p50']:,.0f} ms, p95 {q['p95']:,.0f} ms")
        ax.plot([q["p50"]], [.5], "o", color=color, ms=7, markeredgecolor="white", markeredgewidth=1.5)
    ax.set_xscale("log")
    ax.set_xlim(30, 5000)
    ax.xaxis.set_major_locator(FixedLocator([30, 50, 100, 200, 500, 1000, 2000, 5000]))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}"))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.set_ylim(0, 1.02)
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    ax.legend(loc="lower right", frameon=False, fontsize=8.5, labelcolor=NAVY, handlelength=1.6)
    ax.set_xlabel("Receipt time minus the venue's own stamp (ms, log scale)", color=NAVY)
    ax.set_title("A. Each feed reaches this laptop with its own delay", loc="left", fontsize=12, color=NAVY, pad=10)

    ax = axes[1]
    setup_axes(ax, "Shocks with a one-tick response")
    ax.plot(august["grid_ms"], august["real"]["cumulative_response"], color=ORANGE, lw=1.6, alpha=.35,
            label="August 14–21, venue clocks")
    for basis, style, name in (("venue", "-", "venue clocks"), ("receipt", "--", "laptop receipt clock")):
        study = summary["event_study"][basis]
        curve, median = study["km_curve"], study["km"]["real"]["median_ms"]
        ax.plot(curve["grid_ms"], curve["real"], color=ORANGE, lw=2.2, ls=style,
                label=f"December, {name}")
        ax.plot(curve["grid_ms"], curve["placebo"], color=GREY, lw=2, ls=style)
        ax.plot([median], [.5], "o", color=ORANGE, ms=7, markeredgecolor="white", markeredgewidth=1.5)
    ax.plot([], [], color=GREY, lw=2, label="December placebo times")
    ax.set_xlim(0, 1000)
    ax.set_ylim(0, 1)
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    ax.legend(loc="lower right", bbox_to_anchor=(1, .27), frameon=False, fontsize=8.5, labelcolor=NAVY)
    ax.set_xlabel("Time from Binance shock trigger (ms)", color=NAVY)
    ax.set_title("B. Time to first one-tick quote response", loc="left", fontsize=12, color=NAVY, pad=10)

    venue, receipt = (summary["event_study"][b] for b in ("venue", "receipt"))
    drift = stamps["wall_minus_monotonic_receipt_range"]
    notes = ("Receipt times use one monotonic clock anchored to UTC at the first message (sntp offset "
             f"{clock_note(summary['clock_before'])} before the run); over the window it drifted "
             f"{drift[1] - drift[0]:.0f} ms from the NTP-disciplined wall clock.",
             "Receipt minus a venue stamp mixes network delay, queueing and clock offset; it is not a latency. "
             "Placebo times come from the same contracts (solid: venue clocks, dashed: receipt clock).",
             f"Panel B: Kaplan–Meier with censoring. Dots mark medians: {venue['km']['real']['median_ms']:.0f} ms on "
             f"venue clocks ({venue['eligible_shocks']} shocks), {receipt['km']['real']['median_ms']:.0f} ms on the "
             f"receipt clock ({receipt['eligible_shocks']}); August {august['real']['median_ms']:.0f} ms.")
    for y, note in zip((.1, .07, .04), notes):
        fig.text(.07, y, note, color=MUTED, fontsize=8)
    fig.savefig(file, dpi=200, facecolor="white")
    plt.close(fig)


def iso(us):
    return datetime.fromtimestamp(us / SECOND, timezone.utc).isoformat(timespec="milliseconds")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, help="run folder; default: the latest under data/local/btc-lead-lag/live")
    parser.add_argument("--out", type=Path, default=Path("reports/btc-lead-lag/live"))
    parser.add_argument("--august", type=Path, default=Path("reports/btc-lead-lag/analysis/rigor-summary.json"),
                        help="August summary whose Kaplan–Meier curve is drawn for reference")
    parser.add_argument("--replot", action="store_true", help="Redraw the figure from --out/live-summary.json")
    args = parser.parse_args()
    august = json.loads(args.august.read_text())["kaplan_meier_from_trigger"]
    if args.replot:
        plot(args.out / "appendix-live-run.png", json.loads((args.out / "live-summary.json").read_text()), august)
        print("replotted")
        return
    folder = args.run or max(p for p in Path("data/local/btc-lead-lag/live").iterdir() if p.is_dir())
    run = Run(folder)
    day = datetime.fromtimestamp(run.anchor[0] / SECOND, timezone.utc).strftime("%Y-%m-%d")
    low, high = run.window
    T, E = (np.frombuffer(run.binance[k], dtype=np.int64) for k in ("T", "E"))
    receipt, wall = (np.frombuffer(run.binance[k], dtype=np.int64) for k in ("receipt", "wall"))
    keep = (receipt >= low) & (receipt < high)
    T, E, receipt, wall = T[keep], E[keep], receipt[keep], wall[keep]
    complete = run.markets()
    tokens = [m.token for m in complete.values() if m.token in run.quotes]
    poly_receipt = np.concatenate([np.frombuffer(run.quotes[t]["receipt"], dtype=np.int64) for t in tokens])
    poly_venue = np.concatenate([np.frombuffer(run.quotes[t]["venue"], dtype=np.int64) for t in tokens])
    keep = (poly_receipt >= low) & (poly_receipt < high)
    poly_receipt, poly_venue = poly_receipt[keep], poly_venue[keep]
    stamps = {"binance": (receipt - T) / MS, "polymarket": (poly_receipt - poly_venue) / MS}
    studies = {basis: event_study(run, basis, day) for basis in BASES}
    summary = {
        "run": folder.name, "policy": run.meta.get("policy"), "started_utc": run.meta.get("started_utc"),
        "finished_utc": run.meta.get("finished_utc"), "clock_before": run.meta.get("clock_before"),
        "clock_after": run.meta.get("clock_after"), "recorder_counts": run.meta.get("counts"),
        "analysis_window_utc": [iso(low), iso(high)],
        "window_rule": "complete 5-minute contracts received before the first jump of more than 1 s in wall "
                       "minus monotonic time (the monotonic clock stops while the laptop sleeps)",
        "first_sleep": None if run.sleep is None else {
            "last_receipt_before_sleep_utc": iso(run.sleep["last_receipt_before_sleep_utc_us"]),
            "first_record_after_wake_utc": iso(run.sleep["first_record_after_wake_utc_us"]),
            "records_dropped": run.counts["records_after_first_sleep"]},
        "message_counts": dict(run.counts) | {"binance_aggTrade_in_window": int(len(T)),
                                              "polymarket_up_rows_in_window": int(len(poly_receipt))},
        "taker_delay_from_changelog": taker_delay(low),
        "contracts_recorded": len(run.contracts),
        "contracts": len(complete),
        "taker_delay_flags": dict(Counter(str(m.taker_delay) for m in complete.values())),
        "bases": BASES,
        "stamp_differences_ms": {
            "note": "receipt minus a venue stamp = network delay + software queueing + clock offset; not latency",
            "binance_receipt_minus_trade_time": spread(stamps["binance"]),
            "binance_receipt_minus_event_time": spread((receipt - E) / MS),
            "binance_event_minus_trade_time": spread((E - T) / MS),
            "polymarket_receipt_minus_timestamp": spread(stamps["polymarket"]),
            "ecdf": {"levels": ECDF_LEVELS.tolist(),
                     "binance_receipt_minus_trade_time": np.percentile(stamps["binance"], ECDF_LEVELS).tolist(),
                     "polymarket_receipt_minus_timestamp": np.percentile(stamps["polymarket"], ECDF_LEVELS).tolist()},
            "wall_minus_monotonic_receipt_range": [float(np.min(wall - receipt) / MS),
                                                   float(np.max(wall - receipt) / MS)],
        },
        "event_study": {basis: study_summary(study) for basis, study in studies.items()},
        "hayashi_yoshida": {basis: hy_basis(run, studies[basis], basis) for basis in BASES},
    }
    blocks = []
    for start in range(low, high, TENOR):
        pm = stamps["polymarket"][(poly_receipt >= start) & (poly_receipt < start + TENOR)]
        bn = stamps["binance"][(receipt >= start) & (receipt < start + TENOR)]
        blocks.append({"start_utc": iso(start), "polymarket_up_rows": int(len(pm)),
                       "polymarket_p50_ms": float(np.median(pm)) if len(pm) else None,
                       "polymarket_share_over_1s": float(np.mean(pm > 1000)) if len(pm) else None,
                       "binance_trades": int(len(bn)), "binance_p50_ms": float(np.median(bn)) if len(bn) else None,
                       "binance_p95_ms": float(np.percentile(bn, 95)) if len(bn) else None})
    summary["stamp_differences_ms"]["polymarket_share_over_1s"] = float(np.mean(stamps["polymarket"] > 1000))
    summary["stamp_differences_ms"]["by_contract"] = blocks
    venue, observer = studies["venue"], studies["receipt"]
    pairs = match(venue.real, observer.real)
    trigger_gap = [(observer.real[j].ts - venue.real[i].ts) / MS for i, j in pairs]
    lag_gap = [(observer.real_results[j][0] - venue.real_results[i][0]) / MS for i, j in pairs
               if venue.real_results[i] and observer.real_results[j]
               and venue.real_results[i][0] is not None and observer.real_results[j][0] is not None]
    summary["matched_shocks"] = {
        "rule": "same sign, nearest trigger within ±500 ms, one-to-one",
        "pairs": len(pairs), "receipt_trigger_minus_venue_trigger_ms": spread(trigger_gap),
        "receipt_lag_minus_venue_lag_ms": spread(lag_gap),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "live-summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    plot(args.out / "appendix-live-run.png", summary, august)
    brief = {k: summary[k] for k in ("contracts", "taker_delay_flags", "message_counts")}
    brief["stamps_p50"] = {k: v["p50"] for k, v in summary["stamp_differences_ms"].items()
                           if isinstance(v, dict) and "p50" in v}
    for basis in BASES:
        study, hy = summary["event_study"][basis], summary["hayashi_yoshida"][basis]
        brief[basis] = {"shocks": study["shocks"], "eligible": study["eligible_shocks"],
                        "km_median_ms": study.get("km", {}).get("real", {}).get("median_ms"),
                        "km_median_ci": study.get("km", {}).get("real", {}).get("median_ci_95"),
                        "by_250ms": study.get("response_by_horizon", {}).get("250"),
                        "hy_peak_ms": hy["peak_lag_ms"], "hy_peak_ci": hy["peak_lag_ci_95"],
                        "hy_llr": hy["lead_lag_ratio"]}
    brief["matched"] = summary["matched_shocks"]
    print(json.dumps(brief, indent=1))


if __name__ == "__main__":
    main()
