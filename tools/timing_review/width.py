"""X26. Recompute response widths when the quote clock changes.

Uses cached venue-clock event anchors and tapes only. Run from the trusted project root.
An offset d adds d to every quote timestamp, so the original quote at time u - d
becomes the quote at the unmodified Binance detector time u.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np

from tools.signal_lab import archive, delay_levels as original, recorder, recorder_events
from tools.signal_lab.stress import HOUR, SEED
from tools.speed_bump.tape import Market, SECOND

OUT = Path("reports/timing-review")
SOURCE = OUT / "reference.json"
PERIODS = ("250_all", "50_all", "150")
MS = 1000
STEP = 25
OFFSETS = np.arange(-300, 301, STEP)
ZERO = len(OFFSETS) // 2
GRID = original.GRID[original.ZERO:]  # 0 through 3,000 ms
# One set of as-of queries covers all overlapping grids.
EXTENDED = np.arange(-300, 3301, STEP) * MS
LEFT = (OFFSETS[-1] - OFFSETS) // STEP
SLOT = 300 * SECOND


@dataclass
class Events:
    time: np.ndarray
    shock: np.ndarray
    valid: np.ndarray        # each original [-500, +3000] window, by offset
    level: np.ndarray        # signed doubled midpoint in 0.0001 dollars, as of each grid time
    prior: np.ndarray        # signed level strictly before each shifted trigger

    def select(self, mask):
        return Events(*(v[mask] for v in vars(self).values()))


def extract(tape, start, ts, direction, real):
    """Keep every anchor for hour sampling, including rows unusable for the price curve."""
    old = ts[:, None] - OFFSETS * MS
    left, right = old + original.GRID[0], old + GRID[-1]
    t = tape.t
    # Include the as-of quote at the left boundary and every intervening record.
    i, j = np.searchsorted(t, left, "right") - 1, np.searchsorted(t, right, "right")
    bad = np.r_[0, np.cumsum(~tape.valid())]
    valid = (left >= start) & (right < start + SLOT) & (i >= 0) & (bad[j] == bad[i])
    mid = np.r_[tape.mid2, 0]  # sentinel for index -1, always excluded by valid
    prior = np.searchsorted(t, old, "left") - 1
    level = np.searchsorted(t, ts[:, None] + EXTENDED, "right") - 1
    sign = direction.astype(np.int32)[:, None]
    return Events(ts, real, valid, sign * mid[level], sign * mid[prior])


def read_day(day, spreads=None):
    if day in archive.DATES:
        sample = "main" if day >= "2026-08-14" else "replication"
        with np.load(original.AUGUST / f"{day}-{sample}.npz", allow_pickle=False) as z:
            meta = z["meta"]
            meta = meta[meta[:, 4] == 1]  # the frozen 1.5 bp detector
        def tape_at(start):
            m = Market(f"btc-updown-5m-{start // SECOND}", start, start + SLOT, None)
            return archive.cached(archive.CACHE, m)
    else:
        with np.load(recorder_events.WORK / "venue" / f"{day}.npz", allow_pickle=False) as z:
            meta = z["meta"]
        with np.load(recorder.CACHE / f"{day}.npz", allow_pickle=False) as z:
            keys = ("start", "q_n", "p_n", "q_v", "q_r", "q_b", "q_a", "tick_v")
            rec = recorder.Recording(day, {k: z[k] for k in keys})
        slots = {m.start: i for i, m in enumerate(rec.markets)}
        def tape_at(start):
            return rec.tape(slots[start], "venue")

    starts = meta[:, 0] // SLOT * SLOT
    for start in np.unique(starts):
        m = meta[starts == start]
        tape = tape_at(int(start))
        if spreads is not None:
            ix = np.searchsorted(tape.t, m[:, 0], "left") - 1
            spreads.append(np.where(ix >= 0, (tape.ask[ix] - tape.bid[ix]) / 100, np.nan))
        yield extract(tape, start, m[:, 0], m[:, 1], m[:, 2] == 0)


def load(spreads=None):
    parts = []
    for day in (*archive.DATES, *recorder.DAYS):
        parts.extend(read_day(day, spreads))
    return Events(*(np.concatenate([getattr(p, key) for p in parts]) for key in vars(parts[0])))


def widths(curve):
    """First crossings, linear interpolation, clipping at zero and missing nonpositive targets."""
    q25 = original.crossing(GRID, curve, 0.25)
    q75 = original.crossing(GRID, curve, 0.75)
    return q25, q75, q75 - q25


def number(x, digits=3):
    return round(float(x), digits) if np.isfinite(x) else None


def summary(x, digits=3):
    drawn = x[1:][np.isfinite(x[1:])]
    q = np.quantile(drawn, [0.025, 0.975]) if len(drawn) else [np.nan, np.nan]
    return [number(t, digits) for t in (x[0], *q)]


def counts(events, use):
    return {"shocks": int((events.shock & use).sum()), "controls": int((~events.shock & use).sum())}


def bootstrap(events, values, use, rng, reps):
    """Use every occupied UTC hour. Resample each hour's original rows jointly over all columns."""
    hours = np.unique(events.time // HOUR)
    n = len(hours)
    weights = np.vstack((np.ones(n), rng.multinomial(n, np.full(n, 1 / n), size=reps)))

    def mean(mask):
        return original.block_means(values, events.time, mask & use, hours, weights)

    with np.errstate(invalid="ignore", divide="ignore"):
        return mean(events.shock) - mean(~events.shock)


def verify(events, ref):
    """Use the publication's float32 event paths and its exact RNG restart for each period."""
    use = events.valid[:, ZERO]
    v = events.level[:, LEFT[ZERO]:LEFT[ZERO] + len(GRID)] - events.prior[:, [ZERO]]
    curves = bootstrap(events, (v / 200).astype(np.float32), use, np.random.default_rng(SEED), original.DRAWS)
    q25, q75, w = widths(curves)
    n = counts(events, use)
    if (list(n.values()) != ref["shocks"] or len(np.unique(events.time // HOUR)) != ref["hours"]
            or summary(w, 1) != ref["width_ms"]
            or summary(q25, 1) != ref["quarter_ms"][0] or summary(q75, 1) != ref["quarter_ms"][2]
            or not np.array_equal(np.round(curves[0], 4), ref["cents"][original.ZERO:])):
        raise ValueError("Zero-offset replication differs from delay.json")
    return {**n, "hours": ref["hours"], "width_ms": summary(w, 1),
            "invalid_draws": int((~np.isfinite(w[1:])).sum())}


def sweep(events, rng, reps):
    use = events.valid.all(axis=1)
    # On common support means are linear. Sum signed integer levels by hour once,
    # then subtract each shifted baseline. No repeated event-level rounding.
    levels = np.column_stack([events.level, events.prior])
    joint = bootstrap(events, levels, use, rng, reps) / 200
    rows, matrix = [], []
    for j, (offset, start) in enumerate(zip(OFFSETS, LEFT)):
        base = len(EXTENDED) + j
        curves = joint[:, start:start + len(GRID)] - joint[:, [base]]
        a, b, w = widths(curves)
        matrix.append(w)
        rows.append({"offset_ms": int(offset), "width_ms": summary(w),
                     "q25_ms": number(a[0]), "q75_ms": number(b[0]),
                     "end_cents": number(curves[0, -1], 6),
                     "invalid_draws": int((~np.isfinite(w[1:])).sum()),
                     "q25_clipped_draws": int((a[1:] == 0).sum()),
                     "q75_clipped_draws": int((b[1:] == 0).sum()),
                     "available": counts(events, events.valid[:, j])})
    fixed = {**counts(events, use), "hours_with_eligible_rows": len(np.unique(events.time[use] // HOUR))}
    # Pure translation moves both the integration window and the crossing times together.
    base = rows[ZERO]
    for row in rows:
        for key in ("q25_ms", "q75_ms"):
            val = base[key]
            row["translated_" + key] = None if val is None else number(val + row["offset_ms"])
    fixed["translated_width_ms"] = base["width_ms"]
    return fixed, rows, np.column_stack(matrix)


def family(matrices, radius):
    """Joint two-sided max-error band on the full width-difference surface.

    Invalid bootstrap surfaces count as infinite error. Unidentified point widths or
    a nonfinite critical value imply only the logical range [-3000, 3000] ms.
    """
    idx = np.flatnonzero(np.abs(OFFSETS) <= radius)
    diffs = {k: matrices["150"][:, idx, None] - matrices[k][:, None, idx] for k in PERIODS[:2]}
    maxima = np.maximum.reduce([np.abs(g[1:] - g[0]).max(axis=(1, 2)) for g in diffs.values()])
    invalid = ~np.isfinite(maxima)
    maxima[invalid] = np.inf
    critical = np.quantile(maxima, 0.95, method="higher")
    meta = {"radius_ms": radius, "pairs_per_comparison": len(idx) ** 2,
            "invalid_draws": int(invalid.sum()), "critical_ms": number(critical),
            "logical_bound_only": bool(not np.isfinite(critical))}

    def summarize(g, same):
        shifts = OFFSETS[idx]
        i, j = np.indices(g.shape[1:])
        use = (i == j) if same else np.ones(i.shape, bool)
        gap = g[0, use]
        finite = np.isfinite(gap).all()
        low, high = (np.min(gap), np.max(gap)) if finite else (np.nan, np.nan)
        arg = int(np.argmin(gap))
        invalid_draws = ~np.isfinite(g[1:, use]).all(axis=1)
        lower = max(-3000, low - critical) if finite else -3000
        return {"min_gap_ms": number(low), "max_gap_ms": number(high),
                "autumn_offset_ms": int(shifts[i[use][arg]]) if finite else None,
                "august_offset_ms": int(shifts[j[use][arg]]) if finite else None,
                "invalid_points": int((~np.isfinite(gap)).sum()), "invalid_draws": int(invalid_draws.sum()),
                "simultaneous_lower_ms": number(lower), "positive_throughout": bool(lower > 0)}

    return meta, {k: {"same": summarize(g, True), "independent": summarize(g, False)} for k, g in diffs.items()}


def run():
    if not (OUT / "protocol.md").exists():
        raise FileNotFoundError("Read the written timing-review protocol before scoring.")
    reference = json.loads(SOURCE.read_text())["delay"]["shape"]["periods"]
    events = load()
    rng = np.random.default_rng(SEED)
    periods, matrices = {}, {}
    for k in PERIODS:
        lo, hi = original.PERIODS[k]
        e = events.select((events.time >= lo) & (events.time < hi))
        replicated = verify(e, reference[k])
        fixed, rows, matrices[k] = sweep(e, rng, original.DRAWS)
        fixed["q25_at_zero"] = sum(r["q25_ms"] == 0 for r in rows)
        fixed["q75_at_zero"] = sum(r["q75_ms"] == 0 for r in rows)
        fixed["invalid_points"] = int((~np.isfinite(matrices[k][0])).sum())
        fixed["invalid_draws"] = int((~np.isfinite(matrices[k][1:]).all(axis=1)).sum())
        periods[k] = {"all": counts(e, np.ones(len(e.time), bool)), "original": replicated,
                      "fixed": fixed, "rows": rows}
        print(k, replicated, fixed, flush=True)

    full, comparisons = family(matrices, 300)
    small, subset = family(matrices, 100)
    for k, result in comparisons.items():
        d = matrices["150"] - matrices[k]
        result["rows"] = [{"offset_ms": int(o), "gap_ms": summary(g)} for o, g in zip(OFFSETS, d.T)]
        result["within_100"] = subset[k]
    return {"schema": "review-width-v1", "seed": SEED, "draws": original.DRAWS,
            "offsets_ms": OFFSETS.tolist(), "direction": "add to Polymarket quote timestamp",
            "periods": periods, "comparisons": comparisons, "band": full, "band_100": small}


def main():
    result = run()
    (OUT / "width.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(result["band"], result["band_100"])
    for k, comparison in result["comparisons"].items():
        print(k, {name: v for name, v in comparison.items() if name != "rows"})


if __name__ == "__main__":
    main()
