"""Read-only batch-capacity and REST-versus-WebSocket freshness experiments."""

import argparse
import asyncio
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import threading
import time

import httpx
import requests
import websocket

import benchmark_orderbook as bench


def write_csv(path, rows):
    if not rows:
        path.write_text("")
        return
    fields = sorted({key for row in rows for key in row})
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def discover(output, count):
    records, metadata, seen = [], [], set()
    with requests.Session() as session:
        for offset in range(0, 1000, 100):
            markets = bench.app.get_json(session, f"{bench.app.GAMMA}/markets", active="true", closed="false",
                                         limit=100, offset=offset, order="volume24hr", ascending="false")
            for market in markets:
                if not market.get("enableOrderBook") or market.get("acceptingOrders") is False or market.get("closed"):
                    continue
                try:
                    pairs = bench.app.outcome_ids(market)
                except ValueError:
                    continue
                metadata.append(market)
                for label, asset in pairs:
                    if asset not in seen:
                        seen.add(asset)
                        records.append({"asset_id": asset, "question": market["question"], "outcome": label,
                                        "volume24hr": market.get("volume24hr", ""), "version": market.get("version")})
                if len(records) >= count:
                    records = records[:count]
                    break
            if len(records) >= count or len(markets) < 100:
                break
    if len(records) < count:
        raise ValueError(f"Only found {len(records)} distinct active outcomes; requested {count}")
    write_csv(output / "manifest.csv", records)
    (output / "markets.json").write_text(json.dumps(metadata, indent=2))
    print(f"Saved {len(records)} outcomes from {len(metadata)} markets: {output / 'manifest.csv'}", flush=True)


def read_manifest(path):
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


async def capacity(output, manifest, sizes, seconds):
    records = read_manifest(manifest)
    assets = [record["asset_id"] for record in records]
    if len(assets) < max(sizes) or len(set(assets)) != len(assets):
        raise ValueError("Manifest must have enough distinct outcome IDs")
    write_csv(output / "manifest.csv", records)
    budget = bench.RequestBudget(limit=50)
    summaries, rows, signatures = [], [], {}
    # The installed Brotli decoder failed on a large response during the first
    # capacity run. Negotiate supported gzip instead; retain TLS verification.
    async with httpx.AsyncClient(timeout=10, limits=httpx.Limits(max_connections=16),
                                 headers={"Accept-Encoding": "gzip"}, trust_env=True) as client:
        with gzip.open(output / "batches.jsonl.gz", "wt", compresslevel=1) as archive:
            for size in sizes:
                print(f"Testing {size} distinct books per batch at 5 requests/s for {seconds:g}s...", flush=True)
                summary, measurements = await bench.run_stage(
                    client, assets[:size], 5, seconds, budget, archive, signatures, batch=True)
                summaries.append(summary)
                for row in measurements:
                    row["batch_size"] = size
                    rows.append({key: value for key, value in row.items() if key != "book_measurements"})
                (output / "summary.json").write_text(json.dumps(summaries, indent=2))
                write_csv(output / "requests.csv", rows)
                print(json.dumps({key: value for key, value in summary.items() if key != "per_asset"}), flush=True)
                if summary["stop_reason"]:
                    break


def canonical(sides):
    """Stable across wire ordering and equivalent decimal representations."""
    value = []
    for side in ("bids", "asks"):
        value.append([(str(price.normalize()), str(size.normalize()))
                      for price, size in sorted(sides[side].items()) if size])
    return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


def features(sides):
    if not sides["bids"] or not sides["asks"]:
        return {"two_sided": False}
    bid, ask = max(sides["bids"]), min(sides["asks"])
    bid_size, ask_size = sides["bids"][bid], sides["asks"][ask]
    total = bid_size + ask_size
    return {"two_sided": True, "best_bid": float(bid), "best_ask": float(ask),
            "bid_size": float(bid_size), "ask_size": float(ask_size),
            "spread": float(ask - bid), "midpoint": float((bid + ask) / 2),
            "imbalance": float((bid_size - ask_size) / total),
            "microprice": float((ask * bid_size + bid * ask_size) / total), "crossed": bid > ask}


def distribution(values):
    values = list(values)
    if not values:
        return {"count": 0, "min": None, "p50": None, "p95": None, "p99": None, "max": None}
    return {
        "count": len(values),
        "min": min(values),
        "p50": bench.percentile(values, .5),
        "p95": bench.percentile(values, .95),
        "p99": bench.percentile(values, .99),
        "max": max(values),
    }


def source_to_receive_latency(frames, event_type="price_change"):
    """Measure server timestamp to local UTC receipt; requires synchronized clocks."""
    values = []
    for frame in frames:
        received = frame.get("received_at_utc")
        if not received:
            continue
        received_ms = datetime.fromisoformat(received).timestamp() * 1000
        payload = frame.get("payload")
        events = payload if isinstance(payload, list) else [payload]
        for event in events:
            if not isinstance(event, dict) or event.get("event_type") != event_type:
                continue
            try:
                values.append(received_ms - float(event["timestamp"]))
            except (KeyError, TypeError, ValueError):
                continue
    result = distribution(values)
    result["negative"] = sum(value < 0 for value in values)
    return result


def sides_from_raw(raw):
    return {side: {level.price: level.size for level in bench.app.parse_levels(raw[side])}
            for side in ("bids", "asks")}


def reconstruct(frames, assets):
    books, states, events = {}, [], Counter()
    for frame in frames:
        payload = frame["payload"]
        for event in payload if isinstance(payload, list) else [payload]:
            kind = event.get("event_type", "unknown")
            events[kind] += 1
            if kind == "book" and str(event.get("asset_id")) in assets:
                asset = str(event["asset_id"])
                books[asset] = sides_from_raw(event)
                states.append({"asset_id": asset, "received_ns": frame["received_ns"],
                               "server_timestamp": event.get("timestamp"), "hash": event.get("hash"),
                               "fingerprint": canonical(books[asset]), "event": "book", **features(books[asset])})
            elif kind == "price_change":
                for change in event.get("price_changes", []):
                    asset = str(change.get("asset_id"))
                    if asset not in books:
                        continue
                    if change["side"] not in ("BUY", "SELL"):
                        raise ValueError("Unexpected stream side")
                    side = "bids" if change["side"] == "BUY" else "asks"
                    price, size = Decimal(change["price"]), Decimal(change["size"])
                    if not price.is_finite() or not size.is_finite() or not 0 <= price <= 1 or size < 0:
                        raise ValueError("Invalid stream price or size")
                    if size:
                        books[asset][side][price] = size
                    else:
                        books[asset][side].pop(price, None)
                    states.append({"asset_id": asset, "received_ns": frame["received_ns"],
                                   "server_timestamp": event.get("timestamp"), "hash": change.get("hash"),
                                   "fingerprint": canonical(books[asset]), "event": "price_change", **features(books[asset])})
    return states, events


def analyze_freshness(output, rest, frames, assets, error):
    states, events = reconstruct(frames, set(assets))
    by_asset, by_content, by_hash = defaultdict(list), defaultdict(list), defaultdict(list)
    for state in states:
        by_asset[state["asset_id"]].append(state)
        by_content[(state["asset_id"], state["fingerprint"])].append(state)
        if state["hash"]:
            by_hash[(state["asset_id"], state["hash"])].append(state)
    rows, per_asset = [], []
    for sample in rest:
        for raw in sample["books"]:
            asset = str(raw["asset_id"])
            fingerprint = canonical(sides_from_raw(raw))
            same = by_content.get((asset, fingerprint), [])
            before = [state for state in by_asset[asset] if state["received_ns"] <= sample["sent_ns"]]
            during = [state for state in by_asset[asset] if sample["sent_ns"] < state["received_ns"] <= sample["received_ns"]]
            by_receive = [state for state in by_asset[asset] if state["received_ns"] <= sample["received_ns"]]
            if before and before[-1]["fingerprint"] == fingerprint:
                classification = "matches_latest_WS_at_request_start"
            elif any(state["fingerprint"] == fingerprint for state in during):
                classification = "matches_WS_state_during_request"
            elif same and any(state["received_ns"] > sample["received_ns"] for state in same):
                classification = "REST_state_also_seen_later_on_WS"
            elif same:
                classification = "matches_only_an_older_observed_WS_state"
            else:
                classification = "not_seen_in_reconstructed_WS_states"
            hashed = by_hash.get((asset, raw.get("hash")), [])
            rows.append({"asset_id": asset, "sent_ns": sample["sent_ns"], "received_ns": sample["received_ns"],
                         "http_ms": (sample["received_ns"] - sample["sent_ns"]) / 1e6,
                         "book_timestamp": raw.get("timestamp"), "book_hash": raw.get("hash"),
                         "fingerprint": fingerprint, "classification": classification,
                         "matches_any_WS_content": bool(same), "same_hash_seen_on_WS": bool(hashed),
                         "matches_latest_WS_at_response": bool(by_receive and by_receive[-1]["fingerprint"] == fingerprint),
                         "same_hash_content_consistent": any(state["fingerprint"] == fingerprint for state in hashed) if hashed else "",
                         "same_hash_has_multiple_WS_contents": len({state["fingerprint"] for state in hashed}) > 1,
                         "REST_minus_first_WS_content_ms": (sample["received_ns"] - same[0]["received_ns"]) / 1e6 if same else ""})
    for asset in assets:
        samples = [row for row in rows if row["asset_id"] == asset]
        asset_states = by_asset[asset]
        first_rest, first_ws = {}, {}
        for row in samples:
            first_rest.setdefault(row["fingerprint"], row["received_ns"])
        for state in asset_states:
            first_ws.setdefault(state["fingerprint"], state["received_ns"])
        common = first_rest.keys() & first_ws.keys()
        poll_start = min((row["sent_ns"] for row in samples), default=0)
        # Exclude initial/warmup states; their first-observation difference is
        # dominated by experiment startup rather than transport freshness.
        differences = [(first_rest[key] - first_ws[key]) / 1e6 for key in common if first_ws[key] >= poll_start]
        per_asset.append({"asset_id": asset, "REST_samples": len(samples),
                          "REST_distinct_contents": len(first_rest), "WS_distinct_contents": len(first_ws),
                          "WS_updates_after_snapshot": sum(state["event"] == "price_change" for state in asset_states),
                          "shared_distinct_contents": len(common), "new_shared_contents_for_timing": len(differences),
                          "first_observation_difference_p50_ms": bench.percentile(differences, .5),
                          "first_observation_difference_p95_ms": bench.percentile(differences, .95),
                          "classifications": dict(Counter(row["classification"] for row in samples))})
    summary = {"REST_batches": len(rest), "REST_book_samples": len(rows), "WS_frames": len(frames),
               "WS_event_counts": dict(events), "WS_reconstructed_states": len(states),
               "REST_http_ms": distribution(
                   (sample["received_ns"] - sample["sent_ns"]) / 1e6 for sample in rest),
               "WS_price_change_source_to_receive_ms": source_to_receive_latency(frames),
               "classifications": dict(Counter(row["classification"] for row in rows)),
               "matching_content_samples": sum(row["matches_any_WS_content"] for row in rows),
               "same_hash_samples": sum(row["same_hash_seen_on_WS"] for row in rows),
               "same_hash_content_mismatches": sum(row["same_hash_content_consistent"] is False for row in rows),
               "error": error, "per_asset": per_asset}
    write_csv(output / "REST_comparisons.csv", rows)
    write_csv(output / "WS_states.csv", states)
    (output / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({key: value for key, value in summary.items() if key != "per_asset"}), flush=True)
    return summary


async def freshness(output, manifest, seconds, count, rate=5):
    records = read_manifest(manifest)[:count]
    assets = [record["asset_id"] for record in records]
    write_csv(output / "manifest.csv", records)
    frames, rest = [], []
    stop, ready = threading.Event(), threading.Event()
    stream_error = []

    def receive():
        sock = None
        try:
            sock = websocket.create_connection("wss://ws-subscriptions-clob.polymarket.com/ws/market", timeout=10)
            sock.send(json.dumps({"type": "market", "assets_ids": assets}))
            last_ping, deadline = time.monotonic(), time.monotonic() + seconds + 20
            initial = set()
            with gzip.open(output / "WS_frames.jsonl.gz", "wt", compresslevel=1) as handle:
                while not stop.is_set() and time.monotonic() < deadline:
                    if time.monotonic() - last_ping >= 9:
                        sock.send("PING")
                        last_ping = time.monotonic()
                    sock.settimeout(.5)
                    try:
                        data = sock.recv()
                        received = time.monotonic_ns()
                    except websocket.WebSocketTimeoutException:
                        continue
                    if data == "PONG":
                        continue
                    if not data:
                        raise RuntimeError("WebSocket disconnected")
                    payload = json.loads(data)
                    frame = {"received_ns": received, "received_at_utc": datetime.now(timezone.utc).isoformat(), "payload": payload}
                    frames.append(frame)
                    handle.write(json.dumps(frame, separators=(",", ":")) + "\n")
                    for event in payload if isinstance(payload, list) else [payload]:
                        if event.get("event_type") == "book":
                            initial.add(str(event.get("asset_id")))
                    if set(assets) <= initial:
                        ready.set()
        except Exception as exc:
            stream_error.append(f"{type(exc).__name__}: {exc}")
            stop.set()
            ready.set()
        finally:
            if sock:
                sock.close()

    thread = threading.Thread(target=receive, daemon=True)
    thread.start()
    initialized = await asyncio.to_thread(ready.wait, 12)
    if not initialized or stream_error:
        stop.set()
        await asyncio.to_thread(thread.join, 2)
        raise RuntimeError(stream_error or "Did not receive all initial WebSocket book snapshots")
    await asyncio.sleep(1)
    budget = bench.RequestBudget(limit=500 if rate > 5 else 50)
    pending, error = set(), None
    issued = 0
    async with httpx.AsyncClient(timeout=5, headers={"Accept-Encoding": "gzip"}, trust_env=True) as client:
        async def poll():
            nonlocal error, issued
            issued += 1
            sent = time.monotonic_ns()
            try:
                response = await client.post(f"{bench.app.CLOB}/books", json=[{"token_id": asset} for asset in assets])
                received = time.monotonic_ns()
                response.raise_for_status()
                raw = response.json()
                bench.validate_batch(raw, assets)
                rest.append({"sent_ns": sent, "received_ns": received,
                             "received_at_utc": datetime.now(timezone.utc).isoformat(), "books": raw})
            except (httpx.HTTPError, ValueError, KeyError, TypeError, ArithmeticError) as exc:
                error = f"{type(exc).__name__}: {exc}"
                stop.set()
        start, due = time.monotonic(), time.monotonic()
        while due < start + seconds and not stop.is_set():
            await asyncio.sleep(max(0, due - time.monotonic()))
            if time.monotonic() >= start + seconds:
                break
            if len(pending) >= 16:
                error = "Excessive HTTP backlog"
                break
            await budget.acquire()
            task = asyncio.create_task(poll())
            pending.add(task)
            task.add_done_callback(pending.discard)
            now = time.monotonic()
            due = now + 1 / rate if now - due >= 1 / rate else due + 1 / rate
        dispatch_seconds = time.monotonic() - start
        if pending:
            await asyncio.gather(*list(pending))
        completion_seconds = time.monotonic() - start
    await asyncio.sleep(2)
    stop.set()
    await asyncio.to_thread(thread.join, 3)
    with gzip.open(output / "REST_batches.jsonl.gz", "wt", compresslevel=1) as handle:
        for sample in sorted(rest, key=lambda row: row["received_ns"]):
            handle.write(json.dumps(sample, separators=(",", ":")) + "\n")
    analyze_freshness(output, sorted(rest, key=lambda row: row["received_ns"]), frames, assets, error or (stream_error[0] if stream_error else None))
    summary_path = output / "summary.json"
    result = json.loads(summary_path.read_text())
    result.update(target_batch_hz=rate, polling_seconds=seconds,
                  issued_requests=issued, dispatch_seconds=dispatch_seconds,
                  actual_issued_hz=issued / dispatch_seconds,
                  complete_batch_hz_including_drain=len(rest) / completion_seconds)
    summary_path.write_text(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", choices=["discover", "freshness", "capacity"])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--count", type=int, default=500)
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--rate", type=float, default=5, help="Freshness probe batch Hz, up to published 50")
    parser.add_argument("--sizes", type=int, nargs="+", default=[10, 50, 100, 250, 500])
    args = parser.parse_args()
    max_count = 2000 if args.experiment == "discover" else 500
    if not 1 <= args.count <= max_count or any(not 1 <= size <= 500 for size in args.sizes):
        parser.error(f"Book count must be between 1 and {max_count}; batch sizes between 1 and 500")
    if not 1 <= args.seconds <= 120:
        parser.error("Duration must be between 1 and 120 seconds")
    if not 0 < args.rate <= 50:
        parser.error("Freshness rate must be positive and at most 50")
    if args.experiment != "discover" and not args.manifest:
        parser.error("--manifest is required for this experiment")
    args.output.mkdir(parents=True, exist_ok=False)
    if args.experiment == "discover":
        discover(args.output, args.count)
    elif args.experiment == "capacity":
        asyncio.run(capacity(args.output, args.manifest, args.sizes, args.seconds))
    else:
        asyncio.run(freshness(args.output, args.manifest, args.seconds, args.count, args.rate))


if __name__ == "__main__":
    main()
