"""X17: retrospective exclusion around clock steps, compared on known synthetic paths."""

from dataclasses import replace
import json
import numpy as np

from tools.timebase.model import Assumptions, NS_PER_MS, at_receipt, fit
from tools.timebase.simulate import simulate
from .calibration import EXTRA, SEEDS, scenario
from .stress import EVIDENCE, json_write


def guards(receipts, origin, minute, flags, populated):
    """Return raw, additional pre/post and additional interpolated guards using observables only."""
    slots = (receipts - origin) // minute
    if np.any((slots < 0) | (slots >= len(flags))):
        raise ValueError("Receipt outside step mask")
    raw = flags[slots]
    before = ~raw & np.r_[flags[1:], False][slots]
    after = ~raw & np.r_[False, flags[:-1]][slots]
    # Use exactly the interpolation weights of the fitted floor, skipping unavailable centers.
    centers = origin + np.arange(len(flags), dtype=np.int64) * minute + minute // 2
    weight = at_receipt(receipts, centers, np.where(populated, flags.astype(float), np.nan))
    overlap = np.zeros(len(slots), bool) if weight is None else ~raw & (weight > 0)
    return raw, before, after, overlap


def masks(model):
    m = model.messages["binance"]
    w = model.windows
    populated = (w["floor_binance"].notna() | w["common_ms"].notna()).to_numpy()
    g = guards(m["recv_ns"].to_numpy(), model.t0_ns, model.window_ns, w["step"].to_numpy(), populated)
    if not np.array_equal(g[0], m["step_window"].to_numpy()):
        raise ValueError("Window mapping disagrees with fitted flags")
    return g


def score(m, truth, guards):
    """Compare only after computing the masks. Keep integer precision at epoch-scale times."""
    raw, before, after, overlap = guards
    truth = truth.iloc[m["row"].to_numpy()]
    actual = truth["event_receiver_ns"].to_numpy(np.int64) - np.rint(
        m["drift_ms"].to_numpy() * NS_PER_MS
    ).astype(np.int64)
    valid = ~raw & ~truth["bad_stamp"].to_numpy(bool)
    lo = m["event_lo_ns"].to_numpy(dtype=np.int64, na_value=0)
    hi = m["event_hi_ns"].to_numpy(dtype=np.int64, na_value=0)
    missing = m[["event_lo_ns", "event_hi_ns"]].isna().any(axis=1).to_numpy()
    empty = missing | m["inconsistent"].to_numpy(bool) | (hi < lo)
    gap = np.maximum(lo - actual, actual - hi)
    missed = valid & (empty | (gap > 1000))
    wide = before | after

    def count(mask):
        return int(np.count_nonzero(mask))

    counts = dict(
        eligible=count(valid),
        missed=count(missed),
        empty=count(valid & empty),
        before_missed=count(missed & before),
        after_missed=count(missed & after),
        added=count(valid & wide),
        remaining=count(missed & ~wide),
        overlap_added=count(valid & overlap),
        overlap_remaining=count(missed & ~overlap),
        raw_withheld=count(raw),
        all_added=count(wide),
        all_overlap_added=count(overlap),
    )
    return counts, gap[missed & ~empty], (hi - lo)[valid & ~empty]


def stats_ms(arrays):
    values = np.concatenate(arrays)
    vals = np.quantile(values, [0.50, 0.95, 1.0]) if len(values) else [None] * 3
    return {
        k: None if x is None else round(float(x) / NS_PER_MS, 6)
        for k, x in zip(("p50", "p95", "max"), vals)
    }


def evaluate(extra, seeds, jumps, reference=None):
    rows, distances, widths = [], [], []
    for index, seed in enumerate(seeds):
        case = replace(scenario(seed, extra), receiver_steps=jumps)
        feeds, truth = simulate(case)
        model = fit(feeds, Assumptions(receiver_site=case.receiver_site))
        guard = masks(model)
        row, outside, width = score(model.messages["binance"], truth["messages"]["binance"], guard)
        if reference is not None:
            old = reference["by_seed"][index]
            for key in ("eligible", "missed", "empty"):
                if row[key] != old[key]:
                    raise ValueError(f"Calibration mismatch at +{extra} ms for seed {seed}, {key}")
            if round(float(outside.max(initial=0)) / NS_PER_MS, 4) != old["largest_ms"]:
                raise ValueError("Maximum miss changed")
        distances.append(outside)
        widths.append(width)
        rows.append(dict(seed=seed, steps=len(model.steps), **row))
    total = {k: sum(r[k] for r in rows) for k in rows[0] if k != "seed"}
    return dict(
        extra_ms=extra, **total, distance_ms=stats_ms(distances), width_ms=stats_ms(widths), by_seed=rows
    )


def main():
    cal = json.loads((EVIDENCE / "calibration.json").read_text())
    if cal["seeds"] != list(SEEDS) or cal["tolerance_us"] != 1:
        raise ValueError("Calibration design changed")
    ref = {r["extra_ms"]: r for r in cal["cases"]}
    out = {
        "tolerance_us": 1,
        "design": "X17",
        "window_s": 60,
        "receiver_step_ms": 40,
        "timing": "Retrospective on receipt minutes. Positive interpolation weight or an extra window either side.",
        "step_after_s": {"original": 3600, "off_grid": 3623, "no_step": None},
    }
    for name, start in out["step_after_s"].items():
        seeds = SEEDS if name == "original" else range(5, 10)
        jumps = () if start is None else ((start / 3600, 40.0),)
        out[name] = []
        for extra in EXTRA:
            r = evaluate(extra, seeds, jumps, ref[extra] if name == "original" else None)
            out[name].append(r)
            print(
                name,
                extra,
                *(
                    r[k]
                    for k in (
                        "steps",
                        "eligible",
                        "missed",
                        "before_missed",
                        "after_missed",
                        "added",
                        "remaining",
                        "overlap_added",
                        "overlap_remaining",
                    )
                ),
                flush=True,
            )
            if extra == 30:
                print("distance", r["distance_ms"], "width", r["width_ms"], flush=True)
    json_write(EVIDENCE / "step-guard.json", out)


if __name__ == "__main__":
    main()
