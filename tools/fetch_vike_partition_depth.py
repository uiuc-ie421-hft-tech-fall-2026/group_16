#!/usr/bin/env python3
"""Fetch Vike as-of depth for each YES leg in a saved partition observation."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import requests

from vike_other_event_probe import parse_response


ENDPOINT = "https://data.vike.io/mcp"


def fetch(token_id: str, timestamp: int, depth: int, api_key: str) -> list[dict[str, Any]]:
    request = {
        "jsonrpc": "2.0",
        "id": f"{token_id[-8:]}-{timestamp}",
        "method": "tools/call",
        "params": {
            "name": "polymarket_orderbook",
            "arguments": {"token_id": token_id, "ts": timestamp, "depth": depth},
        },
    }
    response = requests.post(
        ENDPOINT,
        headers={
            "X-API-KEY": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        json=request,
        timeout=60,
    )
    rows = parse_response(response)
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"Vike returned no depth rows for token {token_id}")
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True,
                        help="saved vike_partition_scan.py result")
    parser.add_argument("--observation", type=int, default=0)
    parser.add_argument("--depth", type=int, default=25)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.depth <= 0:
        parser.error("--depth must be positive")
    api_key = os.environ.get("VIKE_API_KEY")
    if not api_key:
        parser.error("VIKE_API_KEY is not configured")

    candidate = json.loads(args.candidate.read_text())
    try:
        observation = candidate["observations"][args.observation]
    except (KeyError, IndexError) as error:
        parser.error(f"candidate observation is unavailable: {error}")
    timestamp = int(observation["timestamp"])
    books = {}
    for leg in observation["legs"]:
        condition_id = str(leg["condition_id"])
        token_id = str(leg["yes"]["token_id"])
        books[condition_id] = {
            "token_id": token_id,
            "rows": fetch(token_id, timestamp, args.depth, api_key),
        }

    result = {
        "requested_ts": timestamp,
        "requested_depth": args.depth,
        "books": books,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "requested_ts": timestamp,
        "requested_depth": args.depth,
        "contracts": len(books),
        "rows": {contract: len(book["rows"]) for contract, book in books.items()},
        "output": str(args.output),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
