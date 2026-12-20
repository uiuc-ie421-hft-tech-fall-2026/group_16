"""Inject known-lag steps into complete historical placebo paths.

The counterfactual moves a midpoint, not a simulated tradable order book.
Holding all paths, directions, bounds and original background changes fixed
isolates what a first-passage detector can actually time.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .stress import (
    RUNS,
    WORK,
    EVIDENCE,
    INDEX,
    TIME,
    HOUR,
    complete_path,
    draws,
    estimates,
    rounded,
    json_write,
)

LAGS = np.array([-100, 0, 50, 100, 250, 500])
SHIFTS = (-100, 0, 100)
AMPLITUDE = (1, 2, 4)
HORIZON = 750
MARGIN = 25
MISS = 10**6
METRICS = [
    "untreated_hit",
    "treated_hit",
    "hit_gain",
    "early",
    "within_25",
    "late",
    "miss",
    "attributed_within_25",
    "within_25_stamp",
    "moved_earlier",
]


def backgrounds(z, folder):
    ts, sign, times, offsets, mid, starts, ends = (
        z["placebo_" + k]
        for k in ("us", "direction", "rel_us", "offsets", "mid_cents", "market_start", "market_end")
    )
    frame = pd.read_csv(folder / "placebo.csv.gz").set_index("placebo_us").sort_index()
    if not np.array_equal(ts, frame.index) or not np.array_equal(sign, frame.shock_direction):
        raise ValueError("Placebo rows and local cache disagree")
    ticks = frame.polymarket_baseline_tick_cents.to_numpy()
    units = []
    paths = []
    arrivals = []
    hours = []
    complete = 0
    # Retain common support for the largest step, even when testing smaller ones.
    for i, t in enumerate(ts):
        a, b = offsets[i : i + 2]
        events = times[a:b]
        p, reason = complete_path(events, mid[a:b], starts[i] - t, ends[i] - t)
        if p is None:
            continue
        complete += 1
        q = p if sign[i] > 0 else 100 - p
        if np.max(q[INDEX + int(LAGS[0]) :]) + max(AMPLITUDE) * ticks[i] >= 100 - 1e-8:
            continue
        units.append(round(ticks[i] * 200))
        paths.append(np.rint(q * 200).astype(np.int32))
        stamps = np.r_[events // 1000, MISS]
        arrivals.append(stamps[np.searchsorted(stamps, LAGS)])
        hours.append(t // HOUR)
    # Project all paths onto signed half-units of 0.0001 dollars.
    # The caller uses the event's own baseline tick, even across clock scenarios.
    return (
        np.array(paths),
        np.array(arrivals),
        np.array(hours),
        np.array(units),
        {
            "drawn": len(ts),
            "complete": complete,
            "n": len(paths),
            "boundary_excluded": complete - len(paths),
            "hours": len(set(hours)),
        },
    )


def first(mask):
    return np.where(np.any(mask, axis=1), np.argmax(mask, axis=1), MISS)


def detect(change, step, tick, arrival):
    """A step already in the strictly prior baseline cancels exactly."""
    start = np.asarray(arrival)
    h = np.arange(change.shape[1])
    active = (start >= 0) & (start < len(h))
    add = (h[None, :] >= start[:, None]) & active[:, None]
    return first((change + add * (tick * step)[:, None]) >= tick[:, None])


def measure(untreated, treated, latent, shift):
    # Categories use the latent imposed lag, not the apparent moved timestamp.
    found = treated < MISS
    within = found & (abs(treated - latent) <= MARGIN)
    sooner = treated < untreated
    return np.column_stack(
        (
            untreated < MISS,
            found,
            found.astype(np.int8) - (untreated < MISS).astype(np.int8),
            found & (treated < latent - MARGIN),
            within,
            found & (treated > latent + MARGIN),
            ~found,
            within & sooner,
            found & (abs(treated - latent - shift) <= MARGIN),
            sooner,
        )
    )


def run(name):
    date, folder = RUNS[name]
    with np.load(WORK / f"windows-spot-2026-08-{date}.npz", allow_pickle=False) as z:
        path, receive, hours, tick, counts = backgrounds(z, folder)
    blocks = np.unique(hours)
    w = draws(len(blocks), 2000)
    output = []
    for shift in SHIFTS:
        start = INDEX - shift
        changes = path[:, start : start + HORIZON + 1] - path[:, start - 1 : start]
        baseline = first(changes >= tick[:, None])
        for i, lag in enumerate(LAGS):
            for mode, at in (("exact", np.full(len(hours), lag)), ("next_group", receive[:, i])):
                for step in AMPLITUDE:
                    treated = detect(changes, step, tick, at + shift)
                    cols = measure(baseline, treated, lag, shift)
                    if np.any(cols[:, 3:7].sum(axis=1) != 1):
                        raise ValueError("Injection classification lost a path")
                    if mode == "exact" and lag + shift < 0 and np.any(treated != baseline):
                        raise ValueError("Pre-baseline step affected the detector")
                    estimates_pp = estimates(100 * cols.astype(float), hours, blocks, w)
                    lo, hi = np.quantile(estimates_pp[1:], [0.025, 0.975], axis=0)
                    output.append(
                        {
                            "mode": mode,
                            "ticks": step,
                            "lag_ms": int(lag),
                            "shift_ms": shift,
                            "metrics": rounded(np.c_[estimates_pp[0], lo, hi], 4),
                        }
                    )
    return {**counts, "rows": output}


def main():
    result = {
        "fields": METRICS,
        "horizon_ms": HORIZON,
        "margin_ms": MARGIN,
        "seed": 421,
        "draws": 2000,
        "scenarios": list(SHIFTS),
        "lags": LAGS.tolist(),
        "ticks": list(AMPLITUDE),
    }
    for name in RUNS:
        result[name] = run(name)
        print(name, result[name]["n"], flush=True)
        for row in result[name]["rows"]:
            if row["mode"] == "exact" and row["lag_ms"] == 100 and row["ticks"] == 1:
                print(row, flush=True)
    json_write(EVIDENCE / "injection.json", result)


if __name__ == "__main__":
    main()
