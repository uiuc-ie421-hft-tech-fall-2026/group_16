"""C16, part 6. The frozen timing monitor on every complete two-hour block of the recording.

Each minute takes the first percentile of arrival minus venue stamp for Bitcoin trades and for Polymarket
quotes. A block warns when the gap between those two floors stays more than 5 ms from its own 15-minute
baseline for three minutes in a row. The rule was fixed on December 18, before this recording was chosen.

The recorder subscribes to a new contract every five minutes. Floor steps that fall on those minutes point to
the new subscription. That count was added after scoring.

Two planted changes have a known answer. A step added to the Bitcoin arrivals halfway through a block should
warn. The same shift added to the whole block cannot: every floor moves, and so does the baseline.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from tools.speed_bump.tape import day_start
from .recorder import DAYS, MS, Recording
from .stress import EVIDENCE, json_write, rounded

NS = 1_000_000  # one millisecond
MINUTE = 60_000 * NS
SPAN = 120  # minutes in a block
WARMUP = 15
STREAK = 3
ONSET = 60  # minute of a planted step
HOURS = 2
BLOCK = HOURS * 3_600_000_000  # microseconds
STEPS = (2, 5, 10, 15, 20, 30, 60)  # ms
THRESHOLD = 5
SLOT_MIN = 5  # the recorder switches contract at minutes divisible by this
EXAMPLES = (("2026-10-19", 4), ("2026-11-07", 4))


def summarize(receipts, stamps, start, intervals=SPAN):
    """Lower order statistic without interpolating. Deduplicate only equal stamp pairs."""
    r = np.asarray(receipts, dtype=np.int64)
    v = np.asarray(stamps, dtype=np.int64)
    if len(r) != len(v) or np.any(r[1:] < r[:-1]):
        raise ValueError("Receipts must be ordered and paired")
    edges = np.searchsorted(r, start + np.arange(intervals + 1) * MINUTE, side="left")
    result = np.zeros((3, intervals), dtype=np.int64)
    gaps = r - v
    for i, (lo, hi) in enumerate(zip(edges[:-1], edges[1:])):
        # Most receipt times are unique. Tied rows can include a non-adjacent duplicate.
        a = r[lo:hi]
        d = gaps[lo:hi]
        if len(d) < 20:
            continue
        ties = a[1:] == a[:-1]
        if ties.any():
            ix = np.flatnonzero(np.r_[False, ties] | np.r_[ties, False])
            order = np.lexsort((d[ix], a[ix]))
            j = ix[order]
            duplicate = j[1:][(a[j[1:]] == a[j[:-1]]) & (d[j[1:]] == d[j[:-1]])]
            if len(duplicate):
                d = np.delete(d, duplicate)
        if len(d) < 20:
            continue
        k = (len(d) - 1) // 100
        result[:, i] = [int(d.min()), int(np.partition(d, k)[k]), len(d)]
    return result


def warnings(floors, threshold=5):
    """Frozen baseline. First 15 minutes must all be supported. Values in nanoseconds."""
    if floors.shape[0:2] != (2, 3) or floors.shape[2] < WARMUP:
        raise ValueError("Need two feeds and a full baseline")
    supported = (floors[:, 2] >= 20).all(axis=0)
    gap = floors[0, 1] - floors[1, 1]
    if not supported[:WARMUP].all():
        return {
            "status": "no baseline",
            "first": None,
            "first_sign": None,
            "episodes": [],
            "minutes": 0,
            "unsupported": int((~supported).sum()),
        }
    follow = supported[WARMUP:]
    opportunity = (
        len(follow) >= STREAK and np.lib.stride_tricks.sliding_window_view(follow, STREAK).all(1).any()
    )
    base = int(np.median(gap[:WARMUP]))
    delta = gap - base
    side = np.where(delta > threshold * NS, 1, np.where(delta < -threshold * NS, -1, 0))
    side[~supported] = 0
    side[:WARMUP] = 0
    confirmed = np.zeros(len(side), bool)
    for i in range(STREAK - 1, len(side)):
        confirmed[i] = side[i] != 0 and np.all(side[i - STREAK + 1 : i + 1] == side[i])
    # Report the minute END since origin. A streak is never backdated.
    starts = np.flatnonzero(confirmed & ~np.r_[False, confirmed[:-1]]) + 1
    return {
        "status": "watch" if len(starts) else "quiet" if opportunity else "no opportunity",
        "baseline_ms": base / NS,
        "unsupported": int((~supported).sum()),
        "episodes": starts.tolist(),
        "first": int(starts[0]) if len(starts) else None,
        "first_sign": int(side[starts[0] - 1]) if len(starts) else None,
        "minutes": int(confirmed.sum()),
        "peak_abs_ms": float(np.abs(delta[supported]).max() / NS),
        "deviation_ms": [d / NS if ok else None for d, ok in zip(delta.tolist(), supported)],
    }


def feeds(rec):
    """Arrival and venue stamps of every Bitcoin trade and every kept quote, in arrival order."""
    a = rec.arrays
    start = np.repeat(a["start"], a["q_n"])
    r, v = start + a["q_r"].astype(np.int64) * MS, start + a["q_v"].astype(np.int64) * MS
    order = np.argsort(r, kind="stable")
    return (a["b_r"], a["b_v"]), (r[order], v[order])


def cut(pair, start):
    """One block, in nanoseconds."""
    r, v = pair
    lo, hi = np.searchsorted(r, [start, start + BLOCK], "left")
    return r[lo:hi] * 1000, v[lo:hi] * 1000


def planted(bitcoin, quotes, start, step, onset):
    """First warning after a known delay is added to the Bitcoin arrivals from one minute on."""
    r, v = bitcoin
    late = np.where(r >= (start + onset * 60_000_000) * 1000, step * NS, 0)
    moved = np.maximum.accumulate(r + late)
    return warnings(np.stack((summarize(moved, v, start * 1000), quotes)), THRESHOLD)


def moved_feed(floors, minute):
    """Which floor had moved further from its own baseline when the warning came, and by how much."""
    change = [floors[k, 1, minute - 1] - int(np.median(floors[k, 1, :WARMUP])) for k in (0, 1)]
    return int(np.argmax(np.abs(change))), [c / NS for c in change]


def steps(floor, count):
    """Minutes whose floor moved by more than the threshold, split by place in the five-minute slot."""
    ok = (count[1:] >= 20) & (count[:-1] >= 20)
    jump = ok & (np.abs(np.diff(floor)) > THRESHOLD * NS)
    switch = np.arange(1, len(floor)) % SLOT_MIN == 0
    return [int(jump.sum()), int((jump & switch).sum()), int(ok.sum()), int((ok & switch).sum())]


def day_blocks(day):
    bitcoin, quotes = feeds(Recording.load(day))
    out = []
    whole = [summarize(r * 1000, v * 1000, day_start(day) * 1000, 1440) for r, v in (bitcoin, quotes)]
    moved = [steps(f[1], f[2]) for f in whole]
    fastest = [f[0][f[2] >= 20].min() / NS for f in whole]
    typical = [float(np.median(f[1][f[2] >= 20])) / NS for f in whole]
    drawn = [
        {"day": day, "hour": hour, "floors_ms": [rounded(f[1, hour * 60 : hour * 60 + SPAN] / NS, 1) for f in whole]}
        for d, hour in EXAMPLES
        if d == day
    ]
    for k in range(24 // HOURS):
        start = day_start(day) + k * BLOCK
        a, b = cut(bitcoin, start), cut(quotes, start)
        ref = summarize(*b, start * 1000)
        floors = np.stack((summarize(*a, start * 1000), ref))
        complete = bool((floors[:, 2] >= 20).all())
        w = warnings(floors, THRESHOLD)
        row = {"day": day, "hour": k * HOURS, "complete": complete, "status": w["status"], "first": w["first"], "minutes": w["minutes"]}
        if complete:
            row["peak_ms"] = round(w["peak_abs_ms"], 1)
            row["floors_ms"] = rounded([float(np.median(floors[j, 1])) / NS for j in (0, 1)], 1)
            if w["first"] is not None:
                feed, change = moved_feed(floors, w["first"])
                row["feed"], row["change_ms"] = ("bitcoin", "quotes")[feed], rounded(change, 1)
            # Only blocks quiet at the onset can show whether a planted step is caught.
            quiet = w["first"] is None or w["first"] > ONSET + 10
            row["quiet_at_onset"] = quiet
            row["step_first"] = [planted(a, ref, start, s, ONSET)["first"] for s in STEPS] if quiet else None
            row["constant_first"] = [planted(a, ref, start, s, -1)["first"] for s in (30, 60)]
        out.append(row)
    return out, moved, drawn, fastest, typical


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=EVIDENCE / "recorder-monitor.json")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        days = list(pool.map(day_blocks, DAYS))
    rows = [r for day in days for r in day[0]]
    jumps = np.array([day[1] for day in days]).sum(0)
    full = [r for r in rows if r["complete"]]
    warned = [r for r in full if r["first"] is not None]
    quiet = [r for r in full if r["quiet_at_onset"]]
    caught = [sum(r["step_first"][j] is not None and ONSET < r["step_first"][j] <= ONSET + 10 for r in quiet) for j in range(len(STEPS))]
    delays = [[r["step_first"][j] - ONSET for r in quiet if r["step_first"][j] is not None and ONSET < r["step_first"][j] <= ONSET + 10] for j in range(len(STEPS))]
    result = {
        "schema": "recorder-monitor-v1",
        "rule": {"baseline_min": WARMUP, "threshold_ms": THRESHOLD, "streak_min": STREAK, "pairs_per_min": 20, "block_h": HOURS},
        "blocks": len(rows),
        "complete": len(full),
        "warned": len(warned),
        "by_feed": {k: sum(r["feed"] == k for r in warned) for k in ("bitcoin", "quotes")},
        "first_minute": rounded(np.quantile([r["first"] for r in warned], [0.25, 0.5, 0.75]), 1) if warned else None,
        "incomplete_status": {s: sum(r["status"] == s for r in rows if not r["complete"]) for s in sorted({r["status"] for r in rows if not r["complete"]})},
        "planted_step": {"onset_min": ONSET, "within_min": 10, "blocks": len(quiet), "ms": list(STEPS), "caught": caught, "median_delay_min": [float(np.median(d)) if d else None for d in delays]},
        "planted_constant": {"blocks": len(full), "ms": [30, 60], "changed_verdicts": [sum(r["constant_first"][j] != r["first"] for r in full) for j in (0, 1)]},
        "by_day": [{"day": d, "complete": sum(r["complete"] for r in rows if r["day"] == d), "warned": sum(r["complete"] and r["first"] is not None for r in rows if r["day"] == d)} for d in DAYS],
        "floor_steps": {
            name: {"over_5ms": int(n), "at_switch": int(k), "minutes": int(m), "switch_minutes": int(w)}
            for name, (n, k, m, w) in zip(("bitcoin", "quotes"), jumps)
        },
        "fastest_ms": {name: [float(min(x)), float(max(x))] for name, x in zip(("bitcoin", "quotes"), zip(*(day[3] for day in days)))},
        "floor_by_day_ms": {name: rounded(x, 1) for name, x in zip(("bitcoin", "quotes"), zip(*(day[4] for day in days)))},
        "examples": [x for day in days for x in day[2]],
        "rows": rows,
    }
    json_write(args.out, result)
    print({k: v for k, v in result.items() if k not in ("rows", "by_day", "examples", "floor_by_day_ms")})
    print([(d["day"][5:], d["warned"], d["complete"]) for d in result["by_day"]])


if __name__ == "__main__":
    main()
