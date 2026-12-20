"""C16, parts 4 and 7. What order do the same messages have on another clock, and what does a stamp mark?

pairs      each shock's triggering Binance trade and first aligned quote, in venue stamps and in arrivals at
           the recording server (fixed in challenge-plan.md before scoring)
histories  one such pair under two clock histories that leave every stamp unchanged
stages     time from a quote leaving the traded price to the stamp on the print that took it. Added after
           scoring, when the cost paid against the previous midpoint suggested that a stamp changed meaning.
           Also how soon each kind of message reaches its recorder, which tells whether a stamp marks sending
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

from tools.speed_bump.tape import SECOND
from .archive import CACHE as TAPES
from .archive import DATES, RAW, by_day, cached
from .challenge import DRAWS, INF, Z
from .challenge import WORK as AUGUST
from .recorder import DAYS, MS, Recording
from .recorder_events import WORK
from .stress import EVIDENCE, HOUR, draws, json_write, rounded

DIFFER = (0, 10, 25, 50, 100, 200)  # how far apart the two venue clocks might be, ms
EDGES = (0, 50, 100, 150, 200, 300, 1000)
BIN = 10  # ms
REACH = 600
SHIFTED = 10 * SECOND
EVERY = 6  # contracts sampled for the stage check, one in this many
GROUPS = 12  # August quote files are read one row group in this many for delivery times


def recorder_pairs(day):
    """Trigger trade and first aligned quote for every answered shock: stamps and arrivals in ms."""
    rec = Recording.load(day)
    with np.load(WORK / "venue" / f"{day}.npz", allow_pickle=False) as z:
        use = (z["meta"][:, 2] == 0) & (z["lag"][:, Z] < INF)
        ts, start, lag = z["meta"][use, 0], z["contract"][use], z["lag"][use, Z]
    sent, got = rec.arrays["b_v"], rec.arrays["b_r"]
    order = np.argsort(sent, kind="stable")
    sent, got = sent[order], got[order]
    i = np.searchsorted(sent, ts, "right") - 1
    quote = ts + lag
    seen = np.empty(len(ts), dtype=np.int64)
    place = {int(m.start): k for k, m in enumerate(rec.markets)}
    for s in np.unique(start):
        v, r, _, _ = rec.rows(place[int(s)])
        for k in np.flatnonzero(start == s):
            seen[k] = s + int(r[np.flatnonzero(v == (quote[k] - s) // MS)[-1]]) * MS
    return np.c_[ts, sent[i], quote, got[i], seen]


def august_gaps(day):
    """Stamp gaps for August. PMData has no Binance arrivals."""
    from tools.speed_bump.tape import load_trades

    with np.load(AUGUST / f"{day}-{'main' if day >= '2026-08-14' else 'replication'}.npz", allow_pickle=False) as z:
        if "cell" not in z.files or day > "2026-08-18":
            return np.zeros((0, 2), dtype=np.int64)
        ts, lag = z["cell"][:, 0].astype(np.int64), z["lag"][:, Z]
    t, _ = load_trades(RAW, day)
    ok = lag < INF
    return np.c_[ts[ok], ts[ok] + lag[ok] - t[np.searchsorted(t, ts[ok], "right") - 1]]


def share(x, ts, reps=DRAWS):
    """Percentage of True values with whole UTC hours resampled."""
    blocks = np.unique(ts // HOUR)
    at = np.searchsorted(blocks, ts // HOUR)
    hit, n = np.bincount(at, x, len(blocks)), np.bincount(at, minlength=len(blocks))
    w = draws(len(blocks), reps)
    d = 100 * (w @ hit) / (w @ n)
    return rounded([100 * x.mean(), *np.quantile(d, [0.025, 0.975])], 2)


def pairs(workers):
    with ProcessPoolExecutor(workers) as pool:
        x = np.concatenate(list(pool.map(recorder_pairs, DAYS)))
    ts, trade, quote, trade_in, quote_in = x.T
    stamp, arrival = (quote - trade) / MS, (quote_in - trade_in) / MS
    rows = []
    for lo, hi in zip(EDGES[:-1], EDGES[1:]):
        use = (stamp >= lo) & (stamp < hi if hi < 1000 else stamp <= 1100)
        rows.append({"from_ms": lo, "to_ms": hi, "pairs": int(use.sum()), "quote_first_pct": rounded(100 * (arrival[use] < 0).mean(), 4)})
    q = [0.05, 0.25, 0.5, 0.75, 0.95]
    near = np.flatnonzero((stamp > 0) & (stamp < 30))
    first = near[np.argmin(ts[near])]
    return {
        "pairs": len(x),
        "quantiles": q,
        "stamp_gap_ms": rounded(np.quantile(stamp, q), 1),
        "arrival_gap_ms": rounded(np.quantile(arrival, q), 1),
        "quote_first": share(arrival < 0, ts),
        "same_ms": int((arrival == 0).sum()),
        "trade_delay_ms": rounded(np.quantile((trade_in - trade) / MS, q), 1),
        "quote_delay_ms": rounded(np.quantile((quote_in - quote) / MS, q), 1),
        "by_gap": rows,
        "trade_first_if_clocks_differ": [{"ms": g, "pct": share(stamp > g, ts)} for g in DIFFER],
        "points_ms": np.c_[stamp, arrival].astype(int).tolist(),
        "histogram": {"edges_ms": list(range(-400, 1101, 50)), "stamp": np.histogram(stamp, range(-400, 1101, 50))[0].tolist(), "arrival": np.histogram(arrival, range(-400, 1101, 50))[0].tolist()},
    }, x[first]


def histories(row, shift=60):
    """Two clock settings for one pair. Stamps and arrivals are fixed, so each delay absorbs the clock change."""
    ts, trade, quote, trade_in, quote_in = (int(v) for v in row)
    out = {
        "trade_stamp": str(np.datetime64(trade, "us")),
        "quote_stamp_gap_ms": (quote - trade) / MS,
        "arrival_gap_ms": (quote_in - trade_in) / MS,
        "trade_delay_seen_ms": (trade_in - trade) / MS,
        "quote_delay_seen_ms": (quote_in - quote) / MS,
        "histories": [],
    }
    for ahead in (0, -shift // 2):
        # Binance's clock reads `ahead` ms ahead of Polymarket's, whose clock is taken as the reference.
        gap = (quote - trade) / MS + ahead
        out["histories"].append({"binance_ahead_ms": ahead, "trade_delay_ms": (trade_in - trade) / MS + ahead, "quote_delay_ms": (quote_in - quote) / MS, "true_gap_ms": gap, "first": "trade" if gap > 0 else "quote"})
    return out


def leaving(tape):
    """When the ask rises or the bid falls, with the price it left."""
    ok = tape.valid()
    t, b, a = tape.t, tape.bid, tape.ask
    up = np.flatnonzero(ok[1:] & ok[:-1] & (a[1:] > a[:-1])) + 1
    down = np.flatnonzero(ok[1:] & ok[:-1] & (b[1:] < b[:-1])) + 1
    return {1: (t[up], a[up - 1], a[up]), -1: (t[down], b[down - 1], b[down])}


def nearest(t, price, side, moves, shift):
    """Offset from each print to the nearest quote change that gives up the traded price, NaN if none is near."""
    out = np.full(len(t), np.nan)
    for s, (at, old, new) in moves.items():
        mine = np.flatnonzero(side == s)
        x = t[mine] + shift
        lo, hi = np.searchsorted(at, x - REACH * MS), np.searchsorted(at, x + REACH * MS)
        for k, a, b in zip(mine, lo, hi):
            gave = (old[a:b] <= price[k]) & (new[a:b] > price[k]) if s == 1 else (old[a:b] >= price[k]) & (new[a:b] < price[k])
            d = at[a:b][gave] - (t[k] + shift)
            if len(d):
                out[k] = d[np.abs(d).argmin()] / MS
    return out


def delivery(day):
    """Median arrival minus stamp of quote changes and of trade reports, in ms."""
    if day not in DATES:
        rec = Recording.load(day)
        quotes = np.concatenate([r - v for v, r, _, _ in map(rec.rows, range(0, len(rec.markets), EVERY))])
        return [float(np.median(quotes)), float(np.median(rec.arrays["p_r"] - rec.arrays["p_v"]))]
    out = []
    for name, columns in (("l2", ["event_type"]), ("trades", [])):
        source = pq.ParquetFile(RAW / f"{name}-{day}.parquet")
        t = source.read_row_groups(range(0, source.num_row_groups, GROUPS if columns else 1), columns=["timestamp", "local_timestamp", *columns])
        if columns:
            t = t.filter(pc.equal(pc.cast(t["event_type"], "string"), "price_change"))
        sent, got = (pc.cast(pc.cast(t[c], "timestamp[us]"), "int64").to_numpy() for c in ("timestamp", "local_timestamp"))
        out.append(float(np.median(got - sent)) / MS)
    return out


def stage_day(day):
    """Counts of nearest offsets in 10 ms bins for the true print times and for times moved by 10 s."""
    edges = np.arange(-REACH, REACH + 1, BIN)
    count, n = np.zeros((2, len(edges) - 1)), 0
    if day in DATES:
        t = pq.read_table(RAW / f"trades-{day}.parquet", columns=["market_slug", "timestamp", "outcome", "price", "side"]).to_pandas()
        up = t.outcome.eq("yes").to_numpy()
        t["s"] = np.where(up == t.side.eq("BUY").to_numpy(), 1, -1)
        t["p"] = np.rint(np.where(up, t.price, 1 - t.price) * 10_000)
        t["at"] = t.timestamp.astype("datetime64[us]").astype("int64")
        groups = dict(tuple(t.groupby("market_slug")))
        items = [(cached(TAPES, m), groups[m.slug]) for m in by_day(RAW)[day][::EVERY] if m.slug in groups]
        items = [(tape, g["at"].to_numpy(), g.p.to_numpy(), g.s.to_numpy()) for tape, g in items]
    else:
        rec = Recording.load(day)
        items = []
        for i in range(0, len(rec.markets), EVERY):
            at, price, side, _ = rec.prints(i)
            items.append((rec.tape(i), at, price.astype(float), side.astype(int)))
    for tape, at, price, side in items:
        moves = leaving(tape)
        n += len(at)
        for k, shift in enumerate((0, SHIFTED)):
            count[k] += np.histogram(nearest(at, price, side, moves, shift), edges)[0]
    return day, n, count, delivery(day)


def stages(workers):
    """Excess of true over moved counts, per 100 prints, for each day and each month."""
    with ProcessPoolExecutor(workers) as pool:
        days = list(pool.map(stage_day, [*DATES, *DAYS]))
    mid = np.arange(-REACH, REACH, BIN) + BIN / 2
    cause = (mid > -400) & (mid < 0)  # the quote change comes at or before the print's stamp

    def lead(count, use=cause):
        x = np.clip(count[0] - count[1], 0, None) * use
        edge = np.cumsum(x) / x.sum()
        return round(float(-np.interp(0.5, edge, mid + BIN / 2)), 1)

    out = {"mid_ms": mid.tolist(), "bin_ms": BIN, "sampled": f"every {EVERY}th contract", "days": [], "months": {}}
    for day, n, count, (quote, trade) in days:
        out["days"].append({"day": day, "prints": n, "median_lead_ms": lead(count), "quote_arrives_ms": rounded(quote, 1), "trade_arrives_ms": rounded(trade, 1)})
    for name, group in (("august", DATES), ("fall", DAYS)):
        n, total = sum(d[1] for d in days if d[0] in group), sum(d[2] for d in days if d[0] in group)
        span = lambda key: [pick([r[key] for r in out["days"] if r["day"] in group]) for pick in (min, max)]
        out["months"][name] = {"prints": n, "median_lead_ms": lead(total), "either_order_ms": lead(total, np.abs(mid) < 400), "day_range_ms": span("median_lead_ms"), "quote_arrives_ms": span("quote_arrives_ms"), "trade_arrives_ms": span("trade_arrives_ms"), "per_100_prints": rounded(100 * (total[0] - total[1]) / n, 4)}
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=EVIDENCE / "order.json")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    table, example = pairs(args.workers)
    with ProcessPoolExecutor(args.workers) as pool:
        a = np.concatenate(list(pool.map(august_gaps, DATES)))
    result = {
        "schema": "order-v1",
        "seed": 421,
        "draws": DRAWS,
        "pairs": table,
        "august_calm": {"pairs": len(a), "trade_first_if_clocks_differ": [{"ms": g, "pct": share(a[:, 1] / MS > g, a[:, 0])} for g in DIFFER]},
        "example": histories(example),
        "stages": stages(args.workers),
    }
    json_write(args.out, result)
    p = result["pairs"]
    print({k: v for k, v in p.items() if k != "histogram"})
    print("august calm", result["august_calm"])
    print(result["example"])
    print({k: {a: b for a, b in v.items() if a != "per_100_prints"} for k, v in result["stages"]["months"].items()})
    print([(d["day"][5:], d["median_lead_ms"]) for d in result["stages"]["days"]])


if __name__ == "__main__":
    main()
