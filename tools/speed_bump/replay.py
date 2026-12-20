"""Fixed-tape maker order lifecycle and paired execution measurements."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from heapq import heappop, heappush

from .study import asof, fair_value
from .tape import ONE, SECOND, ZERO

POLICIES = ("midpoint", "spot", "jump", "stale")
FILL_MODES = ("touch", "queue")
DEFAULT_LATENCIES = (25, 100, 250)
ORDER_SIZE = Decimal(10)
POSITION_LIMIT = Decimal(100)
STARTING_COLLATERAL = Decimal(200)
COOLDOWN = SECOND


@dataclass(frozen=True)
class Decision:
    ts: int
    fair: float | None
    shock: int
    regular: bool


def decisions(market, reference, jumps, strike, ready, basis, clock_shift_us=0):
    first = market.start + 5 * SECOND
    last = market.end - 30 * SECOND
    regular = set(range(first, last, 500_000))
    shock = {j.ts + clock_shift_us: j.direction for j in jumps if first <= j.ts + clock_shift_us < last}
    return [Decision(t, fair_value(reference, market, t - clock_shift_us, strike, basis)
                     if ready is not None and t > ready else None, shock.get(t, 0), t in regular)
            for t in sorted(regular | shock.keys())]


@dataclass
class Order:
    price: Decimal
    remaining: Decimal
    ahead: Decimal


@dataclass
class Side:
    order: Order | None = None
    desired: Decimal | None = None
    pending: str | None = None
    blocked_until: int = 0
    recovery_spread: Decimal | None = None
    recovery_depth: Decimal | None = None


@dataclass
class Result:
    pnl: Decimal = ZERO
    cash: Decimal = ZERO
    inventory: Decimal = ZERO
    peak_inventory: Decimal = ZERO
    fills: dict = field(default_factory=dict)
    traded: Decimal = ZERO
    spread_capture: Decimal = ZERO
    signed_markout: Decimal = ZERO
    markout_qty: Decimal = ZERO
    side_seconds: float = 0.0
    cancels: int = 0
    rejected_places: int = 0
    uncertain: bool = False
    trace: list = field(default_factory=list)


def passive_target(state, sign, fair, inventory):
    if state.mid is None:
        return None
    edge = state.tick
    own_levels = state.bids if sign == 1 else state.asks
    center = (Decimal(str(fair)) - inventory / POSITION_LIMIT * edge) if fair is not None else state.mid
    desired = center - edge if sign == 1 else center + edge
    rounding = ROUND_FLOOR if sign == 1 else ROUND_CEILING
    price = (desired / edge).to_integral_value(rounding=rounding) * edge
    # Keep our quote within the observed five levels and never improve the displayed touch.
    touch, outer = own_levels[0][0], own_levels[-1][0]
    price = min(price, touch) if sign == 1 else max(price, touch)
    return price if min(touch, outer) <= price <= max(touch, outer) and ZERO < price < ONE else None


def quantity_for_fill(order, trade, sign, mode):
    if order is None or trade.direction != -sign or (trade.price - order.price) * sign > ZERO:
        return ZERO
    if mode == "queue":
        # Only recorded opposing volume removes quantity ahead. Quote moves and
        # cancellations are unassigned in aggregate depth and get no queue credit.
        ahead = min(order.ahead, trade.size)
        order.ahead -= ahead
        return min(order.remaining, trade.size - ahead)
    if mode != "touch":
        raise ValueError(f"unknown fill scenario {mode!r}")
    return min(order.remaining, trade.size)


def run_replay(market, states, prints, frames, name, latency_ms, mode, stale_ticks=2, *, trace=False):
    if market.winner not in (0, 1):
        raise ValueError("Settlement outcome is required for replay P&L")
    if name not in (*POLICIES, "recover") or not states or not frames:
        raise ValueError("Replay requires known policy, book states, and decisions")
    times = [state.ts for state in states]
    stop = market.end - 30 * SECOND
    by_trade = {}
    for index, trade in enumerate(prints):
        if frames[0].ts <= trade.ts < market.end:
            by_trade.setdefault(trade.ts, []).append((index, trade))
    by_frame = {frame.ts: frame for frame in frames}
    invalid = {s.ts for i, s in enumerate(states) if not s.trusted and i and states[i - 1].trusted
               and frames[0].ts <= s.ts < market.end}
    external = iter(sorted(by_trade.keys() | by_frame.keys() | invalid | {stop}))
    next_external = next(external, None)
    delay = latency_ms * 1000
    sides = {1: Side(), -1: Side()}
    commands = []
    result = Result()
    last = frames[0].ts

    def log(ts, kind, sign, price=None, qty=None, **fields):
        if trace:
            item = {"ts_us": ts, "kind": kind, "side": sign, "inventory": str(result.inventory)}
            if price is not None:
                item["price"] = str(price)
            if qty is not None:
                item["qty"] = str(qty)
            result.trace.append(item | fields)

    def schedule(ts, sign):
        side = sides[sign]
        if side.pending:
            return
        if side.order and side.order.price != side.desired:
            side.pending = "cancel"
            result.cancels += 1
            log(ts, "cancel_sent", sign, side.order.price)
        elif not side.order and side.desired is not None and ts < stop and ts >= side.blocked_until:
            side.pending = "place"
            log(ts, "place_sent", sign, side.desired)
        else:
            return
        heappush(commands, (ts + delay, sign, side.pending, side.desired))

    def apply_command(command, allow_fills):
        ts, sign, kind, intended = command
        side = sides[sign]
        side.pending = None
        if kind == "cancel":
            log(ts, "cancel_effective", sign, side.order.price if side.order else None)
            side.order = None
        elif allow_fills and ts < stop:
            state = asof(states, times, ts, strict=True)
            if not state or state.mid is None or intended is None:
                result.rejected_places += 1
                log(ts, "place_rejected", sign, intended)
                return
            other_touch = state.asks[0][0] if sign == 1 else state.bids[0][0]
            levels = state.bids if sign == 1 else state.asks
            boundary = levels[-1][0]
            qty = min(ORDER_SIZE, POSITION_LIMIT - sign * result.inventory)
            # Either side can fill independently. Test the side's worst settlement before resting.
            cash, position = result.cash - sign * qty * intended, result.inventory + sign * qty
            if ((other_touch - intended) * sign <= ZERO or (intended - boundary) * sign < ZERO
                    or qty <= ZERO or STARTING_COLLATERAL + cash + min(position, ZERO) < ZERO):
                result.rejected_places += 1
                log(ts, "place_rejected", sign, intended)
                return
            side.order = Order(intended, qty, dict(levels).get(intended, ZERO))
            log(ts, "place_effective", sign, intended, qty)
        schedule(ts, sign)

    while next_external is not None or commands:
        due = commands[0][0] if commands else market.end
        ts = min(due, next_external if next_external is not None else market.end)
        if ts >= market.end:
            break
        result.side_seconds += (ts - last) / SECOND * sum(s.order is not None for s in sides.values())
        last = ts
        # A same-time print sees the order that was resting before the private command.
        if next_external == ts:
            next_external = next(external, None)
            if ts in invalid:
                if any(s.order or s.pending == "place" for s in sides.values()):
                    result.uncertain = True
                    log(ts, "unknown_exposure", 0)
                commands.clear()
                for side in sides.values():
                    side.pending = None
                    side.order = None
                    side.desired = None
            prior = asof(states, times, ts, strict=True)
            for idx, trade in by_trade.get(ts, ()):
                sign = -trade.direction
                side = sides[sign]
                qty = quantity_for_fill(side.order, trade, sign, mode)
                if qty <= ZERO:
                    continue
                price = side.order.price
                qty = min(qty, POSITION_LIMIT - sign * result.inventory)
                if qty <= ZERO:
                    continue
                result.cash -= sign * qty * price
                result.inventory += sign * qty
                result.peak_inventory = max(result.peak_inventory, abs(result.inventory))
                result.traded += qty
                side.order.remaining -= qty
                if side.order.remaining == ZERO:
                    side.order = None
                mark = asof(states, times, ts + SECOND)
                signed = None
                if ts + SECOND < market.end and mark and mark.mid is not None:
                    after_index = bisect_right(times, ts + SECOND)
                    at_index = bisect_left(times, ts)
                    if all(s.trusted for s in states[at_index:after_index]):
                        signed = sign * (mark.mid - price)
                        result.signed_markout += qty * signed
                        result.markout_qty += qty
                result.fills[idx] = (qty, signed)
                if prior and prior.mid is not None:
                    result.spread_capture += sign * qty * (prior.mid - price)
                log(ts, "fill", sign, price, qty, markout_1s=None if signed is None else str(signed))

            frame = by_frame.get(ts)
            visible = asof(states, times, ts, strict=True) if frame else None
            if frame and visible and visible.mid is not None:
                fair = frame.fair if name != "midpoint" else None
                if frame.shock and name in ("jump", "stale", "recover"):
                    exposed = -frame.shock
                    side = sides[exposed]
                    target = side.order.price if side.order else side.desired
                    stale = (exposed * (target - Decimal(str(fair))) >= stale_ticks * visible.tick
                             if fair is not None and target is not None else False)
                    log(ts, "shock_check", exposed, target, fair=fair, tick=str(visible.tick),
                        should_cancel=name == "jump" or stale)
                    if name == "jump" or stale:
                        side.blocked_until = ts + COOLDOWN
                        side.desired = None
                        if name == "recover":
                            side.recovery_spread = visible.asks[0][0] - visible.bids[0][0]
                            side.recovery_depth = (visible.bids if exposed == 1 else visible.asks)[0][1]
                        log(ts, "shock_gate", exposed, target, fair=fair)
                        schedule(ts, exposed)
                if frame.regular:
                    for sign, side in sides.items():
                        if side.recovery_spread is not None and ts >= side.blocked_until:
                            spread = visible.asks[0][0] - visible.bids[0][0]
                            depth = (visible.bids if sign == 1 else visible.asks)[0][1]
                            if spread <= side.recovery_spread and depth >= side.recovery_depth:
                                side.recovery_spread = side.recovery_depth = None
                        side.desired = passive_target(visible, sign, fair, result.inventory) if (
                            ts >= side.blocked_until and side.recovery_spread is None
                            and (name == "midpoint" or fair is not None)
                        ) else None
                        schedule(ts, sign)
            if ts == stop or (frame and visible and visible.trusted and visible.mid is None):
                for sign, side in sides.items():
                    side.desired = None
                    schedule(ts, sign)
        while commands and commands[0][0] == ts:
            apply_command(heappop(commands), ts not in invalid)
    result.side_seconds += (market.end - last) / SECOND * sum(s.order is not None for s in sides.values())
    result.pnl = result.cash + result.inventory * market.winner
    return result


def paired_fill_cost(baseline, refined):
    harmful, favorable = ZERO, ZERO
    for trade, (qty, markout) in baseline.fills.items():
        if markout is None:
            continue
        forgone = max(ZERO, qty - refined.fills.get(trade, (ZERO, None))[0])
        if markout < ZERO:
            harmful += forgone
        elif markout > ZERO:
            favorable += forgone
    return float(harmful), float(favorable)
