#!/usr/bin/env python3
"""Probe Vike coverage for structured Polymarket events from Gamma metadata."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
from typing import Any

import requests


ENDPOINT = "https://data.vike.io/mcp"


def json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if not value:
        return []
    parsed = json.loads(value)
    if not isinstance(parsed, list):
        raise ValueError("expected a JSON array")
    return parsed


def parse_response(response: requests.Response) -> Any:
    response.raise_for_status()
    body = response.text
    if body.startswith("event:") or "\ndata: " in body:
        body = next(line[6:] for line in body.splitlines() if line.startswith("data: "))
    envelope = json.loads(body)
    if "error" in envelope:
        return {"mcp_error": envelope["error"]}
    blocks = envelope.get("result", {}).get("content", [])
    texts = [block["text"] for block in blocks if block.get("type") == "text"]
    if len(texts) != 1:
        return texts
    try:
        return json.loads(texts[0])
    except json.JSONDecodeError:
        return texts[0]


def token_stats(token_id: str, key: str) -> dict[str, Any]:
    request = {
        "jsonrpc": "2.0",
        "id": token_id[-12:],
        "method": "tools/call",
        "params": {
            "name": "polymarket_market_stats",
            "arguments": {"token_id": token_id},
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
    if isinstance(value, list) and value:
        return value[0]
    if isinstance(value, dict):
        return value
    return {"unexpected_response": value}


def market_volume(market: dict[str, Any]) -> float:
    value = market.get("volumeNum", market.get("volume", 0))
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def compact_market(market: dict[str, Any]) -> dict[str, Any]:
    outcomes = [str(value) for value in json_list(market.get("outcomes"))]
    tokens = [str(value) for value in json_list(market.get("clobTokenIds"))]
    return {
        "condition_id": market.get("conditionId"),
        "question": market.get("question"),
        "description": market.get("description"),
        "slug": market.get("slug"),
        "outcomes": outcomes,
        "token_ids": tokens,
        "outcome_tokens": [
            {"outcome": outcomes[index] if index < len(outcomes) else None, "token_id": token}
            for index, token in enumerate(tokens)
        ],
        "start_date": market.get("startDate") or market.get("startDateIso"),
        "end_date": market.get("endDate") or market.get("endDateIso"),
        "closed": market.get("closed"),
        "neg_risk": market.get("negRisk"),
        "neg_risk_other": market.get("negRiskOther"),
        "group_item_title": market.get("groupItemTitle"),
        "group_item_threshold": market.get("groupItemThreshold"),
        "sports_market_type": market.get("sportsMarketType"),
        "game_id": market.get("gameId"),
        "resolution_source": market.get("resolutionSource"),
        "resolution_mechanism": market.get("resolutionMechanism"),
        "fees_enabled": market.get("feesEnabled"),
        "fee_type": market.get("feeType"),
        "taker_base_fee": market.get("takerBaseFee"),
        "maker_base_fee": market.get("makerBaseFee"),
        "volume": market_volume(market),
    }


def summarize_event(event: dict[str, Any], markets: list[dict[str, Any]]) -> dict[str, Any]:
    tokens = [token for market in markets for token in market["outcome_tokens"]]
    recorded_tokens = [token for token in tokens if int(token.get("stats", {}).get("total_events") or 0) > 0]
    recorded_conditions = [
        market for market in markets
        if any(int(token.get("stats", {}).get("total_events") or 0) > 0
               for token in market["outcome_tokens"])
    ]
    intervals = [
        (int(token["stats"]["first_ms"]), int(token["stats"]["last_ms"]))
        for token in recorded_tokens
        if token.get("stats", {}).get("first_ms") is not None
        and token.get("stats", {}).get("last_ms") is not None
    ]
    overlap_start = max((start for start, _ in intervals), default=None)
    overlap_end = min((end for _, end in intervals), default=None)
    common_overlap_ms = (max(0, overlap_end - overlap_start)
                         if overlap_start is not None and overlap_end is not None else None)
    return {
        "event_id": str(event.get("id")),
        "title": event.get("title"),
        "slug": event.get("slug"),
        "description": event.get("description"),
        "start_date": event.get("startDate") or event.get("startTime"),
        "end_date": event.get("endDate"),
        "closed": event.get("closed"),
        "neg_risk": event.get("negRisk"),
        "enable_neg_risk": event.get("enableNegRisk"),
        "neg_risk_augmented": event.get("negRiskAugmented"),
        "resolution_source": event.get("resolutionSource"),
        "series_slug": event.get("seriesSlug"),
        "tags": [tag.get("label") for tag in event.get("tags", []) if tag.get("label")],
        "event_market_count": len(event.get("markets", [])),
        "probed_market_count": len(markets),
        "probed_token_count": len(tokens),
        "recorded_market_count": len(recorded_conditions),
        "recorded_token_count": len(recorded_tokens),
        "first_recorded_ms": min((start for start, _ in intervals), default=None),
        "last_recorded_ms": max((end for _, end in intervals), default=None),
        "common_overlap_start_ms": overlap_start,
        "common_overlap_end_ms": overlap_end,
        "common_overlap_ms": common_overlap_ms,
        "total_recorded_events": sum(int(token.get("stats", {}).get("total_events") or 0)
                                     for token in recorded_tokens),
        "total_recorded_snapshots": sum(int(token.get("stats", {}).get("snapshots") or 0)
                                        for token in recorded_tokens),
        "total_recorded_trades": sum(int(token.get("stats", {}).get("trades") or 0)
                                     for token in recorded_tokens),
        "market_type_counts": dict(Counter(
            market.get("sports_market_type") or "untyped" for market in markets
        )),
        "markets": markets,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gamma-events", type=Path, required=True)
    parser.add_argument("--event-id", action="append", required=True)
    parser.add_argument("--max-markets", type=int, help="probe only the highest-volume markets per event")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    key = os.environ.get("VIKE_API_KEY")
    if not key:
        parser.error("VIKE_API_KEY is not configured")

    wanted = set(args.event_id)
    source = json.loads(args.gamma_events.read_text())
    selected = [event for event in source if str(event.get("id")) in wanted]
    missing = sorted(wanted - {str(event.get("id")) for event in selected})
    if missing:
        parser.error(f"event IDs absent from Gamma file: {', '.join(missing)}")

    output = []
    for event in selected:
        raw_markets = sorted(event.get("markets", []), key=market_volume, reverse=True)
        if args.max_markets is not None:
            raw_markets = raw_markets[:args.max_markets]
        markets = [compact_market(market) for market in raw_markets]
        jobs = {
            token["token_id"]: token
            for market in markets
            for token in market["outcome_tokens"]
            if token.get("token_id")
        }
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = {executor.submit(token_stats, token_id, key): token_id for token_id in jobs}
            for future in as_completed(futures):
                token_id = futures[future]
                try:
                    jobs[token_id]["stats"] = future.result()
                except (requests.RequestException, ValueError, json.JSONDecodeError) as error:
                    jobs[token_id]["stats"] = {"request_error": str(error)}
        summary = summarize_event(event, markets)
        output.append(summary)
        print(
            f"{summary['event_id']} {summary['title']}: "
            f"{summary['recorded_market_count']}/{summary['probed_market_count']} markets, "
            f"{summary['recorded_token_count']}/{summary['probed_token_count']} tokens, "
            f"events={summary['total_recorded_events']:,}, overlap_ms={summary['common_overlap_ms']}"
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
