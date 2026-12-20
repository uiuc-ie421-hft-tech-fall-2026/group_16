"""Checks added on December 20, 2026, after Codex reviewed the paper (reports/timing-review/audit.md).

quoted       how far missing outcomes can move the result among shocks and controls that had a two-sided
             quote just before them. The condition uses nothing that happened after the shock.
days         the matched move on each day, also with quiet Bitcoin moments as the only controls
first_trade  the order of each autumn pair, timed from the first trade that completed the move instead of
             the last trade the detector saw
moved_clock  how long the average response takes when the quote clock is moved and everything is measured
             again. Sliding a finished curve cannot change its length. Moving the clock can, because it
             also moves the starting price and the end point.

quoted and moved_clock repeat two of Codex's experiments (X25 and X26) with separate code.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

import numpy as np

from .archive import CACHE as TAPES
from .archive import DATES, RAW, by_day, cached
from .challenge import DRAWS, INF, Z
from .challenge import WORK as AUGUST
from .delay_levels import PERIODS, crossing
from .lifetime import contrast
from .recorder import DAYS, MS, Recording
from .recorder_events import WORK
from .stamp_order import DIFFER, histories, recorder_pairs, share
from .stress import EVIDENCE, HOUR, SEED, draws, json_write, rounded

SAMPLES = ("main", "replication", "autumn")
LIFE = 300_000 * MS  # a contract's length in microseconds
LEFT = ((0, 60), (60, 120), (120, 300))  # seconds until the contract ends
EARLIER = (0, 5000)  # ms before the event at which both sides of the book must be quoted
OFFSETS = np.arange(-300, 301, 25)  # ms added to every quote stamp
GRID = np.arange(-800, 3301, 25)  # ms around the event, wide enough for every offset
STARTS = (0, 500)  # the response is measured from this many ms before the shock, to 3 s after it
SEASONS = ("250_all", "50_all", "150")
NARROW = 100  # ms, the smaller range of clock errors
# Autumn against both August periods, then August before against after. Each family has one band that covers
# its comparisons at every pair of offsets.
FAMILIES = ({"autumn less 250": ("150", "250_all"), "autumn less 50": ("150", "50_all")}, {"250 less 50": ("250_all", "50_all")})


def load(day):
    """One day's events with their 250 ms labels, and its contracts with their quotes."""
    if day in DATES:
        sample = "main" if day >= "2026-08-14" else "replication"
        with np.load(AUGUST / f"{day}-{sample}.npz", allow_pickle=False) as z:
            use = z["meta"][:, 4] == 1  # the 1.5 bp detector
            meta, hit = z["meta"][use], z["y"][use][:, Z, 0, 1]
        markets = by_day(RAW)[day]
        return sample, meta, hit, markets, lambda i: cached(TAPES, markets[i])
    rec = Recording.load(day)
    with np.load(WORK / "venue" / f"{day}.npz", allow_pickle=False) as z:
        meta, hit = z["meta"], z["y"][:, Z, 0, 1]
    return "autumn", meta, hit, rec.markets, rec.tape


def look(tape, market, ts, side):
    """What one contract's quotes show around each event. Prices are signed midpoints in cents."""
    ok = tape.valid()
    mid = np.r_[np.where(ok, tape.mid2, 0) / 200, 0.0]
    bad = np.r_[0, np.cumsum(~ok)]

    def before(at):  # the last quote strictly before
        return np.searchsorted(tape.t, at, "left") - 1

    def asof(at):
        return np.searchsorted(tape.t, at, "right") - 1

    def whole(a, b):
        """Both sides quoted from a to b ms without a break, inside the contract."""
        i, j = asof(ts + a * MS), asof(ts + b * MS)
        return (i >= 0) & (ts + a * MS >= market.start) & (ts + b * MS < market.end) & (bad[j + 1] == bad[i.clip(0)])

    quoted = np.stack([(i >= 0) & ok[i.clip(0)] for i in (before(ts - k * MS) for k in EARLIER)], 1)
    move = (mid[asof(ts + 250 * MS)] - mid[before(ts)]) - (mid[asof(ts - 250 * MS)] - mid[before(ts - 500 * MS)])
    level = mid[asof(ts[:, None] + GRID * MS)]
    prior = mid[before(ts[:, None] - OFFSETS * MS)]
    sign = side[:, None]
    return quoted, np.where(whole(-801, 1050), side * move, np.nan), whole(GRID[0], GRID[-1]), sign * level, sign * prior


def oneday(day):
    sample, meta, hit, markets, tape = load(day)
    ts, side, kind, origin, _ = meta.T
    slot = np.searchsorted([m.start for m in markets], ts, "right") - 1
    order, parts = [], []
    for i in np.unique(slot):
        use = np.flatnonzero(slot == i)
        order.append(use)
        parts.append(look(tape(i), markets[i], ts[use], side[use]))
    order = np.concatenate(order)
    quoted, move, whole, level, prior = (np.concatenate(x) for x in zip(*parts))
    out = {"ts": ts, "kind": kind, "origin": origin, "hit": hit.astype(int)}
    out = {k: v[order] for k, v in out.items()} | {"quoted": quoted, "move": move, "whole": whole}
    return out | {"level": level.astype(np.float32), "prior": prior.astype(np.float32), "sample": np.full(len(ts), SAMPLES.index(sample))}


def quoted(e):
    """The hit excess with every lost outcome counted against the association, where both sides were quoted."""
    blocks = np.unique(e["ts"] // HOUR)
    slot, weights = np.searchsorted(blocks, e["ts"] // HOUR), draws(len(blocks), DRAWS)
    real, hit = e["kind"] == 0, e["hit"]
    worst = np.where(hit < 0, np.where(real, 0, 1), hit)
    lost = hit < 0
    out = {"shocks": int(real.sum()), "unknown": int((real & lost).sum()), "no_quote_before": int((real & ~e["quoted"][:, 0]).sum())}
    left = LIFE - e["ts"] % LIFE  # contracts start on multiples of five minutes
    out["by_time_left"] = [
        {"from_s": lo, "to_s": hi, "shocks": int(now.sum()), "quoted": int((now & e["quoted"][:, 0]).sum())}
        for lo, hi in LEFT
        for now in [real & (left > lo * 1000 * MS) & (left <= hi * 1000 * MS)]
    ]
    for k, ms in enumerate(EARLIER):
        use = e["quoted"][:, k]
        out[f"at_{ms}_ms"] = {
            "shocks": int((use & real).sum()),
            "controls": int((use & ~real).sum()),
            "lost_shocks": int((use & real & lost).sum()),
            "lost_controls": int((use & ~real & lost).sum()),
            "worst_pp": contrast(worst, real, slot, weights, use)["pp"],
        }
    return out


def sets(e, controls):
    """Each complete shock less the mean of its complete controls among those allowed."""
    real = np.flatnonzero((e["kind"] == 0) & np.isfinite(e["move"]))
    real = real[np.argsort(e["ts"][real])]
    mine = np.flatnonzero(controls & np.isfinite(e["move"]))
    at = np.searchsorted(e["ts"][real], e["origin"][mine])
    found = at < len(real)
    found[found] = e["ts"][real][at[found]] == e["origin"][mine][found]
    at, mine = at[found], mine[found]
    n = np.bincount(at, minlength=len(real))
    total = np.bincount(at, e["move"][mine], minlength=len(real))
    use = n > 0
    return e["ts"][real][use], e["move"][real][use] - total[use] / n[use]


def days(e):
    out = {}
    for name, controls in (("any", e["kind"] > 0), ("quiet", e["kind"] == 2)):
        ts, y = sets(e, controls)
        day = ts // (24 * HOUR)
        means = [float(y[day == d].mean()) for d in np.unique(day)]
        out[name] = {"sets": len(y), "cents": round(float(y.mean()), 5), "days": len(means), "positive": int(sum(m > 0 for m in means)), "lowest": round(min(means), 4)}
    return out


def completing(sent, price, ts, side):
    """Row of the first trade after the 100 ms reference price that completes each shock's 1.5 bp move."""
    out = []
    for t, s in zip(ts, side):
        base, last = np.searchsorted(sent, [t - 100 * MS, t], "right") - 1
        done = s * np.log(price[base + 1 : last + 1] / price[base]) * 1e4 >= 1.5 - 1e-9
        out.append(base + 1 + int(np.flatnonzero(done)[0]))
    return np.array(out, dtype=int)


def qualifying(day):
    """Each autumn pair with the stamp and arrival time of the trade that completed its move."""
    a = Recording.load(day).arrays
    order = np.argsort(a["b_v"], kind="stable")
    sent, got, price = (a[k][order] for k in ("b_v", "b_r", "b_p"))
    with np.load(WORK / "venue" / f"{day}.npz", allow_pickle=False) as z:
        use = (z["meta"][:, 2] == 0) & (z["lag"][:, Z] < INF)
        k = completing(sent, price, z["meta"][use, 0], z["meta"][use, 1])
    return np.c_[recorder_pairs(day), sent[k], got[k]]


def first_trade(workers):
    with ProcessPoolExecutor(workers) as pool:
        x = np.concatenate(list(pool.map(qualifying, DAYS)))
    ts, last, quote, _, seen, sent, got = x.T
    gap, arrival = (quote - sent) / MS, (seen - got) / MS
    near = np.flatnonzero((quote - last > 0) & (quote - last < 30 * MS))
    k = near[np.argmin(ts[near])]  # the paper's example pair
    return {
        "pairs": len(x),
        "same_stamp_as_last": int((sent == last).sum()),
        "quote_first": share(arrival < 0, ts),
        "same_ms": int((arrival == 0).sum()),
        "stamp_gap_ms": round(float(np.median(gap)), 1),
        "arrival_gap_ms": round(float(np.median(arrival)), 1),
        "trade_first_if_clocks_differ": [{"ms": g, "pct": share(gap > g, ts)} for g in DIFFER],
        "example": histories((ts[k], sent[k], quote[k], got[k], seen[k])),
    }


def lengths(level, prior, start):
    """Time from a quarter to three quarters of the move, for every offset and resample. Rows are resamples."""
    out = np.empty((len(level), len(OFFSETS)))
    for j, d in enumerate(OFFSETS):
        g = np.arange(-start, 3001, 25)
        at = (g - d - GRID[0]) // 25
        curve = level[:, at] - (level[:, at[:1]] if start else prior[:, [j]])
        out[:, j] = crossing(g * MS, curve, 0.75) - crossing(g * MS, curve, 0.25)
    return out


def gap(a, b, radius):
    """The smallest difference a - b over all pairs of offsets, with every resample's largest miss."""
    use = np.abs(OFFSETS) <= radius
    d = a[:, use][:, :, None] - b[:, use][:, None, :]
    i, j = np.unravel_index(np.argmin(d[0]), d[0].shape)
    miss = np.abs(d[1:] - d[0]).max((1, 2))
    at = [int(OFFSETS[use][i]), int(OFFSETS[use][j])]
    return float(d[0, i, j]), at, np.where(np.isfinite(miss), miss, np.inf)


def moved_clock(e, reps=DRAWS):
    """Response lengths in three periods when quote stamps are moved by the same or by different amounts."""
    width = {}
    out = {"offsets_ms": OFFSETS.tolist(), "start_ms_before": list(STARTS), "periods": {}, "gaps": {}}
    for k, name in enumerate(SEASONS):
        lo, hi = PERIODS[name]
        here = (e["ts"] >= lo) & (e["ts"] < hi)
        hours = np.unique(e["ts"][here] // HOUR)
        rng = np.random.default_rng([SEED, k])  # periods are resampled separately
        w = np.vstack((np.ones(len(hours)), rng.multinomial(len(hours), np.full(len(hours), 1 / len(hours)), size=reps)))
        means = []
        for real in (True, False):
            use = here & e["whole"] & ((e["kind"] == 0) == real)
            at = np.searchsorted(hours, e["ts"][use] // HOUR)
            total = np.zeros((len(hours), len(GRID) + len(OFFSETS)))
            np.add.at(total, at, np.c_[e["level"][use], e["prior"][use]].astype(float))
            n = np.bincount(at, minlength=len(hours))
            means.append((w @ total) / (w @ n)[:, None])
        level, prior = np.split(means[0] - means[1], [len(GRID)], axis=1)
        row = {"shocks": int((here & e["whole"] & (e["kind"] == 0)).sum())}
        for start in STARTS:
            x = width[name, start] = lengths(level, prior, start)
            row[f"from_{start}"] = {"width_ms": rounded(x[0], 1), "zero": rounded([x[0, len(OFFSETS) // 2], *np.nanquantile(x[1:, len(OFFSETS) // 2], [0.025, 0.975])], 1), "range": rounded([x[0].min(), x[0].max()], 1)}
        out["periods"][name] = row
    for start in STARTS:
        for radius in (OFFSETS[-1], NARROW):
            a = {k: width[k, start] for k in SEASONS}
            rows = out["gaps"][f"from_{start}_within_{radius}"] = {}
            for family in FAMILIES:
                found = {k: gap(a[p], a[q], radius) for k, (p, q) in family.items()}
                margin = float(np.quantile(np.maximum.reduce([m for *_, m in found.values()]), 0.95, method="higher"))
                for k, (v, at, _) in found.items():
                    rows[k] = {"least_ms": round(v, 1), "at_ms": at, "lower_ms": round(v - margin, 1) if np.isfinite(margin) else None}
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=EVIDENCE / "review.json")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        parts = list(pool.map(oneday, [*DATES, *DAYS]))
    every = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    small = [k for k in every if k not in ("level", "prior", "whole")]
    result = {"schema": "review-v1", "seed": SEED, "draws": DRAWS, "clock": "venue stamps", "quoted": {}, "days": {}}
    for i, name in enumerate(SAMPLES):
        e = {k: every[k][every["sample"] == i] for k in small}
        result["quoted"][name], result["days"][name] = quoted(e), days(e)
    # This module scores the matched move from the tapes. It must land on the published one.
    stress, recorder = (json.loads((EVIDENCE / f"{k}.json").read_text()) for k in ("stress", "recorder"))
    for name, published in (("main", stress["main"]["paired_stress"]), ("replication", stress["replication"]["paired_stress"]), ("autumn", recorder["venue"]["timing"])):
        mine, middle = result["days"][name]["any"], published["fixed"][len(published["fixed"]) // 2][0]
        if mine["sets"] != published["n"] or abs(mine["cents"] - middle) > 2e-5:
            raise ValueError(f"{name}: matched move {mine} differs from the published {published['n']}, {middle}")
    result["first_trade"] = first_trade(args.workers)
    result["moved_clock"] = moved_clock(every)
    json_write(args.out, result)
    for k in ("quoted", "days"):
        print(k, result[k])
    print("first trade", {k: v for k, v in result["first_trade"].items() if k != "example"}, result["first_trade"]["example"])
    print("moved clock", {k: {a: b for a, b in v.items() if a == "shocks"} | {s: (v[s]["zero"], v[s]["range"]) for s in ("from_0", "from_500")} for k, v in result["moved_clock"]["periods"].items()})
    print(result["moved_clock"]["gaps"])


if __name__ == "__main__":
    main()
