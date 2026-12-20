"""Blind lag recovery under controlled timestamp and observation errors.

This simulation is a unit and power check on estimators. It is deliberately stylized,
has no currency units and is not fitted to any venue. All horizons are milliseconds.
"""

from __future__ import annotations

from argparse import ArgumentParser
from dataclasses import dataclass
from math import ceil
from pathlib import Path

import numpy as np
from scipy.fft import rfft, irfft

from .stress import EVIDENCE, json_write, rounded, SEED

N = 8192
STEP = 5
M = 500 // STEP
LAGS = np.arange(-M, M + 1)
SAFE = 400
TIME = np.arange(N)
INTERIOR = (TIME >= SAFE) & (TIME < N - SAFE)
LABELS = ("raw", "smoothed", "hy")
TOLERANCE = 25
SEED_SIM = SEED + 9000


@dataclass(frozen=True)
class World:
    name: str
    lag: int = 100
    kind: str = "clean"
    size: int = 0


WORLDS = [
    World("independent", 0, "null"),
    World("same_time", 0),
    World("reverse", -100),
    World("small", 50),
    World("clean"),
    World("long", 250),
    World("same_plus_clock", 0, "offset", 100),
    World("cancel", 100, "offset", -100),
    World("reverse_clock", 100, "offset", -200),
    World("ramp", 100, "ramp", 200),
    World("step", 100, "step", -200),
    World("stalls", 100, "stalls", 1000),
    World("active_loss", 100, "active_loss", 80),
    World("mixture", 100, "mixture", 100),
    World("null_mixture", 0, "null_mixture", 100),
    World("null_drop_99", 0, "null_drop", 99),
    World("same_mixture", 0, "mixture", 100),
    World("same_drop_99", 0, "drop", 99),
    *[World(f"fifo_{d}", 100, "fifo", d) for d in [10, 25, 50, 75, 100, 150, 250, 500]],
    *[World(f"batch_{d}", 100, "batch", d) for d in [25, 50, 100, 250, 500]],
    *[World(f"drop_{d}", 100, "drop", d) for d in [25, 50, 75, 90, 95, 99]],
    *[World(f"noise_{d}", 100, "noise", d) for d in [2, 4, 8, 16, 32]],
]


def latent(rng):
    # Independent volatilities even in the null, with occasional two-sided jumps.
    level = np.repeat(rng.lognormal(-0.12, 0.5, N // 128), 128)
    innovations = level * rng.normal(0, 0.055, N) + (rng.random(N) < 0.004) * rng.normal(0, 0.62, N)
    return innovations.cumsum()


def make_tapes(seed):
    rng = np.random.default_rng(seed)
    p, independent = latent(rng), latent(rng)
    tx = np.flatnonzero(rng.random(N) < 0.12)
    ty = np.flatnonzero(rng.random(N) < 0.18)
    x = p[tx] + rng.normal(0, 0.06, len(tx))
    return (tx, x), (
        ty,
        p[ty],
        independent[ty],
        rng.normal(0, 0.09, len(ty)),
        rng.random(len(ty)),
        rng.random(len(ty)),
    )


def observe(data, world):
    """Two clocks. Preserve FIFO and collapse a tied batch to the last observable state."""
    t, y, independent, noise, lag_u, missing = data
    n, kind = world.size, world.kind
    stamp = t + world.lag // STEP
    if kind.startswith("null"):
        y = independent
    y = np.round((y + noise * (n if kind == "noise" else 1)) / 0.1) * 0.1
    keep = np.ones(len(t), dtype=bool)
    if kind == "offset":
        stamp += n // STEP
    if kind == "ramp":
        stamp += np.rint((t / N - 0.5) * n / STEP).astype(int)
    if kind == "step":
        stamp += (t >= N // 2) * (n // STEP)
    if kind == "stalls":
        period, duration = 4000 // STEP, n // STEP
        stamp += np.maximum(duration - stamp % period, 0)
    if kind in ("fifo", "mixture", "null_mixture"):
        stamp += np.floor(lag_u * (n // STEP + 1)).astype(int)
    if kind in ("batch", "mixture", "null_mixture"):
        period = (50 if kind != "batch" else n) // STEP
        stamp = -((-stamp) // period) * period
    if kind in ("drop", "null_drop", "mixture", "null_mixture"):
        keep = missing >= (n / 100 if kind in ("drop", "null_drop") else 0.25)
    if kind == "active_loss":
        active = np.abs(np.diff(y, prepend=y[0])) >= 0.2 - 1e-9
        keep = ~(active & (missing < n / 100))
    stamp = np.maximum.accumulate(stamp[keep])
    last = np.r_[stamp[1:] != stamp[:-1], True] if len(stamp) else np.array([], dtype=bool)
    inside = last & (stamp >= 0) & (stamp < N)
    return stamp[inside], y[keep][inside]


def previous(t, p):
    return p[np.maximum(0, np.searchsorted(t, TIME, side="right") - 1)]


def changes(z, length):
    return z - np.r_[np.repeat(z[0], length), z[:-length]]


def prepare(t, p):
    if t[0] >= SAFE - M or t[-1] <= N - SAFE + M:
        raise ValueError("Not enough X guard observations")
    before = previous(t, p)
    after = p[np.minimum(len(p) - 1, np.searchsorted(t, TIME))]
    z = np.array([changes(before, 1), changes(before, 20), after, before])
    # For the grid scores use a scale fixed across lags. All products have the
    # same central Y support. The guard prevents circular wrap at any tested lag.
    norm2 = (z[:2, INTERIOR] ** 2).sum(axis=1)
    inc = np.diff(p)
    vx = (inc[INTERIOR[t[1:]]] ** 2).sum()
    return np.conj(rfft(z)), np.r_[norm2, vx]


def hy_pulses(t, p):
    left, right = t[:-1], t[1:]
    ok = (left >= SAFE) & (right < N - SAFE)
    d = np.diff(p)[ok]
    ends = np.zeros(N)
    starts = np.zeros(N)
    ends[right[ok]], starts[left[ok]] = d, d
    return ends, starts


def score(leader, ty, py):
    """Positive lag means X earlier. HY sums products of overlapping half-open increments."""
    if len(ty) < 3:
        return np.zeros((3, len(LAGS)))
    x, varx = leader
    y = previous(ty, py)
    ends, starts = hy_pulses(ty, py)
    z = np.array([changes(y, 1) * INTERIOR, changes(y, 20) * INTERIOR, ends, starts])
    raw = irfft(rfft(z) * x, n=N)[:, LAGS]
    raw[2] -= raw[3]
    return raw[:3] / np.sqrt(np.maximum(1e-20, varx * (z[:3] ** 2).sum(axis=1))[:, None])


def estimate(curves):
    # Break numerical ties toward zero, then the earlier lag. The maximum over
    # all 201 lags is calibrated on the independent null (positive association).
    peak = curves.max(axis=1)
    arg = np.argmin(np.where(curves >= peak[:, None] - 1e-12, np.abs(LAGS), N), axis=1)
    return np.stack([LAGS[arg] * STEP, peak], axis=-1)


def trial(seed, worlds):
    x, tapes = make_tapes(seed)
    leader = prepare(*x)
    out = []
    for w in worlds:
        ty, py = observe(tapes, w)
        out.append(estimate(score(leader, ty, py)))
    return np.array(out)


def wilson(n, total):
    p = n / total
    z = 1.959964
    denom = 1 + z * z / total
    mid = (p + z * z / (2 * total)) / denom
    half = z * np.sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denom
    return rounded([p, max(0, mid - half), min(1, mid + half)])


def summarize(values, w, cutoff, buffer):
    null = w.kind.startswith("null")
    out = {}
    for j, label in enumerate(LABELS):
        lag, peak = values[:, j, :].T
        detected = peak > cutoff[j]
        accepted = detected & (np.abs(lag) > buffer[j])
        lead = accepted & (lag > 0)
        lagging = accepted & (lag < 0)
        right = accepted & (lag * w.lag > 0)
        close = detected & (np.abs(lag - w.lag) <= TOLERANCE)

        def rate(mask):
            return wilson(int(mask.sum()), len(mask))

        out[label] = dict(
            detect=rate(detected),
            any_direction=rate(accepted),
            positive=rate(lead),
            negative=rate(lagging),
            abstain=rate(~accepted),
            correct_direction=rate(right) if not null and w.lag else None,
            within_25=rate(close) if not null else None,
            raw_lag_ms=rounded(np.quantile(lag, [0.05, 0.5, 0.95])),
            median_absolute_error_ms=None if null else float(np.median(np.abs(lag - w.lag))),
            median_peak=round(float(np.median(peak)), 6),
        )
    return dict(
        name=w.name,
        true_lag_ms=None if null else w.lag,
        perturbation=w.kind,
        severity=w.size,
        methods=out,
    )


def recalibrate(sims, cal, n):
    """An independent, known simulation rig can measure a recorder-specific null and timing bias."""
    index = {w.name: i for i, w in enumerate(WORLDS)}
    out = {}
    for k, kind in enumerate(("mixture", "drop_99")):
        null, aligned = cal[:, 2 + 2 * k], cal[:, 3 + 2 * k]
        cut = np.sort(null[:, :, 1], axis=0)[ceil(0.99 * (n + 1)) - 1]
        # Keep calibration data separate from test paths. Estimate the center on half
        # of known simultaneous tapes, and abstention radius on the other half.
        a = n // 2
        bias = np.median(aligned[:a, :, 0], axis=0)
        buf = np.maximum(
            TOLERANCE, np.sort(abs(aligned[a:, :, 0] - bias), axis=0)[ceil(0.95 * (n - a + 1)) - 1]
        )
        rows = []
        for name in ["null_" + kind, "same_" + kind, kind]:
            i = index[name]
            values = sims[:, i].copy()
            values[:, :, 0] -= bias
            rows.append(summarize(values, WORLDS[i], cut, buf))
        out[kind] = dict(
            null_cutoff=rounded(cut, 9), bias_ms=rounded(bias), buffer_ms=rounded(buf), scores=rows
        )
    return out


def run(reps=512, calibration=999):
    if reps < 10 or calibration < 99:
        raise ValueError("Require at least 99 nulls and 10 independent test paths")
    seeds = np.random.SeedSequence(SEED_SIM).spawn(reps + calibration)
    by_name = {w.name: w for w in WORLDS}
    group = [
        by_name[k]
        for k in (
            "independent",
            "same_time",
            "null_mixture",
            "same_mixture",
            "null_drop_99",
            "same_drop_99",
        )
    ]
    cal = np.array([trial(seed, group) for seed in seeds[:calibration]])
    # An exchangeable held-out null exceeds the first cutoff with probability <= 1%.
    cutoff = np.sort(cal[:, 0, :, 1], axis=0)[ceil(0.99 * (calibration + 1)) - 1]
    buffer = np.maximum(
        TOLERANCE, np.sort(abs(cal[:, 1, :, 0]), axis=0)[ceil(0.95 * (calibration + 1)) - 1]
    )
    print("clean null thresholds", cutoff, buffer, flush=True)
    sims = np.array([trial(seed, WORLDS) for seed in seeds[calibration:]])
    if not (np.array_equal(sims[:, 4], sims[:, 6]) and np.array_equal(sims[:, 1], sims[:, 7])):
        raise AssertionError("Economic lag and constant offset must be observationally equivalent here")
    return dict(
        version=1,
        seed=SEED_SIM,
        replicates=reps,
        calibration=calibration,
        dt_ms=STEP,
        length_ms=N * STEP,
        estimation_ms=(N - 2 * SAFE) * STEP,
        description="Synthetic asynchronous random walks in arbitrary units with burst volatility, jumps, rounded noisy quotes and FIFO timestamps. Not calibrated to a venue.",
        methods=list(LABELS),
        null_peak_threshold=rounded(cutoff, 9),
        direction_buffer_ms=rounded(buffer),
        detection="Peak positive covariance over 201 shifts exceeds an estimator-specific 99% independent-null cutoff.",
        direction="Detect and exceed the greater of 25 ms and a clean simultaneous 95% absolute lag cutoff. Otherwise abstain.",
        accuracy="Detect and peak within ±25 ms of the planted lag, divided by all trials. Directional abstention is allowed.",
        rates="Fraction and 95% Wilson interval over new test seeds, conditional on calibration, no multiplicity adjustment between scenarios.",
        recalibrated=recalibrate(sims, cal, calibration),
        scores=[summarize(sims[:, i], w, cutoff, buffer) for i, w in enumerate(WORLDS)],
    )


def main():
    args = ArgumentParser(description=__doc__)
    args.add_argument("--reps", type=int, default=512)
    args.add_argument("--calibration", type=int, default=999)
    args.add_argument("--out", type=Path, default=EVIDENCE / "recovery.json")
    a = args.parse_args()
    data = run(a.reps, a.calibration)
    json_write(a.out, data)
    for row in data["scores"]:
        m = row["methods"]["hy"]
        print(row["name"], m["raw_lag_ms"], m["any_direction"][0], (m["within_25"] or [None])[0])


if __name__ == "__main__":
    main()
