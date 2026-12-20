"""Within-minute phase rotations requested by Claude Code, conditional on detection."""

import numpy as np
from .challenge import merge, WORK, Z, SAMPLES, labels
from .archive import CACHE, RAW, cached, by_day
from .stress import json_write, EVIDENCE, rounded, SEED
from tools.speed_bump.tape import STEP, SECOND

MINUTE = 60 * SECOND
POINTS = MINUTE // STEP
NDRAW = 1999


def rotate(indices, amount):
    return (indices // POINTS) * POINTS + ((indices % POINTS + amount) % POINTS)


def partitions(times, staggered):
    """Calendar minutes or a 30s stagger with clipped contract edges."""
    period = 5 * MINUTE
    shift = MINUTE // 2 if staggered else 0
    keys = (times // period) * 6 + ((times % period + shift) // MINUTE)
    unique, slot = np.unique(keys, return_inverse=True)
    left = np.maximum(0, (unique % 6) * MINUTE - shift)
    right = np.minimum(period, ((unique % 6) + 1) * MINUTE - shift)
    return slot, left // STEP, (right - left) // STEP


def run(sample, markets, staggered=False):
    bank = merge(WORK, sample)
    keep = bank["meta"][:, -1] == 1
    meta = bank["meta"][keep]
    old = bank["y"][keep, Z, 0, 1]
    t, side, kind, _, _ = meta.T
    if np.any(t % STEP):
        raise ValueError("Anchor off detector grid")
    slot, left, length = partitions(t, staggered)
    windows = left
    rng = np.random.default_rng(SEED)
    total = np.zeros((2, 2, NDRAW + 1), dtype=np.int64)
    # One phase per minute across both signs and both control arms.
    phase = np.column_stack(
        (
            np.zeros(len(windows), dtype=np.int16),
            rng.integers(0, POINTS, (len(windows), NDRAW), dtype=np.int16),
        )
    )
    if staggered:
        phase[length < POINTS] %= POINTS // 2
    checked = 0
    starts = t // (300 * SECOND) * (300 * SECOND)
    for start in np.unique(starts):
        market = markets[start]
        tape = cached(CACHE, market)
        ix = np.flatnonzero(starts == start)
        indices = (t[ix] - start) // STEP
        a = left[slot[ix], None]
        at = a + ((indices[:, None] - a + phase[slot[ix]]) % length[slot[ix], None])
        # Find all reachable (grid time, sign) combinations just once per market.
        signed = at + (side[ix, None] > 0) * 5 * POINTS
        ids = np.flatnonzero(np.bincount(signed.ravel(), minlength=10 * POINTS))
        times = start + ids % (5 * POINTS) * STEP
        direction = np.where(ids >= 5 * POINTS, 1, -1)
        y, _, _ = labels(tape, market, times, direction, np.array([0]), False)
        table = np.full(10 * POINTS, -2, dtype=np.int8)
        table[ids] = y[:, 0, 0, 1]
        out = table[signed]
        if not np.array_equal(old[ix], out[:, 0]) or np.any(out < -1):
            raise ValueError("Identity rotation disagrees")
        checked += len(ix)
        for k, which in enumerate((kind[ix] == 0, kind[ix] > 0)):
            total[k, 0] += (out[which] == 1).sum(0)
            total[k, 1] += (out[which] >= 0).sum(0)
    original = total[:, :, 0]
    rates = 100 * total[:, 0] / total[:, 1]
    dif = rates[0] - rates[1]

    def stats(x):
        return {
            "observed": round(float(x[0]), 6),
            "mean": round(float(np.mean(x[1:])), 6),
            "range": rounded(np.quantile(x[1:], [0.025, 0.975])),
            "max": round(float(x[1:].max()), 6),
            "upper_tail": float((1 + (x[1:] >= x[0]).sum()) / len(x)),
        }

    return {
        "anchors": checked,
        "minutes": len(windows),
        "original": original.tolist(),
        "rates": [stats(x) for x in rates],
        "contrast": stats(dif),
        "null_pp": rounded(np.sort(dif[1:]), 5),
    }


def main():
    markets = {m.start: m for rows in by_day(RAW).values() for m in rows}
    result = {"draws": NDRAW, "seed": SEED, "resolution_ms": STEP // 1000, "samples": {}}
    for s in SAMPLES:
        v = run(s, markets)
        print(s, v["original"], v["rates"], v["contrast"], flush=True)
        second = run(s, markets, True)
        v["staggered"] = {k: x for k, x in second.items() if k != "null_pp"}
        print("staggered", s, second["contrast"], flush=True)
        result["samples"][s] = v
    json_write(EVIDENCE / "rotation.json", result)


if __name__ == "__main__":
    main()
