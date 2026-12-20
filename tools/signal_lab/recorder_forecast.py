"""C16, part 5. Does Bitcoin help forecast the next quote that the recording server would receive?

Arrival times only. The features, the ridge penalty and the 250 ms target were fixed on December 18, before
this recording was chosen.
Each day from October 24 is scored by a model trained on every earlier day. The Bitcoin feed is then moved
earlier or later and the model retrained. Earlier feeds were not available to this server: they show what
faster data would have been worth to this forecaster.

Ridge regression needs only sums of products, so each day is reduced to one matrix per feed shift.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from .recorder import DAYS, MS, SLOT, Recording, last_of_each
from .stress import EVIDENCE, bands, json_write, rounded

H = 250 * MS  # forecast horizon
TENOR = SLOT * MS  # one contract
LAGS = np.array([0, 50, 100, 250, 500, 1000], dtype=np.int64) * MS
RIDGE = 0.01
SHIFTS = (-100, -75, -50, -25, 0, 25, 50, 100, 150, 250, 500, 1000)  # ms, positive is later
HERE = SHIFTS.index(0)
FIRST_SCORED = "2026-10-24"
REPS = 5000
SEED = 421


def history(t, decision, offsets):
    """Return strictly prior observations, preserving frequent price repeats and the last tie."""
    return np.searchsorted(t, decision[:, None] - offsets, side="left") - 1


def btc_features(bt, bp, decision, delay, sensitivity):
    cut = decision - delay * MS
    ix = history(bt, cut, LAGS)
    safe = np.maximum(ix, 0)
    age = cut[:, None] - LAGS - bt[safe]
    ok = (ix >= 0) & (age <= 1000 * MS) & (age > 0)
    available = ok[:, :1] & ok[:, 1:]
    moves = np.clip(1e4 * np.log(bp[safe[:, :1]] / bp[safe[:, 1:]]), -10, 10)
    moves = np.where(available, moves, 0.0)
    return np.c_[moves, moves * sensitivity[:, None], 1.0 - available], available[:, 2]


def contract_grid(q, start):
    t, venue, bid, ask = q
    if len(t) == 0 or (np.diff(t) <= 0).any():
        raise ValueError("Quote times must be unique and increasing after receipt-time grouping")
    valid = (bid > 0) & (bid < ask) & (ask < 10000)
    mid = (bid + ask) / 200
    spread = (ask - bid) / 100
    grid = np.arange(start + 1000 * MS, start + TENOR - H, H)
    ix = history(t, grid, LAGS)
    j = np.searchsorted(t, grid + H, side="left") - 1  # disjoint [t,t+H) labels
    left, right = np.maximum(ix[:, -1], 0), np.maximum(j, 0)
    now = np.maximum(ix[:, 0], 0)
    invalid = np.r_[0, np.cumsum(~valid)]
    steps = np.r_[0, np.cumsum(np.diff(t) > 1000 * MS)]
    # Predictors must be constructible at t. Label eligibility is tracked separately.
    past = (
        (ix[:, -1] >= 0)
        & (invalid[now + 1] == invalid[left])
        & (steps[now] == steps[left])
        & (grid - 1000 * MS - t[left] <= 1000 * MS)
        & (grid - t[now] <= H)
    )
    known = past & (invalid[right + 1] == invalid[now + 1])
    usable = ix[known]
    current = usable[:, 0]
    at = grid[known]
    p = mid[current] / 100
    slope = 4 * p * (1 - p)
    imbalance = 2 * p - 1
    remaining = (start + TENOR - at) / TENOR
    targets = mid[right[known]] - mid[current]
    # The recorded source gap is for diagnostics only. It is not a regressor or a filter.
    source_gap = (t[current] - venue[current]) / MS
    own = np.c_[
        mid[current, None] - mid[usable[:, 1:]],
        slope,
        imbalance,
        remaining,
        spread[current],
        np.log1p((at - t[current]) / MS),
        np.log1p(current - usable[:, 3]),
        np.log1p(current - usable[:, -1]),
    ]
    info = {
        "grid": len(grid),
        "valid_at_decision": int(past.sum()),
        "labels": int(known.sum()),
        "no_new_group": int((right[known] == current).sum()),
        "unchanged": int((targets == 0).sum()),
    }
    return at, own, slope, targets, source_gap, info


def received(rec, i):
    """The touch of contract i as the server saw it: one row per arrival millisecond, the last to arrive."""
    v, r, bid, ask = rec.rows(i)
    start = rec.arrays["start"][i]
    keep = last_of_each(r) & (r >= 0) & (r < SLOT)
    t, stamp, bid, ask = (x[keep].astype(np.int64) for x in (r, v, bid, ask))
    return np.stack((start + t * MS, start + stamp * MS, bid, ask))


def examples(day):
    """Decision times, quote features, price sensitivity and the next 250 ms change for one day."""
    rec = Recording.load(day)
    parts, info = [], {"grid": 0, "valid_at_decision": 0, "labels": 0, "unchanged": 0}
    for i, m in enumerate(rec.markets):
        q = received(rec, i)
        if q.shape[1] == 0:
            continue
        at, own, slope, y, _, n = contract_grid(q, m.start)
        parts.append((at, own, slope, y))
        for k in info:
            info[k] += n[k]
    at, own, slope, y = (np.concatenate(x) for x in zip(*parts))
    return rec.bitcoin("arrival"), at, own, slope, y, info


def moments(x, y):
    """Cross products of the columns (1, x, y). Days add."""
    z = np.c_[np.ones(len(y)), x, y]
    return z.T @ z


def ridge(total, penalty=RIDGE):
    """Ridge regression from sums of products: standardize on the training days, then shrink."""
    n, mean, avg = total[0, 0], total[0, 1:-1] / total[0, 0], total[0, -1] / total[0, 0]
    sxx = total[1:-1, 1:-1] - n * np.outer(mean, mean)
    sxy = total[1:-1, -1] - n * mean * avg
    sd = np.sqrt(np.clip(np.diag(sxx), 0, None) / n)
    active = sd > 1e-9
    scale = sd[active]
    a = sxx[np.ix_(active, active)] / np.outer(scale, scale) + n * penalty * np.eye(active.sum())
    coef = np.zeros(len(mean))
    coef[active] = np.linalg.solve(a, sxy[active] / scale) / scale
    return avg - coef @ mean, coef


def reduce_day(day):
    (bt, bp), at, own, slope, y, info = examples(day)
    out = [moments(own, y)]
    for shift in SHIFTS:
        out.append(moments(np.c_[own, btc_features(bt, bp, at, shift, slope)[0]], y))
    return day, out, info


def score_day(task):
    """Summed squared and absolute errors for no change, quote history, and each feed shift."""
    day, models = task
    (bt, bp), at, own, slope, y, _ = examples(day)
    forecasts = [np.zeros(len(y))]
    for k, (base, coef) in enumerate(models):
        x = own if k == 0 else np.c_[own, btc_features(bt, bp, at, SHIFTS[k - 1], slope)[0]]
        forecasts.append(base + x @ coef)
    error = y[:, None] - np.column_stack(forecasts)
    moved = y != 0
    return day, len(y), int(moved.sum()), (error**2).sum(0), np.abs(error).sum(0), float(np.var(y))


def gains(loss, n, reps=REPS):
    """Percentage cut in mean loss, with whole scored days resampled. Rows: the sample, then draws."""
    w = np.random.default_rng(SEED).multinomial(len(n), np.full(len(n), 1 / len(n)), size=reps)
    total = np.vstack((loss.sum(0), w @ loss))
    return total, np.r_[n.sum(), w @ n]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=EVIDENCE / "recorder-forecast.json")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    scored = [d for d in DAYS if d >= FIRST_SCORED]
    with ProcessPoolExecutor(args.workers) as pool:
        reduced = {d: (m, info) for d, m, info in pool.map(reduce_day, DAYS)}
        tasks = []
        for d in scored:
            before = [reduced[e][0] for e in DAYS if e < d]
            tasks.append((d, [ridge(sum(m[k] for m in before)) for k in range(len(SHIFTS) + 1)]))
        rows = list(pool.map(score_day, tasks))
    n = np.array([r[1] for r in rows])
    square, absolute = (np.array([r[k] for r in rows]) for k in (3, 4))
    result = {
        "schema": "recorder-forecast-v1",
        "clock": "arrival times at one recording server; no venue stamp is used",
        "target": "change in the received Up midpoint over the next 250 ms, cents",
        "trained_on": "every earlier day of the recording",
        "scored_days": scored,
        "forecasts": int(n.sum()),
        "grid": int(sum(reduced[d][1]["grid"] for d in scored)),
        "unchanged_share": rounded(1 - sum(r[2] for r in rows) / n.sum(), 5),
        "penalty": RIDGE,
        "lags_ms": (LAGS[1:] // MS).tolist(),
        "shifts_ms": list(SHIFTS),
        "interval": f"{REPS:,} resamples of the {len(scored)} scored days, models held fixed",
        "seed": SEED,
    }
    for name, loss in (("squared", square), ("absolute", absolute)):
        total, size = gains(loss, n)
        own, full = total[:, 1], total[:, 2:]
        table = 100 * (1 - full / own[:, None])
        simultaneous, _ = bands(table)
        point = np.quantile(table[1:], [0.025, 0.975], axis=0).T
        none = 100 * (1 - total[:, [0]] / own[:, None])
        mean = loss.sum(0) / n.sum()
        each = 100 * (1 - loss[:, 2 + HERE] / loss[:, 1])
        result[name] = {
            "mean_loss": {"no_change": rounded(mean[0], 6), "quotes": rounded(mean[1], 6), "with_bitcoin": rounded(mean[2:], 6)},
            "gain_pct": rounded(simultaneous, 3),
            "gain_pointwise95": rounded(point, 3),
            "no_change_gain_pct": rounded([none[0, 0], *np.quantile(none[1:, 0], [0.025, 0.975])], 3),
            "bitcoin_v_no_change_pct": rounded([100 * (1 - total[0, 2 + HERE] / total[0, 0]), *np.quantile(100 * (1 - total[1:, 2 + HERE] / total[1:, 0]), [0.025, 0.975])], 3),
            "by_day": rounded(each, 3),
            "days_better": int((each > 0).sum()),
        }
    json_write(args.out, result)
    for k in ("squared", "absolute"):
        r = result[k]
        print(k, r["mean_loss"]["no_change"], r["mean_loss"]["quotes"], r["mean_loss"]["with_bitcoin"][HERE], "days better", r["days_better"], "of", len(scored))
        print("  bitcoin over no change", r["bitcoin_v_no_change_pct"], "no change over quotes", r["no_change_gain_pct"])
        for s, g, p in zip(SHIFTS, r["gain_pct"], r["gain_pointwise95"]):
            print("  shift", s, "gain", g, "pointwise", p)
    print(result["forecasts"], "of", result["grid"], "unchanged", result["unchanged_share"])


if __name__ == "__main__":
    main()
