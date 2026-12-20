"""PMData's August 2026 archive on its collector's receipt clock.

The archive gives every Polymarket message and every Chainlink report the collector's receipt time.
- Receipt minus the source's own stamp equals (collector clock − source clock) + delivery delay.
- So its floor per minute moves only when one of those clocks moves or the fastest route changes.
- The gap between two sources' floors cancels the collector's clock.

The "clock-free" comparison of response times across the taker-delay change needs one assumption. The change
was from 250 to 50 ms, on Aug 17, 2026 at 11:00 UTC. The offset between Polymarket's and Binance's clocks must
hold steady across that hour.
- The Binance archive has no receipt times, so only the Polymarket half can be tested.
- The test: did Polymarket's stamps shift against the collector's clock, or against Chainlink's, when the delay
  changed?
- Each change across that hour is compared with the change across the same hour on every other day.

    .venv/bin/python -I tools/timebase/pmdata.py --raw data/local/speed-bump/raw
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if __package__ in (None, ""):          # run as a script under -I: make the repository importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from tools.timebase.model import Assumptions, NS_PER_MS, despike, find_steps, window_floor

MINUTE = 60 * 1_000_000_000
DAY_MINUTES = 24 * 60
UNIT = {"s": 1_000_000_000, "ms": 1_000_000, "us": 1_000, "ns": 1}
FEEDS = ("pm_change", "pm_book", "pm_trade", "chainlink")
LABELS = {"pm_change": "Polymarket price changes", "pm_book": "Polymarket book snapshots",
          "pm_trade": "Polymarket trades", "chainlink": "Chainlink reports"}
GAPS = {"pm_change_minus_chainlink": ("pm_change", "chainlink"),
        "pm_trade_minus_pm_change": ("pm_trade", "pm_change"),
        "pm_book_minus_pm_change": ("pm_book", "pm_change")}
EVENTS = {"taker_delay_50ms": "2026-08-17T11:00", "chainlink_twap_60s": "2026-08-14T00:00"}
LATE_MS = 100.0


def as_ns(column):
    """A timestamp column as int64 ns since the epoch, exactly (never through floating point)."""
    if not pa.types.is_timestamp(column.type):
        raise ValueError(f"expected a timestamp column, got {column.type}")
    return column.cast(pa.int64()).to_numpy() * UNIT[column.type.unit]


def load(path, recv, venue, kinds=()):
    """Receipt and source stamps for rows that have both, plus a mask per requested event type."""
    table = pq.read_table(path, columns=[recv, venue] + (["event_type"] if kinds else []))
    table = table.filter(pc.and_(pc.is_valid(table[recv]), pc.is_valid(table[venue])))
    masks = {k: pc.fill_null(pc.equal(table["event_type"], k), False).to_numpy(zero_copy_only=False)
             for k in kinds}
    return as_ns(table[recv]), as_ns(table[venue]), masks, table.num_rows


def minute_stats(name, recv_ns, venue_ns, lo, hi, a):
    """Per minute lo..hi-1 (minutes since the epoch): count, floor, minimum, late share and p99 excess.

    Distinct (receipt, stamp) pairs only, as in model.window_floor. Excess is measured against the minute's
    own floor, so it needs no clock assumption."""
    pairs = pd.DataFrame({"r": recv_ns, "v": venue_ns}).drop_duplicates()
    r, v = pairs["r"].to_numpy(), pairs["v"].to_numpy()
    index = pd.RangeIndex(lo, hi, name="minute")
    count, floor = window_floor(r, v, 0, MINUTE, index, a)
    minute = r // MINUTE
    inside = (minute >= lo) & (minute < hi)
    y = (r[inside] - v[inside]) / NS_PER_MS
    minute = minute[inside]
    excess = y - floor.reindex(minute).to_numpy()
    late = pd.Series(np.where(np.isfinite(excess), excess > LATE_MS, np.nan))
    return pd.DataFrame({f"n_{name}": count,
                         f"floor_raw_{name}": floor,
                         f"min_{name}": pd.Series(y).groupby(minute).min().reindex(index).where(count >= a.min_count),
                         f"late_{name}": late.groupby(minute).mean().reindex(index),
                         f"p99_{name}": pd.Series(excess).groupby(minute).quantile(.99).reindex(index)},
                        index=index)


def day_minutes(raw, day, guard, a):
    """All feeds for one archive day.

    Files hold whole markets, so a file starts a few minutes before its date and ends a few minutes after.
    Minutes within `guard` of midnight are dropped, so no minute is split between two files."""
    start = pd.Timestamp(day, tz="UTC").value // MINUTE
    lo, hi = start + guard, start + DAY_MINUTES - guard
    rows = {}
    r, v, masks, rows["l2"] = load(raw / f"l2-{day}.parquet", "local_timestamp", "timestamp",
                                   kinds=("price_change", "book"))
    parts = [minute_stats("pm_change", r[masks["price_change"]], v[masks["price_change"]], lo, hi, a),
             minute_stats("pm_book", r[masks["book"]], v[masks["book"]], lo, hi, a)]
    del r, v, masks
    r, v, _, rows["trades"] = load(raw / f"trades-{day}.parquet", "local_timestamp", "timestamp")
    parts.append(minute_stats("pm_trade", r, v, lo, hi, a))
    r, v, _, rows["chainlink"] = load(raw / f"chainlink_streams_twap60s-{day}.parquet",
                                      "receiveMicrosecondTimestamp", "observationsTimestamp")
    parts.append(minute_stats("chainlink", r, v, lo, hi, a))
    return pd.concat(parts, axis=1), rows


def change(series, at, minutes):
    """Median over [at, at + minutes) minus median over [at − minutes, at), in the series' units.

    None unless both sides have at least half their minutes populated."""
    idx = series.index.to_numpy()
    before = series[(idx >= at - minutes) & (idx < at)].dropna()
    after = series[(idx >= at) & (idx < at + minutes)].dropna()
    if len(before) < minutes / 2 or len(after) < minutes / 2:
        return None
    return float(after.median() - before.median())


def event_test(series, event_minute, other_minutes, minutes):
    """The change across the event against the same clock time on other days (placebo switches)."""
    observed = change(series, event_minute, minutes)
    placebo = [c for c in (change(series, m, minutes) for m in other_minutes) if c is not None]
    if observed is None or not placebo:
        return {"change": observed, "placebo": placebo}
    bigger = sum(abs(p) >= abs(observed) for p in placebo)
    return {"change": round(observed, 4), "placebo": [round(p, 4) for p in placebo],
            "placebo_abs_max": round(max(abs(p) for p in placebo), 4),
            # Share of days (the event day included) whose change is at least as large: a permutation p-value.
            "p_value": round((bigger + 1) / (len(placebo) + 1), 4),
            "outside_placebo_range": bool(abs(observed) > max(abs(p) for p in placebo))}


def runs(mask, gap=5):
    """(first, last) index values of runs where mask is true, bridging gaps of up to `gap` minutes."""
    idx = mask[mask.fillna(False).astype(bool)].index.to_numpy()
    if not len(idx):
        return []
    breaks = np.flatnonzero(np.diff(idx) > gap)
    return list(zip(np.r_[idx[0], idx[breaks + 1]].tolist(), np.r_[idx[breaks], idx[-1]].tolist()))


def iso(minute):
    return pd.Timestamp(int(minute) * MINUTE).strftime("%Y-%m-%d %H:%M")


def episodes(windows, threshold_ms=10.0, around=180, capture_share=.1):
    """Stretches where the archive's clock or capture misbehaved.

    - Floor excursions: the price-change floor sits more than `threshold_ms` from its centred 6 h median.
      Each feed's deviation is measured against its own floor over the `around` minutes on either side.
      Chainlink is an independent source on the same receipt clock. If its floor moves the same way, the
      collector's clock moved, or a path shared by both did. Polymarket's own clock did not.
    - Capture drops: price-change messages fall below `capture_share` of their centred 6 h median count.
      A quote record from such a stretch is incomplete, even where it never goes silent for two seconds."""
    floor = windows["floor_raw_pm_change"]
    base = floor.rolling(361, center=True, min_periods=60).median()
    found = {"floor_excursions": [], "capture_drops": []}
    for first, last in runs((floor - base).abs() > threshold_ms, gap=20):   # one episode, slow recovery included
        idx = windows.index
        inside = (idx >= first) & (idx <= last)
        near = ((idx >= first - around) & (idx < first)) | ((idx > last) & (idx <= last + around))
        moves = {}
        for f in FEEDS:
            x, ref = windows.loc[inside, f"floor_raw_{f}"].dropna(), windows.loc[near, f"floor_raw_{f}"].dropna()
            if len(x) and len(ref):
                d = x - ref.median()
                moves[f] = {"median_ms": round(float(d.median()), 2), "min_ms": round(float(d.min()), 2),
                            "max_ms": round(float(d.max()), 2), "minutes": int(len(x)),
                            "se_ms": round(float(1.2533 * ref.std() / np.sqrt(len(x))), 2)}
        pm, cl = moves.get("pm_change"), moves.get("chainlink")
        shared = bool(pm and cl and np.sign(cl["median_ms"]) == np.sign(pm["median_ms"])
                      and abs(cl["median_ms"]) > 2 * cl["se_ms"])
        found["floor_excursions"].append({
            "start": iso(first), "end": iso(last), "minutes": int(inside.sum()), "deviation": moves,
            "chainlink_moves_too": shared,
            "reading": "the collector's clock (or a path shared with Chainlink) moved, not Polymarket's clock"
                       if shared else "unresolved: Chainlink does not show the same move"})
    count = windows["n_pm_change"]
    typical = count.rolling(361, center=True, min_periods=60).median()
    for first, last in runs(count < capture_share * typical):
        span = count.loc[first:last]
        found["capture_drops"].append({"start": iso(first), "end": iso(last), "minutes": int(len(span)),
                                       "median_messages_per_minute": int(span.median()),
                                       "typical_messages_per_minute": int(typical.loc[first])})
    return found


def analyze(windows, days, a, hours=(1, 6), step_ms=3.0):
    clean = pd.DataFrame(index=windows.index)
    spikes = {}
    for f in FEEDS:
        clean[f], spike = despike(windows[f"floor_raw_{f}"], a.spike_ms)
        spikes[f] = int(spike.sum())
    for name, (x, y) in GAPS.items():
        clean[name] = clean[x] - clean[y]
    for f in ("pm_change", "pm_trade"):
        clean[f"late_{f}"] = windows[f"late_{f}"]
        clean[f"p99_{f}"] = windows[f"p99_{f}"]

    def spread(s):
        s = s.dropna()
        return {"minutes": int(len(s)), "p5": round(float(s.quantile(.05)), 3), "p50": round(float(s.median()), 3),
                "p95": round(float(s.quantile(.95)), 3)} if len(s) else {"minutes": 0}

    summary = {"feeds": {f: {"label": LABELS[f], "messages": int(windows[f"n_{f}"].sum()),
                             "minutes_with_floor": int(windows[f"floor_raw_{f}"].notna().sum()),
                             "despiked_minutes": spikes[f], "floor_ms": spread(clean[f]),
                             "minimum_ms": spread(windows[f"min_{f}"]),
                             "late_share_minute_median": spread(windows[f"late_{f}"]).get("p50"),
                             "p99_excess_ms": spread(windows[f"p99_{f}"])} for f in FEEDS},
               "gaps_ms": {g: spread(clean[g]) for g in GAPS},
               "episodes": episodes(windows),
               "steps_ms": {}, "events": {}}
    for f in list(FEEDS) + list(GAPS):
        found = find_steps(clean[f], step_ms)
        summary["steps_ms"][f] = [{"time": str(pd.Timestamp(s["window"] * MINUTE)), "size_ms": round(s["size_ms"], 3)}
                                  for s in found][:50]
    day_starts = [pd.Timestamp(d, tz="UTC").value // MINUTE for d in days]
    for name, when in EVENTS.items():
        at = pd.Timestamp(when, tz="UTC").value // MINUTE
        others = [s + (at - pd.Timestamp(when[:10], tz="UTC").value // MINUTE) for s in day_starts]
        others = [m for m in others if m != at]
        summary["events"][name] = {"at": when, "tests": {
            f"{h}h": {stat: event_test(clean[stat], at, others, 60 * h) for stat in clean.columns}
            for h in hours}}
    return clean, summary


def daily_changes(series, days, when, minutes=60):
    """(time, change) across the same clock time as `when` on every day: hour after minus hour before."""
    at = pd.Timestamp(when, tz="UTC")
    offset = at.hour * 60 + at.minute
    out = []
    for d in days:
        m = pd.Timestamp(d, tz="UTC").value // MINUTE + offset
        c = change(series, m, minutes)
        if c is not None:
            out.append((pd.Timestamp(m * MINUTE), c))
    return out


def plot(clean, days, path, title, found=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter
    from tools.timebase.report import BLUE, CREAM, GRID, GREY, MUTED, NAVY, ORANGE, TEAL, setup

    hourly = clean.groupby(clean.index // 60).median()
    x = pd.to_datetime(hourly.index.to_numpy() * 3600, unit="s")
    fig, axes = plt.subplots(4, 1, figsize=(11, 11.5), sharex=True, facecolor=CREAM)
    colors = {"pm_change": BLUE, "pm_trade": ORANGE, "pm_book": TEAL}
    found = found or {"floor_excursions": [], "capture_drops": []}
    shaded = found["floor_excursions"] + found["capture_drops"]
    for ax in axes:   # stretches where the archive's own clock or capture misbehaved
        for e in shaded:
            ax.axvspan(pd.Timestamp(e["start"]), pd.Timestamp(e["end"]) + pd.Timedelta("1min"), color=GRID,
                       alpha=.9, zorder=0, linewidth=0)

    ax = axes[0]
    top = 10.0
    setup(ax, "A  Floor of receipt − Polymarket stamp, per minute (hourly median; shaded: archive episodes)", "ms")
    for f in ("pm_trade", "pm_book", "pm_change"):
        ax.plot(x, hourly[f].clip(-1, top), color=colors[f], linewidth=1.4, label=LABELS[f])
    ax.set_ylim(-1, top)
    for e in found["floor_excursions"]:
        d = e["deviation"]["pm_change"]
        extreme = d["min_ms"] if abs(d["min_ms"]) > abs(d["max_ms"]) else d["max_ms"]
        ax.annotate(f"{pd.Timestamp(e['start']):%b %d}: archive clock\n{extreme:+.0f} ms at worst".replace("-", "−"),
                    (pd.Timestamp(e["end"]), top), xytext=(4, -16), textcoords="offset points", va="top",
                    fontsize=8, color=MUTED)
    ax.legend(loc="upper left", frameon=False, fontsize=8.5, ncols=1, labelcolor=NAVY)

    ax = axes[1]
    switch = EVENTS["taker_delay_50ms"]
    setup(ax, "B  Price-change floor: median over 11:00–12:00 UTC minus median over 10:00–11:00 UTC, each day",
          "ms")
    ax.axhline(0, color=GREY, linewidth=.8)
    limit = 1.0
    ax.set_ylim(-limit, limit)
    points = daily_changes(clean["pm_change"], days, switch)
    event = pd.Timestamp(switch)
    for t, c in points:
        inside = abs(c) <= limit
        y = c if inside else np.sign(c) * limit * .93
        ax.scatter([t], [y], s=70 if t == event else 30, color=BLUE, marker="o" if inside else "v" if c < 0 else "^",
                   edgecolor=NAVY if t == event else BLUE, linewidth=1.6 if t == event else .5, zorder=4)
        if t == event:
            ax.annotate(f"Aug 17, the switch: {c:+.2f} ms", (t, y), xytext=(8, 8), textcoords="offset points",
                        va="bottom", fontsize=8.5, color=NAVY)
        elif not inside:
            ax.annotate(f"{t:%b %d}: {c:+.1f} ms, off scale (archive clock)".replace("-", "−"), (t, y), xytext=(8, 0),
                        textcoords="offset points", va="center", fontsize=8, color=MUTED)

    ax = axes[2]
    setup(ax, "C  Floor gaps between Polymarket message types (hourly median)", "ms")
    for g, f in (("pm_trade_minus_pm_change", "pm_trade"), ("pm_book_minus_pm_change", "pm_book")):
        ax.plot(x, hourly[g], color=colors[f], linewidth=1.4,
                label=f"{LABELS[f].replace('Polymarket ', '').capitalize()} minus price changes")
    ax.legend(loc="center left", frameon=False, fontsize=8.5, ncols=2, labelcolor=NAVY)

    ax = axes[3]
    setup(ax, f"D  Share of messages more than {LATE_MS:g} ms above their minute's floor (no clock assumption)",
          "share")
    for f in ("pm_change", "pm_trade"):
        ax.plot(x, hourly[f"late_{f}"], color=colors[f], linewidth=1.4, label=LABELS[f])
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=1))
    ax.legend(loc="upper left", frameon=False, fontsize=8.5, ncols=2, labelcolor=NAVY)

    for name, when in EVENTS.items():
        t = pd.Timestamp(when)
        for ax in axes:
            ax.axvline(t, color=GREY, linestyle="--", linewidth=1, zorder=0)
        text = "Taker delay 250 → 50 ms" if name.startswith("taker") else "Chainlink TWAP 30 → 60 s"
        axes[0].annotate(text, (t, 1), xycoords=("data", "axes fraction"), xytext=(-4, -2),   # left of the line,
                         textcoords="offset points", va="top", ha="right", fontsize=8.5,     # clear of episodes
                         color=MUTED)
    axes[-1].xaxis.set_major_locator(mdates.DayLocator())
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    axes[-1].set_xlabel("Receipt time on the PMData collector's clock (UTC)", color=NAVY, fontsize=9)
    fig.suptitle(title, x=.07, ha="left", fontsize=13, color=NAVY, weight="bold")
    fig.text(.07, .008, "Receipt minus source stamp = collector clock − source clock + delivery delay; it is not a "
             "latency. Floor: the 1% quantile of distinct\n(receipt, stamp) pairs per minute; minutes within 15 min "
             "of midnight dropped. Shaded: the archive's clock left its usual level by more than 10 ms, or\n"
             "Polymarket's message rate fell under 10% of usual (trades stopped; see README). Chainlink, an "
             "independent source on the same receipt clock, moved with\nPolymarket in both clock episodes "
             "(summary.json). Its floor varies by tens of ms from minute to minute, so it is not drawn.",
             fontsize=8, color=MUTED)
    fig.tight_layout(rect=(0, .055, 1, .97))
    fig.savefig(path, dpi=150, facecolor=CREAM)
    plt.close(fig)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--raw", type=Path, default=Path("data/local/speed-bump/raw"))
    p.add_argument("--days", help="comma-separated YYYY-MM-DD; default: every day with all three files")
    p.add_argument("--out", type=Path, default=Path("reports/timebase/pmdata-aug2026"))
    p.add_argument("--work", type=Path, default=Path("data/local/timebase/pmdata-aug2026"))
    p.add_argument("--guard-min", type=int, default=15)
    p.add_argument("--step-ms", type=float, default=3.0)
    p.add_argument("--from-minutes", action="store_true",
                   help="reuse WORK/minutes.csv from an earlier run instead of reading the archive")
    args = p.parse_args(argv)
    a = Assumptions()
    if args.from_minutes:
        windows = pd.read_csv(args.work / "minutes.csv", index_col="minute")
        windows = windows[[c for c in windows.columns if not c.startswith("clean_")]]
        days = sorted({str(pd.Timestamp(int(m) * MINUTE).date()) for m in windows.index})
        old = args.out / "summary.json"
        rows = json.loads(old.read_text())["inputs"]["rows"] if old.exists() else {}
    else:
        days = args.days.split(",") if args.days else sorted(
            m.group(1) for f in args.raw.glob("l2-*.parquet")
            if (m := re.fullmatch(r"l2-(\d{4}-\d\d-\d\d)\.parquet", f.name))
            and (args.raw / f"trades-{m.group(1)}.parquet").exists()
            and (args.raw / f"chainlink_streams_twap60s-{m.group(1)}.parquet").exists())
        frames, rows = [], {}
        for day in days:
            frame, rows[day] = day_minutes(args.raw, day, args.guard_min, a)
            frames.append(frame)
            print(day, {f: int(frame[f"n_{f}"].sum()) for f in FEEDS}, flush=True)
        windows = pd.concat(frames).sort_index()
    clean, summary = analyze(windows, days, a, step_ms=args.step_ms)
    summary = {"what": "PMData receipt clock against Polymarket and Chainlink stamps, Aug 2026",
               "inputs": {"raw": str(args.raw), "days": days, "rows": rows, "guard_minutes": args.guard_min,
                          "quantile": a.quantile, "min_count": a.min_count, "late_ms": LATE_MS,
                          "step_ms": args.step_ms},
               **summary}
    args.out.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)
    windows.join(clean.add_prefix("clean_")).to_csv(args.work / "minutes.csv")
    (args.out / "summary.json").write_text(json.dumps(summary, indent=1))
    plot(clean, days, args.out / "floors.png",
         f"Polymarket's stamps against PMData's receipt clock, {days[0]} to {days[-1]}", summary["episodes"])
    switch = summary["events"]["taker_delay_50ms"]["tests"]
    print(json.dumps({"switch_1h_ms": switch["1h"]["pm_change"]["change"],
                      "switch_6h_ms": switch["6h"]["pm_change"]["change"],
                      "episodes": summary["episodes"]}, indent=1))


if __name__ == "__main__":
    main()
