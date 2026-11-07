#!/usr/bin/env python3
"""Run paper-style arbitrage experiments on saved Vike and live CLOB data."""

from __future__ import annotations

import argparse
from collections import Counter
from decimal import Decimal
import gzip
import json
from pathlib import Path
from typing import Any

from combinatorial_arbitrage import (
    DepthBook,
    Level,
    Quote,
    RelationSystem,
    evaluate_portfolio,
    optimize_best_quotes,
    optimize_depth,
)


FED_EVENT_ID = "481717"
POLITICS_FEE_RATE = 0.04
ECONOMICS_FEE_RATE = 0.05
MAXIMUM_TAKER_REBATE = 0.50
LIVE_GRAPH = {
    "dem_house": {
        "condition_id": "0xd5d9fc47718bd553592d126b1fa5e87183d27f3936975b0c04cc0f2dec1f1bb4",
        "yes_asset_id": "83247781037352156539108067944461291821683755894607244160607042790356561625563",
    },
    "rep_senate": {
        "condition_id": "0x86bfb53af7250a40928975c551d12c185b762fa4ce0b40c6a64a50c946d72587",
        "yes_asset_id": "51939490109676186832507970701169130490548061087912630009168726706475001411420",
    },
    "rep_sweep": {
        "condition_id": "0xc5eae79d1ffe716572353962eb926b1e3964c500a4880a7a94f58408218ee76b",
        "yes_asset_id": "103704141773947678931823410030956181918562062788486034785782641603149828893320",
    },
}


def _vike_depth_experiment(path: Path, system: RelationSystem,
                           directions: dict[str, int]) -> dict[str, Any]:
    payload = json.loads(path.read_text())
    unknown = set(payload["books"]) - set(system.contracts)
    missing = set(system.contracts) - set(payload["books"])
    if unknown or missing:
        raise ValueError(f"Vike depth contracts differ from the relation system: "
                         f"unknown={sorted(unknown)}, missing={sorted(missing)}")
    as_of_values = []
    level_counts = {}
    maximum_rebate_rate = ECONOMICS_FEE_RATE * (1 - MAXIMUM_TAKER_REBATE)
    books_by_fee: dict[float, dict[str, DepthBook]] = {
        0: {}, ECONOMICS_FEE_RATE: {}, maximum_rebate_rate: {},
    }
    for contract, book in payload["books"].items():
        rows = book["rows"]
        if not rows:
            raise ValueError(f"Vike depth book for {contract} is empty")
        as_of = {int(row["as_of_ts"]) for row in rows}
        if len(as_of) != 1:
            raise ValueError(f"Vike depth book for {contract} mixes snapshot times")
        as_of_values.extend(as_of)
        bids = tuple(Level(float(row["price"]), float(row["size"]))
                     for row in rows if row["side"] == "bid")
        asks = tuple(Level(float(row["price"]), float(row["size"]))
                     for row in rows if row["side"] == "ask")
        level_counts[contract] = {"bids": len(bids), "asks": len(asks)}
        for fee_rate in books_by_fee:
            books_by_fee[fee_rate][contract] = DepthBook(bids, asks, fee_rate)
    requested = int(payload["requested_ts"])
    return {
        "requested_timestamp": requested,
        "maximum_age_ms": requested - min(as_of_values),
        "snapshot_skew_ms": max(as_of_values) - min(as_of_values),
        "level_counts": level_counts,
        "gross": optimize_depth(system, books_by_fee[0], directions=directions).to_dict(),
        "with_documented_5pct_taker_fees": optimize_depth(
            system, books_by_fee[ECONOMICS_FEE_RATE], directions=directions
        ).to_dict(),
        "with_maximum_taker_rebate": optimize_depth(
            system, books_by_fee[maximum_rebate_rate], directions=directions
        ).to_dict(),
    }


def fed_experiment(event_path: Path, candidate_path: Path,
                   depth_path: Path | None = None) -> dict[str, Any]:
    events = json.loads(event_path.read_text())
    event = next(value for value in events if value["event_id"] == FED_EVENT_ID)
    candidate = json.loads(candidate_path.read_text())
    observation = candidate["observations"][0]
    labels = {market["condition_id"]: market.get("group_item_title") or market["question"]
              for market in event["markets"]}
    contracts = tuple(leg["condition_id"] for leg in observation["legs"])
    system = RelationSystem(contracts)
    system.exact_one(contracts, "exactly one Federal Reserve decision bucket")

    gross_quotes = {}
    fee_quotes = {}
    gross_books = {}
    fee_books = {}
    for leg in observation["legs"]:
        contract = leg["condition_id"]
        yes = leg["yes"]
        gross_quotes[contract] = Quote(yes["best_bid"], yes["best_ask"],
                                       yes["bid_size"], yes["ask_size"])
        fee_quotes[contract] = Quote(yes["best_bid"], yes["best_ask"],
                                     yes["bid_size"], yes["ask_size"], ECONOMICS_FEE_RATE)
        levels = {
            "bids": (Level(yes["best_bid"], yes["bid_size"]),),
            "asks": (Level(yes["best_ask"], yes["ask_size"]),),
        }
        gross_books[contract] = DepthBook(**levels)
        fee_books[contract] = DepthBook(**levels, fee_rate=ECONOMICS_FEE_RATE)

    gross = optimize_best_quotes(system, gross_quotes)
    directions = {contract: (1 if position > 0 else -1 if position < 0 else 0)
                  for contract, position in gross.positions.items()}
    unit_with_fees = evaluate_portfolio(system, gross.positions, fee_quotes)
    maximum_rebate_quotes = {
        contract: Quote(quote.bid, quote.ask, quote.bid_size, quote.ask_size,
                        ECONOMICS_FEE_RATE * (1 - MAXIMUM_TAKER_REBATE))
        for contract, quote in gross_quotes.items()
    }
    unit_with_maximum_rebate = evaluate_portfolio(
        system, gross.positions, maximum_rebate_quotes
    )
    fee_curve = sum(quote.bid * (1 - quote.bid) for quote in gross_quotes.values())
    break_even_fee_rate = gross.guaranteed_profit / fee_curve
    gross_depth = optimize_depth(system, gross_books, directions=directions)
    fee_depth = optimize_depth(system, fee_books, directions=directions)
    result = {
        "event_id": FED_EVENT_ID,
        "title": event["title"],
        "timestamp": observation["timestamp"],
        "labels": labels,
        "relation_confidence": "venue-confirmed exhaustive partition",
        "contracts": list(contracts),
        "admissible_states": system.state_dicts(),
        "quote_age_ms": observation["max_age_ms"],
        "snapshot_skew_ms": observation["snapshot_skew_ms"],
        "gross_best_quote": gross.to_dict(),
        "same_unit_portfolio_with_documented_5pct_taker_fees": unit_with_fees.to_dict(),
        "same_unit_portfolio_with_maximum_taker_rebate": unit_with_maximum_rebate.to_dict(),
        "top_level_depth_gross": gross_depth.to_dict(),
        "top_level_depth_with_documented_5pct_taker_fees": fee_depth.to_dict(),
        "fee_rate": ECONOMICS_FEE_RATE,
        "fee_verification": {
            "formula": "shares * fee_rate * price * (1 - price)",
            "fee_precision_usdc": 0.00001,
            "taker_only": True,
            "break_even_fee_rate_for_unit_basket": break_even_fee_rate,
            "maximum_taker_rebate": MAXIMUM_TAKER_REBATE,
            "maximum_rebate_effective_fee_rate": (
                ECONOMICS_FEE_RATE * (1 - MAXIMUM_TAKER_REBATE)
            ),
            "source": "Polymarket fee docs and Gamma feeSchedule for all five markets",
        },
        "depth_limitation": "saved candidate retains only the best level; deeper Vike levels are not included",
    }
    if depth_path:
        result["vike_depth_25"] = _vike_depth_experiment(depth_path, system, directions)
        result["depth_limitation"] = (
            "Vike's as-of endpoint returned at most 25 levels per side; this is deeper than the "
            "saved candidate but can still truncate displayed depth"
        )
    return result


def conservative_midterm_system() -> RelationSystem:
    system = RelationSystem(tuple(LIVE_GRAPH))
    system.implication("rep_sweep", "rep_senate", "Republican sweep implies Republican Senate")
    system.at_most_one(("rep_sweep", "dem_house"),
                       "Republican sweep and Democratic House are mutually exclusive")
    return system


def conjunction_midterm_system() -> RelationSystem:
    system = conservative_midterm_system()
    # This reverse implication requires the additional assumption that not-Democratic
    # House means Republican House. It is reported as a hypothesis, not certified.
    system.add_leq({"rep_senate": 1, "dem_house": -1, "rep_sweep": -1}, 0,
                   "Republican Senate and non-Democratic House imply Republican sweep")
    return system


def _side(levels: list[dict[str, str]]) -> dict[Decimal, Decimal]:
    return {Decimal(level["price"]): Decimal(level["size"])
            for level in levels if Decimal(level["size"]) > 0}


def _apply_live_payload(payload: Any, books: dict[str, dict[str, dict[Decimal, Decimal]]],
                        wanted_assets: set[str]) -> tuple[bool, int | None]:
    events = payload if isinstance(payload, list) else [payload]
    touched = False
    timestamp = None
    for event in events:
        if not isinstance(event, dict):
            continue
        if event.get("timestamp") is not None:
            timestamp = max(timestamp or 0, int(event["timestamp"]))
        if event.get("event_type") == "book":
            asset = str(event.get("asset_id"))
            if asset in wanted_assets:
                books[asset] = {"bids": _side(event.get("bids", [])),
                                "asks": _side(event.get("asks", []))}
                touched = True
        elif event.get("event_type") == "price_change":
            for change in event.get("price_changes", []):
                asset = str(change.get("asset_id"))
                if asset not in wanted_assets or asset not in books:
                    continue
                side_name = "bids" if change["side"] == "BUY" else "asks"
                price, size = Decimal(change["price"]), Decimal(change["size"])
                if size:
                    books[asset][side_name][price] = size
                else:
                    books[asset][side_name].pop(price, None)
                touched = True
    return touched, timestamp


def _quotes(books: dict[str, dict[str, dict[Decimal, Decimal]]], fee_rate: float) -> dict[str, Quote] | None:
    result = {}
    for contract, metadata in LIVE_GRAPH.items():
        asset = metadata["yes_asset_id"]
        if asset not in books or not books[asset]["bids"] or not books[asset]["asks"]:
            return None
        bid = max(books[asset]["bids"])
        ask = min(books[asset]["asks"])
        result[contract] = Quote(float(bid), float(ask),
                                 float(books[asset]["bids"][bid]),
                                 float(books[asset]["asks"][ask]), fee_rate)
    return result


def _window_summary(observations: list[dict[str, Any]], field: str) -> dict[str, Any]:
    windows = []
    start = best = None
    for observation in observations:
        profit = observation[field]["guaranteed_profit"]
        if profit > 1e-8:
            if start is None:
                start = observation
                best = observation
            elif profit > best[field]["guaranteed_profit"]:
                best = observation
        elif start is not None:
            windows.append({
                "start_received_ns": start["received_ns"],
                "end_received_ns": observation["received_ns"],
                "duration_ms": (observation["received_ns"] - start["received_ns"]) / 1e6,
                "best_profit_per_unit": best[field]["guaranteed_profit"],
                "best_positions": best[field]["positions"],
            })
            start = best = None
    if start is not None:
        end = observations[-1]
        windows.append({
            "start_received_ns": start["received_ns"],
            "end_received_ns": None,
            "observed_duration_ms": (end["received_ns"] - start["received_ns"]) / 1e6,
            "best_profit_per_unit": best[field]["guaranteed_profit"],
            "best_positions": best[field]["positions"],
            "right_censored": True,
        })
    return {
        "count": len(windows),
        "windows": windows,
        "positive_observations": sum(value[field]["guaranteed_profit"] > 1e-8
                                     for value in observations),
    }


def live_experiment(frames_path: Path) -> dict[str, Any]:
    conservative = conservative_midterm_system()
    conjunction = conjunction_midterm_system()
    wanted_assets = {value["yes_asset_id"] for value in LIVE_GRAPH.values()}
    books: dict[str, dict[str, dict[Decimal, Decimal]]] = {}
    observations = []
    event_counts: Counter[str] = Counter()
    with gzip.open(frames_path, "rt") as handle:
        for line in handle:
            frame = json.loads(line)
            payload = frame["payload"]
            for event in payload if isinstance(payload, list) else [payload]:
                if isinstance(event, dict):
                    event_counts[event.get("event_type", "unknown")] += 1
            touched, timestamp = _apply_live_payload(payload, books, wanted_assets)
            if not touched:
                continue
            gross_quotes = _quotes(books, 0)
            fee_quotes = _quotes(books, POLITICS_FEE_RATE)
            if gross_quotes is None or fee_quotes is None:
                continue
            observations.append({
                "received_ns": int(frame["received_ns"]),
                "received_at_utc": frame["received_at_utc"],
                "source_timestamp": timestamp,
                "quotes": {contract: {
                    "bid": quote.bid, "ask": quote.ask,
                    "bid_size": quote.bid_size, "ask_size": quote.ask_size,
                } for contract, quote in gross_quotes.items()},
                "conservative_gross": optimize_best_quotes(conservative, gross_quotes).to_dict(),
                "conservative_with_fees": optimize_best_quotes(conservative, fee_quotes).to_dict(),
                "conjunction_hypothesis_gross": optimize_best_quotes(conjunction, gross_quotes).to_dict(),
                "conjunction_hypothesis_with_fees": optimize_best_quotes(conjunction, fee_quotes).to_dict(),
            })
    if not observations:
        raise ValueError("no complete graph observations reconstructed")
    fields = ("conservative_gross", "conservative_with_fees",
              "conjunction_hypothesis_gross", "conjunction_hypothesis_with_fees")
    best = {field: max(observations, key=lambda value: value[field]["guaranteed_profit"])[field]
            for field in fields}
    return {
        "contracts": LIVE_GRAPH,
        "fee_rate": POLITICS_FEE_RATE,
        "event_counts": dict(event_counts),
        "evaluation_count": len(observations),
        "first_received_at_utc": observations[0]["received_at_utc"],
        "last_received_at_utc": observations[-1]["received_at_utc"],
        "conservative_relations": [value.label for value in conservative.constraints],
        "conservative_admissible_states": conservative.state_dicts(),
        "conjunction_hypothesis_relations": [value.label for value in conjunction.constraints],
        "conjunction_hypothesis_states": conjunction.state_dicts(),
        "best_results": best,
        "windows": {field: _window_summary(observations, field) for field in fields},
        "observations": observations,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fed-events", type=Path, required=True)
    parser.add_argument("--fed-candidate", type=Path, required=True)
    parser.add_argument("--fed-depth", type=Path,
                        help="optional ignored Vike as-of depth response for the Fed timestamp")
    parser.add_argument("--live-frames", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = {
        "paper_replication_scope": {
            "method": "enumerated feasible binary payoff vectors plus best-quote and depth LPs",
            "limitations": [
                "prototype is limited to components of at most 20 contracts",
                "no cutting-plane integer oracle or five-leg MILP is implemented",
                "the optional Vike as-of response is capped at 25 levels per side",
                "the 5% historical fee is supported by current closed-market metadata and an "
                "earlier changelog rollout, not a decoded per-fill fee receipt",
                "the maximum taker-rebate case uses the current account-tier table as a sensitivity",
                "live experiment is a bounded previously captured feed sample and places no orders",
            ],
        },
        "historical_fed_partition": fed_experiment(
            args.fed_events, args.fed_candidate, args.fed_depth
        ),
        "live_midterm_graph": live_experiment(args.live_frames),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "historical_fed_partition": {
            key: value for key, value in result["historical_fed_partition"].items()
            if key in ("gross_best_quote", "same_unit_portfolio_with_documented_5pct_taker_fees",
                       "same_unit_portfolio_with_maximum_taker_rebate",
                       "top_level_depth_gross", "top_level_depth_with_documented_5pct_taker_fees",
                       "vike_depth_25")
        },
        "live_midterm_graph": {
            "evaluation_count": result["live_midterm_graph"]["evaluation_count"],
            "best_results": result["live_midterm_graph"]["best_results"],
            "window_counts": {key: value["count"]
                              for key, value in result["live_midterm_graph"]["windows"].items()},
        },
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
