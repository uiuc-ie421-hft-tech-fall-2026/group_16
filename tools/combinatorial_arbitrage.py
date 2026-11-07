#!/usr/bin/env python3
"""Small-component replica of Shi & Zhai's combinatorial-arbitrage program.

The empirical paper enumerates feasible payoff vectors inside bounded active
blocks and reuses them across quote states.  This module follows that approach,
then solves the paper's best-quote LP and full-depth execution LP with HiGHS.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import itertools
import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
from scipy.optimize import linprog


TOLERANCE = 1e-9


@dataclass(frozen=True)
class PayoffConstraint:
    coefficients: tuple[float, ...]
    upper_bound: float
    label: str

    def accepts(self, state: tuple[int, ...], tolerance: float = TOLERANCE) -> bool:
        return sum(value * bit for value, bit in zip(self.coefficients, state)) <= self.upper_bound + tolerance


@dataclass
class RelationSystem:
    contracts: tuple[str, ...]
    constraints: list[PayoffConstraint] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.contracts or len(set(self.contracts)) != len(self.contracts):
            raise ValueError("contracts must be a nonempty unique sequence")
        if len(self.contracts) > 20:
            raise ValueError("enumeration prototype is limited to 20 contracts")
        self._index = {contract: index for index, contract in enumerate(self.contracts)}

    def add_leq(self, coefficients: Mapping[str, float], upper_bound: float, label: str) -> None:
        unknown = set(coefficients) - set(self.contracts)
        if unknown:
            raise ValueError(f"constraint refers to unknown contracts: {sorted(unknown)}")
        row = tuple(float(coefficients.get(contract, 0)) for contract in self.contracts)
        if not any(row):
            raise ValueError("constraint must contain a nonzero coefficient")
        self.constraints.append(PayoffConstraint(row, float(upper_bound), label))

    def at_most_one(self, members: Iterable[str], label: str | None = None) -> None:
        members = tuple(members)
        self._validate_members(members)
        self.add_leq({member: 1 for member in members}, 1, label or f"at most one of {members}")

    def exact_one(self, members: Iterable[str], label: str | None = None) -> None:
        members = tuple(members)
        self._validate_members(members)
        prefix = label or f"exactly one of {members}"
        self.add_leq({member: 1 for member in members}, 1, f"{prefix}: upper")
        self.add_leq({member: -1 for member in members}, -1, f"{prefix}: lower")

    def implication(self, antecedent: str, consequent: str, label: str | None = None) -> None:
        self._validate_members((antecedent, consequent))
        self.add_leq({antecedent: 1, consequent: -1}, 0,
                     label or f"{antecedent} implies {consequent}")

    def conjunction(self, conjunction: str, left: str, right: str,
                    label: str | None = None) -> None:
        self._validate_members((conjunction, left, right))
        prefix = label or f"{conjunction} = {left} AND {right}"
        self.add_leq({conjunction: 1, left: -1}, 0, f"{prefix}: conjunction implies left")
        self.add_leq({conjunction: 1, right: -1}, 0, f"{prefix}: conjunction implies right")
        self.add_leq({left: 1, right: 1, conjunction: -1}, 1,
                     f"{prefix}: operands imply conjunction")

    def states(self) -> tuple[tuple[int, ...], ...]:
        feasible = tuple(
            state for state in itertools.product((0, 1), repeat=len(self.contracts))
            if all(constraint.accepts(state) for constraint in self.constraints)
        )
        if not feasible:
            raise ValueError("logical constraints admit no payoff state")
        return feasible

    def state_dicts(self) -> list[dict[str, int]]:
        return [dict(zip(self.contracts, state)) for state in self.states()]

    def _validate_members(self, members: tuple[str, ...]) -> None:
        if not members or len(set(members)) != len(members):
            raise ValueError("relation members must be nonempty and unique")
        unknown = set(members) - set(self.contracts)
        if unknown:
            raise ValueError(f"relation refers to unknown contracts: {sorted(unknown)}")

    @classmethod
    def from_spec(cls, spec: Mapping[str, Any]) -> "RelationSystem":
        system = cls(tuple(str(value) for value in spec["contracts"]))
        for relation in spec.get("relations", []):
            kind = relation["type"]
            if kind == "at_most_one":
                system.at_most_one(relation["members"], relation.get("label"))
            elif kind == "partition":
                system.exact_one(relation["members"], relation.get("label"))
            elif kind == "implication":
                system.implication(relation["antecedent"], relation["consequent"], relation.get("label"))
            elif kind == "conjunction":
                system.conjunction(relation["conjunction"], relation["left"], relation["right"],
                                   relation.get("label"))
            elif kind == "linear":
                system.add_leq(relation["coefficients"], relation["upper_bound"],
                               relation.get("label", "custom linear relation"))
            else:
                raise ValueError(f"unknown relation type: {kind!r}")
        return system


def fee_per_share(price: float, fee_rate: float) -> float:
    if not 0 <= price <= 1 or fee_rate < 0:
        raise ValueError("price must be in [0, 1] and fee rate must be nonnegative")
    return fee_rate * price * (1 - price)


@dataclass(frozen=True)
class Quote:
    bid: float
    ask: float
    bid_size: float = 1.0
    ask_size: float = 1.0
    fee_rate: float = 0.0

    def __post_init__(self) -> None:
        values = (self.bid, self.ask, self.bid_size, self.ask_size, self.fee_rate)
        if not all(math.isfinite(value) for value in values):
            raise ValueError("quote values must be finite")
        if not 0 <= self.bid <= self.ask <= 1:
            raise ValueError("quote must satisfy 0 <= bid <= ask <= 1")
        if self.bid_size < 0 or self.ask_size < 0 or self.fee_rate < 0:
            raise ValueError("sizes and fee rate must be nonnegative")

    @property
    def adjusted_bid(self) -> float:
        return self.bid - fee_per_share(self.bid, self.fee_rate)

    @property
    def adjusted_ask(self) -> float:
        return self.ask + fee_per_share(self.ask, self.fee_rate)


@dataclass(frozen=True)
class Level:
    price: float
    size: float

    def __post_init__(self) -> None:
        if not math.isfinite(self.price) or not math.isfinite(self.size):
            raise ValueError("level values must be finite")
        if not 0 <= self.price <= 1 or self.size < 0:
            raise ValueError("level price must be in [0, 1] and size nonnegative")


@dataclass(frozen=True)
class DepthBook:
    bids: tuple[Level, ...]
    asks: tuple[Level, ...]
    fee_rate: float = 0.0

    def __post_init__(self) -> None:
        if self.fee_rate < 0:
            raise ValueError("fee rate must be nonnegative")


@dataclass
class OptimizationResult:
    positions: dict[str, float]
    worst_payoff: float
    cash_cost: float
    guaranteed_profit: float
    buy_cost: float
    sale_proceeds: float
    state_count: int
    active_legs: int
    status: str

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["positions"] = {key: amount for key, amount in self.positions.items()
                              if abs(amount) > TOLERANCE}
        return value


@dataclass(frozen=True)
class _DecisionVariable:
    contract_index: int
    exposure: int
    unit_cost: float
    upper_bound: float
    label: str


def _clean(value: float) -> float:
    return 0.0 if abs(value) < 1e-8 else float(value)


def _optimize(system: RelationSystem, variables: list[_DecisionVariable]) -> OptimizationResult:
    states = np.asarray(system.states(), dtype=float)
    if not variables:
        return OptimizationResult({contract: 0.0 for contract in system.contracts}, 0, 0, 0, 0, 0,
                                  len(states), 0, "no executable depth")
    count = len(variables)
    objective = np.zeros(count + 1)
    objective[:count] = [variable.unit_cost for variable in variables]
    objective[-1] = -1  # maximize eta - cost
    constraints = np.zeros((len(states), count + 1))
    for row, state in enumerate(states):
        for column, variable in enumerate(variables):
            constraints[row, column] = -state[variable.contract_index] * variable.exposure
        constraints[row, -1] = 1
    bounds = [(0, variable.upper_bound) for variable in variables] + [(None, None)]
    solved = linprog(objective, A_ub=constraints, b_ub=np.zeros(len(states)),
                     bounds=bounds, method="highs")
    if not solved.success:
        raise RuntimeError(f"arbitrage LP failed: {solved.message}")

    quantities = solved.x[:count]
    position_values = np.zeros(len(system.contracts))
    cash_cost = buy_cost = sale_proceeds = 0.0
    for amount, variable in zip(quantities, variables):
        position_values[variable.contract_index] += amount * variable.exposure
        cash_cost += amount * variable.unit_cost
        if variable.exposure > 0:
            buy_cost += amount * variable.unit_cost
        else:
            sale_proceeds += -amount * variable.unit_cost
    payoffs = states @ position_values
    worst = float(np.min(payoffs))
    profit = worst - cash_cost
    positions = {contract: _clean(position_values[index])
                 for index, contract in enumerate(system.contracts)}
    return OptimizationResult(
        positions=positions,
        worst_payoff=_clean(worst),
        cash_cost=_clean(cash_cost),
        guaranteed_profit=_clean(profit),
        buy_cost=_clean(buy_cost),
        sale_proceeds=_clean(sale_proceeds),
        state_count=len(states),
        active_legs=int(sum(abs(value) > 1e-7 for value in position_values)),
        status=solved.message,
    )


def optimize_best_quotes(system: RelationSystem, quotes: Mapping[str, Quote],
                         position_limit: float = 1.0) -> OptimizationResult:
    if position_limit <= 0:
        raise ValueError("position limit must be positive")
    missing = set(system.contracts) - set(quotes)
    if missing:
        raise ValueError(f"missing quotes: {sorted(missing)}")
    variables: list[_DecisionVariable] = []
    for index, contract in enumerate(system.contracts):
        quote = quotes[contract]
        variables.extend((
            _DecisionVariable(index, 1, quote.adjusted_ask, position_limit, f"buy {contract}"),
            _DecisionVariable(index, -1, -quote.adjusted_bid, position_limit, f"sell {contract}"),
        ))
    return _optimize(system, variables)


def optimize_depth(system: RelationSystem, books: Mapping[str, DepthBook],
                   directions: Mapping[str, int] | None = None) -> OptimizationResult:
    missing = set(system.contracts) - set(books)
    if missing:
        raise ValueError(f"missing books: {sorted(missing)}")
    variables: list[_DecisionVariable] = []
    for index, contract in enumerate(system.contracts):
        book = books[contract]
        direction = None if directions is None else int(directions.get(contract, 0))
        if direction not in (None, -1, 0, 1):
            raise ValueError("directions must be -1, 0, or 1")
        if direction in (None, 1):
            for level_index, level in enumerate(sorted(book.asks, key=lambda value: value.price)):
                if level.size:
                    price = level.price + fee_per_share(level.price, book.fee_rate)
                    variables.append(_DecisionVariable(index, 1, price, level.size,
                                                       f"buy {contract} ask {level_index}"))
        if direction in (None, -1):
            for level_index, level in enumerate(sorted(book.bids, key=lambda value: value.price, reverse=True)):
                if level.size:
                    price = level.price - fee_per_share(level.price, book.fee_rate)
                    variables.append(_DecisionVariable(index, -1, -price, level.size,
                                                       f"sell {contract} bid {level_index}"))
    return _optimize(system, variables)


def evaluate_portfolio(system: RelationSystem, positions: Mapping[str, float],
                       quotes: Mapping[str, Quote]) -> OptimizationResult:
    vector = np.asarray([float(positions.get(contract, 0)) for contract in system.contracts])
    states = np.asarray(system.states(), dtype=float)
    worst = float(np.min(states @ vector))
    cash_cost = buy_cost = sale_proceeds = 0.0
    for index, contract in enumerate(system.contracts):
        amount = vector[index]
        if amount > 0:
            cost = amount * quotes[contract].adjusted_ask
            buy_cost += cost
            cash_cost += cost
        elif amount < 0:
            proceeds = -amount * quotes[contract].adjusted_bid
            sale_proceeds += proceeds
            cash_cost -= proceeds
    return OptimizationResult(
        positions={contract: _clean(vector[index]) for index, contract in enumerate(system.contracts)},
        worst_payoff=_clean(worst), cash_cost=_clean(cash_cost),
        guaranteed_profit=_clean(worst - cash_cost), buy_cost=_clean(buy_cost),
        sale_proceeds=_clean(sale_proceeds), state_count=len(states),
        active_legs=int(sum(abs(value) > 1e-7 for value in vector)), status="evaluated fixed portfolio",
    )


def coherence_distance(system: RelationSystem, prices: Mapping[str, float]) -> float:
    """Return the l1 distance from a single quote vector to the coherent set."""
    states = np.asarray(system.states(), dtype=float)
    contract_count = len(system.contracts)
    state_count = len(states)
    objective = np.concatenate((np.zeros(state_count), np.ones(contract_count * 2)))
    equalities = [np.concatenate((np.ones(state_count), np.zeros(contract_count * 2)))]
    targets = [1.0]
    for index, contract in enumerate(system.contracts):
        row = np.zeros(state_count + contract_count * 2)
        row[:state_count] = states[:, index]
        row[state_count + index] = -1
        row[state_count + contract_count + index] = 1
        equalities.append(row)
        targets.append(float(prices[contract]))
    solved = linprog(objective, A_eq=np.asarray(equalities), b_eq=np.asarray(targets),
                     bounds=[(0, None)] * len(objective), method="highs")
    if not solved.success:
        raise RuntimeError(f"coherence-distance LP failed: {solved.message}")
    return _clean(float(solved.fun))


def _quote_from_json(value: Mapping[str, Any], use_fees: bool) -> Quote:
    return Quote(float(value["bid"]), float(value["ask"]),
                 float(value.get("bid_size", 1)), float(value.get("ask_size", 1)),
                 float(value.get("fee_rate", 0)) if use_fees else 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True, help="JSON relation-system specification")
    parser.add_argument("--quotes", type=Path, required=True, help="JSON object containing a quotes mapping")
    parser.add_argument("--no-fees", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    quote_document = json.loads(args.quotes.read_text())
    system = RelationSystem.from_spec(spec)
    quotes = {contract: _quote_from_json(value, not args.no_fees)
              for contract, value in quote_document["quotes"].items()}
    result = {
        "contracts": list(system.contracts),
        "constraints": [asdict(value) for value in system.constraints],
        "states": system.state_dicts(),
        "optimization": optimize_best_quotes(system, quotes).to_dict(),
    }
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered)
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
