"""Price tapes from the October 17 to November 8, 2026 recording, on either clock.

recorder_fetch.py downloads the source. Here each day is sorted by arrival, every condition ID is mapped to
its five-minute slot, and the touch is stored in compact arrays. Load a contract on venue stamps to repeat
the August method, or on arrival times to see what the recording server could have known.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
import time

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from tools.speed_bump.lead_lag import DAY, GAP
from tools.speed_bump.tape import Market, build_reference, day_start
from .archive import AGREED, INVALID, SILENT, UNIT, Tape
from .recorder_fetch import DAYS, OUT

CACHE = Path("data/local/signal-lab/recorder")
SLOT = 300_000  # ms
MS = 1_000  # microseconds
LEFTOVER = 2_000  # ms. The recorder moves to the next contract within half a second.
NEVER = np.iinfo(np.int32).max
CLOCKS = ("venue", "arrival")


def units(price):
    """Prices as whole 0.0001 dollars. Reject anything off that grid."""
    k = np.rint(price * UNIT)
    if not np.isfinite(price).all() or np.any((k < 0) | (k > UNIT) | (np.abs(price * UNIT - k) > 1e-8)):
        raise ValueError("Unexpected price")
    return k.astype(np.int16)


def codes(column):
    """Integer codes, -1 where missing, and the names behind them."""
    joined = column.combine_chunks()
    joined = joined.chunk(0) if isinstance(joined, pa.ChunkedArray) else joined
    return joined.indices.fill_null(-1).to_numpy(), joined.dictionary.to_pylist()


def slot_of(arrival):
    """The five-minute slot that holds most of a contract's arrivals."""
    slots, n = np.unique(arrival // SLOT, return_counts=True)
    return int(slots[n.argmax()]) * SLOT


def quotes_and_prints(day, root):
    """Arrays for every contract recorded on one UTC day, in arrival order."""
    t = pq.read_table(root / "polymarket" / f"{day}.parquet", read_dictionary=["conditionId", "outcome", "eventType", "tradeSide"])
    cid, names = codes(t["conditionId"])
    kind, kinds = codes(t["eventType"])
    r, v = t["receivedTimestampMs"].to_numpy(), t["exchangeTimestampMs"].to_numpy()
    bid, ask = t["bestBid"].to_numpy(), t["bestAsk"].to_numpy()
    is_quote, is_tick, is_print = (kind == kinds.index(k) if k in kinds else np.zeros(len(kind), bool) for k in ("price_change", "tick_size_change", "last_trade_price"))
    outcome, outcomes = codes(t["outcome"])
    side_code, sides = codes(t["tradeSide"])
    price, size = t["tradePrice"].to_numpy(), t["tradeSize"].to_numpy()
    out = {k: [] for k in ("start", "tick_v", "tick_r", "q_n", "q_v", "q_r", "q_b", "q_a", "p_n", "p_v", "p_r", "p_price", "p_side", "p_size")}
    order = np.argsort(r, kind="stable")  # some hours are stored out of order
    order = order[np.argsort(cid[order], kind="stable")]  # by contract, then arrival, ties in file order
    edges = np.flatnonzero(np.r_[True, np.diff(cid[order]) != 0, True])
    for a, b in zip(edges[:-1], edges[1:]):
        rows = order[a:b]
        start = slot_of(r[rows])
        if not day_start(day) <= start * MS < day_start(day) + DAY:
            continue
        if r[rows].max() - start < LEFTOVER:
            continue  # closing messages of the previous contract, at midnight or after a restart
        q = rows[is_quote[rows]]
        rel_v, rel_r = v[q] - start, r[q] - start
        near = ((rel_v >= 0) & (rel_v < SLOT)) | ((rel_r >= 0) & (rel_r < SLOT))
        same = np.r_[(np.diff(rel_v) == 0) & (np.diff(rel_r) == 0), False]  # a later row has both stamps
        q, rel_v, rel_r = (x[near & ~same] for x in (q, rel_v, rel_r))
        if not len(q):
            continue
        ticks = rows[is_tick[rows]]
        p = rows[is_print[rows]]
        up = np.array([outcomes[k] == "UP" for k in outcome[p]], bool)
        buy = np.array([sides[k] == "BUY" for k in side_code[p]], bool)
        paid = units(price[p])
        out["start"].append(start * MS)
        out["tick_v"].append(int(v[ticks].min() - start) if len(ticks) else NEVER)
        out["tick_r"].append(int(r[ticks].min() - start) if len(ticks) else NEVER)
        out["q_n"].append(len(q))
        for key, x in (("q_v", rel_v), ("q_r", rel_r)):
            out[key].append(x.astype(np.int32))
        for key, x in (("q_b", bid[q]), ("q_a", ask[q])):
            out[key].append(units(x))
        out["p_n"].append(len(p))
        for key, x in (("p_v", v[p] - start), ("p_r", r[p] - start)):
            out[key].append(x.astype(np.int32))
        out["p_price"].append(np.where(up, paid, UNIT - paid).astype(np.int16))
        out["p_side"].append(np.where(up == buy, 1, -1).astype(np.int8))
        out["p_size"].append(size[p].astype(np.float32))
    by_start = np.argsort(out["start"], kind="stable")
    result = {k: np.array([out[k][i] for i in by_start], dtype=np.int64) for k in ("start", "tick_v", "tick_r", "q_n", "p_n")}
    for k in ("q_v", "q_r", "q_b", "q_a", "p_v", "p_r", "p_price", "p_side", "p_size"):
        result[k] = np.concatenate([out[k][i] for i in by_start])
    if len(np.unique(result["start"])) != len(result["start"]):
        raise ValueError(f"{day}: two condition IDs share a slot")
    return result


def bitcoin(day, root):
    t = pq.read_table(root / "btc" / f"{day}.parquet", columns=["price", "exchangeTimestampMs", "receivedTimestampMs"])
    r, v, p = (t[k].to_numpy() for k in ("receivedTimestampMs", "exchangeTimestampMs", "price"))
    order = np.argsort(r, kind="stable")
    if not np.isfinite(p).all() or p.min() <= 0:
        raise ValueError("Bad Bitcoin price")
    return {"b_v": v[order] * MS, "b_r": r[order] * MS, "b_p": p[order]}


def build(task):
    day, root, cache = task
    began = time.time()
    pa.set_cpu_count(3)
    arrays = quotes_and_prints(day, root) | bitcoin(day, root)
    cache.mkdir(parents=True, exist_ok=True)
    part = cache / f"{day}.part.npz"
    np.savez(part, **arrays)
    part.replace(cache / f"{day}.npz")
    return f"{day} {len(arrays['start'])} contracts, {len(arrays['q_v']):,} quote rows, {len(arrays['p_v']):,} prints, {len(arrays['b_p']):,} Bitcoin trades, {time.time() - began:.0f}s"


def last_of_each(t):
    """Keep the final row at each time. Input must be sorted."""
    return np.r_[np.diff(t) != 0, True] if len(t) else np.zeros(0, bool)


@dataclass(frozen=True)
class Recording:
    """One UTC day. Times are UTC microseconds on the chosen clock."""

    day: str
    arrays: dict

    @classmethod
    def load(cls, day, cache=CACHE):
        with np.load(Path(cache) / f"{day}.npz", allow_pickle=False) as z:
            return cls(day, {k: z[k] for k in z.files})

    @cached_property
    def markets(self):
        return [Market(f"btc-updown-5m-{s // 1_000_000}", int(s), int(s) + SLOT * MS, None) for s in self.arrays["start"]]

    @cached_property
    def edges(self):
        return {k: np.r_[0, np.cumsum(self.arrays[k + "_n"])] for k in "qp"}

    def rows(self, i):
        """Raw touch rows of contract i in arrival order: venue ms, arrival ms, bid, ask."""
        a, b = self.edges["q"][i : i + 2]
        return tuple(self.arrays[k][a:b] for k in ("q_v", "q_r", "q_b", "q_a"))

    def tape(self, i, clock="venue"):
        """The touch in the same form as the August cache, with a marker after two silent seconds."""
        v, r, bid, ask = self.rows(i)
        t = v if clock == "venue" else r
        order = np.argsort(t, kind="stable")
        t = t[order]
        keep = last_of_each(t) & (t >= 0) & (t < SLOT)
        t, order = t[keep], order[keep]
        start = self.arrays["start"][i]
        at = start + t.astype(np.int64) * MS
        bid, ask = bid[order].astype(np.int32), ask[order].astype(np.int32)
        code = np.where((bid > 0) & (bid < ask) & (ask < UNIT), AGREED, INVALID)
        ends = np.flatnonzero(np.r_[np.diff(at) > GAP, True]) if len(at) else np.zeros(0, int)
        where = ends + 1
        at, bid, ask, code = (np.insert(x, where, y) for x, y in ((at, at[ends] + GAP), (bid, -1), (ask, -1), (code, SILENT)))
        tick = self.arrays["tick_v" if clock == "venue" else "tick_r"][i]
        when, size = (np.array([start + tick * MS]), np.array([UNIT // 1000])) if tick != NEVER else (np.zeros(0, int), np.zeros(0, int))
        return Tape(at, bid, ask, code, when, size)

    def prints(self, i, clock="venue"):
        """Taker prints as Up trades: time, price in 0.0001 dollars, side, size."""
        a, b = self.edges["p"][i : i + 2]
        t = self.arrays["p_v" if clock == "venue" else "p_r"][a:b]
        order = np.argsort(t, kind="stable")
        price, side, size = (self.arrays[k][a:b][order] for k in ("p_price", "p_side", "p_size"))
        return self.arrays["start"][i] + t[order].astype(np.int64) * MS, price, side, size

    def bitcoin(self, clock="venue"):
        t = self.arrays["b_v" if clock == "venue" else "b_r"]
        order = np.argsort(t, kind="stable")
        return t[order], self.arrays["b_p"][order]

    def reference(self, clock="venue"):
        return build_reference(*self.bitcoin(clock), day_start(self.day), day_start(self.day) + DAY)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=OUT)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--days", nargs="*", default=DAYS)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        for line in pool.map(build, [(d, args.source, args.cache) for d in args.days]):
            print(line, flush=True)


if __name__ == "__main__":
    main()
