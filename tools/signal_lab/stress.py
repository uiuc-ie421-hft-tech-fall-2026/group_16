"""Re-price historical shock and control windows under uncertainty in the relative clock.

All calculations are offline.  Shifting a quote timestamp by +d ms means comparing the BTC
trigger against the original book at time -d.  No corrected timestamps are inferred from prices.
Run from the repository root: python -m tools.signal_lab.stress
"""

from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.ndimage import maximum_filter1d

ROOT = Path("reports/btc-lead-lag")
EVIDENCE = ROOT / "evidence"
WORK = Path("data/local/btc-lead-lag")
RUNS = {"main": ("14_2026-08-21", ROOT), "replication": ("08_2026-08-13", ROOT / "replication-aug08-13")}
SEED = 421
HOUR = 3_600_000_000
GRID = np.arange(-800, 801, 5)
RADIUS = GRID[GRID >= 0]
ZERO = len(GRID) // 2
TIME = np.arange(-801, 1051)  # ms. The extra observation at -801 gives a strictly prior baseline.
INDEX = -TIME[0]
LOOKUP = INDEX - GRID
H = 250
PRE = 500
PRE_OFFSETS = np.arange(-100, 101, 5)
PRE_GRID = (PRE_OFFSETS + 800) // 5
OFF = 5
SPAN = 300  # largest clock error for a matched set, ms
ANY = np.arange(-2 * SPAN, 2 * SPAN + 1) / 2  # every shift that can change an answer, see any_shift()


def utc(day):
    return datetime.fromtimestamp(int(day) * 86400, timezone.utc).date().isoformat()


def rounded(x, digits=6):
    return np.round(np.asarray(x, dtype=float), digits).tolist()


def json_write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")


def limits(frames, eps):
    """First crossings on the tested grid. No extrapolation and no assumption of monotonicity."""
    x, lo, hi = frames.T

    def first(test):
        hits = np.flatnonzero(test)
        return None if not len(hits) else int(RADIUS[hits[0]])

    return {
        "half": first(x <= x[0] / 2),
        "tenth": first(x <= x[0] / 10),
        "no_positive_lower": first(lo <= 0),
        "nonpositive": first(x <= 0),
        "upper_nonpositive": first(hi <= 0),
        "inside_margin": first((lo > -eps) & (hi < eps)),
    }


@dataclass
class Cohort:
    rows: pd.DataFrame
    scores: np.ndarray  # event, metric (endpoint cents, tick hit x100), grid shift
    continuous: np.ndarray
    features: np.ndarray
    moves: np.ndarray  # event, shift in ANY: the 250 ms move less the one that ended 250 ms before it
    excluded: dict
    checked: int

    @property
    def t(self):
        return self.rows.index.to_numpy(dtype=np.int64)

    @property
    def hours(self):
        return self.t // HOUR


def complete_path(relative_us, mid, opened, closes):
    """An inclusive, within-contract, 1 ms as-of path. Embedded gap markers stay invalid."""
    if opened > TIME[0] * 1000 or closes <= TIME[-1] * 1000:
        return None, "contract_edge"
    if len(relative_us) == 0 or relative_us[0] > TIME[0] * 1000:
        return None, "no_prior_quote"
    if np.any(np.diff(relative_us) <= 0) or np.any(relative_us % 1000):
        raise ValueError("Expected unique, sorted, millisecond source groups")
    ix = np.searchsorted(relative_us, TIME * 1000, side="right") - 1
    if not np.isfinite(mid[ix[0] : ix[-1] + 1]).all():
        return None, "invalid_quote_or_gap"
    return mid[ix], "complete"


def path_scores(path, side, tick, kind):
    """Endpoint and hit. Keep the unshifted tick denominator for comparability."""
    signed = side * path
    before = signed[LOOKUP - 1]
    changes = signed[LOOKUP + H] - before
    high = maximum_filter1d(signed, H + 1, mode="nearest")[LOOKUP + H // 2] - before
    hits = 100.0 * (high >= tick - 1e-6)
    # A second, exact endpoint envelope over real shifts. The response is piecewise constant:
    # at integer raw start k read [k-1,k+250], inside (k,k+1) read [k,k+250].
    # Both possibilities are required because the baseline is strict and the endpoint inclusive.
    boundary = signed[H + 1 :] - signed[: -H - 1]
    interior = signed[H + 1 : -1] - signed[1 : -H - 1]
    n = len(boundary) // 2
    op = np.minimum if kind == "shock" else np.maximum
    pairs = op(boundary[n + 1 :], boundary[:n][::-1])
    pairs = op(pairs, op(interior[n:], interior[:n][::-1]))
    exact = op.accumulate(np.r_[boundary[n], pairs])[::OFF]
    # Matching diagnostics end before the BTC detector's trailing return begins.
    prior = path[INDEX - 800 : INDEX - 199]
    f = [prior[-1], np.count_nonzero(np.diff(prior)), abs(prior[-1] - prior[0])]
    return np.stack((changes, hits)), exact, f


def any_shift(path, side):
    """The matched move of one event at every real clock shift within SPAN.

    Quotes sit on whole milliseconds, so the answer is constant between them. Whole numbers in ANY are the
    boundaries: the baseline is strictly before the start and the endpoint is inclusive. Halves stand for
    the open gap between two boundaries.
    """
    start = -ANY
    left, right = np.ceil(start).astype(int) - 1 + INDEX, np.floor(start).astype(int) + H + INDEX
    return side * ((path[right] - path[left]) - (path[right - PRE] - path[left - PRE]))


def collect(z, folder, kind):
    shock = kind == "shock"
    rows = pd.read_csv(folder / ("events.csv.gz" if shock else "placebo.csv.gz"), low_memory=False)
    if shock:
        old = rows.pivot(index="shock_us", columns="polymarket_shift_ms", values="response_250ms")
        ticks_constant = rows.groupby("shock_us").polymarket_baseline_tick_cents.nunique().eq(1)
        rows = rows.loc[rows.polymarket_shift_ms == 0]
    rows = rows.set_index(kind + "_us").sort_index()
    if not rows.index.is_unique:
        raise ValueError("Duplicate event times")
    ts, sign, seq, offsets, mid, opens, ends = (
        z[kind + "_" + k]
        for k in ("us", "direction", "rel_us", "offsets", "mid_cents", "market_start", "market_end")
    )
    if not (np.array_equal(ts, rows.index.values) and np.array_equal(sign, rows.shock_direction.values)):
        raise ValueError(f"{kind} windows and event table disagree")
    if not (offsets[0] == 0 and np.all(np.diff(offsets) >= 0) and offsets[-1] == len(seq) == len(mid)):
        raise ValueError("Out-of-range window boundary")
    tick = rows.polymarket_baseline_tick_cents.to_numpy()
    scores = np.empty((len(ts), 2, len(GRID)))
    continuous = np.empty((len(ts), len(RADIUS)))
    features = np.empty((len(ts), 3))
    moves = np.empty((len(ts), len(ANY)), dtype=np.float32)
    keep, lost = [], Counter()
    for i, t in enumerate(ts):
        a, b = offsets[i : i + 2]
        path, reason = complete_path(seq[a:b], mid[a:b], opens[i] - t, ends[i] - t)
        if path is None:
            lost[reason] += 1
            continue
        j = len(keep)
        scores[j], continuous[j], features[j] = path_scores(path, sign[i], tick[i], kind)
        moves[j] = any_shift(path, sign[i])
        keep.append(i)
    n = len(keep)
    rows = rows.iloc[keep]
    if not np.array_equal(scores[:n, 1, ZERO], rows.response_250ms.to_numpy() * 100):
        raise ValueError("Failed to reproduce the frozen unshifted hit labels")
    checked = n
    if shock:
        same = ticks_constant.to_numpy()[keep]
        for delta in old.columns:
            j = ZERO + int(delta) // OFF
            if not np.array_equal(scores[:n, 1, j][same], old[delta].to_numpy()[keep][same] * 100):
                raise ValueError("Failed to reproduce fixed-tick labels")
        checked = int(same.sum()) * (len(old.columns) - 1) + n
    return Cohort(
        rows, scores[:n].copy(), continuous[:n].copy(), features[:n].copy(), moves[:n].copy(), dict(lost), checked
    )


def stress_paths(x, kind):
    """All fixed shifts, expectation under discrete uniform jitter and a separate adversary per row."""
    center = x.shape[1] // 2
    both = np.c_[x[:, center], x[:, :center][:, ::-1] + x[:, center + 1 :]]
    expected = both.cumsum(axis=1) / np.arange(1, x.shape[1] + 1, 2)
    op = np.minimum if kind == "shock" else np.maximum
    extreme = op.accumulate(op(x[:, center:], x[:, center::-1]), axis=1)
    return np.c_[x, expected, extreme]


def farthest(x, kind="shock"):
    """Each row's least favorable value over every shift up to each 5 ms radius. Columns of x follow ANY."""
    op = np.minimum if kind == "shock" else np.maximum
    middle = x.shape[1] // 2
    return op.accumulate(op(x[:, middle:], x[:, middle::-1]), axis=1)[:, :: 2 * OFF]


def sums(values, ids, blocks):
    idx = np.searchsorted(blocks, ids)
    total = np.zeros((len(blocks), values.shape[1]))
    np.add.at(total, idx, values)
    return total, np.bincount(idx, minlength=len(blocks))


def draws(n, reps):
    picks = np.random.default_rng(SEED).integers(n, size=(reps, n))
    return np.stack([np.bincount(p, minlength=n) for p in picks]).astype(float)


def estimates(values, ids, blocks, weights):
    total, n = sums(values, ids, blocks)
    denominator = weights @ n
    if np.any(denominator == 0):
        raise ValueError("No support in a block resample")
    return np.vstack((total.sum(0) / n.sum(), (weights @ total) / denominator[:, None]))


def bands(x):
    """Simultaneous max-standardized-deviation band over all columns supplied together."""
    point = x[0]
    diff = x[1:] - point
    sd = diff.std(axis=0, ddof=1)
    crit = float(np.quantile(np.max(np.abs(diff) / np.maximum(sd, 1e-10), axis=1), 0.95))
    return np.c_[point, point - crit * sd, point + crit * sd], crit


def budget_lower(contrasts):
    """Minimum over the SAME offset for each row in a group, summed across groups."""
    n = contrasts.shape[1] // 2
    return np.minimum.accumulate(np.minimum(contrasts[:, n:], contrasts[:, n::-1]), axis=1).sum(axis=0)


def sweep(a, b, k, blocks, weights):
    aa, bb = a.scores[:, k], b.scores[:, k]
    effect = estimates(stress_paths(aa, "shock"), a.hours, blocks, weights)
    effect -= estimates(stress_paths(bb, "placebo"), b.hours, blocks, weights)
    interval, crit = bands(effect)
    fixed, jitter, worst = np.split(interval, [len(GRID), len(GRID) + len(RADIUS)])
    common = sums(aa, a.hours, blocks)[0] / len(aa) - sums(bb, b.hours, blocks)[0] / len(bb)
    lower = budget_lower(common)
    joint = budget_lower(common.sum(axis=0, keepdims=True))
    if (lower + 1e-8 < worst[:, 0]).any() or (lower > joint + 1e-8).any():
        raise ValueError("Nested uncertainty sets violated")
    profiles = {"later": fixed[ZERO:], "earlier": fixed[ZERO::-1], "uniform": jitter, "adverse": worst}
    results = {
        "fixed": rounded(fixed),
        "uniform": rounded(jitter),
        "adverse": rounded(worst),
        "hour_lower": rounded(lower),
        "global_lower": rounded(joint),
        "critical": crit,
        "breaks": {m: limits(v, 0.5 if k == 0 else 5) for m, v in profiles.items()},
    }
    results["breaks"]["adverse"].pop("inside_margin")  # a bound cannot establish equivalence
    if k == 0:
        exact = estimates(a.continuous, a.hours, blocks, weights) - estimates(
            b.continuous, b.hours, blocks, weights
        )
        full, critical = bands(exact)
        if np.any(full[:, 0] > worst[:, 0] + 1e-8):
            raise ValueError("Continuous minimum exceeds the grid minimum")
        results["continuous"] = rounded(full)
        results["continuous_critical"] = critical
        results["breaks"]["continuous"] = limits(full, 0.5)
        results["breaks"]["continuous"].pop("inside_margin")
        results["max_discretization_cents"] = float((worst[:, 0] - full[:, 0]).max())
        results["margins"] = {
            str(e): {m: limits(v, e)["inside_margin"] for m, v in profiles.items() if m != "adverse"}
            for e in (0.1, 0.25, 0.5, 1.0)
        }
    return results


def paired_differences(a, b, grid=PRE_GRID):
    """Give each retained shock the same weight regardless of how many placebo paths survive.

    grid=None returns the matched move at every shift in ANY instead of a set of 5 ms steps.
    """
    idx = a.rows.index.get_indexer(b.rows.source_shock_us)
    use = idx >= 0
    src = idx[use]
    if not np.array_equal(a.rows.market_slug.to_numpy()[src], b.rows.market_slug.to_numpy()[use]):
        raise ValueError("A placebo leaves its shock contract")
    if not np.array_equal(
        a.rows.shock_direction.to_numpy()[src], b.rows.shock_direction.to_numpy()[use]
    ):
        raise ValueError("A placebo changes its source sign")
    counts = np.bincount(src, minlength=len(a.t))
    keep = np.flatnonzero(counts)

    # At offset d, a prior interval [-500,-250] starts at -(500+d).
    def post_pre(c):
        if grid is None:
            return c.moves.astype(float)
        return c.scores[:, 0, grid] - c.scores[:, 0, grid + PRE // OFF]

    aa, bb = post_pre(a), post_pre(b)
    ctrl = np.zeros_like(aa)
    np.add.at(ctrl, src, bb[use])
    y = aa[keep] - ctrl[keep] / counts[keep, None]
    return y, keep, int(use.sum())


def activity_match(a, b):
    """Nearest pre-shock state in the same market. With replacement. Outcomes never select controls."""
    markets = {}
    for i, name in enumerate(b.rows.market_slug):
        markets.setdefault(name, []).append(i)
    pairs = []
    for i, name in enumerate(a.rows.market_slug):
        ix = np.array(markets.get(name, []), dtype=int)
        if not len(ix):
            continue
        dt = np.abs(b.t[ix] - a.t[i]) / 1e6
        dm = np.abs(b.features[ix, 0] - a.features[i, 0])
        dc = np.abs(np.log((b.features[ix, 1] + 1) / (a.features[i, 1] + 1)))
        dr = np.abs(b.features[ix, 2] - a.features[i, 2])
        ok = (dt <= 60) & (dm <= 10) & (dc <= np.log(3)) & (dr <= 2)
        if not ok.any():
            continue
        dist = (dt / 60) ** 2 + (dm / 10) ** 2 + (dc / np.log(3)) ** 2 + (dr / 2) ** 2
        j = ix[np.argmin(np.where(ok, dist, np.inf))]
        pairs.append((i, j))
    i, j = np.asarray(pairs).T
    sign = a.rows.shock_direction.to_numpy()[i] * b.rows.shock_direction.to_numpy()[j]
    ret = a.scores[i, 0, :] - sign[:, None] * b.scores[j, 0, :]
    return ret[:, PRE_GRID] - ret[:, PRE_GRID + PRE // OFF], i, len(np.unique(j))


def contrast(y, hours, reps):
    blocks = np.unique(hours)
    est = estimates(y, hours, blocks, draws(len(blocks), reps))
    interval, crit = bands(est)
    return {
        "n": len(y),
        "hours": len(blocks),
        "shifts": PRE_OFFSETS.tolist(),
        "effect": rounded(interval),
        "zero": rounded(interval[len(interval) // 2]),
        "weakest_lower": float(interval[:, 1].min()),
        "critical": crit,
    }


def paired_stress(a, b, reps):
    """Vary the offset of a whole matched set, retaining the prior-trend adjustment throughout.

    Constant and random errors are shown in 5 ms steps. A worst case may pick any shift up to each radius.
    """
    width = SPAN // OFF
    idx = np.arange(ZERO - width, ZERO + width + 1)
    y, keep, _ = paired_differences(a, b, idx)
    every, same, _ = paired_differences(a, b, None)
    step = 2 * OFF  # columns of ANY between two 5 ms steps
    if not np.array_equal(keep, same) or not np.allclose(every[:, ::step], y, atol=1e-4):
        raise ValueError("The finer shifts disagree with the 5 ms grid")
    hours = a.hours[keep]
    blocks = np.unique(hours)
    shifts = GRID[idx]
    steps = np.c_[stress_paths(y, "shock")[:, : len(idx) + width + 1], farthest(every)]
    effects = estimates(steps, hours, blocks, draws(len(blocks), reps))
    intervals, critical = bands(effects)
    fixed, uniform, adverse = np.split(intervals, [len(idx), len(idx) + width + 1])
    sums_hour = sums(every, hours, blocks)[0] / len(keep)
    lower = budget_lower(sums_hour)[::step]
    common = budget_lower(sums_hour.sum(axis=0, keepdims=True))[::step]
    if np.any(adverse[:, 0] > lower + 1e-8) or np.any(lower > common + 1e-8):
        raise ValueError("Nested paired uncertainty sets violated")
    profiles = {
        "later": fixed[width:],
        "earlier": fixed[width::-1],
        "uniform": uniform,
        "adverse": adverse,
    }
    breaks = {k: limits(v, 0.5) for k, v in profiles.items()}
    breaks["adverse"].pop("inside_margin")
    # The same family with whole days redrawn. A sample has only 6 to 23 of them.
    dates = np.unique(hours // 24)
    by_day, _ = bands(estimates(steps, hours // 24, dates, draws(len(dates), reps)))
    # Ex post deletion of entire matched sets is adversarial. It is not a model of random missingness.
    ranked = np.sort(y[:, width])
    worst = ranked.cumsum()[::-1] / np.arange(len(ranked), 0, -1)
    erase = np.flatnonzero(worst <= 0)
    fractions = np.arange(0, 51)
    drops = np.floor(len(ranked) * fractions / 100).astype(int)
    inverted = (-ranked[::-1]).cumsum()[::-1] / np.arange(len(ranked), 0, -1)
    return {
        "shifts": shifts.tolist(),
        "n": len(keep),
        "critical": critical,
        "fixed": rounded(fixed),
        "uniform": rounded(uniform),
        "adverse": rounded(adverse),
        "breaks": breaks,
        "breaks_by_day": limits(by_day[len(idx) + width + 1 :], 0.5)["no_positive_lower"],
        "hour_lower": rounded(lower),
        "global_lower": rounded(common),
        "definition": "Shock 250 ms endpoint less prior window less mean of its own controls' same difference. A shift is shared by all four legs of one set. Worst cases search every real shift up to each radius; fixed and uniform use 5 ms steps. One simultaneous family over fixed, uniform and worst-set profiles.",
        "deletion": {
            "percent": fractions.tolist(),
            "removed": drops.tolist(),
            "lowest_mean": rounded(worst[drops]),
            "highest_mean": rounded(-inverted[drops]),
            "erase_count": int(erase[0]) if len(erase) else None,
            "erase_share": float(erase[0] / len(ranked)) if len(erase) else None,
        },
    }


def checks(a, b, reps):
    y, keep, controls = paired_differences(a, b)
    matched = contrast(y, a.hours[keep], reps)
    matched["controls"] = controls
    ym, ia, unique = activity_match(a, b)
    active = contrast(ym, a.hours[ia], reps)
    active["distinct_controls"] = unique
    group = a.rows.market_slug.to_numpy()[keep]
    day = a.hours[keep] // 24
    target = y[:, len(PRE_GRID) // 2]
    per_day = []
    for d in np.unique(day):
        ix = d == day
        per_day.append(
            {
                "day": utc(d),
                "n": int(ix.sum()),
                "effect": float(target[ix].mean()),
                "leave_out": float(target[~ix].mean()),
                "share": float(ix.mean()),
            }
        )
    contract, idx = np.unique(group, return_inverse=True)
    total = np.bincount(idx, weights=target)
    counts = np.bincount(idx)
    # Joint sign reversal of an entire contract preserves its within-contract clustering.
    rng = np.random.default_rng(SEED + 1)
    flips = rng.integers(0, 2, size=(9999, len(total)), dtype=np.int8) * 2 - 1
    null = flips @ total / len(target)
    sign = a.rows.shock_direction.to_numpy()[keep]
    ex = a.rows.expiry_ms.to_numpy()[keep]
    midpoint = a.rows.baseline_mid_cents.to_numpy()[keep]
    q = a.scores[keep, 0]
    subsets = {
        "up": sign == 1,
        "down": sign == -1,
        "expiry_lt60": ex < 60000,
        "expiry_ge60": ex >= 60000,
        "mid20_80": (midpoint >= 20) & (midpoint <= 80),
        "flat_prior": np.abs(q[:, ZERO + 100]) <= 0.5,
        "hit_label_agreement": (
            a.rows.agree_response_250ms.to_numpy()[keep] == a.rows.response_250ms.to_numpy()[keep]
        ),
    }
    return {
        "paired": matched,
        "activity_match": active,
        "by_day": per_day,
        "paired_shock_post_pre": rounded([q[:, ZERO].mean(), q[:, ZERO + 100].mean()]),
        "by_subset": {
            key: {"n": int(m.sum()), "effect": float(target[m].mean()) if m.any() else None}
            for key, m in subsets.items()
        },
        "equal_day_effect": float(np.mean([r["effect"] for r in per_day])),
        "equal_contract_effect": float(np.mean(total / counts)),
        "contracts": len(contract),
        "sign_flip": {
            "unit": "contract",
            "draws": len(null),
            "seed": SEED + 1,
            "null95": rounded(np.quantile(null, [0.025, 0.975])),
            "p_two_sided": float((1 + np.sum(np.abs(null) >= abs(target.mean()))) / (len(null) + 1)),
        },
    }


def run(label, reps=2000):
    date, folder = RUNS[label]
    with np.load(WORK / f"windows-spot-2026-08-{date}.npz", allow_pickle=False) as z:
        a, b = [collect(z, folder, k) for k in ("shock", "placebo")]
    hours = np.unique(np.r_[a.hours, b.hours])
    weights = draws(len(hours), reps)
    out = {
        "n": [len(a.t), len(b.t)],
        "hours": len(hours),
        "excluded": [a.excluded, b.excluded],
        "labels_checked": a.checked + b.checked,
        "zero_means": {
            "real": rounded(a.scores[:, :, ZERO].mean(axis=0)),
            "placebo": rounded(b.scores[:, :, ZERO].mean(axis=0)),
        },
        "checks": checks(a, b, reps),
        "paired_stress": paired_stress(a, b, reps),
    }
    paired = out["paired_stress"]
    original = out["checks"]["paired"]
    if not np.allclose(np.asarray(paired["fixed"])[40:81, 0], np.asarray(original["effect"])[:, 0]):
        raise ValueError("Overlapping shift contrasts disagree")
    for k, metric in enumerate(["cents", "pp"]):
        out[metric] = sweep(a, b, k, hours, weights)
    return out


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--draws", type=int, default=2000)
    parser.add_argument("--out", type=Path, default=EVIDENCE / "stress.json")
    args = parser.parse_args()
    if args.draws < 100:
        parser.error("Use at least 100 resamples")
    result = {
        "version": 1,
        "seed": SEED,
        "draws": args.draws,
        "horizon_ms": H,
        "grid_ms": GRID.tolist(),
        "n_order": ["shock", "placebo"],
        "units": ["signed midpoint cents", "one-tick percentage points"],
        "triples": ["estimate", "simultaneous 95% lower", "simultaneous 95% upper"],
        "fixed": "add ms to Polymarket. Positive shifts read earlier book windows",
        "uniform": "mean over 5 ms grid at or within each radius, independently per event",
        "adverse": "minimum per shock minus maximum per control on 5 ms grid",
        "continuous": "adverse endpoint envelope including every real shift inside each radius",
        "hour_lower": "one shift per hour shared by all shocks and controls, descriptive sample bound",
        "global_lower": "same shift for every observation, descriptive sample bound",
        "note": "Complete windows only. Clock sensitivity, not a calibrated delay distribution.",
    }
    for label in RUNS:
        out = result[label] = run(label, args.draws)
        print(
            label,
            out["n"],
            "paired",
            out["checks"]["paired"]["zero"],
            "on grid",
            out["cents"]["breaks"]["adverse"],
            "full",
            out["cents"]["breaks"]["continuous"],
            flush=True,
        )
    json_write(args.out, result)


if __name__ == "__main__":
    main()
