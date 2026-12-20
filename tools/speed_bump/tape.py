"""Normalize the public sample without merging its independent clock domains."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from functools import lru_cache
from importlib import import_module
from itertools import groupby
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as csv
import pyarrow.parquet as pq

reconstruction = import_module("tools.orderbook-analysis.reconstruction")
L2Book = reconstruction.L2Book
normalize = reconstruction.normalize
PRICE_UNIT = Decimal("0.0001")
SIZE_UNIT = reconstruction.SIZE_QUANTUM
ZERO = Decimal(0)
ONE = Decimal(1)
SECOND = 1_000_000
CUTOFF = int(datetime(2026, 8, 17, 11, tzinfo=timezone.utc).timestamp()) * SECOND
STEP = 50_000


def iso(us):
    return datetime.fromtimestamp(us / SECOND, timezone.utc).isoformat(timespec="milliseconds")


@lru_cache(maxsize=16384)
def exact(value, unit):
    return normalize(Decimal(str(value)), unit)


@dataclass(frozen=True)
class Market:
    slug: str
    start: int
    end: int
    winner: int | None


@dataclass(frozen=True)
class Trade:
    ts: int
    received: int
    price: Decimal
    size: Decimal
    direction: int            # Aggressive buy/sell of the canonical Up outcome.


@dataclass(frozen=True)
class State:
    ts: int
    received: int
    bids: tuple
    asks: tuple
    tick: Decimal
    trusted: bool

    @property
    def mid(self):
        if self.trusted and self.bids and self.asks and self.bids[0][0] < self.asks[0][0]:
            return (self.bids[0][0] + self.asks[0][0]) / 2
        return None


@dataclass(frozen=True)
class Jump:
    ts: int
    bps: float

    @property
    def direction(self):
        return 1 if self.bps > 0 else -1


@dataclass
class Reference:
    start: int
    price: np.ndarray
    age: np.ndarray
    cumulative: np.ndarray
    sigma: np.ndarray

    def index(self, ts):
        i = (ts - self.start) // STEP
        return i if 0 <= i < len(self.price) else None

    def at(self, ts):
        i = self.index(ts)
        if i is None or self.age[i] > 2 * SECOND:
            return None
        return float(self.price[i])

    def mean(self, start, end):
        i, j = self.index(start), self.index(end)
        if i is None or j is None or i >= j or not np.isfinite(self.price[i]):
            return None
        return float((self.cumulative[j + 1] - self.cumulative[i + 1]) / (j - i))

    def jumps(self, threshold, cooldown=5 * SECOND):
        bps = np.log(self.price[2:] / self.price[:-2]) * 10_000
        candidates = np.flatnonzero((np.abs(bps) >= threshold) & (self.age[2:] <= 2 * STEP)
                                    & (self.age[:-2] <= 2 * STEP))
        previous = -cooldown
        for i in candidates:
            ts = self.start + (int(i) + 2) * STEP
            if ts - previous >= cooldown:
                yield Jump(ts, float(bps[i]))
                previous = ts


def integer_columns(table, names):
    for name in names:
        pos = table.schema.get_field_index(name)
        table = table.set_column(pos, name, pc.cast(table[name], pa.int64()))
    return table


def load_markets(root):
    table = integer_columns(pq.read_table(root / "markets.parquet"), ("start_time", "end_time"))
    values = {"yes": 1, "no": 0, None: None}
    return [Market(r["market_slug"], r["start_time"], r["end_time"], values[r["winning_outcome"]])
            for r in table.to_pylist()]


def load_oracle(root, day):
    columns = ("observationsTimestamp", "receiveMicrosecondTimestamp", "price")
    table = pq.ParquetFile(root / f"chainlink_streams_twap60s-{day}.parquet").read(columns=columns)
    table = integer_columns(table, columns[:2])
    data = sorted(table.to_pylist(), key=lambda r: (r[columns[0]], r[columns[1]]))
    by_time = {}
    for r in data:
        by_time.setdefault(r[columns[0]], (r[columns[1]], Decimal(r["price"]).scaleb(-18)))
    return by_time


AGG_COLUMNS = ("id", "price", "size", "first", "last", "ts", "buyer", "best")
# Binance USD-M archives share the spot file names, so the fetch script keeps them in this subdirectory.
VENUE_DIRS = {"spot": "", "um": "um"}


def day_start(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()) * SECOND


def read_agg_trades(archive, day, with_side=False):
    """Return trade times in UTC microseconds and prices from a Binance aggTrades archive.

    The 2026 spot archives have no header and microsecond times. The USD-M archives have a header
    row and millisecond times. Units are checked against the expected UTC day, not assumed. With
    `with_side`, also return whether the buyer was the maker, so the trade hit the bid.
    """
    archive = Path(archive)
    with ZipFile(archive) as zipped:
        member = archive.stem + ".csv"
        with zipped.open(member) as peek:
            first_line = peek.readline().decode("ascii", "replace").strip()
        fields = first_line.split(",")
        header = not fields[0].isdigit()
        columns = ["price", "ts", "buyer"] if with_side else ["price", "ts"]
        with zipped.open(member) as source:
            table = csv.read_csv(
                source,
                read_options=csv.ReadOptions(column_names=list(AGG_COLUMNS[:len(fields)]),
                                             skip_rows=1 if header else 0),
                convert_options=csv.ConvertOptions(
                    include_columns=columns, true_values=["true", "True"], false_values=["false", "False"],
                    column_types={"price": pa.float64(), "ts": pa.int64(), "buyer": pa.bool_()}),
            )
    times = table["ts"].to_numpy()
    prices = table["price"].to_numpy()
    buyer_maker = table["buyer"].to_numpy(zero_copy_only=False) if with_side else None
    start = day_start(day)
    if not len(times):
        raise ValueError(f"No Binance trades in {archive.name}")
    if abs(int(times[0]) - start) < 24 * 3600 * SECOND:
        pass
    elif abs(int(times[0]) * 1000 - start) < 24 * 3600 * SECOND:
        times = times * 1000
    else:
        raise ValueError(f"Binance timestamps match neither microseconds nor milliseconds for {day}")
    if np.any(times[1:] < times[:-1]):
        order = np.argsort(times, kind="stable")
        times, prices = times[order], prices[order]
        buyer_maker = buyer_maker[order] if with_side else None
    return (times, prices, buyer_maker) if with_side else (times, prices)


def side_mid(times, prices, buyer_maker, max_age=SECOND):
    """Midpoint of the last seller-initiated (bid) and buyer-initiated (ask) prints, at each trade.

    Used for the USD-M perpetual, whose aggregate trades bounce across spreads that widen for
    milliseconds during fast moves. Rows where either side is older than `max_age` are dropped.
    """
    index = np.arange(len(prices))
    last_bid = np.maximum.accumulate(np.where(buyer_maker, index, -1))
    last_ask = np.maximum.accumulate(np.where(~buyer_maker, index, -1))
    known = (last_bid >= 0) & (last_ask >= 0)
    bid_at, ask_at = np.clip(last_bid, 0, None), np.clip(last_ask, 0, None)
    fresh = known & (times - times[bid_at] <= max_age) & (times - times[ask_at] <= max_age)
    return times[fresh], ((prices[bid_at] + prices[ask_at]) / 2)[fresh]


def trade_archive(root, day, pair="BTCUSDT", venue="spot"):
    return Path(root) / VENUE_DIRS[venue] / f"{pair}-aggTrades-{day}.zip"


def load_trades(root, day, pair="BTCUSDT", venue="spot"):
    """Sorted times (UTC microseconds) and prices for one UTC day.

    Spot uses trade prices, as frozen in the event study. The USD-M perpetual uses `side_mid()`,
    a deviation recorded in reports/btc-lead-lag/analysis-plan.md.
    """
    if venue == "um":
        return side_mid(*read_agg_trades(trade_archive(root, day, pair, venue), day, with_side=True))
    return read_agg_trades(trade_archive(root, day, pair, venue), day)


def load_reference(root, day, pair="BTCUSDT", venue="spot"):
    times, prices = load_trades(root, day, pair, venue)
    start = day_start(day)
    return build_reference(times, prices, start, start + 24 * 3600 * SECOND)


def build_reference(times, prices, start, end):
    """Last trade price on the 50 ms grid [start, end), with its age and a 20-minute volatility."""
    grid = np.arange(start, end, STEP)
    idx = np.searchsorted(times, grid, side="right") - 1
    price = np.where(idx >= 0, prices[idx], np.nan)
    age = np.where(idx >= 0, grid - times[idx], np.iinfo(np.int64).max)
    cumulative = np.r_[0.0, np.cumsum(np.nan_to_num(price, nan=0.0))][1:]
    one_second = price[::SECOND // STEP]
    log_returns = np.r_[0.0, np.nan_to_num(np.diff(np.log(one_second)), nan=0.0)]
    csum = np.r_[0, np.cumsum(log_returns ** 2)]
    i = np.arange(len(one_second)) + 1
    left = np.maximum(i - 1200, 0)
    vol = np.sqrt((csum[i] - csum[left]) / (i - left))
    return Reference(start, price, age, cumulative, np.maximum(vol, 0.00001))


def parquet_by_market(root: Path, stream, day, slugs):
    file = root / f"{stream}-{day}.parquet"
    table = pq.read_table(file, filters=[("market_slug", "in", sorted(slugs))])
    table = integer_columns(table, ("timestamp", "local_timestamp"))
    groups = {}
    for batch in table.to_batches(max_chunksize=32768):
        for slug, rows in groupby(batch.to_pylist(), key=lambda r: r["market_slug"]):
            groups.setdefault(slug, []).extend(rows)
    return groups


def snapshot(row, side):
    prices, sizes = row[f"{side}_prices"], row[f"{side}_sizes"]
    return json.dumps(
        [[str(exact(p, PRICE_UNIT)), str(exact(q, SIZE_UNIT))] for p, q in zip(prices, sizes, strict=True)]
    )


def book_states(market, source, *, initial_tick=Decimal("0.01"), observe_group=None):
    """Apply whole equal-time groups before publishing a new book state."""
    audit = Counter()
    book = L2Book(market.slug)
    tick = initial_tick
    audit["book_rows"] = len(source)
    result = []
    previous = ((), (), tick, False)
    previous_time = None
    for ts, events in groupby(sorted(source, key=lambda r: (r["timestamp"], r["local_timestamp"])),
                             key=lambda r: r["timestamp"]):
        if ts >= market.end:
            break
        packets = list(events)
        audit["timestamp_groups_with_multiple_book_rows"] += len(packets) > 1
        if previous_time is not None and ts - previous_time > 2 * SECOND:
            # The feed has no gap flags. A long interval is a conservative replay exclusion.
            audit["silence_intervals"] += 1
            if result and result[-1].trusted:
                last = result[-1]
                result.append(State(previous_time + 2 * SECOND, last.received, last.bids, last.asks, last.tick, False))
                previous = (last.bids, last.asks, last.tick, False)
            book.trusted = False
        previous_time = ts
        touched = False
        for row in packets:
            kind = row["event_type"]
            if kind == "tick_size_change":
                if row["new_tick_size"]:
                    tick = Decimal(row["new_tick_size"])
                    if tick <= ZERO:
                        raise ValueError(f"invalid tick size in {market.slug}")
                    touched = True
                continue
            if kind == "book":
                applied = book.apply({"event_type": "book", "bids": snapshot(row, "bid"), "asks": snapshot(row, "ask")})
                audit["snapshots"] += 1
                if applied.comparison and applied.comparison.trusted_before:
                    audit["snapshot_comparisons"] += 1
                    audit["snapshot_agreements"] += applied.comparison.exact
                touched = True
                continue
            if kind != "price_change" or not book.trusted:
                continue
            side = row["pc_side"].lower()
            price = exact(row["pc_price"], PRICE_UNIT)
            size = exact(row["pc_size"], SIZE_UNIT)
            book.apply({"event_type": "price_change", "side": side, "price": price, "size": size})
            prior = previous[0 if side == "buy" else 1]
            touched |= len(prior) < 5 or (price >= prior[-1][0] if side == "buy" else price <= prior[-1][0])
        raw = packets[-1]
        if raw["event_type"] == "price_change" and book.trusted:
            bid = exact(raw["best_bid"], PRICE_UNIT) if raw["best_bid"] else None
            ask = exact(raw["best_ask"], PRICE_UNIT) if raw["best_ask"] else None
            if bid is not None and ask is not None:
                audit["touch_checks"] += 1
                actual_bid = book.best_bid() if touched else (previous[0][0][0] if previous[0] else None)
                actual_ask = book.best_ask() if touched else (previous[1][0][0] if previous[1] else None)
                if (bid, ask) != (actual_bid, actual_ask):
                    audit["touch_mismatches"] += 1
        if observe_group is not None:
            observe_group(ts, packets, book, tick)
        if touched or book.trusted != previous[3]:
            bids = tuple(sorted(book.bids.items(), reverse=True)[:5])
            asks = tuple(sorted(book.asks.items())[:5])
            uncrossed = not (bids and asks and bids[0][0] >= asks[0][0])
            audit["crossed_groups"] += not uncrossed
            # Empty bid or ask is a valid observation, distinct from loss of tape continuity.
            state = (bids, asks, tick, book.trusted and uncrossed)
            if state != previous:
                result.append(State(ts, raw["local_timestamp"], *state))
                previous = state
    return result, audit


def trades(market, rows):
    result = []
    for row in sorted(rows, key=lambda r: (r["timestamp"], r["local_timestamp"])):
        ts = row["timestamp"]
        if not market.start <= ts < market.end:
            continue
        p, q = exact(row["price"], PRICE_UNIT), exact(row["size"], SIZE_UNIT)
        direction = {"BUY": 1, "SELL": -1}[row["side"]]
        if row["outcome"] == "no":
            p, direction = ONE - p, -direction
        elif row["outcome"] != "yes":
            raise ValueError(f"unknown trade outcome {row['outcome']!r}")
        result.append(Trade(ts, row["local_timestamp"], p, q, direction))
    return result
