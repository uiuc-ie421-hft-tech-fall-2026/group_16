"""Three checks of the October-November recording: are its best prices right, which hours are missing, and how
far apart are the stamps of a trade report and of the quote change that the trade caused?

The tapes use the best prices printed on each price-change message. For a few contracts, rebuild the whole
Up book from the snapshots and changes instead, and compare the touch after the last message at each venue
millisecond. Only contracts with a snapshot in the sections read can be rebuilt.

The trade check needs no snapshot, so it covers more contracts in the same sections. It pairs each trade with a
quote decrease of the same price and exact size within a second, whichever came first, and reports the gap
between their stamps. Moving the trades by five seconds shows what chance matches look like. print_pairs.py
runs the same match on four August days. The size match supports a pair but does not prove it.

This reads about 40 MB from the pinned public source and keeps nothing but the counts.

An hour is nearly empty if a feed has under a tenth of that day's median hourly messages.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from tools.speed_bump.tape import day_start
from .print_pairs import decreases, match, prepare
from .recorder import DAYS, MS, Recording
from .recorder_fetch import Source, Sparse, footer, spans
from .stress import EVIDENCE, json_write

COLUMNS = ["conditionId", "outcome", "eventType", "bestBid", "bestAsk", "bidPrice", "bidSize", "askPrice", "askSize", "bids", "asks", "exchangeTimestampMs", "receivedTimestampMs", "tradePrice", "tradeSize"]
PARTS = (("2026-10-20", 0.55), ("2026-10-24", 0.55), ("2026-10-28", 0.6), ("2026-11-03", 0.6), ("2026-11-08", 0.6))
GROUPS = 4  # consecutive row groups read from each day
EDGE = 1_000_000  # trades this close to either end of a section, in microseconds, could miss their quote change
MOVED = (0, -5, 5)  # seconds added to the trade stamps


def levels(side):
    """Price and size pairs from a snapshot, stored as text or as a list."""
    side = json.loads(side) if isinstance(side, str) else side or []
    pairs = ((e["price"], e["size"]) if isinstance(e, dict) else e[:2] for e in side)
    return {round(float(p), 4): float(q) for p, q in pairs if float(q) > 0}


def replay(rows):
    """Counts per contract: states compared, and states whose rebuilt touch equals the printed one."""
    books, seen = {}, {}
    for i, r in enumerate(rows):
        c = r["conditionId"]
        if r["eventType"] == "book":
            books[c] = levels(r["bids"]), levels(r["asks"])
            seen.setdefault(c, [0, 0])
            continue
        if r["eventType"] != "price_change" or c not in books:
            continue
        for book, p, q in zip(books[c], (r["bidPrice"], r["askPrice"]), (r["bidSize"], r["askSize"])):
            if p is None:
                continue
            if q and q > 1e-12:
                book[round(p, 4)] = q
            else:
                book.pop(round(p, 4), None)
        last = i + 1 == len(rows) or rows[i + 1]["exchangeTimestampMs"] != r["exchangeTimestampMs"]
        if last:
            bid, ask = max(books[c][0], default=0.0), min(books[c][1], default=1.0)
            seen[c][0] += 1
            seen[c][1] += abs(bid - r["bestBid"]) < 1e-9 and abs(ask - r["bestAsk"]) < 1e-9
    return seen


def fills(t, start):
    """Match one contract's trades to its Up quote decreases at each shift. Times are microseconds from start."""

    def column(rows, name):
        return rows[name].to_numpy(zero_copy_only=False).astype(float)

    def clock(rows, name):
        return rows[name].to_numpy().astype(np.int64) * 1000 - start

    quotes = t.filter(pc.and_(pc.equal(t["eventType"], "price_change"), pc.equal(t["outcome"], "UP")))
    trades = t.filter(pc.equal(t["eventType"], "last_trade_price"))
    if not len(quotes) or not len(trades):
        return None
    stamp, seen = (clock(quotes, k) for k in ("exchangeTimestampMs", "receivedTimestampMs"))
    sides = []
    for k, name in enumerate(("bid", "ask")):
        price, size = column(quotes, name + "Price"), column(quotes, name + "Size")
        ok = np.isfinite(price)  # a size of zero or none removes the level
        sides.append((np.full(ok.sum(), k), price[ok], stamp[ok], seen[ok], np.nan_to_num(size[ok])))
    book = prepare(decreases(*(np.concatenate(x) for x in zip(*sides))))
    up, price = pc.equal(trades["outcome"], "UP").to_numpy(zero_copy_only=False), column(trades, "tradePrice")
    level = np.rint(10_000 * np.where(up, price, 1 - price)).astype(np.int64)
    trade = level, clock(trades, "exchangeTimestampMs"), clock(trades, "receivedTimestampMs"), column(trades, "tradeSize")
    inside = (trade[1] > stamp.min() + EDGE) & (trade[1] < stamp.max() - EDGE)
    trade = tuple(x[inside] for x in trade)
    return [match(book, trade, s) for s in MOVED]


def gaps(found):
    """Stamp gaps, quote change less trade report, over every contract. Negative means the quote was stamped first."""

    def row(x):
        g = x[:, 0] / 1000
        return {
            "n": len(g),
            "quote_first_pct": round(100 * float((g < 0).mean()), 2),
            "same_ms_pct": round(100 * float((g == 0).mean()), 2),
            "gap_ms": [round(float(v), 1) for v in np.percentile(g, [5, 25, 50, 75, 95])],
        }

    out = []
    for k, shift in enumerate(MOVED):
        x = np.concatenate([r[k][1] for r in found])
        out.append({"trades_moved_s": shift, "nearest": row(x), "one_to_one": row(x[x[:, 2] == 1])})
    return {"contracts": len(found), "trades": int(sum(r[0][0]["trades"] for r in found)), "percentiles": [5, 25, 50, 75, 95], "matches": out}


def part(task):
    day, where = task
    source = Source(f"polymarket/{day}.parquet")
    size, meta = footer(source)
    first = int(meta.num_row_groups * where)
    tables = []
    for g in range(first, first + GROUPS):
        blocks = [(a, source.read(f"{a}-{b - 1}")[0]) for a, b in spans(meta.row_group(g), COLUMNS)]
        tables.append(pq.ParquetFile(pa.PythonFile(Sparse(size, blocks)), metadata=meta, pre_buffer=False).read_row_group(g, columns=COLUMNS))
    t = pa.concat_tables(tables)
    seen = replay(t.filter(pc.equal(t["outcome"], "UP")).to_pylist())
    rows = [{"day": day, "contract": c[:10], "states": n, "agree": ok} for c, (n, ok) in seen.items() if n]
    found = [fills(t.filter(pc.equal(t["conditionId"], c)), day_start(day)) for c in pc.unique(t["conditionId"]).to_pylist()]
    return rows, [f for f in found if f]


def thin_hours(day):
    """Hours of one day with almost no Binance trades, and with almost no Polymarket quotes."""
    a = Recording.load(day).arrays
    quotes = np.repeat(a["start"], a["q_n"]) + a["q_r"].astype(np.int64) * MS
    out = []
    for t in (a["b_r"], quotes):
        n = np.bincount(np.clip((t - day_start(day)) // 3_600_000_000, 0, 23), minlength=24)
        out.append(np.flatnonzero(n < 0.1 * np.median(n)).tolist())
    return {"day": day, "bitcoin": out[0], "quotes": out[1]}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=EVIDENCE / "recorder-book.json")
    args = parser.parse_args()
    with ThreadPoolExecutor(len(PARTS)) as pool:
        parts = list(pool.map(part, PARTS))
    rows = [r for x, _ in parts for r in x]
    pairs = gaps([f for _, x in parts for f in x])
    with ThreadPoolExecutor(4) as pool:
        thin = list(pool.map(thin_hours, DAYS))
    either = [sorted({*r["bitcoin"], *r["quotes"]}) for r in thin]
    coverage = {
        "hours": 24 * len(DAYS),
        "days_without_last_hour": sum(23 in h for h in either),
        "other_thin_hours": sum(len([x for x in h if x != 23]) for h in either),
        "by_day": thin,
    }
    out = {"schema": "recorder-book-v3", "coverage": coverage, "fills": pairs, "contracts": len(rows), "states": sum(r["states"] for r in rows), "agree": sum(r["agree"] for r in rows), "rows": rows}
    json_write(args.out, out)
    print({k: v for k, v in out.items() if k != "rows"} | {"coverage": {k: v for k, v in coverage.items() if k != "by_day"}})


if __name__ == "__main__":
    main()
