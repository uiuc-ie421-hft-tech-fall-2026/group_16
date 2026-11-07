"""Exact-decimal L2 order-book reconstruction for flattened capture events."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_EVEN
import json
from typing import Any, Iterable


ZERO = Decimal("0")
SIZE_QUANTUM = Decimal("0.000001")


def normalize(value: Decimal, quantum: Decimal, tolerance: Decimal = Decimal("1e-12")) -> Decimal:
    """Remove JSON binary-float text noise while retaining genuinely off-grid values."""
    if not quantum:
        return value
    candidate = (value / quantum).to_integral_value(rounding=ROUND_HALF_EVEN) * quantum
    return candidate if abs(value - candidate) <= tolerance else value


def text(value: Any) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


def levels(raw: str, tick_size: Decimal | None = None) -> list[tuple[Decimal, Decimal]]:
    """Parse a JSON level array without converting prices through float."""
    if not raw:
        return []
    parsed = json.loads(raw, parse_float=Decimal, parse_int=Decimal)
    if not isinstance(parsed, list):
        raise ValueError("book side must be a JSON array")
    result: list[tuple[Decimal, Decimal]] = []
    for item in parsed:
        if not isinstance(item, list) or len(item) != 2:
            raise ValueError(f"malformed price level: {item!r}")
        price, size = Decimal(item[0]), Decimal(item[1])
        if not price.is_finite() or not size.is_finite() or size < ZERO:
            raise ValueError(f"invalid price level: {item!r}")
        if tick_size:
            price = normalize(price, tick_size)
        size = normalize(size, SIZE_QUANTUM)
        result.append((price, size))
    return result


def side_map(raw: str, tick_size: Decimal | None = None) -> dict[Decimal, Decimal]:
    result: dict[Decimal, Decimal] = {}
    for price, size in levels(raw, tick_size):
        if price in result:
            raise ValueError(f"duplicate price in snapshot: {price}")
        if size:
            result[price] = size
    return result


@dataclass
class SnapshotComparison:
    trusted_before: bool
    bid_differences: int
    ask_differences: int

    @property
    def exact(self) -> bool:
        return self.bid_differences == 0 and self.ask_differences == 0


@dataclass
class ApplyResult:
    event_type: str
    action: str | None = None
    comparison: SnapshotComparison | None = None


@dataclass
class L2Book:
    token_id: str
    bids: dict[Decimal, Decimal] = field(default_factory=dict)
    asks: dict[Decimal, Decimal] = field(default_factory=dict)
    trusted: bool = False
    has_snapshot: bool = False
    last_seq: int | None = None

    def compare(self, bids: dict[Decimal, Decimal], asks: dict[Decimal, Decimal]) -> SnapshotComparison:
        return SnapshotComparison(
            trusted_before=self.trusted,
            bid_differences=sum(self.bids.get(p) != bids.get(p) for p in self.bids.keys() | bids.keys()),
            ask_differences=sum(self.asks.get(p) != asks.get(p) for p in self.asks.keys() | asks.keys()),
        )

    def apply(self, row: dict[str, Any], size_mode: str = "absolute") -> ApplyResult:
        event_type = text(row["event_type"])
        if event_type == "status":
            if row.get("status") == "gap_start":
                self.trusted = False
            return ApplyResult(event_type)

        if event_type == "book" or bool(row.get("is_snapshot")):
            tick_size = Decimal(row.get("tick_size", ZERO))
            bids = side_map(row.get("bids", ""), tick_size)
            asks = side_map(row.get("asks", ""), tick_size)
            comparison = self.compare(bids, asks) if self.has_snapshot else None
            self.bids, self.asks = bids, asks
            self.trusted = True
            self.has_snapshot = True
            seq = int(row.get("seq", 0))
            self.last_seq = seq or self.last_seq
            return ApplyResult(event_type, "snapshot", comparison)

        if event_type != "price_change":
            return ApplyResult(event_type)

        side = text(row["side"])
        if side not in ("buy", "sell"):
            raise ValueError(f"unknown update side: {side!r}")
        book_side = self.bids if side == "buy" else self.asks
        price = normalize(Decimal(row["price"]), Decimal(row.get("tick_size", ZERO)))
        supplied = normalize(Decimal(row["size"]), SIZE_QUANTUM)
        old = book_side.get(price, ZERO)
        new = supplied if size_mode == "absolute" else old + supplied
        if new < ZERO:
            raise ValueError("level update produced a negative size")
        if new == ZERO:
            action = "deletion" if price in book_side else "zero_noop"
            book_side.pop(price, None)
        else:
            action = "addition" if price not in book_side else ("noop" if old == new else "modification")
            book_side[price] = new
        seq = int(row.get("seq", 0))
        self.last_seq = seq or self.last_seq
        return ApplyResult(event_type, action)

    def best_bid(self) -> Decimal | None:
        return max(self.bids) if self.bids else None

    def best_ask(self) -> Decimal | None:
        return min(self.asks) if self.asks else None

    def depth(self, count: int | None = None) -> tuple[Decimal, Decimal]:
        bids: Iterable[tuple[Decimal, Decimal]] = sorted(self.bids.items(), reverse=True)
        asks: Iterable[tuple[Decimal, Decimal]] = sorted(self.asks.items())
        if count is not None:
            bids = list(bids)[:count]
            asks = list(asks)[:count]
        return sum((s for _, s in bids), ZERO), sum((s for _, s in asks), ZERO)

    def metrics(self) -> dict[str, Any]:
        bid, ask = self.best_bid(), self.best_ask()
        all_bid, all_ask = self.depth()
        total = all_bid + all_ask
        result: dict[str, Any] = {
            "best_bid": bid,
            "best_ask": ask,
            "spread": ask - bid if bid is not None and ask is not None else None,
            "midpoint": (ask + bid) / 2 if bid is not None and ask is not None else None,
            "depth_all_bid": all_bid,
            "depth_all_ask": all_ask,
            "imbalance": (all_bid - all_ask) / total if total else None,
            "trusted": self.trusted,
        }
        for count in (1, 5, 10):
            bdepth, adepth = self.depth(count)
            result[f"depth_{count}_bid"] = bdepth
            result[f"depth_{count}_ask"] = adepth
        return result
