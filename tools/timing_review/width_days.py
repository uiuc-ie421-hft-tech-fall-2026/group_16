"""Exploratory X26 follow-up. Keep each UTC day intact, including August 17.

Perform only the common-support width comparison. The published and original X26
results are read-only. A missing period in a draw invalidates that draw.
"""

from __future__ import annotations

import json
import numpy as np

from tools.timing_review import width as w

DAY = 24 * w.HOUR


def resample(time, rng, reps):
    """Index all days before splitting August. The August 17 weight is shared."""
    dates, index = np.unique(time // DAY, return_inverse=True)
    n = len(dates)
    weights = np.vstack([np.ones(n), rng.multinomial(n, np.full(n, 1 / n), size=reps)])
    return dates, index, weights


def changed_levels(events, index, weights):
    """Recompute the pooled difference with each day's bootstrap multiplicity."""
    levels = np.column_stack([events.level, events.prior])
    keep = events.valid.all(axis=1)
    n = weights.shape[1]

    def mean(group):
        use = group & keep
        sums = np.zeros((n, levels.shape[1]))
        np.add.at(sums, index[use], levels[use])
        counts = np.bincount(index[use], minlength=n)
        mass = (weights @ counts)[:, None]
        return np.divide(weights @ sums, mass, out=np.full((len(weights), levels.shape[1]), np.nan), where=mass > 0)

    return (mean(events.shock) - mean(~events.shock)) / 200


def period(events, index, weights, ref):
    joint = changed_levels(events, index, weights)
    values, rows = [], []
    for j, (offset, start) in enumerate(zip(w.OFFSETS, w.LEFT)):
        base = len(w.EXTENDED) + j
        curves = joint[:, start:start + len(w.GRID)] - joint[:, [base]]
        _, _, width = w.widths(curves)
        if w.number(width[0]) != ref["rows"][j]["width_ms"][0]:
            raise ValueError("Point estimate changed in the day bootstrap")
        rows.append({"offset_ms": int(offset), "width_ms": w.summary(width),
                     "invalid_draws": int((~np.isfinite(width[1:])).sum())})
        values.append(width)
    matrix = np.column_stack(values)
    return {"days": len(np.unique(index)), "empty_draws": int((~np.isfinite(joint[1:, 0])).sum()),
            "invalid_draws": int((~np.isfinite(matrix[1:]).all(axis=1)).sum()), "rows": rows}, matrix


def run():
    reference = json.loads((w.OUT / "width.json").read_text())
    rng = np.random.default_rng(w.SEED)
    events = w.load()
    periods, matrices = {}, {}
    for keys, expected in ((w.PERIODS[:2], 14), (w.PERIODS[2:], 23)):
        lo, hi = w.original.PERIODS[keys[0]][0], w.original.PERIODS[keys[-1]][1]
        season = events.select((events.time >= lo) & (events.time < hi))
        dates, index, weights = resample(season.time, rng, w.original.DRAWS)
        if len(dates) != expected or not (np.diff(dates) == 1).all():
            raise ValueError("Unexpected calendar coverage")
        for k in keys:
            start, end = w.original.PERIODS[k]
            use = (season.time >= start) & (season.time < end)
            periods[k], matrices[k] = period(season.select(use), index[use], weights, reference["periods"][k])

    full, gaps = w.family(matrices, 300)
    small, subset = w.family(matrices, 100)
    for k in gaps:
        gaps[k]["within_100"] = subset[k]
    return {"schema": "review-width-days-v1", "seed": w.SEED, "draws": w.original.DRAWS,
            "bootstrap": "UTC days, Aug 17 multiplicity shared across the split",
            "exploratory": True, "offsets_ms": w.OFFSETS.tolist(), "periods": periods,
            "comparisons": gaps, "band": full, "band_100": small}


def main():
    result = run()
    (w.OUT / "width-days.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    for key, value in result["periods"].items():
        print(key, value["days"], "days,", value["empty_draws"], "empty,", value["invalid_draws"], "invalid")
    print(result["band"], result["band_100"])
    print(result["comparisons"])


if __name__ == "__main__":
    main()
