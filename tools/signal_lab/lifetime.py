"""C15. Split the falsification checks and the matched move at each contract's last minute.

The design was recorded before scoring on December 19, 2026; see challenge-plan.md. Exploratory: the
four screens and their verdicts do not change. Binance trade stamps are compared with Polymarket
venue stamps at zero relative adjustment. Five-minute contracts settle on an average over their
last 60 seconds, so that minute is treated separately. Until August 14 the average covered 30 seconds,
so the earlier sample is also split there. That second split was added after scoring.
"""

from __future__ import annotations

import json

import numpy as np

from tools.speed_bump.tape import SECOND
from .challenge import WORK, SAMPLES, DRAWS, Z, merge
from .stress import EVIDENCE, HOUR, PRE_GRID, RUNS, SEED, collect, draws, estimates
from .stress import json_write, paired_differences, rounded
from .stress import WORK as WINDOWS

LIFE = 300 * SECOND
LAST = 60 * SECOND
EARLY_LAST = 30 * SECOND
BIN = 30 * SECOND
HORIZON = 250_000
# Each check scores [trigger + offset, trigger + offset + 250 ms].
OFFSETS = {
    "pre": -500_000,
    "minus10": -10 * SECOND,
    "plus10": 10 * SECOND,
    "reverse": 0,
    "forward": 0,
}


def left_after(trigger, offset=0):
    """Microseconds between the end of a test window and the expiry of the trigger's own contract."""
    return (trigger // LIFE + 1) * LIFE - (trigger + offset + HORIZON)


def summary(x):
    """The sample value with a 95% percentile interval over the resamples that have support."""
    good = x[1:][np.isfinite(x[1:])]
    if not np.isfinite(x[0]) or len(good) < 0.95 * (len(x) - 1):
        return None
    return rounded([x[0], *np.quantile(good, [0.025, 0.975])], 5)


def totals(flag, slot, weights):
    """Hits and scored windows for the sample, then for each resample of whole hours."""
    n = weights.shape[1]
    cells = np.stack([np.bincount(slot, flag == 1, n), np.bincount(slot, flag >= 0, n)])
    return np.c_[cells.sum(1), cells @ weights.T]


def contrast(flag, real, slot, weights, mask):
    """Shock hit rate less control hit rate among the windows in mask. Unknown outcomes stay out."""
    a, b = (totals(flag[mask & g], slot[mask & g], weights) for g in (real, ~real))
    with np.errstate(divide="ignore", invalid="ignore"):
        p, q = a[0] / a[1], b[0] / b[1]
        return {
            "real": a[:, 0].astype(int).tolist(),
            "control": b[:, 0].astype(int).tolist(),
            "pp": summary(100 * (p - q)),
            "rr": summary(p / q),
        }


def standardized(flag, real, slot, weights, left):
    """Excess after giving controls the shocks' mix of time to expiry, in 30-second bins."""
    bins = left // BIN
    gap = np.zeros(len(weights) + 1)
    size = np.zeros(len(weights) + 1)
    for k in np.unique(bins[real & (flag >= 0)]):
        a, b = (totals(flag[g & (bins == k)], slot[g & (bins == k)], weights) for g in (real, ~real))
        if not b[1, 0]:
            raise ValueError("No scored control with the same time to expiry")
        use = (a[1] > 0) & (b[1] > 0)
        gap[use] += a[0, use] - a[1, use] * b[0, use] / b[1, use]
        size[use] += a[1, use]
    return summary(100 * gap / size)


def checks(bank, published, cut=LAST):
    """Split each check. The pooled rows must reproduce the published screens."""
    ts, _, kind, _, level = bank["meta"].T
    use = level == 1
    ts, kind = ts[use], kind[use]
    rev = bank["rev"]
    flags = dict(zip(("pre", "minus10", "plus10"), bank["alts"].T, strict=True))
    flags["forward"] = bank["y"][use][:, Z, 0, 1]
    blocks = np.unique(np.r_[ts, rev[:, 0]] // HOUR)
    weights = draws(len(blocks), DRAWS)
    known = {row["name"]: row for row in published["tests"]}
    out = {"hours": len(blocks)}
    for name, offset in OFFSETS.items():
        t, group = (rev[:, 0], rev[:, 2]) if name == "reverse" else (ts, kind)
        flag = rev[:, 4] if name == "reverse" else flags[name].astype(int)
        real = group == 0
        slot = np.searchsorted(blocks, t // HOUR)
        left = left_after(t, offset)
        row = {
            key: contrast(flag, real, slot, weights, mask)
            for key, mask in (
                ("all", np.ones(len(t), dtype=bool)),
                ("earlier", left >= cut),
                ("last", left < cut),
            )
        }
        row["same_mix"] = standardized(flag, real, slot, weights, left)
        if name in known:
            old = known[name]
            same = row["all"]["real"] == old["real"][1:] and row["all"]["control"] == old["control"][1:]
            if not same or not np.allclose(row["all"]["pp"], old["pointwise"], atol=2e-5):
                raise ValueError(f"The pooled {name} check does not reproduce challenge.json")
        out[name] = row
    return out


def matched(label, published, cut=LAST):
    """The same split for the matched endpoint move in cents, one vote per shock."""
    date, folder = RUNS[label]
    with np.load(WINDOWS / f"windows-spot-2026-08-{date}.npz", allow_pickle=False) as z:
        a, b = [collect(z, folder, k) for k in ("shock", "placebo")]
    y, keep, _ = paired_differences(a, b)
    y = y[:, [len(PRE_GRID) // 2]]
    left = left_after(a.t[keep])
    out = {}
    for key, mask in (
        ("all", np.ones(len(keep), dtype=bool)),
        ("earlier", left >= cut),
        ("last", left < cut),
    ):
        hours = a.hours[keep][mask]
        blocks = np.unique(hours)
        est = estimates(y[mask], hours, blocks, draws(len(blocks), DRAWS))[:, 0]
        out[key] = {"sets": int(mask.sum()), "hours": len(blocks), "cents": summary(est)}
    if out["all"]["sets"] != published["n"] or abs(out["all"]["cents"][0] - published["zero"][0]) > 2e-5:
        raise ValueError("The pooled matched move does not reproduce stress.json")
    return out


def main():
    screens = json.loads((EVIDENCE / "challenge.json").read_text())["samples"]
    moves = json.loads((EVIDENCE / "stress.json").read_text())
    out = {
        "design": "C15",
        "seed": SEED,
        "draws": DRAWS,
        "last_s": LAST // SECOND,
        "bin_s": BIN // SECOND,
        "counts": ["hits", "scored"],
        "columns": ["point", "lo95", "hi95"],
        "checks": {},
        "matched": {},
    }
    for sample in SAMPLES:
        out["checks"][sample] = checks(merge(WORK, sample), screens[sample]["falsification"])
        for name in OFFSETS:
            row = out["checks"][sample][name]
            print(sample, name, *(row[k]["pp"] for k in ("all", "earlier", "last")), row["same_mix"])
    for label in RUNS:
        out["matched"][label] = matched(label, moves[label]["checks"]["paired"])
        print(label, "matched", out["matched"][label], flush=True)
    early = "replication"
    out["early_rule"] = {
        "last_s": EARLY_LAST // SECOND,
        "checks": checks(merge(WORK, early), screens[early]["falsification"], EARLY_LAST),
        "matched": matched(early, moves[early]["checks"]["paired"], EARLY_LAST),
    }
    json_write(EVIDENCE / "lifetime.json", out)


if __name__ == "__main__":
    main()
