"""Test confidence in a clock interval when the assumed maximum fast-path delay is wrong."""

from dataclasses import replace
import numpy as np

from tools.timebase.simulate import Scenario, simulate
from tools.timebase.model import NS_PER_MS, Assumptions, fit
from .stress import EVIDENCE, json_write

EXTRA = (0, 20, 25, 28, 30, 35, 40)
SEEDS = range(5)


def coverage(messages, truth):
    """Compare on the receiver's drift-adjusted reference. Keep row identity after sorting."""
    actual = truth.iloc[messages["row"].to_numpy()]
    correct = ~actual["bad_stamp"].to_numpy(dtype=bool)
    step = messages["step_window"].to_numpy(dtype=bool)
    valid = correct & ~step
    # Preserve nanoseconds through subtraction. Convert to floating point only for reporting.
    target = actual["event_receiver_ns"].to_numpy(dtype=np.int64) - np.rint(
        messages["drift_ms"].to_numpy() * NS_PER_MS
    ).astype(np.int64)
    lo = messages["event_lo_ns"].to_numpy(dtype=np.int64, na_value=0)
    hi = messages["event_hi_ns"].to_numpy(dtype=np.int64, na_value=0)
    missing = messages[["event_lo_ns", "event_hi_ns"]].isna().any(axis=1).to_numpy()
    empty = messages["inconsistent"].to_numpy(dtype=bool) | missing | (lo > hi)
    error = np.maximum(np.maximum(lo - target, target - hi), 0)
    missed = (error > 1000) | empty
    return dict(
        total=len(messages),
        eligible=int(valid.sum()),
        missed=int((missed & valid).sum()),
        empty=int((empty & valid).sum()),
        step=int((correct & step).sum()),
        step_missed=int((missed & correct & step).sum()),
        bad=int((~correct).sum()),
        flagged_bad=int((~correct & empty).sum()),
        largest_ms=round(float(error[valid & ~empty].max(initial=0)) / NS_PER_MS, 4),
    )


def scenario(seed, extra):
    base = Scenario(seed=seed)
    venues = tuple(
        replace(v, processing_ms=v.processing_ms + extra) if v.name == "binance" else v
        for v in base.venues
    )
    return replace(base, venues=venues)


def main():
    out = {"seeds": list(SEEDS), "hours": 2, "tolerance_us": 1, "cases": []}
    for extra in EXTRA:
        rows = []
        relaxed = []
        for seed in SEEDS:
            case = scenario(seed, extra)
            feeds, truth = simulate(case)
            model = fit(feeds, Assumptions(receiver_site=case.receiver_site))
            rows.append(coverage(model.messages["binance"], truth["messages"]["binance"]))
            allowance = Assumptions(receiver_site=case.receiver_site)
            wide = fit(feeds, replace(allowance, processing_ms=allowance.processing_ms + extra))
            alternative = coverage(wide.messages["binance"], truth["messages"]["binance"])
            for field in ("row", "step_window"):
                if not model.messages["binance"][field].equals(wide.messages["binance"][field]):
                    raise ValueError("Relaxing the cap changed row identity or step selection")
            if alternative["eligible"] != rows[-1]["eligible"]:
                raise ValueError("Can only compare on the same eligible messages")
            relaxed.append(alternative)
        pooled = {k: sum(r[k] for r in rows) for k in rows[0] if k != "largest_ms"}
        pooled["largest_ms"] = max(r["largest_ms"] for r in rows)
        print(extra, pooled, flush=True)
        out["cases"].append(
            {
                "extra_ms": extra,
                "pooled": pooled,
                "by_seed": rows,
                "oracle": relaxed,
                "oracle_misses": sum(r["missed"] for r in relaxed),
            }
        )
    json_write(EVIDENCE / "calibration.json", out)


if __name__ == "__main__":
    main()
