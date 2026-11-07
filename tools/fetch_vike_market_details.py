#!/usr/bin/env python3
"""Resolve condition IDs in a Vike Parquet file through the Vike MCP API."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any

import pyarrow.parquet as pq
import requests


ENDPOINT = "https://data.vike.io/mcp"


def conditions(path: Path) -> list[str]:
    result: set[str] = set()
    parquet = pq.ParquetFile(path)
    for batch in parquet.iter_batches(columns=["condition_id"], batch_size=262_144):
        result.update(value for value in batch.column(0).to_pylist() if value)
    return sorted(result)


def payload(response: requests.Response) -> dict[str, Any]:
    response.raise_for_status()
    body = response.text
    if body.startswith("event:") or "\ndata: " in body:
        body = next(line[6:] for line in body.splitlines() if line.startswith("data: "))
    return json.loads(body)


def content(result: dict[str, Any]) -> Any:
    if "error" in result:
        return {"mcp_error": result["error"]}
    blocks = result.get("result", {}).get("content", [])
    texts = [block["text"] for block in blocks if block.get("type") == "text"]
    if len(texts) == 1:
        try:
            return json.loads(texts[0])
        except json.JSONDecodeError:
            return texts[0]
    return texts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    key = os.environ.get("VIKE_API_KEY")
    if not key:
        parser.error("VIKE_API_KEY is not configured")

    records = []
    with requests.Session() as session:
        session.headers.update({
            "X-API-KEY": key,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        })
        for index, condition_id in enumerate(conditions(args.input), start=1):
            request = {
                "jsonrpc": "2.0",
                "id": index,
                "method": "tools/call",
                "params": {
                    "name": "polymarket_market_detail",
                    "arguments": {"condition_id": condition_id},
                },
            }
            try:
                response = session.post(ENDPOINT, json=request, timeout=60)
                detail = content(payload(response))
            except (requests.RequestException, json.JSONDecodeError, StopIteration) as error:
                detail = {"request_error": str(error)}
            records.append({"condition_id": condition_id, "detail": detail})
            if isinstance(detail, dict):
                title = detail.get("question") or detail.get("title") or detail.get("market", {}).get("question")
            else:
                title = None
            print(f"{index}: {condition_id} {title or '[no title returned]'}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
