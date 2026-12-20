"""C16, parts 2 and 3. Polymarket's response to a Bitcoin shock under three taker delays.

Taker orders were held 250 ms until August 17, 2026, 11:00 UTC, then 50 ms, and 150 ms throughout the
October-November recording. Three measurements, all on venue stamps:

first quote   time to the first aligned one-tick move of the Up midpoint, with unfinished windows censored
first print   share of shocks with an aligned taker print by each time, less the same share for controls
curve         mean signed midpoint move after a shock, less its controls

The first two were fixed in challenge-plan.md before scoring. The curve was added after the prediction for
the first one failed, and so were the print times at half of the peak. Sliding a finished curve leaves its
length alone, but moving the clock before measuring does not: review.py measures how much that can matter.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from tools.speed_bump.tape import CUTOFF, SECOND, day_start
from .archive import CACHE as TAPES
from .archive import DATES, RAW, by_day, cached
from .challenge import DRAWS, INF, Z
from .challenge import WORK as AUGUST
from .recorder import DAYS, Recording
from .recorder_events import WORK, merge
from .regimes import HOUR, SEED, categorize, finite, interval, overlap_weights, read, vector
from .stress import EVIDENCE, json_write, rounded

DAY = 24 * HOUR
FIRST, LAST = day_start(DAYS[0]), day_start(DAYS[-1]) + DAY
CALM = day_start("2026-08-14"), day_start("2026-08-19")
PERIODS = {
    "250": (CALM[0], CUTOFF),
    "50": (CUTOFF, CALM[1]),
    "150": (FIRST, LAST),
    "250_all": (day_start("2026-08-08"), CUTOFF),
    "50_all": (CUTOFF, day_start("2026-08-22")),
}
PAIRS = (("250", "50"), ("250", "150"), ("50", "150"), ("250_all", "50_all"), ("250_all", "150"), ("50_all", "150"))
GRID = np.arange(-500, 3001, 25) * 1000
ZERO = int(np.flatnonzero(GRID == 0)[0])
PRINT = np.arange(0, 1001, 25) * 1000
SHARES = (0.25, 0.5, 0.75)


def recorder_shocks():
    """The recorder's shocks with the columns that regimes.read() builds for August."""
    b = merge("venue")
    use = b["meta"][:, 2] == 0
    ts, lag, stop = b["meta"][use, 0], b["lag"][use][:, Z], b["stop"][use][:, Z]
    bps, price, _, left, _ = b["cell"][use].T
    d = pd.DataFrame({"shock_us": ts, "eligible": stop > -INF, "time_left_s": left, "abs_bp": np.abs(bps), "up_cents": price})
    d["utc_hour"], d["hit"] = ts // HOUR, lag < INF
    d["duration"] = np.where(d.hit, lag, np.maximum(stop, 0))
    return d.sort_values("shock_us", ignore_index=True)


def pick(d, period):
    lo, hi = PERIODS[period]
    return d[(d.shock_us >= lo) & (d.shock_us < hi)]


def hour_draws(frames, reps, seed=SEED):
    """Resample each period's occupied hours separately. Return event weights, the sample first."""
    rng = np.random.default_rng(seed)
    out = []
    for full in frames:
        hours = np.unique(full.utc_hour)
        n = len(hours)
        w = np.vstack((np.ones(n), rng.multinomial(n, np.full(n, 1 / n), size=reps)))
        out.append((hours, w))
    return out


def compare(a, b, reps=DRAWS):
    """Medians in two periods, raw and weighted to their common mix of time left, size and price."""
    pair = [x[x.eligible] for x in (a, b)]
    blocks = hour_draws((a, b), reps)
    place = [np.searchsorted(h, x.utc_hour) for (h, _), x in zip(blocks, pair)]
    keys = [categorize(x) for x in pair]
    result = {"shocks": [len(a), len(b)], "eligible": [len(x) for x in pair]}
    draws = {"raw": [], "matched": []}
    for lo in range(0, reps + 1, 128):
        w = [wt[lo : lo + 128][:, j] for (_, wt), j in zip(blocks, place)]
        for mode, use in (("raw", w), ("matched", overlap_weights(keys, w))):
            v = np.stack([vector(x, u) for x, u in zip(pair, use)])
            draws[mode].append(np.vstack((v, v[0] - v[1])))
    for mode, parts in draws.items():
        v = np.concatenate(parts, axis=1)
        result[mode] = {
            "medians_ms": [finite(x) for x in v[:2, 0]],
            "median_ci_ms": [interval(x[1:]) for x in v[:2]],
            "drop_ms": finite(v[2, 0]),
            "ci_ms": interval(v[2, 1:]),
        }
    return result


def daily(d):
    rows = []
    for day, x in d.groupby(d.shock_us // DAY):
        ok = x[x.eligible]
        date = str(np.datetime64(int(day) * DAY, "us"))[:10]
        rows.append({"day": date, "shocks": len(x), "eligible": len(ok), "median_ms": finite(vector(ok, np.ones((1, len(ok))))[0])})
    return rows


def first_print(t, side, ts, direction):
    """Time from each event to the first aligned print, INF when none follows."""
    out = np.full(len(ts), INF, dtype=np.int64)
    for s in (-1, 1):
        mine, at = t[side == s], direction == s
        i = np.searchsorted(mine, ts[at], "left")
        out[at] = np.where(i < len(mine), np.r_[mine, INF][np.minimum(i, len(mine))] - ts[at], INF)
    return out


def path(tape, start, end, ts, side):
    """Signed midpoint change from the last quote before each event, in cents. NaN rows are incomplete."""
    out = np.full((len(ts), len(GRID)), np.nan, dtype=np.float32)
    bad = np.r_[0, np.cumsum(~tape.valid())]
    for n, (u, s) in enumerate(zip(ts, side)):
        if u + GRID[0] < start or u + GRID[-1] >= end:
            continue
        ix = np.searchsorted(tape.t, u + GRID, "right") - 1
        base = np.searchsorted(tape.t, u, "left") - 1
        if ix[0] >= 0 and bad[ix[-1] + 1] == bad[ix[0]]:
            out[n] = s * (tape.mid2[ix] - tape.mid2[base]) / 200
    return out


def august_prints(day, start):
    t = pq.read_table(RAW / f"trades-{day}.parquet", columns=["market_slug", "timestamp", "outcome", "side"]).to_pandas()
    up = t.outcome.eq("yes").to_numpy()
    if not (t.outcome.isin(["yes", "no"]).all() and t.side.isin(["BUY", "SELL"]).all()):
        raise ValueError("Unexpected trade rows")
    side = np.where(up == t.side.eq("BUY").to_numpy(), 1, -1)
    at = t.timestamp.astype("datetime64[us]").astype("int64").to_numpy()
    market = t.market_slug.str.rsplit("-", n=1).str[-1].astype("int64").to_numpy() * SECOND
    groups = {}
    for s in np.unique(market):
        use = market == s
        order = np.argsort(at[use], kind="stable")
        groups[int(s)] = (at[use][order], side[use][order])
    return groups


def oneday(day):
    """Event paths and first aligned prints for every shock and control of one day."""
    if day in DATES:
        markets = by_day(RAW)[day]
        prints = august_prints(day, None)
        with np.load(AUGUST / f"{day}-{'main' if day >= '2026-08-14' else 'replication'}.npz", allow_pickle=False) as z:
            meta = z["meta"][z["meta"][:, 4] == 1]

        def tape(i):
            return cached(TAPES, markets[i])

        def trades(i):
            return prints.get(markets[i].start, (np.zeros(0, np.int64), np.zeros(0, np.int64)))

    else:
        rec = Recording.load(day)
        markets = rec.markets
        with np.load(WORK / "venue" / f"{day}.npz", allow_pickle=False) as z:
            meta = z["meta"]

        def tape(i):
            return rec.tape(i)

        def trades(i):
            at, _, side, _ = rec.prints(i)
            return at, side

    slot = np.searchsorted([m.start for m in markets], meta[:, 0], "right") - 1
    out = []
    for i in np.unique(slot):
        m = meta[slot == i]
        lag = first_print(*trades(i), m[:, 0], m[:, 1])
        whole = m[:, 0] + PRINT[-1] < markets[i].end
        out.append((m[:, 0], m[:, 2] == 0, np.where(whole, lag, -1), path(tape(i), markets[i].start, markets[i].end, m[:, 0], m[:, 1])))
    return [np.concatenate(x) for x in zip(*out)]


def block_means(value, ts, mask, hours, weights):
    """Weighted means of the rows in mask for the sample and every resample of hours."""
    v, at = value[mask], np.searchsorted(hours, ts[mask] // HOUR)
    total = np.zeros((len(hours), v.shape[1]))
    np.add.at(total, at, v)
    n = np.bincount(at, minlength=len(hours))
    return (weights @ total) / (weights @ n)[:, None]


def crossing(grid, curve, share):
    """Time at which each row first reaches a share of its final value, between grid points."""
    target = share * curve[:, -1]
    above = curve >= target[:, None]
    i = np.where(above.any(1), above.argmax(1), 0)
    j = np.maximum(i - 1, 0)
    rows = np.arange(len(curve))
    a, b = curve[rows, j], curve[rows, i]
    part = np.divide(target - a, b - a, out=np.ones(len(a)), where=b > a)
    return np.where(above.any(1) & (target > 0), (grid[j] + part * (grid[i] - grid[j])) / 1000, np.nan)


def half_peak(grid, curve):
    """Time at which each row first reaches half of its own maximum."""
    top = curve.argmax(1)
    cut = [crossing(grid[: k + 1], row[None, : k + 1], 0.5)[0] if k else np.nan for k, row in zip(top, curve)]
    return np.array(cut)


def span(x, digits=1):
    return rounded([x[0], *np.nanquantile(x[1:], [0.025, 0.975])], digits)


def shapes(reps=DRAWS, workers=5):
    """Response curves and first-print curves for every period, with whole hours resampled."""
    with ProcessPoolExecutor(workers) as pool:
        days = list(pool.map(oneday, [*DATES, *DAYS]))
    ts, real, lag, move = (np.concatenate(x) for x in zip(*days))
    ok = np.isfinite(move[:, 0])
    seen = lag >= 0
    hit = (lag[:, None] <= PRINT).astype(np.float32)
    out, keep = {}, {}
    for name, (lo, hi) in PERIODS.items():
        here = (ts >= lo) & (ts < hi)
        hours = np.unique(ts[here] // HOUR)
        rng = np.random.default_rng(SEED)
        w = np.vstack((np.ones(len(hours)), rng.multinomial(len(hours), np.full(len(hours), 1 / len(hours)), size=reps)))
        curve = block_means(move, ts, here & ok & real, hours, w) - block_means(move, ts, here & ok & ~real, hours, w)
        prints = 100 * (block_means(hit, ts, here & seen & real, hours, w) - block_means(hit, ts, here & seen & ~real, hours, w))
        q = np.stack([crossing(GRID[ZERO:], curve[:, ZERO:], s) for s in SHARES])
        p = np.stack([crossing(PRINT, prints, s) for s in SHARES])
        peak = half_peak(PRINT, prints)
        keep[name] = (q, p, peak)
        out[name] = {
            "hours": len(hours),
            "shocks": [int((here & ok & real).sum()), int((here & ok & ~real).sum())],
            "cents": rounded(curve[0], 4),
            "cents_lo": rounded(np.quantile(curve[1:], 0.025, axis=0), 4),
            "cents_hi": rounded(np.quantile(curve[1:], 0.975, axis=0), 4),
            "final": span(curve[:, -1], 3),
            "share_500ms": span(100 * curve[:, int(np.flatnonzero(GRID == 500_000)[0])] / curve[:, -1]),
            "quarter_ms": [span(x) for x in q],
            "width_ms": span(q[2] - q[0]),
            "print_events": [int((here & seen & real).sum()), int((here & seen & ~real).sum())],
            "print_pp": rounded(prints[0], 4),
            "print_half_ms": span(p[1]),
            "print_quarter_ms": [span(x) for x in p],
            "print_peak_pp": span(prints.max(1), 2),
            "print_half_peak_ms": span(peak),
        }
    gaps = {}
    for a, b in PAIRS:
        gaps[f"{a}-{b}"] = {
            "half_ms": span(keep[a][0][1] - keep[b][0][1]),
            "width_ms": span((keep[a][0][2] - keep[a][0][0]) - (keep[b][0][2] - keep[b][0][0])),
            "print_half_ms": span(keep[a][1][1] - keep[b][1][1]),
            "print_half_peak_ms": span(keep[a][2] - keep[b][2]),
        }
    return {"grid_ms": (GRID // 1000).tolist(), "print_grid_ms": (PRINT // 1000).tolist(), "shares": SHARES, "periods": out, "differences": gaps}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=EVIDENCE / "delay.json")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    shape = shapes(workers=args.workers)
    august, recent = read(), recorder_shocks()
    every = pd.concat([august[recent.columns], recent], ignore_index=True)
    pairs = {f"{a}-{b}": compare(pick(every, a), pick(every, b)) for a, b in PAIRS}
    result = {
        "schema": "delay-v2",
        "seed": SEED,
        "draws": DRAWS,
        "clock": "Binance trade stamps against Polymarket venue stamps, no relative adjustment",
        "delay_ms": {"250": 250, "50": 50, "150": 150, "250_all": 250, "50_all": 50},
        "periods": {k: [str(np.datetime64(x, "us"))[:16] for x in v] for k, v in PERIODS.items()},
        "days": daily(every),
        "first_quote": pairs,
        "shape": shape,
    }
    json_write(args.out, result)
    for k, v in pairs.items():
        print(k, "raw", v["raw"]["medians_ms"], v["raw"]["drop_ms"], v["raw"]["ci_ms"], "matched", v["matched"]["medians_ms"], v["matched"]["drop_ms"], v["matched"]["ci_ms"])
    for k, v in shape["periods"].items():
        print(k, "final", v["final"], "by 500 ms", v["share_500ms"], "quartiles", [x[0] for x in v["quarter_ms"]], "half", v["quarter_ms"][1], "width", v["width_ms"], "| print half", v["print_half_ms"], "1 s excess", v["print_pp"][-1])
    for k, v in shape["differences"].items():
        print("difference", k, v)


if __name__ == "__main__":
    main()
