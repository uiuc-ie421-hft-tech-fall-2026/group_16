"""X14. Audit whether unequal weights or different scored rows explain C6."""

from __future__ import annotations

import json
import numpy as np

from .challenge import WORK, DRAWS, Z, merge
from .followup import joint, trends, X10, classes
from .stress import EVIDENCE, HOUR, SEED, draws, json_write, rounded, utc


def paired(t, real, origin, flat, y):
    """Require complete pre/post labels on a shock and at least one of its flat controls."""
    if not np.isin(y, [-1, 0, 1]).all():
        raise ValueError("Unexpected censoring or hit label")
    shocks = t[real]
    if not np.array_equal(origin[real], shocks) or len(np.unique(shocks)) != len(shocks):
        raise ValueError("Shock IDs must be unique trigger times")
    parents = {stamp: i for i, stamp in enumerate(shocks)}
    ids = np.array([parents[s] for s in origin], dtype=int)
    if np.any(t // HOUR != origin // HOUR):
        raise ValueError("Control and shock belong to different hour blocks")
    valid = flat & (y >= 0).all(axis=1)
    idx = valid & ~real
    n = np.bincount(ids[idx], minlength=len(shocks))
    keep = valid[real] & (n > 0)
    if not keep.any():
        raise ValueError("No jointly complete sets")
    counts = np.zeros((len(shocks), 2), dtype=int)
    np.add.at(counts, ids[idx], y[idx])
    ctrl = counts[keep] / n[keep, None]
    hit = y[real][keep]
    diff = 100 * (hit - ctrl)
    return shocks[keep], n[keep], hit, ctrl, np.column_stack((diff, diff[:, 1] - diff[:, 0]))


def delete_bounds(diff, count=5):
    """Sharp componentwise bounds at fixed membership, omitting any count sets."""
    if not 0 < count < len(diff):
        raise ValueError("Need more sets than omissions")
    values = np.sort(diff, axis=0)
    return rounded(np.column_stack((values[:-count].mean(0), values[count:].mean(0))))


def block_intervals(times, diff, width):
    hours, ids = np.unique(times // (width * HOUR), return_inverse=True)
    weights = draws(len(hours), DRAWS)
    totals = np.zeros((len(hours), 3))
    np.add.at(totals, ids, diff)
    den = weights @ np.bincount(ids)
    reps = (weights @ totals) / den[:, None]
    intervals = np.quantile(reps, [0.025, 0.975], axis=0)
    return {"blocks": len(hours), "pp": rounded(np.vstack([diff.mean(axis=0), intervals]).T)}


def summarize(times, n, hit, ctrl, diff):
    primary = block_intervals(times, diff, 1)
    days = times // (24 * HOUR)
    leave = []
    for day in np.unique(days):
        use = days != day
        leave.append(
            {
                "omit": utc(day),
                "omitted": int((~use).sum()),
                "pp": rounded(diff[use].mean(axis=0)) if use.any() else None,
            }
        )
    pooled = 100 * (hit.mean(axis=0) - np.average(ctrl, weights=n, axis=0))
    return {
        "shocks": len(times),
        "controls": int(n.sum()),
        "hours": primary["blocks"],
        "controls_per_shock": np.bincount(n, minlength=4)[1:].tolist(),
        "real_rates": rounded(hit.mean(axis=0)),
        "control_rates": rounded(ctrl.mean(axis=0)),
        "pooled_complete_pp": rounded(pooled),
        "leave_out": leave,
        "pp": primary["pp"],
        "drop_five": delete_bounds(diff),
        "longer": {str(h): block_intervals(times, diff, h) for h in (4, 24)},
    }


def run(sample, c6):
    bank = merge(WORK, sample)
    use = bank["meta"][:, -1] == 1
    t, side, kind, origin, _ = bank["meta"][use].T
    real = kind == 0
    ref = trends(t, side, sample, {k: X10[k] for k in ("own_any_age", "perp_any_age")})
    category = joint(ref["own_any_age"], ref["perp_any_age"])
    pre, post = bank["alts"][:, 0], bank["y"][use, Z, 0, 1]
    original = classes(category, t, real, origin, pre, post)["flat"]
    if original != c6:
        raise ValueError("Could not reproduce the C6 margins")
    result = summarize(*paired(t, real, origin, category == 0, np.column_stack((pre, post))))
    result["prior_drawn"] = c6["matched_pre"]["real"][0]
    return result


def main():
    original = json.loads((EVIDENCE / "followup.json").read_text())["x10"]["variants"]["both_any_age"]
    out = {
        "design": "X14",
        "seed": SEED,
        "draws": DRAWS,
        "order": ["pre", "post", "post_minus_pre"],
        "columns": ["point_pp", "lo95", "hi95"],
    }
    for name in ("main", "replication"):
        result = run(name, original[name]["groups"]["flat"])
        out[name] = result
        print(name, result, flush=True)
    json_write(EVIDENCE / "paired.json", out)


if __name__ == "__main__":
    main()
