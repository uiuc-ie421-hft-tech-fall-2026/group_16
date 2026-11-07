#!/usr/bin/env python3
"""Scan an exhaustive binary-market partition using Vike as-of snapshots."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
from typing import Any

import requests

from vike_other_event_probe import parse_response


ENDPOINT = "https://data.vike.io/mcp"


def snapshot(token_id: str, timestamp: int, key: str) -> dict[str, Any]:
    request = {
        "jsonrpc": "2.0",
        "id": f"{token_id[-8:]}-{timestamp}",
        "method": "tools/call",
        "params": {
            "name": "polymarket_orderbook",
            "arguments": {"token_id": token_id, "ts": timestamp, "depth": 5},
        },
    }
    response = requests.post(
        ENDPOINT,
        headers={
            "X-API-KEY": key,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        json=request,
        timeout=60,
    )
    value = parse_response(response)
    if not isinstance(value, list) or not value:
        return {"token_id": token_id, "rows": value, "available": False}
    asks = [row for row in value if row.get("side") == "ask"]
    bids = [row for row in value if row.get("side") == "bid"]
    best_ask = min(asks, key=lambda row: float(row["price"])) if asks else None
    best_bid = max(bids, key=lambda row: float(row["price"])) if bids else None
    as_of = max(int(row["as_of_ts"]) for row in value)
    return {
        "token_id": token_id,
        "available": best_ask is not None and best_bid is not None,
        "as_of_ts": as_of,
        "age_ms": timestamp - as_of,
        "best_ask": float(best_ask["price"]) if best_ask else None,
        "ask_size": float(best_ask["size"]) if best_ask else None,
        "best_bid": float(best_bid["price"]) if best_bid else None,
        "bid_size": float(best_bid["size"]) if best_bid else None,
    }


def evaluate(markets: list[dict[str, Any]], books: dict[str, dict[str, Any]],
             timestamp: int, max_age_ms: int) -> dict[str, Any]:
    legs = []
    for market in markets:
        outcomes = {token["outcome"].lower(): token["token_id"]
                    for token in market["outcome_tokens"] if token.get("outcome")}
        yes_token, no_token = outcomes.get("yes"), outcomes.get("no")
        if not yes_token or not no_token:
            raise ValueError(f"condition {market['condition_id']} is not Yes/No")
        legs.append({
            "condition_id": market["condition_id"],
            "label": market.get("group_item_title") or market.get("question"),
            "yes": books[yes_token],
            "no": books[no_token],
        })
    selected = [leg[outcome] for leg in legs for outcome in ("yes", "no")]
    available = all(book.get("available") for book in selected)
    ages = [book.get("age_ms") for book in selected if book.get("age_ms") is not None]
    as_of = [book.get("as_of_ts") for book in selected if book.get("as_of_ts") is not None]
    valid = (available and len(ages) == len(selected)
             and all(0 <= age <= max_age_ms for age in ages)
             and max(as_of) - min(as_of) <= max_age_ms)
    yes_asks = [leg["yes"].get("best_ask") for leg in legs]
    no_asks = [leg["no"].get("best_ask") for leg in legs]
    yes_sizes = [leg["yes"].get("ask_size") for leg in legs]
    no_sizes = [leg["no"].get("ask_size") for leg in legs]
    n = len(legs)
    return {
        "timestamp": timestamp,
        "valid": valid,
        "available": available,
        "max_age_ms": max(ages) if ages else None,
        "snapshot_skew_ms": max(as_of) - min(as_of) if as_of else None,
        "yes_partition_cost": sum(yes_asks) if all(value is not None for value in yes_asks) else None,
        "yes_gross_edge": (1 - sum(yes_asks) if all(value is not None for value in yes_asks) else None),
        "yes_max_shares": min(yes_sizes) if all(value is not None for value in yes_sizes) else None,
        "no_partition_cost": sum(no_asks) if all(value is not None for value in no_asks) else None,
        "no_gross_edge": ((n - 1) - sum(no_asks) if all(value is not None for value in no_asks) else None),
        "no_max_shares": min(no_sizes) if all(value is not None for value in no_sizes) else None,
        "legs": legs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event-probe", type=Path, required=True)
    parser.add_argument("--event-id", required=True)
    parser.add_argument("--samples", type=int, default=48)
    parser.add_argument("--timestamp-ms", type=int,
                        help="probe one exact timestamp instead of an evenly spaced scan")
    parser.add_argument("--max-age-ms", type=int, default=60_000)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    key = os.environ.get("VIKE_API_KEY")
    if not key:
        parser.error("VIKE_API_KEY is not configured")

    events = json.loads(args.event_probe.read_text())
    event = next((value for value in events if value["event_id"] == args.event_id), None)
    if not event:
        parser.error("event ID is absent from probe file")
    markets = [
        market for market in event["markets"]
        if len(market["outcome_tokens"]) == 2
        and all(int(token.get("stats", {}).get("total_events") or 0) > 0
                for token in market["outcome_tokens"])
    ]
    if len(markets) < 2:
        parser.error("fewer than two fully recorded binary markets")
    start = max(int(token["stats"]["first_ms"])
                for market in markets for token in market["outcome_tokens"])
    end = min(int(token["stats"]["last_ms"])
              for market in markets for token in market["outcome_tokens"])
    if end <= start:
        parser.error("markets have no common recorded interval")
    if args.timestamp_ms is not None:
        if not start <= args.timestamp_ms <= end:
            parser.error("--timestamp-ms is outside the common recorded interval")
        timestamps = [args.timestamp_ms]
    else:
        timestamps = ([start] if args.samples == 1 else
                      [start + (end - start) * index // (args.samples - 1)
                       for index in range(args.samples)])
    token_ids = [token["token_id"] for market in markets for token in market["outcome_tokens"]]

    jobs = {}
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        for timestamp in timestamps:
            for token_id in token_ids:
                jobs[executor.submit(snapshot, token_id, timestamp, key)] = (timestamp, token_id)
        books: dict[tuple[int, str], dict[str, Any]] = {}
        for future in as_completed(jobs):
            timestamp, token_id = jobs[future]
            try:
                books[(timestamp, token_id)] = future.result()
            except (requests.RequestException, ValueError, json.JSONDecodeError) as error:
                books[(timestamp, token_id)] = {
                    "token_id": token_id, "available": False, "request_error": str(error)
                }

    observations = [
        evaluate(markets, {token_id: books[(timestamp, token_id)] for token_id in token_ids},
                 timestamp, args.max_age_ms)
        for timestamp in timestamps
    ]
    valid = [item for item in observations if item["valid"]]
    result = {
        "event_id": event["event_id"],
        "title": event["title"],
        "relationship_assumption": "exactly one Yes outcome pays 1",
        "candidate_semantics": (
            "valid means all nearest as-of snapshots passed availability, age, and skew checks; "
            "event-tape gap validation is still required before counting executable arbitrage"
        ),
        "fee_types": sorted({str(market.get("fee_type")) for market in markets}),
        "market_count": len(markets),
        "token_count": len(token_ids),
        "scan_start_ms": start,
        "scan_end_ms": end,
        "samples": len(observations),
        "valid_samples": len(valid),
        "positive_yes_edges": sum(item["yes_gross_edge"] > 0 for item in valid),
        "positive_no_edges": sum(item["no_gross_edge"] > 0 for item in valid),
        "best_yes_gross_edge": max((item["yes_gross_edge"] for item in valid), default=None),
        "best_no_gross_edge": max((item["no_gross_edge"] for item in valid), default=None),
        "observations": observations,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: result[key] for key in result if key != "observations"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
