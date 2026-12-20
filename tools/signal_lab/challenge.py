"""Re-run frozen and alternative detectors on the August archive.

Read challenge-plan.md for the design. Individual labels are cached locally.
The display gets counts and aggregate uncertainty, never the underlying books.
"""

from __future__ import annotations

from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np
import pandas as pd
import pyarrow as pa

from tools.speed_bump import lead_lag as ll
from tools.speed_bump.tape import CUTOFF, STEP, SECOND, Jump, build_reference, day_start, load_trades
from .archive import RAW, CACHE, DATES, UNIT, by_day, cached
from .stress import ROOT, EVIDENCE, HOUR, bands, draws, rounded, json_write

WORK = CACHE.parent / "challenge"
SAMPLES = {"main": ROOT, "replication": ROOT / "replication-aug08-13", "perp": ROOT / "perp"}
THRESHOLDS = (1.0, 1.5, 2.0)
SHIFT = np.arange(-100, 101, 10, dtype=np.int64)
Z = int(np.searchsorted(SHIFT, 0))
H = np.array([100, 250, 500], dtype=np.int64)
OFF = np.array([-500, -10000, 10000], dtype=np.int64)
INF = 10**15
DRAWS = 2000


def first_hit(t, price, valid, at, end, side, delta):
    """Stop at the first invalid quote, expiry or one second. No imputation.

    The time series already includes explicit silence markers. A first hit
    only needs the prices that changed, subject to the original stopping time.
    Returns lag (INF if absent) and inclusive follow-up, -INF for no baseline.
    """
    base = np.searchsorted(t, at, "left") - 1
    lag = np.full(len(at), INF, dtype=np.int64)
    if not len(t):
        return lag, -lag
    ok = (base >= 0) & (at < end) & valid[base]
    bad = t[~valid]
    next_bad = np.r_[bad, np.iinfo(np.int64).max][np.searchsorted(bad, at, "left")]
    stop = np.minimum(np.minimum(end, next_bad) - 1, at + SECOND)
    changed = np.flatnonzero(np.r_[True, price[1:] != price[:-1]])
    ct, cp = t[changed], price[changed]
    i = np.searchsorted(ct, at, "left")
    j = np.searchsorted(ct, stop, "right")
    # All queued queries advance to the next change together.
    todo = np.flatnonzero(ok & (i < j))
    while len(todo):
        move = side[todo] * (cp[i[todo]] - price[base[todo]])
        hit = move >= delta[todo]
        done = todo[hit]
        lag[done] = ct[i[done]] - at[done]
        todo = todo[~hit]
        i[todo] += 1
        todo = todo[i[todo] < j[todo]]
    return lag, np.where(ok, stop - at, -INF)


def flags(lag, stop, h=H):
    """Unknown = -1, observed no = 0, observed yes = 1."""
    horizon = np.asarray(h, dtype=np.int64) * 1000
    return np.where(lag[..., None] <= horizon, 1, np.where(stop[..., None] >= horizon, 0, -1)).astype(
        np.int8
    )


def labels(tape, market, ts, direction, offsets=SHIFT, strict=True):
    shift = offsets * 1000
    at = (ts[:, None] - shift).ravel()
    end = np.broadcast_to(np.minimum(market.end, market.end - shift), (len(ts), len(shift))).ravel()
    side = np.repeat(direction, len(shift))
    tick = 2 * tape.ticks(at)
    results = [
        first_hit(tape.t, tape.mid2, tape.valid(check), at, end, side, tick)
        for check in ([False, True] if strict else [False])
    ]
    lag, stop = [
        np.stack(v, axis=-1).reshape(len(ts), len(shift), -1) for v in zip(*results, strict=True)
    ]
    return flags(lag, stop), lag[:, :, 0], stop[:, :, 0]


def reverse_candidates(tape, market, previous):
    """Detect a 1 cent signed rise or fall on the same 50 ms grid."""
    t = tape.t
    if not len(t):
        return [], previous
    grid = np.arange(market.start, market.end, STEP)
    i = np.searchsorted(t, grid, "right") - 1
    good = (i >= 0) & tape.valid()[i] & (grid - t[i] <= 2 * STEP)
    price = tape.mid2[i]
    move = price[2:] - price[:-2]
    chosen = np.flatnonzero(good[:-2] & good[2:] & (np.abs(move) >= 2 * UNIT // 100))
    events = []
    for j in chosen:
        ts = int(grid[j + 2])
        if ts - previous >= 5 * SECOND:
            events.append(Jump(ts, float(move[j] / 200)))
            previous = ts
    return events, previous


def reverse_measure(times, prices, market, ts, side):
    i, j = np.searchsorted(times, [market.start, market.end])
    t, p = times[i:j], prices[i:j]
    if not len(t):
        return np.full(len(ts), -1, dtype=np.int8)
    last = np.r_[np.diff(t) != 0, True]
    t, p = t[last], p[last]
    breaks = np.r_[np.flatnonzero(np.diff(t) > ll.GAP), len(t) - 1]
    stamp = np.r_[t, t[breaks] + ll.GAP]
    value = np.r_[1e4 * np.log(p), np.zeros(len(breaks))]
    valid = np.r_[np.ones(len(t), dtype=bool), np.zeros(len(breaks), dtype=bool)]
    order = np.argsort(stamp, kind="stable")
    lag, stop = first_hit(
        stamp[order], value[order], valid[order], ts, market.end, side, np.full(len(side), 1.5 - 1e-9)
    )
    return flags(lag, stop, [250])[:, 0]


def jobs_for(day, markets, jumps, reference=None, all_detected=None):
    """Identical day-seeded, no-replacement contract controls to the frozen detector."""
    jobs = {}
    results = defaultdict(list)
    starts = np.array([m.start for m in markets])
    for j in jumps:
        i = int(np.searchsorted(starts, j.ts, "right")) - 1
        if i < 0 or j.ts >= markets[i].end:
            raise ValueError("Missing contract during the declared interval")
        m = markets[i]
        jobs.setdefault(m.slug, (m, []))[1].append((j, None))
        results[m.slug].append((j.ts, j.direction, 0, j.ts))
    if jobs:
        bank = jumps if all_detected is None else all_detected
        for m, t, j in ll.placebo_draws(day, jobs, [(j, None) for j in bank]):
            ret = ll.grid_return(reference, t) if reference is not None else None
            quiet = ret is not None and abs(ret) < ll.QUIET_BPS
            results[m.slug].append((t, j.direction, 2 if quiet else 1, j.ts))
    return results


def day_sample(day, sample, markets, reverse, cache, raw, work):
    t, p = load_trades(raw, day, venue="um" if sample == "perp" else "spot")
    ref = build_reference(t, p, day_start(day), day_start(day) + ll.DAY)
    backward = jobs_for(day, markets, reverse)
    cases = defaultdict(list)
    for k, threshold in enumerate(THRESHOLDS):
        by_slug = jobs_for(day, markets, list(ref.jumps(threshold)), ref)
        for slug, items in by_slug.items():
            cases[slug].extend([(*a, k) for a in items])
    bank = defaultdict(list)
    for m in markets:
        if m.slug in cases:
            tape = cached(cache, m)
            meta = np.asarray(cases[m.slug], dtype=np.int64)
            ts, direction, kind, origin, k = meta.T
            y, lag, stop = labels(tape, m, ts, direction)
            bank["meta"].append(meta)
            bank["y"].append(y)
            frozen = k == 1
            if frozen.any():
                anchors = (ts[frozen, None] + OFF * 1000).ravel()
                sign = np.repeat(direction[frozen], len(OFF))
                first, last = first_hit(
                    tape.t, tape.mid2, tape.valid(), anchors, m.end, sign, 2 * tape.ticks(anchors)
                )
                alts = flags(first, last, [250]).reshape(-1, len(OFF))
                bank["alts"].append(alts)
                main = frozen & (kind == 0)
                if main.any() and sample == "main" and day <= "2026-08-18":
                    at = ts[main]
                    base = np.searchsorted(tape.t, at, "left") - 1
                    good = (base >= 0) & tape.valid()[base]
                    bp = np.asarray([ll.grid_return(ref, u) for u in at])
                    price = np.where(good, tape.mid2[base] / 200, np.nan)
                    spread = np.where(good, (tape.ask[base] - tape.bid[base]) / 100, np.nan)
                    bank["cell"].append(np.c_[at, bp, price, spread, (m.end - at) / SECOND])
                    bank["lag"].append(lag[main])
                    bank["stop"].append(stop[main])
        if m.slug in backward:
            meta = np.asarray(backward[m.slug], dtype=np.int64)
            ts, side, kind, origin = meta.T
            bank["rev"].append(np.c_[meta, reverse_measure(t, p, m, ts, side)])
    arrays = {k: np.concatenate(v, axis=0) for k, v in bank.items()}
    np.savez_compressed(work / f"{day}-{sample}.npz", **arrays)
    return len(arrays["meta"]), len(arrays["rev"])


def oneday(task):
    day, markets, cache, raw, work = task
    start = monotonic()
    pa.set_cpu_count(2)
    previous = -5 * SECOND
    reverse = []
    for m in markets:
        entries, previous = reverse_candidates(cached(cache, m), m, previous)
        reverse.extend(entries)
    for name in ["main", "perp"] if day >= "2026-08-14" else ["replication"]:
        forward, back = day_sample(day, name, markets, reverse, cache, raw, work)
        print(
            f"{day} {name} | {forward:,} forward rows, {back:,} reverse rows in {monotonic()-start:.1f}s",
            flush=True,
        )


def merge(work, sample):
    bank = defaultdict(list)
    for path in sorted(work.glob(f"*-{sample}.npz")):
        with np.load(path, allow_pickle=False) as z:
            for k in z.files:
                bank[k].append(z[k])
    if len(bank["meta"]) != (6 if sample == "replication" else 8):
        raise ValueError("Expected every archival day in the analysis")
    return {k: np.concatenate(v, axis=0) for k, v in bank.items()}


def audit(bank, sample):
    ts, side, kind, origin, k = bank["meta"].T
    result = {}
    cols = [f"{p}response_{h}ms" for p in ("", "agree_") for h in H]
    for placebo in (False, True):
        support = (k == 1) & ((kind > 0) == placebo)
        offsets = [0] if placebo else ll.OFFSETS_MS
        key = "placebo" if placebo else "events"
        timekey = "placebo_us" if placebo else "shock_us"
        folder = SAMPLES[sample]
        df = pd.read_csv(folder / (key + ".csv.gz"))
        checks = 0
        for ms in offsets:
            data = (df if placebo else df.loc[df.polymarket_shift_ms == ms]).sort_values(timekey)
            i = np.flatnonzero(support)
            i = i[np.argsort(ts[i], kind="stable")]
            if not np.array_equal(ts[i], data[timekey]) or not np.array_equal(
                side[i], data.shock_direction
            ):
                raise ValueError(f"Detector mismatch for {sample}, {key}")
            if placebo and (
                not np.array_equal(origin[i], data.source_shock_us)
                or not np.array_equal(kind[i] == 2, data.placebo_quiet)
            ):
                raise ValueError("Placebo pairing mismatch")
            new = bank["y"][i, int(np.searchsorted(SHIFT, ms))].reshape(len(i), -1)
            old = data[cols].fillna(-1).to_numpy(dtype=np.int8)
            if not np.array_equal(new, old):
                rows, columns = np.where(new != old)
                diff = [
                    (int(ts[i[r]]), cols[c], int(new[r, c]), int(old[r, c]))
                    for r, c in zip(rows[:6], columns[:6])
                ]
                raise ValueError(f"{sample} mismatch at {ms}ms: {len(rows)} labels, {diff}")
            checks += old.size
        result[key] = {"rows": int(support.sum()), "labels": int(checks)}
    return result


def rates(outcomes, times, blocks, weights):
    """Joint-block hit rates conditional on a known outcome. Unknowns remain explicit."""
    q = outcomes.reshape(len(times), -1)
    slot = np.searchsorted(blocks, times // HOUR)
    totals = np.zeros((2, len(blocks), q.shape[1]), dtype=float)
    np.add.at(totals[0], slot, q == 1)
    np.add.at(totals[1], slot, q >= 0)
    aggregate = totals.sum(1)
    count = np.concatenate((aggregate[:, None, :], weights @ totals), axis=1)
    if np.any(count[1] <= 0):
        raise ValueError("A bootstrap sample has no support for one or more settings")
    return 100 * count[0] / count[1], aggregate.astype(np.int64)


def do_falsification(bank):
    ts, side, kind, origin, k = bank["meta"].T
    ts = ts[k == 1]
    kind = kind[k == 1]
    rev = bank["rev"]
    blocks = np.unique(np.r_[ts, rev[:, 0]] // HOUR)
    weights = draws(len(blocks), DRAWS)
    summaries = []
    diffs = []
    for name, t, group, values in [
        ("pre", ts, kind, bank["alts"][:, 0]),
        ("minus10", ts, kind, bank["alts"][:, 1]),
        ("plus10", ts, kind, bank["alts"][:, 2]),
        ("reverse", rev[:, 0], rev[:, 2], rev[:, 4]),
    ]:
        cells = []
        for chosen in (group == 0, group > 0):
            x, tally = rates(values[chosen], t[chosen], blocks, weights)
            cells.append((x[:, 0], int(chosen.sum()), *tally[:, 0].tolist()))
        diff = cells[0][0] - cells[1][0]
        diffs.append(diff)
        point = diff[0]
        lo, hi = np.quantile(diff[1:], [0.025, 0.975])
        summaries.append(
            {
                "name": name,
                "real": list(cells[0][1:]),
                "control": list(cells[1][1:]),
                "pointwise": rounded([point, lo, hi]),
                "screen": bool(abs(point) < 5 and lo <= 0 <= hi),
                "inside_five": bool(lo > -5 and hi < 5),
            }
        )
    family, crit = bands(np.stack(diffs, axis=1))
    for row, interval in zip(summaries, family, strict=True):
        row["simultaneous"] = rounded(interval[1:])
    return {"blocks": len(blocks), "critical": round(crit, 5), "tests": summaries}


SPEC_COLS = [
    "bp",
    "shift_ms",
    "horizon_ms",
    "agreed",
    "quiet",
    "shocks",
    "hits",
    "scored",
    "controls",
    "control_hits",
    "control_scored",
    "excess_pp",
    "ci_low",
    "ci_high",
    "band_low",
    "band_high",
    "shifted_control_hits",
    "shifted_control_scored",
    "shifted_excess_pp",
    "shifted_ci_low",
    "shifted_ci_high",
    "shifted_band_low",
    "shifted_band_high",
]


def summarize_grid(bank):
    ts, side, kind, origin, k = bank["meta"].T
    y = bank["y"]
    blocks = np.unique(ts // HOUR)
    weights = draws(len(blocks), DRAWS)
    diffs = []
    base = []
    for index, threshold in enumerate(THRESHOLDS):
        sel = (kind == 0) & (k == index)
        real, real_n = rates(y[sel], ts[sel], blocks, weights)
        for quiet in (0, 1):
            ctrl = (kind > quiet) & (k == index)
            control, control_n = rates(y[ctrl], ts[ctrl], blocks, weights)
            for a, shift in enumerate(SHIFT):
                for j in (0, 1):
                    for b, h in enumerate(H):
                        ix = (a * 2 + j) * 3 + b
                        zero = (Z * 2 + j) * 3 + b
                        base.append(
                            (
                                [
                                    threshold,
                                    int(shift),
                                    int(h),
                                    j,
                                    quiet,
                                    int(sel.sum()),
                                    *real_n[:, ix].tolist(),
                                    int(ctrl.sum()),
                                    *control_n[:, zero].tolist(),
                                ],
                                control_n[:, ix].tolist(),
                            )
                        )
                        diffs.extend([real[:, ix] - control[:, zero], real[:, ix] - control[:, ix]])
    mat = np.stack(diffs, axis=1)
    joint, crit = bands(mat)
    point = np.quantile(mat[1:], [0.025, 0.975], axis=0)
    results = np.c_[mat[0], point.T, joint[:, 1:]]
    rows = []
    for i, (head, shifted) in enumerate(base):
        rows.append(head + rounded(results[2 * i], 5) + shifted + rounded(results[2 * i + 1], 5))
    summaries = {}
    for method, start in (("original", 11), ("co_shift", 18)):

        def brief(s):
            arr = np.asarray(s)
            return {
                "n": len(arr),
                "positive": int((arr[:, start] > 0).sum()),
                "lower_positive": int((arr[:, start + 3] > 0).sum()),
                "q": rounded(np.quantile(arr[:, start], [0, 0.25, 0.5, 0.75, 1]), 4),
                "min_row": rows.index(s[int(arr[:, start].argmin())]),
            }

        summaries[method] = {
            "all": brief(rows),
            **{str(h): brief([row for row in rows if row[2] == h]) for h in H},
        }
    return {"blocks": len(blocks), "critical": round(crit, 5), "summary": summaries, "rows": rows}


def crossing_lags(lag, stop, mult=None, columns=None):
    from tools.speed_bump.lead_lag_rigor import km_cdf, crossing

    keep = stop > -INF
    duration = np.minimum(lag[keep], np.maximum(stop[keep], 0))
    hit = lag[keep] < INF
    grid = np.arange(1001)
    if not len(duration):
        raise ValueError("No origin in regime cell")
    cdf = km_cdf(duration, hit, grid * 1000, mult, None if columns is None else columns[keep])
    return crossing(cdf, grid)


def regime(bank):
    cell, lag, stop = bank["cell"], bank["lag"], bank["stop"]
    t, bp, price, spread, ttl = cell.T
    result = []
    samples = []
    rng = np.random.default_rng(421)
    for subset in (t < CUTOFF, t >= CUTOFF):
        q = cell[subset]
        l = lag[subset]
        s = stop[subset]
        known = np.isfinite(q[:, 2])
        times = q[:, 0].astype(np.int64)
        blocks, slot = np.unique(times // HOUR, return_inverse=True)
        n = len(blocks)
        weights = rng.multinomial(n, np.full(n, 1 / n), size=DRAWS)
        km = crossing_lags(l[:, Z], s[:, Z], weights, slot)
        samples.append(km)
        shifts = [int(crossing_lags(l[:, i], s[:, i])[0]) for i in range(len(SHIFT))]
        response = flags(l, s, [250])[:, :, 0]
        fixed = l[:, Z] < INF
        # Fixed message identities shift by exactly the supplied offset.
        rates = 100 * (response == 1).sum(0) / (response >= 0).sum(0)
        result.append(
            {
                "n": len(q),
                "hours": n,
                "baselines": int(known.sum()),
                "shock_abs_bp": round(float(np.median(abs(q[:, 1]))), 4),
                "ttl_s": round(float(np.median(q[:, 4])), 2),
                "mid20_80": float(np.mean((q[known, 2] >= 20) & (q[known, 2] <= 80))),
                "spread_cents": float(np.median(q[known, 3])),
                "hit_pct": rounded(rates, 4),
                "hit_n": (response >= 0).sum(0).tolist(),
                "km_ms": shifts,
                "km_ci": rounded(np.nanquantile(km, [0.025, 0.975])),
                "finite_draws": int(np.isfinite(km).sum()),
                "observed_n": int(fixed.sum()),
                "observed_ms": float(np.median(l[fixed, Z]) / 1000),
            }
        )
    diff = samples[0] - samples[1]
    q = np.asarray([r["km_ms"] for r in result])
    if list(q[:, Z]) != [184, 76]:
        raise ValueError("Original regime medians did not reproduce")
    return {
        "before": result[0],
        "after": result[1],
        "drop_ms": (q[0] - q[1]).tolist(),
        "drop_ci": rounded(np.nanquantile(diff, [0.025, 0.975])),
        "finite_draws": int(np.isfinite(diff).sum()),
        "independent_shift_range": [int(q[0].min() - q[1].max()), int(q[0].max() - q[1].min())],
    }


def summarize(work=WORK):
    result = {
        "schema": "challenge-v1",
        "shifts_ms": SHIFT.tolist(),
        "fields": SPEC_COLS,
        "reps": DRAWS,
        "seed": 421,
        "falsification_counts": ["drawn", "hits", "scored"],
        "falsification_windows_ms": OFF.tolist(),
        "samples": {},
    }
    for sample in SAMPLES:
        bank = merge(work, sample)
        check = audit(bank, sample)
        print(sample, "overlap verified", check, flush=True)
        falsify = do_falsification(bank)
        grid = summarize_grid(bank)
        print(
            sample,
            "tests",
            [(q["name"], q["pointwise"], q["screen"]) for q in falsify["tests"]],
            flush=True,
        )
        print(sample, grid["summary"]["original"]["all"], flush=True)
        result["samples"][sample] = {"audit": check, "falsification": falsify, "grid": grid}
        if sample == "main":
            result["regime"] = regime(bank)
    if sum(len(sample["grid"]["rows"]) for sample in result["samples"].values()) != 2268:
        raise ValueError("Incomplete specification grid")
    json_write(EVIDENCE / "challenge.json", result)
    frame = pd.concat(
        [
            pd.DataFrame(sample["grid"]["rows"], columns=SPEC_COLS).assign(sample=k)
            for k, sample in result["samples"].items()
        ],
        ignore_index=True,
    )
    frame.to_csv(EVIDENCE / "specifications.csv", index=False)


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--raw", type=Path, default=RAW)
    ap.add_argument("--cache", type=Path, default=CACHE)
    ap.add_argument("--work", type=Path, default=WORK)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--days", choices=DATES, nargs="+", default=DATES)
    ap.add_argument("--summarize-only", action="store_true")
    ap.add_argument("--score-only", action="store_true")
    args = ap.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    if not args.summarize_only:
        tasks = [
            (d, markets, args.cache, args.raw, args.work)
            for d, markets in by_day(args.raw).items()
            if d in args.days
        ]
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(oneday, tasks))
    if not args.score_only:
        summarize(args.work)


if __name__ == "__main__":
    main()
