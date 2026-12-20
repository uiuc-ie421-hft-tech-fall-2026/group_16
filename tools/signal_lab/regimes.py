"""X4. Test how much of the recorded lag change survives common support and false switch dates.

The historical event files are inputs. Never modify either the detector or the
source labels. Run at the repository root, as documented in regimes-methods.md.
"""

from __future__ import annotations

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import file_digest
from pathlib import Path

import numpy as np
import pandas as pd

from tools.speed_bump.tape import CUTOFF, day_start
from tools.speed_bump.lead_lag_rigor import km_cdf, crossing
from .stress import EVIDENCE, ROOT, HOUR, SEED, json_write

DAY = 24 * HOUR
BEGIN, END = day_start("2026-08-08"), day_start("2026-08-22")
CALM = day_start("2026-08-14"), day_start("2026-08-19")
BOUNDARIES = {"time_left_s": [60, 180], "abs_bp": [2], "up_cents": [20, 80]}
COLUMNS = [
    "shock_us",
    "shock_bps",
    "expiry_ms",
    "baseline_mid_cents",
    "baseline_status",
    "polymarket_shift_ms",
    "first_response_lag_us",
    "last_observed_rel_us",
]
MODES = ["raw", "tie_stable", "overlap", "overlap_time"]
PATHS = [ROOT / "replication-aug08-13" / "events.csv.gz", ROOT / "events.csv.gz"]


def iso(at):
    return datetime.fromtimestamp(int(at) / 1e6, timezone.utc).strftime("%Y-%m-%d %H:%M")


def read():
    frames = []
    for path in PATHS:
        x = pd.read_csv(path, usecols=COLUMNS)
        frames.append(x.loc[x.polymarket_shift_ms == 0])
    d = pd.concat(frames, ignore_index=True).sort_values("shock_us")
    if not d.shock_us.is_unique or not d.shock_us.between(BEGIN, END - 1).all():
        raise ValueError("Unexpected time coverage or duplicate published detector IDs")
    d["eligible"] = d.baseline_status == "eligible"
    d["time_left_s"] = d.expiry_ms / 1000
    d["abs_bp"] = d.shock_bps.abs()
    d["up_cents"] = d.baseline_mid_cents
    d["utc_hour"] = d.shock_us // HOUR
    d["hit"] = d.first_response_lag_us.notna()
    d["duration"] = d.first_response_lag_us.fillna(d.last_observed_rel_us.clip(lower=0)).astype(np.int64)
    ok = d[d.eligible]
    if (
        ok[list(BOUNDARIES)].isna().any().any()
        or not ok.duration.between(0, 1_000_000).all()
        or (ok.hit & (ok.duration > ok.last_observed_rel_us)).any()
    ):
        raise ValueError("Missing adjustment variable or invalid follow-up")
    return d


def categorize(d, time=False):
    """Lower endpoints are inclusive. Additional sensitivity uses 6 h UTC bands."""
    key = np.zeros(len(d), dtype=np.int64)
    for name, edges in BOUNDARIES.items():
        key = (len(edges) + 1) * key + np.searchsorted(edges, d[name], side="right")
    if time:
        key = 4 * key + (d.utc_hour.to_numpy() % 24) // 6
    return key


def overlap_weights(columns, weights):
    """Coarsened exact matching with smooth overlap weights, rebuilt for every bootstrap draw."""
    mass = []
    n = 1 + max(max(x, default=-1) for x in columns)
    for k, w in zip(columns, weights, strict=True):
        group = np.zeros((len(w), n))
        for j in np.unique(k):
            group[:, j] = w[:, k == j].sum(axis=1)
        mass.append(group)
    total = mass[0] + mass[1]
    result = []
    for i in (0, 1):
        scale = np.divide(mass[1 - i], total, out=np.zeros_like(total), where=total > 0)
        result.append(weights[i] * scale[:, columns[i]])
    if not np.allclose(result[0].sum(1), result[1].sum(1)):
        raise ValueError("Failed to balance strata")
    return result


def km_median(duration, hit, weight):
    """Weighted product limit. At a tied time, events count before withdrawal."""
    if not len(duration):
        return np.full(len(weight), np.nan)
    duration, hit = np.asarray(duration), np.asarray(hit, dtype=bool)
    order = np.argsort(duration, kind="stable")
    unique = np.flatnonzero(np.r_[True, np.diff(duration[order]) > 0])
    w = np.asarray(weight, dtype=float)[:, order]
    risk = np.add.reduceat(w, unique, axis=1)
    risk = np.cumsum(risk[:, ::-1], axis=1)[:, ::-1]
    event = np.add.reduceat(w * hit[order], unique, axis=1)
    hazard = np.divide(event, risk, out=np.zeros_like(event), where=risk > 0)
    crossed = np.cumprod(1 - hazard, axis=1) <= 0.5 + 1e-12
    grid_ms = np.ceil(duration[order][unique] / 1000)
    return np.where(crossed.any(1), grid_ms[np.argmax(crossed, axis=1)], np.nan)


def frozen(rows, w):
    """Exact legacy product order, including the unrounded 0.5 crossing rule."""
    if not len(rows):
        return np.full(len(w), np.nan)
    grid = np.arange(1001)
    cdf = km_cdf(
        rows.duration.to_numpy(),
        rows.hit.to_numpy(),
        grid * 1000,
        w,
        np.arange(len(rows)),
    )
    return crossing(cdf, grid)


def vector(rows, w):
    return km_median(rows.duration.to_numpy(), rows.hit.to_numpy(), w)


def finite(x, digits=3):
    return None if not np.isfinite(x) else round(float(x), digits)


def interval(v):
    if len(v) == 0 or np.isfinite(v).sum() < 0.95 * len(v):
        return None
    return [finite(z) for z in np.nanquantile(v, [0.025, 0.975])]


def balance(pair, w):
    """Signed baseline differences in pooled standard deviation units, pre minus post."""
    out = {}
    for field in BOUNDARIES:
        values = [q[field].to_numpy() for q in pair]
        if any(len(v) < 2 or float(x.sum()) == 0 for v, x in zip(values, w, strict=True)):
            out[field] = None
            continue
        pooled = np.sqrt(np.mean([a.var(ddof=1) for a in values]))
        avg = [np.average(a, weights=x) for a, x in zip(values, w, strict=True)]
        out[field] = finite((avg[0] - avg[1]) / pooled) if pooled else None
    return out


def design(d, lo, cut, hi, reps, seed=SEED, include_time=True, block_hours=1):
    """Compare observed windows, resampling occupied UTC hours separately in each period."""
    if not lo < cut < hi or cut % HOUR or block_hours < 1:
        raise ValueError("Split at an interior UTC hour")
    rng = np.random.default_rng(seed)
    selected = [d.loc[(d.shock_us >= a) & (d.shock_us < b)] for a, b in ((lo, cut), (cut, hi))]
    pair = [q.loc[q.eligible] for q in selected]
    hour_weights = []
    ids = []
    for full, eligible in zip(selected, pair, strict=True):
        hours = np.unique((full.utc_hour - cut // HOUR) // block_hours)
        n = len(hours)
        boot = rng.multinomial(n, np.full(n, 1 / n), size=reps) if n else np.zeros((reps, 0))
        hour_weights.append(np.vstack((np.ones(n), boot)))
        ids.append(np.searchsorted(hours, (eligible.utc_hour.to_numpy() - cut // HOUR) // block_hours))
    result = {
        "from": iso(lo),
        "split": iso(cut),
        "until": iso(hi),
        "hours": [(cut - lo) // HOUR, (hi - cut) // HOUR],
        "shocks": [len(q) for q in selected],
        "occupied_hours": [int(q.utc_hour.nunique()) for q in selected],
        "block_hours": block_hours,
        "occupied_blocks": [w.shape[1] for w in hour_weights],
        "eligible": [len(q) for q in pair],
        "hits_1s": [int(q.hit.sum()) for q in pair],
    }
    modes = MODES if include_time else MODES[:3]
    keys = {
        k: [categorize(q, time=k == "overlap_time") for q in pair]
        for k in modes
        if k.startswith("overlap")
    }
    boot = {k: [] for k in modes}
    for lo_row in range(0, reps + 1, 128):
        w = [a[lo_row : lo_row + 128, j] for a, j in zip(hour_weights, ids, strict=True)]
        for mode in modes:
            weighted = overlap_weights(keys[mode], w) if mode in keys else w
            estimator = frozen if mode == "raw" else vector
            v = np.stack([estimator(a, b) for a, b in zip(pair, weighted, strict=True)])
            boot[mode].append(np.vstack((v, v[0] - v[1])))
            if lo_row == 0:
                point = [row[0] for row in weighted]
                support = [int(np.count_nonzero(x)) for x in point]
                eligible_hours = [
                    int(q.utc_hour[x > 0].nunique()) for q, x in zip(pair, point, strict=True)
                ]
                ess = [finite(x.sum() ** 2 / (x @ x), 1) if x.sum() else 0 for x in point]
                result[mode] = {
                    "support": support,
                    "eligible_hours": eligible_hours,
                    "weight_ess": ess,
                    "smd": balance(pair, point),
                }
                if mode in keys:
                    a, b = keys[mode]
                    shared = np.intersect1d(a, b)
                    counts = [[int((x == k).sum()) for x in (a, b)] for k in shared]
                    result[mode].update(
                        shared_cells=len(shared),
                        sparse_cells=sum(min(n) < 5 for n in counts),
                        union_cells=len(np.union1d(a, b)),
                    )
                    if include_time:
                        result[mode]["cell_counts"] = [
                            [int(k), *n] for k, n in zip(shared, counts, strict=True)
                        ]
    for mode in modes:
        draws = np.concatenate(boot[mode], axis=1)
        result[mode].update(
            medians_ms=[finite(z) for z in draws[:2, 0]],
            drop_ms=finite(draws[2, 0]),
            ci_ms=interval(draws[2, 1:]),
            finite_draws=int(np.isfinite(draws[2, 1:]).sum()),
            median_ci_ms=[interval(x[1:]) for x in draws[:2]],
        )
    return result


def placebos(d, hours, reps):
    """All 14 dates at 11:00 UTC. Edge records are visible but omitted from ranks."""
    entries = []
    for day in range(BEGIN, END, DAY):
        cut = day + 11 * HOUR
        lo = max(cut - hours * HOUR, BEGIN)
        hi = min(cut + hours * HOUR, END)
        result = design(d, lo, cut, hi, reps, include_time=False)
        row = {
            "date": iso(cut)[:10],
            "complete": hi - lo == hours * HOUR * 2,
            "actual": cut == CUTOFF,
        }
        for k in ("hours", "shocks", "eligible", "occupied_hours"):
            row[k] = result[k]
        for mode in MODES[:3]:
            row[mode] = {
                k: result[mode][k] for k in ("support", "medians_ms", "drop_ms", "ci_ms", "finite_draws")
            }
        entries.append(row)
    out = {"hours_each_side": hours, "dates": entries}
    for mode in MODES[:3]:
        observed = next(r[mode]["drop_ms"] for r in entries if r["actual"])
        values = np.array(
            [r[mode]["drop_ms"] for r in entries if r["complete"] and r[mode]["drop_ms"] is not None]
        )
        out[mode] = {
            "full_windows": len(values),
            "direction_rank": int((values >= observed).sum()),
            "absolute_rank": int((abs(values) >= abs(observed)).sum()),
            "actual_ms": observed,
            "other_ms": [r[mode]["drop_ms"] for r in entries if r["complete"] and not r["actual"]],
        }
    return out


def run(reps):
    d = read()
    inputs = {}
    for path in PATHS:
        with path.open("rb") as f:
            inputs[str(path.relative_to(ROOT))] = file_digest(f, "sha256").hexdigest()
    result = {
        "schema": "regimes-v1",
        "utc_cut": iso(CUTOFF),
        "timestamp_basis": "Binance 50 ms source grid to Polymarket quote-group source stamp, zero added shift",
        "sha256": inputs,
        "seed": SEED,
        "reps": reps,
        "edges_inclusive_lower": BOUNDARIES,
        "historical": design(d, CALM[0], CUTOFF, CALM[1], reps),
        "symmetric": design(d, CUTOFF - DAY, CUTOFF, CUTOFF + DAY, reps),
        "same_day": design(d, CUTOFF - 11 * HOUR, CUTOFF, CUTOFF + 11 * HOUR, reps),
        "placebos": placebos(d, 24, reps),
        "same_day_placebos": placebos(d, 11, reps),
    }
    for key, (left, right) in (
        ("historical", CALM),
        ("symmetric", (CUTOFF - DAY, CUTOFF + DAY)),
    ):
        result[key]["coarser_blocks"] = []
        for block in (3, 6):
            alt = design(d, left, CUTOFF, right, reps, block_hours=block)
            result[key]["coarser_blocks"].append(
                {
                    "block_hours": block,
                    "occupied_blocks": alt["occupied_blocks"],
                    **{
                        mode: {
                            "ci_ms": alt[mode]["ci_ms"],
                            "finite_draws": alt[mode]["finite_draws"],
                        }
                        for mode in MODES
                    },
                }
            )
    if result["historical"]["raw"]["medians_ms"] != [184, 76]:
        raise ValueError("Original comparison did not reproduce")
    post = d.loc[(d.shock_us >= CUTOFF) & (d.shock_us < CALM[1]) & d.eligible]
    early = post.duration <= 75_000
    historical_cdf = km_cdf(post.duration.to_numpy(), post.hit.to_numpy(), np.array([75_000]))[0]
    result["boundary"] = {
        "at_ms": 75,
        "eligible": len(post),
        "hits": int((early & post.hit).sum()),
        "withdrawals": int((early & ~post.hit).sum()),
        "historical_cdf": float(historical_cdf),
    }
    return result


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=EVIDENCE / "regimes.json")
    ap.add_argument("--reps", type=int, default=2000)
    args = ap.parse_args()
    if args.reps < 1:
        ap.error("At least one replicate is required")
    data = run(args.reps)
    json_write(args.out, data)
    for scope in ("historical", "symmetric", "same_day"):
        for mode in MODES:
            row = data[scope][mode]
            print(scope, mode, row["medians_ms"], row["drop_ms"], row["ci_ms"])
    print("Wrote", args.out)


if __name__ == "__main__":
    main()
