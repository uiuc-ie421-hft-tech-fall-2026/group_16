"""Observe public feeds and record virtual cancel signals without an execution connection."""

from argparse import ArgumentParser
from bisect import bisect_right
from collections import Counter, deque
from datetime import datetime, timezone
from decimal import Decimal
import json
import math
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, Thread
from time import monotonic, monotonic_ns, time_ns

import requests
import websocket

BINANCE = "wss://data-stream.binance.vision/ws/btcusdt@aggTrade"
POLYMARKET = "wss://ws-subscriptions-clob.polymarket.com/ws/market"


def market_now():
    now = time_ns() // 1_000_000_000
    start = now - now % 300
    slug = f"btc-updown-5m-{start}"
    response = requests.get("https://gamma-api.polymarket.com/events", params={"slug": slug}, timeout=12)
    response.raise_for_status()
    market = response.json()[0]["markets"][0]
    tokens = json.loads(market["clobTokenIds"])
    outcomes = json.loads(market["outcomes"])
    up = tokens[next(i for i, label in enumerate(outcomes) if label.lower() in ("up", "yes"))]
    return slug, up, start


def observe(name, url, queue, done, stats, subscribe=None):
    while not done.is_set():
        connection = None
        try:
            connection = websocket.create_connection(url, timeout=4)
            stats[f"{name}_connections"] += 1
            if subscribe:
                connection.send(json.dumps(subscribe))
            ping = monotonic() + 10
            while not done.is_set():
                if name == "polymarket" and monotonic() >= ping:
                    connection.send("PING")
                    ping = monotonic() + 10
                try:
                    raw = connection.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                if not raw:
                    raise ValueError("feed disconnected")
                if raw in ("PING", "PONG"):
                    continue
                queued = (name, time_ns() // 1000, monotonic_ns(), json.loads(raw))
                try:
                    queue.put_nowait(queued)
                except Full:
                    stats[f"{name}_capture_drops"] += 1
        except (OSError, ValueError, websocket.WebSocketException) as exc:
            stats[f"{name}_errors"] += 1
            stats[f"{name}_{type(exc).__name__}"] += 1
            done.wait(2)
        finally:
            if connection:
                connection.close(timeout=1)


def poly_quote(event, token):
    if event.get("event_type") == "book" and event.get("asset_id") == token:
        bids, asks = event.get("bids", []), event.get("asks", [])
        if bids and asks:
            return (max(Decimal(x["price"]) for x in bids), min(Decimal(x["price"]) for x in asks))
    if event.get("event_type") in ("best_bid_ask", "price_change"):
        for row in event.get("price_changes", [event]):
            if row.get("asset_id") == token and row.get("best_bid") and row.get("best_ask"):
                return Decimal(row["best_bid"]), Decimal(row["best_ask"])
    return None


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=90)
    parser.add_argument("--out", type=Path, default=Path("data/local/speed-bump/shadow"))
    args = parser.parse_args()
    if not 1 <= args.seconds <= 3600:
        parser.error("--seconds must be between 1 and 3600")
    args.out.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    stats = Counter()
    try:
        slug, token, start = market_now()
    except (IndexError, KeyError, OSError, ValueError, StopIteration) as exc:
        (args.out / "summary.json").write_text(json.dumps({"status": "market_lookup_failed",
                 "started_utc": started, "error": type(exc).__name__}, indent=2) + "\n")
        raise SystemExit("Cannot identify the active public market.")
    stats["windows_observed"] = 1
    queue, done = Queue(maxsize=20000), Event()
    jobs = [Thread(target=observe, args=("binance", BINANCE, queue, done, stats), daemon=True),
            Thread(target=observe, args=("polymarket", POLYMARKET, queue, done, stats,
                                        {"assets_ids": [token], "type": "market", "custom_feature_enabled": True}),
                   daemon=True)]
    close = min(monotonic() + args.seconds, monotonic() + max(0, start + 300 - time_ns() / 1e9))
    reference = deque()
    quote = None
    last_trigger = 0
    for job in jobs:
        job.start()
    try:
        with (args.out / "capture.jsonl").open("w") as log:
            while monotonic() < close:
                try:
                    name, received, monotonic_now, frame = queue.get(timeout=.25)
                except Empty:
                    continue
                stats[f"{name}_frames"] += 1
                payload = {"source": name, "receive_utc_us": received, "receive_monotonic_ns": monotonic_now,
                           "message": frame}
                if name == "binance" and isinstance(frame, dict) and frame.get("e") == "aggTrade":
                    ts, price = int(frame["T"]), float(frame["p"])
                    if reference and ts < reference[-1][0]:
                        stats["binance_out_of_order_frames"] += 1
                        continue
                    while reference and reference[0][0] < ts - 1000:
                        reference.popleft()
                    previous = bisect_right([x[0] for x in reference], ts - 100) - 1
                    if previous >= 0 and ts >= last_trigger + 5000:
                        bps = math.log(price / reference[previous][1]) * 10000
                        if abs(bps) >= 1.5:
                            last_trigger = ts
                            stats["reference_shocks"] += 1
                            if quote and received - quote[0] < 2_000_000:
                                side = "ask" if bps > 0 else "bid"
                                payload["virtual_cancel"] = {"side": side, "price": str(quote[2 if side == "ask" else 1]),
                                                             "jump_bps": bps}
                                stats["virtual_cancel_signals"] += 1
                    reference.append((ts, price))
                elif name == "polymarket":
                    for event in frame if isinstance(frame, list) else [frame]:
                        levels = poly_quote(event, token)
                        if levels and levels[0] < levels[1]:
                            quote = (received, *levels)
                            stats["canonical_up_quotes"] += 1
                log.write(json.dumps(payload, separators=(",", ":")) + "\n")
    finally:
        done.set()
        for job in jobs:
            job.join(8)
    status = "dual_feed_observed" if stats["binance_frames"] and stats["canonical_up_quotes"] else "incomplete_feeds"
    summary = {"status": status, "market": slug, "started_utc": started,
               "finished_utc": datetime.now(timezone.utc).isoformat(), "requested_seconds": args.seconds,
               "policy": "fixed jump signal on the public displayed quote",
               "counts": dict(stats)}
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    if status != "dual_feed_observed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
