"""Joint bounds for unresolved binary outcomes, undrawn controls and clock offsets.

Every shock receives three conceptual control slots, including those that could not be
drawn from quiet times in a busy contract. Treat every unresolved outcome as arbitrary
in [0,1]. This is an algebraic completion stress, not an assertion that an absent quote
has a well-defined counterfactual midpoint. No synthetic prices are inserted.
"""

from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path

import numpy as np
import pandas as pd

from .stress import (
    ANY,
    OFF,
    RUNS,
    EVIDENCE,
    WORK,
    HOUR,
    SEED,
    bands,
    draws,
    estimates,
    farthest,
    json_write,
    rounded,
    budget_lower,
    sums,
    stress_paths,
)

SHIFTS = np.arange(-300, 301, 5)
CENTER = len(SHIFTS) // 2
H = 250
SLOTS = 3
STEP = 2 * OFF  # columns of ANY between two entries of SHIFTS


def hit_grid(rel_us, mid, opened, closes, side, tick, shifts=SHIFTS):
    """First hit before any unknown state, retaining censored hits. Source groups sit on integer ms.

    Shifts are whole or half milliseconds. A half stands for every shift between its two neighbors.
    """
    if not len(mid):
        return np.full(len(shifts), np.nan)
    if np.any(np.diff(rel_us) <= 0) or np.any(rel_us % 1000) or not np.isfinite(tick) or tick <= 0:
        raise ValueError("Expected unique millisecond source groups and a positive tick")
    start, end = np.ceil(-shifts).astype(int), np.floor(-shifts).astype(int) + H
    floor = int(start.min()) - 1
    times = np.arange(floor, int(end.max()) + 1)
    indices = np.searchsorted(rel_us, times * 1000, side="right") - 1
    path = np.where(
        (indices >= 0) & (times * 1000 >= opened) & (times * 1000 < closes),
        side * mid[indices.clip(0)],
        np.nan,
    )
    # Validity ends at the first gap, or the earlier physical/shifted contract deadline.
    where, stop = start - floor, end - floor
    next_bad = np.minimum.accumulate(
        np.where(~np.isfinite(path), np.arange(len(times)), len(times))[::-1]
    )[::-1]
    effective = np.minimum(closes, closes - np.rint(shifts * 1000).astype(np.int64))
    last = np.minimum(stop, np.minimum(next_bad[where] - 1, (effective - 1) // 1000 - floor))
    # Sparse range maxima via a dyadic table. No crossing a gap or post-expiry lookahead.
    values = np.where(np.isfinite(path), path, -np.inf)
    table = [values]
    for power in range(1, 8):
        prev = table[-1]
        half = 1 << (power - 1)
        table.append(np.maximum(prev, np.r_[prev[half:], np.full(half, -np.inf)]))
    size = np.maximum(last - where + 1, 1)
    exponent = np.floor(np.log2(size)).astype(int)
    f = np.asarray(table)
    m = np.maximum(f[exponent, where], f[exponent, (last - (1 << exponent) + 1).clip(0, len(times) - 1)])
    base = path[where - 1]
    valid = np.isfinite(base) & (last >= where)
    hit = valid & (m - base >= tick - 1e-6)
    return np.where(hit, 1.0, np.where(valid & (last >= stop), 0.0, np.nan))


def get(z, folder, kind):
    shock = kind == "shock"
    f = pd.read_csv(folder / ("events.csv.gz" if shock else "placebo.csv.gz"), low_memory=False)
    if shock:
        f = f.loc[f.polymarket_shift_ms == 0]
    f = f.set_index(kind + "_us").sort_index()
    t, sign, seq, ix, mid, opens, closes = [
        z[kind + "_" + k]
        for k in ("us", "direction", "rel_us", "offsets", "mid_cents", "market_start", "market_end")
    ]
    if not np.array_equal(f.index, t) or not np.array_equal(f.shock_direction, sign):
        raise ValueError("Event join failed")
    labels = []
    for i, tick in enumerate(f.polymarket_baseline_tick_cents):
        a, b = ix[i : i + 2]
        labels.append(hit_grid(seq[a:b], mid[a:b], opens[i] - t[i], closes[i] - t[i], sign[i], tick, ANY))
    labels = np.array(labels)
    if not np.array_equal(labels[:, STEP * CENTER], f.response_250ms.to_numpy(), equal_nan=True):
        raise ValueError(f"{kind} zero-shift labels differ from original")
    return f, labels


def complete(a, b, owner):
    """Exact lower and upper extrema over all completions at each shift, per shock."""
    if np.any(owner < 0) or np.any(owner >= len(a)) or np.any(np.bincount(owner) > SLOTS):
        raise ValueError("Invalid control assignment")
    upper_controls = np.zeros_like(a)
    nonhits = np.zeros_like(a)
    np.add.at(upper_controls, owner, (b == 1))
    np.add.at(nonhits, owner, (b == 0))
    lo = 100 * ((a == 1) - (1 - nonhits / SLOTS))
    hi = 100 * ((a != 0) - upper_controls / SLOTS)
    if (lo > hi + 1e-8).any():
        raise ValueError("Impossible outcome interval")
    return lo, hi


def envelopes(lo, hi, hours, reps=2000):
    """Bands for both ends of the completion interval under fixed, random and worst-case shifts.

    Constant and random errors use 5 ms steps. A worst case may pick any shift up to each radius.
    """
    blocks = np.unique(hours)
    weights = draws(len(blocks), reps)
    keep = len(SHIFTS) + CENTER + 1
    lower, upper = (
        estimates(np.c_[stress_paths(x[:, ::STEP], kind)[:, :keep], farthest(x, kind)], hours, blocks, weights)
        for x, kind in ((lo, "shock"), (hi, "placebo"))
    )
    family, critical = bands(np.c_[lower, upper])
    return *np.split(family, 2), critical, blocks


def first(x):
    j = np.flatnonzero(x <= 0)
    return int(SHIFTS[CENTER + j[0]]) if len(j) else None


def run(name, reps=2000):
    date, folder = RUNS[name]
    with np.load(WORK / f"windows-spot-2026-08-{date}.npz", allow_pickle=False) as z:
        fa, a = get(z, folder, "shock")
        fb, b = get(z, folder, "placebo")
    owner = fa.index.get_indexer(fb.source_shock_us)
    if not (
        np.array_equal(fa.market_slug.values[owner], fb.market_slug.values)
        and np.array_equal(fa.shock_direction.values[owner], fb.shock_direction.values)
    ):
        raise ValueError("Controls not in source contract or sign changed")
    lo, hi = complete(a, b, owner)
    hours = fa.index.to_numpy() // HOUR
    low, high, crit, blocks = envelopes(lo, hi, hours, reps)
    out = {
        "shocks": len(a),
        "drawn": len(b),
        "slots": len(a) * SLOTS,
        "undrawn": len(a) * SLOTS - len(b),
        "unknown_shocks": int(np.isnan(a[:, STEP * CENTER]).sum()),
        "unknown_drawn": int(np.isnan(b[:, STEP * CENTER]).sum()),
        "hours": len(blocks),
        "critical": crit,
        "labels_checked": len(a) + len(b),
    }
    for name, curve in (("lower", low), ("upper", high)):
        fixed, uniform, adverse = np.split(curve, [len(SHIFTS), len(SHIFTS) + CENTER + 1])
        out[name] = {
            "fixed": rounded(fixed),
            "uniform": rounded(uniform),
            "adverse": rounded(adverse),
            "zero": rounded(fixed[CENTER]),
        }
        if name == "lower":
            profiles = {
                "later": fixed[CENTER:],
                "earlier": fixed[CENTER::-1],
                "uniform": uniform,
                "adverse": adverse,
            }
            out["first_uncertain_ms"] = {k: first(x[:, 1]) for k, x in profiles.items()}
            out["first_nonpositive_ms"] = {k: first(x[:, 0]) for k, x in profiles.items()}
    shares = sums(lo, hours, blocks)[0] / len(a)
    out["worst_hour"] = rounded(budget_lower(shares)[::STEP])
    out["worst_global"] = rounded(budget_lower(shares.sum(axis=0, keepdims=True))[::STEP])
    return out


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=EVIDENCE / "bounds.json")
    args = parser.parse_args()
    result = dict(
        seed=SEED,
        draws=2000,
        shifts_ms=SHIFTS.tolist(),
        unit="percentage points",
        target="All detected shocks, three control slots each. Hit by 250 ms using the original tick, even if a path later becomes unscorable.",
        lower="Every uncertain shock misses and every uncertain or undrawn control hits. Upper bound reverses both assignments.",
        family="Simultaneous 95% bands for both endpoints of the completion interval across all fixed, uniform and worst-set shifts. Hour bootstrap by source shock. Worst cases search every real shift up to each radius; fixed and uniform use 5 ms steps.",
        interpretation="Mathematical completion stress only. Missing states may be structurally undefined and individual completions need not be jointly realizable.",
    )
    for name in RUNS:
        d = result[name] = run(name)
        print(
            name,
            d["lower"]["zero"],
            d["upper"]["zero"],
            d["first_uncertain_ms"],
            d["first_nonpositive_ms"],
        )
    json_write(args.out, result)


if __name__ == "__main__":
    main()
