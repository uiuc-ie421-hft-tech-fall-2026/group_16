"""Replay the August books once for the expanded detector and control grid.

Only price occupancy is required to reconstruct the best quotes. Python integers
encode an arbitrary-width bit set per side, one bit per 0.0001 dollar. Sizes are
absolute. Equal venue timestamps are applied in receipt order before publishing.
The slow Decimal replay remains the reference for the overlap audit.
"""

from __future__ import annotations

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from time import monotonic

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from tools.fetch_speed_bump_data import days
from tools.speed_bump.lead_lag import GAP, DAY, stream_markets
from tools.speed_bump.tape import day_start, integer_columns, load_markets

RAW = Path("data/local/speed-bump/raw")
CACHE = Path("data/local/signal-lab/archive")
UNIT = 10000
AGREED, UNVERIFIED, MISMATCH, INVALID, SILENT = range(5)
DATES = tuple(days("2026-08-08", "2026-08-21"))


@dataclass(frozen=True)
class Tape:
    t: np.ndarray
    bid: np.ndarray
    ask: np.ndarray
    code: np.ndarray
    tick_t: np.ndarray
    tick_size: np.ndarray

    @property
    def mid2(self):
        return self.bid.astype(np.int32) + self.ask

    def ticks(self, at):
        return np.r_[UNIT // 100, self.tick_size][np.searchsorted(self.tick_t, at, "left")]

    def valid(self, strict=False):
        return self.code == AGREED if strict else self.code < INVALID


@lru_cache(maxsize=10001)
def mask(price):
    return 1 << price


def to_units(price):
    """Reject off-grid prices and avoid binary rounding in threshold comparisons."""
    if price is None:
        return -1
    x = price * UNIT
    k = round(x)
    if k < 0 or k > UNIT or abs(k - x) > 1e-8:
        raise ValueError(f"Unexpected price {price}")
    return k


def level_bits(prices, sizes):
    bits = 0
    for price, size in zip(prices, sizes, strict=True):
        if size < 0 or not np.isfinite(size):
            raise ValueError("Invalid level size")
        if size > 1e-12:
            bit = mask(to_units(price))
            if bits & bit:
                raise ValueError("Duplicate snapshot price")
            bits |= bit
    return bits


def book_best(bids, asks):
    return bids.bit_length() - 1, (asks & -asks).bit_length() - 1


def values(col):
    return col.to_numpy(zero_copy_only=False)


def units(col):
    price = np.nan_to_num(values(col), nan=-1 / UNIT)
    p = np.rint(price * UNIT)
    if np.any((p < -1) | (p > UNIT) | (np.abs(price * UNIT - p) > 1e-8)):
        raise ValueError("Unexpected price precision")
    return p.astype(np.int16)


def replay(source, market):
    source = integer_columns(source, ("timestamp", "local_timestamp")).sort_by(
        [("timestamp", "ascending"), ("local_timestamp", "ascending")]
    )
    ts = values(source["timestamp"])
    source = source.slice(0, int(np.searchsorted(ts, market.end)))
    ts = ts[: len(source)]
    kind = pc.cast(source["event_type"], pa.string())
    snap = values(pc.equal(kind, "book"))
    change = values(pc.equal(kind, "price_change"))
    buys = values(pc.fill_null(pc.equal(source["pc_side"], "BUY"), False))
    sells = values(pc.fill_null(pc.equal(source["pc_side"], "SELL"), False))
    pc_sizes = values(source["pc_size"])
    pc_units = units(source["pc_price"])
    if np.any(change & (~(buys | sells) | (pc_units < 0) | (pc_sizes < 0) | ~np.isfinite(pc_sizes))):
        raise ValueError("Bad book delta")
    bid = units(source["best_bid"])
    ask = units(source["best_ask"])
    books = source.select(["bid_prices", "bid_sizes", "ask_prices", "ask_sizes"]).filter(snap)
    snapshots = iter(books.to_pylist())
    ticks = source.select(["timestamp", "new_tick_size"]).filter(pc.equal(kind, "tick_size_change"))
    tick = [
        (r["timestamp"], to_units(float(r["new_tick_size"])))
        for r in ticks.to_pylist()
        if r["new_tick_size"]
    ]
    if any(k <= 0 for _, k in tick):
        raise ValueError("Bad tick size")

    # Publish the last book-affecting row at each source timestamp.
    publish = np.zeros(len(ts), dtype=bool)
    rows = np.flatnonzero(snap | change)
    if len(rows):
        publish[rows[np.r_[np.diff(ts[rows]) != 0, True]]] = True
    action = np.where(snap, 2, np.where(change, np.where(buys, 1, -1), 0))
    entries = zip(
        ts.tolist(),
        action.tolist(),
        pc_units.tolist(),
        (pc_sizes > 1e-12).tolist(),
        bid.tolist(),
        ask.tolist(),
        publish.tolist(),
        strict=True,
    )
    trusted = False
    bids = asks = 0
    prior = last = None
    quotes = []
    for t, act, price, present, b, a, emit in entries:
        if prior is not None and t - prior > GAP:
            trusted = False
        prior = t
        if act == 2:
            row = next(snapshots)
            bids = level_bits(row["bid_prices"], row["bid_sizes"])
            asks = level_bits(row["ask_prices"], row["ask_sizes"])
            b, a = book_best(bids, asks)
            trusted = True
        elif act and trusted:
            bit = mask(price)
            if act == 1:
                bids = bids | bit if present else bids & ~bit
            else:
                asks = asks | bit if present else asks & ~bit
        if emit and t >= market.start:
            if last is not None and t - last > GAP:
                quotes.append((last + GAP - market.start, -1, -1, SILENT))
            if not (0 < b < a < UNIT):
                quality = INVALID
            elif not trusted:
                quality = UNVERIFIED
            else:
                quality = AGREED if (b, a) == book_best(bids, asks) else MISMATCH
            quotes.append((t - market.start, b, a, quality))
            last = t
    if last is not None:
        quotes.append((last + GAP - market.start, -1, -1, SILENT))
    data = np.asarray(quotes, dtype=np.int32).reshape(-1, 4)
    return data, np.asarray(tick, dtype=np.int64).reshape(-1, 2)


def cached(root, market):
    with np.load(root / (market.slug + ".npz"), allow_pickle=False) as z:
        q, k = z["q"], z["k"]
    return Tape(market.start + q[:, 0].astype(np.int64), q[:, 1], q[:, 2], q[:, 3], k[:, 0], k[:, 1])


def oneday(task):
    raw, cache, day, markets = task
    timer = monotonic()
    pa.set_cpu_count(2)
    wanted = {m.slug: m for m in markets}
    counts = np.zeros(5, dtype=np.int64)
    for slug, source in stream_markets(raw / f"l2-{day}.parquet", wanted):
        market = wanted.pop(slug)
        q, k = replay(source, market)
        counts += np.bincount(q[:, 3], minlength=5)
        dest = cache / (slug + ".npz")
        tmp = dest.with_suffix(".part.npz")
        np.savez_compressed(tmp, q=q, k=k)
        tmp.replace(dest)
    if wanted:
        raise ValueError(f"Missing source markets {sorted(wanted)}")
    print(
        f"{day}  {len(markets)} markets  {counts.tolist()} groups in {monotonic()-timer:.1f}s",
        flush=True,
    )


def by_day(raw=RAW):
    markets = sorted(load_markets(raw), key=lambda m: m.start)
    return {d: [m for m in markets if day_start(d) <= m.start < day_start(d) + DAY] for d in DATES}


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--days", choices=DATES, nargs="+", default=DATES)
    ap.add_argument("--raw", type=Path, default=RAW)
    ap.add_argument("--cache", type=Path, default=CACHE)
    args = ap.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    tasks = [
        (args.raw, args.cache, d, markets) for d, markets in by_day(args.raw).items() if d in args.days
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(oneday, tasks))


if __name__ == "__main__":
    main()
