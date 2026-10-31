"""Bounded, paced full-L2 REST benchmark. Stops on errors or excessive backlog.

Uses the existing ubs conda environment. Single-book stages: 10, 25, 50, 100,
150 requests/second. --batch discovers ten books and tests 1, 2, 4, 5 batch
requests/second. Batch mode respects the lower allowance reported by a live
HTTP 429, rather than the larger documentation figure. No automatic retries.
An explicit --probe-published-batch-limit flag tests the published allowance.
Runs are bounded measurements.
"""

import argparse
import asyncio
from collections import Counter, defaultdict, deque
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import importlib
import json
from pathlib import Path
import re
import time

import httpx

app = importlib.import_module("try")
LIMIT = 1500
WINDOW = 10.0
MAX_RATE = LIMIT / WINDOW
MAX_IN_FLIGHT = 64
# Live POST /books 429 on 2026-10-29 explicitly reported 50 requests/10s,
# below the documentation's 500/10s. Use the lower observed allowance.
BATCH_LIMIT = 50
PUBLISHED_BATCH_LIMIT = 500


def batch_budget(probe_published=False):
    """Keep conservative operation separate from an explicit bounded probe."""
    return RequestBudget(limit=PUBLISHED_BATCH_LIMIT if probe_published else BATCH_LIMIT)


def reported_request_limit(body):
    match = re.search(r"rate limit set at (\d+) requests every (\d+) seconds", body, re.IGNORECASE)
    if match:
        return {"requests": int(match[1]), "window_seconds": int(match[2])}
    return None


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * fraction
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)


class RequestBudget:
    """Account for /book requests across stages, including setup snapshots."""

    def __init__(self, limit=LIMIT, window=WINDOW):
        self.limit = limit
        self.window = window
        self.starts = deque()

    async def acquire(self):
        while True:
            now = time.monotonic()
            while self.starts and self.starts[0] <= now - self.window:
                self.starts.popleft()
            if len(self.starts) < self.limit:
                self.starts.append(now)
                return
            await asyncio.sleep(max(0.001, self.starts[0] + self.window - now + 0.002))


def validate_payload(raw, asset):
    # Parse every returned level, not just best quotes or Content-Length.
    book = app.parse_book(raw, "Benchmark", asset)
    if not isinstance(raw.get("hash"), str) or not raw["hash"]:
        raise ValueError("Missing order-book state hash")
    signature = hashlib.sha256(json.dumps(
        {"bids": raw["bids"], "asks": raw["asks"]},
        sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    return book, signature


def validate_batch(raw, assets):
    if not isinstance(raw, list) or len(raw) != len(assets):
        raise ValueError("Batch did not return exactly one book per requested asset")
    by_asset = {}
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("Malformed book in batch response")
        asset = str(item.get("asset_id"))
        if asset in by_asset or asset not in assets:
            raise ValueError("Duplicate or unexpected asset in batch response")
        book, signature = validate_payload(item, asset)
        by_asset[asset] = (book, signature)
    return [by_asset[asset] for asset in assets]


async def run_stage(client, assets, rate, duration, budget, archive, signatures, batch=False,
                    max_in_flight=MAX_IN_FLIGHT):
    rows = []
    pending = set()
    stop = asyncio.Event()
    reason = None
    started = time.monotonic()
    next_due = started
    interval = 1 / rate
    peak_in_flight = 0

    async def fetch(index, asset):
        nonlocal reason
        sent = time.monotonic()
        row = {"stage_target_rps": rate, "request": index, "asset_id": asset,
               "sent_offset_seconds": sent - started, "status": 0,
               "valid_full_payload": False, "error": ""}
        try:
            if batch:
                response = await client.post(f"{app.CLOB}/books", json=[{"token_id": value} for value in assets])
            else:
                response = await client.get(f"{app.CLOB}/book", params={"token_id": asset})
            received = time.monotonic()
            row.update(status=response.status_code, latency_ms=(received - sent) * 1000,
                       completed_offset_seconds=received - started,
                       received_at_epoch_ms=time.time() * 1000,
                       wire_body_bytes=response.num_bytes_downloaded,
                       decoded_bytes=len(response.content),
                       content_encoding=response.headers.get("content-encoding", ""),
                       cf_cache_status=response.headers.get("cf-cache-status", ""),
                       server=response.headers.get("server", ""),
                       via=response.headers.get("via", ""),
                       cf_ray=response.headers.get("cf-ray", ""),
                       retry_after=response.headers.get("retry-after", ""))
            if response.status_code != 200:
                row["error_body_excerpt"] = response.text[:1000]
                row["reported_request_limit"] = reported_request_limit(response.text)
            response.raise_for_status()
            processing_started = time.monotonic()
            raw = response.json()
            if batch and isinstance(raw, list):
                returned_assets = {str(item.get("asset_id")) for item in raw if isinstance(item, dict)}
                row["returned_book_count"] = len(raw)
                row["missing_asset_ids"] = json.dumps(sorted(set(assets) - returned_assets))
                row["unexpected_asset_ids"] = json.dumps(sorted(returned_assets - set(assets)))
            parsed = validate_batch(raw, assets) if batch else [validate_payload(raw, asset)]
            measurements = []
            for book, signature in parsed:
                item = book.raw
                key = (str(item["asset_id"]), item["hash"])
                if key in signatures and signatures[key] != signature:
                    raise ValueError("Identical server hash returned different price-level contents")
                measurements.append({"asset_id": str(item["asset_id"]), "bids": len(item["bids"]),
                                     "asks": len(item["asks"]), "normalized_levels": len(book.bids) + len(book.asks),
                                     "book_hash": item["hash"], "content_sha256": signature,
                                     "book_timestamp": item.get("timestamp", "")})
            for item in measurements:
                signatures[(item["asset_id"], item["book_hash"])] = item["content_sha256"]
            row.update(valid_full_payload=True, book_measurements=measurements)
            if not batch:
                row.update(measurements[0])
            record = {"target_rps": rate, "request": index,
                      "received_at_utc": datetime.now(timezone.utc).isoformat(),
                      "books" if batch else "book": raw}
            row["decode_validate_ms"] = (time.monotonic() - processing_started) * 1000
            archive_started = time.monotonic()
            archive.write(json.dumps(record, separators=(",", ":")) + "\n")
            row["archive_ms"] = (time.monotonic() - archive_started) * 1000
            row["ready_latency_ms"] = (time.monotonic() - sent) * 1000
            row["ready_offset_seconds"] = time.monotonic() - started
            if row["latency_ms"] > 3000:
                reason = reason or "A response exceeded 3 seconds; stopping to avoid server/client queuing"
                stop.set()
        except (httpx.HTTPError, ValueError, KeyError, TypeError, ArithmeticError) as exc:
            row.update(error=f"{type(exc).__name__}: {exc}",
                       completed_offset_seconds=time.monotonic() - started)
            reason = reason or row["error"]
            stop.set()
        finally:
            row.setdefault("latency_ms", (time.monotonic() - sent) * 1000)
            rows.append(row)

    index = 0
    while next_due < started + duration and not stop.is_set():
        await asyncio.sleep(max(0, next_due - time.monotonic()))
        if stop.is_set() or time.monotonic() >= started + duration:
            break
        if len(pending) >= max_in_flight:
            reason = f"Reached {max_in_flight} outstanding requests; stopping before building a client backlog"
            stop.set()
            break
        await budget.acquire()
        if stop.is_set() or time.monotonic() >= started + duration:
            break
        task = asyncio.create_task(fetch(index, assets[index % len(assets)]))
        pending.add(task)
        task.add_done_callback(pending.discard)
        peak_in_flight = max(peak_in_flight, len(pending))
        index += 1
        # No catch-up burst after a late scheduler wakeup.
        now = time.monotonic()
        next_due = now + interval if now - next_due >= interval else next_due + interval
    if not stop.is_set():
        await asyncio.sleep(max(0, started + duration - time.monotonic()))
    dispatch_seconds = time.monotonic() - started
    if pending:
        await asyncio.gather(*list(pending))
    elapsed = time.monotonic() - started
    valid = [row for row in rows if row["valid_full_payload"]]
    latencies = [row["latency_ms"] for row in valid]
    flat_books = [item for row in valid for item in row["book_measurements"]]
    by_asset = defaultdict(list)
    for item in flat_books:
        by_asset[item["asset_id"]].append(item)
    details = []
    for asset in assets:
        sample = by_asset[asset]
        if sample:
            details.append({"asset_id": asset, "valid_books": len(sample),
                            "bid_levels_min": min(row["bids"] for row in sample),
                            "bid_levels_max": max(row["bids"] for row in sample),
                            "ask_levels_min": min(row["asks"] for row in sample),
                            "ask_levels_max": max(row["asks"] for row in sample),
                            "unique_contents": len({row["content_sha256"] for row in sample})})
    summary = {"target_rps": rate, "duration_seconds": duration,
               "dispatch_seconds": dispatch_seconds, "elapsed_including_drain_seconds": elapsed,
               "issued": len(rows), "valid_responses": len(valid), "valid_full_books": len(flat_books),
               "batch_size": len(assets) if batch else 1,
               "actual_issue_rps": len(rows) / dispatch_seconds,
               "full_books_per_second_including_drain": len(flat_books) / elapsed,
               "complete_refreshes_per_second_including_drain": len(valid) / elapsed if batch else len(valid) / elapsed / len(assets),
               "p50_ms": percentile(latencies, 0.5), "p95_ms": percentile(latencies, 0.95),
               "p99_ms": percentile(latencies, 0.99), "peak_in_flight": peak_in_flight,
               "http_statuses": dict(Counter(str(row["status"]) for row in rows)),
               "decoded_megabytes": sum(row.get("decoded_bytes", 0) for row in rows) / 1e6,
               "stop_reason": reason, "per_asset": details}
    summary["reported_request_limits"] = [row["reported_request_limit"] for row in rows
                                         if row.get("reported_request_limit")]
    return summary, rows


def save_results(output, result, rows):
    (output / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    fields = sorted({key for row in rows for key in row if key != "book_measurements"})
    with (output / "requests.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    book_rows = [dict(item, stage_target_rps=row["stage_target_rps"], request=row["request"])
                 for row in rows for item in row.get("book_measurements", [])]
    if book_rows:
        with (output / "book_measurements.csv").open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(book_rows[0]))
            writer.writeheader()
            writer.writerows(book_rows)
    if result.get("mode") == "batch":
        save_batch_report(output, result)
        return
    stages = result["stages"]
    lines = ["# Full L2 fetch-rate benchmark", "", f"Market: {result['question']}",
             f"Started (UTC): {result['started_at_utc']}",
             f"Outcome books: {len(result['assets'])}; requests alternate between their asset IDs.", "",
             "| Target req/s | Actual issued/s | Full books/s incl. drain | Valid / issued | p50 ms | p95 ms | Statuses |",
             "|---:|---:|---:|---:|---:|---:|---|"]
    for stage in stages:
        lines.append(f"| {stage['target_rps']:g} | {stage['actual_issue_rps']:.2f} | "
                     f"{stage['full_books_per_second_including_drain']:.2f} | "
                     f"{stage['valid_full_books']} / {stage['issued']} | "
                     f"{stage['p50_ms'] or 0:.1f} | {stage['p95_ms'] or 0:.1f} | {stage['http_statuses']} |")
    lines.extend(["", "Each successful response was fully downloaded, parsed, and validated for the requested asset ID,",
                  "both sides, all numeric price levels, and state hash. Full responses are retained in",
                  "`books.jsonl.gz`; request measurements are in `requests.csv`.", "",
                  "## Observed depth", "",
                  "| Target req/s | Asset ID | Bid levels min-max | Ask levels min-max | Unique contents |",
                  "|---:|---|---:|---:|---:|"])
    for stage in stages:
        for asset in stage["per_asset"]:
            lines.append(f"| {stage['target_rps']:g} | {asset['asset_id']} | "
                         f"{asset['bid_levels_min']}-{asset['bid_levels_max']} | "
                         f"{asset['ask_levels_min']}-{asset['ask_levels_max']} | {asset['unique_contents']} |")
    lines.extend(["", "## Interpretation", "",
                  "The tested rate is requests for individual outcome books, each containing both bids and asks.",
                  "Divide by the number of outcomes for the approximate rate of complete market sweeps.",
                  "Sweeps are not atomic: each outcome is requested separately.", "",
                  "All exposed levels are retained. This verifies complete responses from the documented public",
                  "L2 endpoint; it cannot independently audit the exchange's internal orders or prove the server",
                  "never omits liquidity. Book counts may change as orders enter or leave.", "",
                  "Successful HTTP status alone cannot rule out silent throttling or caching. Compare completion",
                  "throughput and latency across stages. Repeated snapshots are not distinct exchange updates.",
                  "This bounded test does not establish a permanent maximum or a latency SLA.", "",
                  "The client never intentionally exceeds the published 1,500 requests per sliding 10 seconds.",
                  "This is an IP-wide budget: other clients using the same egress can reduce available capacity.",
                  "No retries, proxy rotation, credential changes, or cache-busting query parameters are used.", "",
                  "[Official rate limits](https://docs.polymarket.com/api-reference/rate-limits)",
                  "[Order-book API](https://docs.polymarket.com/api-reference/market-data/get-order-book)"])
    for stage in stages:
        if stage["stop_reason"]:
            lines.extend(["", f"Stopped: {stage['stop_reason']}"])
    (output / "report.md").write_text("\n".join(lines) + "\n")


def save_batch_report(output, result):
    count = len(result["assets"])
    lines = ["# Batch L2 refresh benchmark", "", f"{count} distinct outcome books in each POST /books request.",
             f"Started (UTC): {result['started_at_utc']}", "",
             "| Target batches/s | Actual issued/s | Valid batches / requests | Full books/s incl. drain | Refreshes/s for EACH book | p95 ms |",
             "|---:|---:|---:|---:|---:|---:|"]
    for stage in result["stages"]:
        lines.append(f"| {stage['target_rps']:g} | {stage['actual_issue_rps']:.2f} | "
                     f"{stage['valid_responses']} / {stage['issued']} | "
                     f"{stage['full_books_per_second_including_drain']:.2f} | "
                     f"{stage['complete_refreshes_per_second_including_drain']:.2f} | {stage['p95_ms'] or 0:.1f} |")
        if stage["stop_reason"]:
            lines.extend(["", f"**Stopped:** {stage['stop_reason']}", ""])
    lines.extend(["", "![Throughput and latency](benchmark.png)", "", "## Selected books", "",
                  "| Market | Outcome | Asset ID |", "|---|---|---|"])
    for item in result.get("manifest", []):
        lines.append(f"| {item['question'].replace('|', '/')} | {item['outcome']} | {item['asset_id']} |")
    lines.extend(["", "## Validation and interpretation", "",
                  f"Every accepted batch returned exactly the requested {count} distinct asset IDs. All price and size",
                  "levels on both sides were parsed and validated, regardless of depth or response ordering.",
                  "`books.jsonl.gz` retains complete successful batch responses; `requests.csv` and",
                  "`book_measurements.csv` retain timing, level counts, hashes and distinct-content evidence.", "",
                  "Each batch consumes one HTTP request while delivering all selected outcome books. For ten books,",
                  "50 batches/s would represent 500 individual book snapshots/s and 50 refreshes/s/book.",
                  "That is request arithmetic, not a promise of 500 distinct exchange state changes.",
                  "Batch responses are not documented as atomic cross-market snapshots. Network time, processing,",
                  "server-side queuing and shared egress can reduce usable throughput.", "",
                  f"Requests are concurrent and paced, with no retries. The local limiter allows {result['effective_limit']['requests']} POST /books calls",
                  f"per {result['effective_limit']['window_seconds']:g} seconds including setup. Errors, responses over three seconds, or {result.get('max_in_flight', MAX_IN_FLIGHT)}",
                  "outstanding requests stop the run. Other clients sharing the IP also consume server quotas.", "",
                  "Latest snapshots after the run are in `latest_books.json` and `latest_levels.csv`; labels and",
                  "asset IDs are in `manifest.csv`. Saving files does not make the snapshots live after exit.", "",
                  "[Rate limits](https://docs.polymarket.com/api-reference/rate-limits)",
                  "[Batch books](https://docs.polymarket.com/market-data/prices-order-books#fetch-multiple-order-books)"])
    (output / "report.md").write_text("\n".join(lines) + "\n")


def export_latest_batch(output, result):
    latest = {}
    with gzip.open(output / "books.jsonl.gz", "rt") as handle:
        for line in handle:
            for raw in json.loads(line)["books"]:
                asset = str(raw["asset_id"])
                if asset not in latest or int(raw.get("timestamp") or 0) >= int(latest[asset].get("timestamp") or 0):
                    latest[asset] = raw
    (output / "latest_books.json").write_text(json.dumps(list(latest.values()), indent=2) + "\n")
    labels = {item["asset_id"]: item for item in result["manifest"]}
    books = [app.parse_book(latest[asset], labels[asset]["question"] + " / " + labels[asset]["outcome"], asset)
             for asset in result["assets"] if asset in latest]
    app.save_csv(books, output / "latest_levels.csv")


def plot_results(output, result):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    stages = result["stages"]
    rates = [stage["target_rps"] for stage in stages]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), layout="constrained")
    axes[0].plot(rates, rates, "--", color="#98a2b3", label="Target")
    axes[0].plot(rates, [stage["actual_issue_rps"] for stage in stages], "o-", label="Issued")
    axes[0].plot(rates, [stage["full_books_per_second_including_drain"] for stage in stages],
                 "o-", label="Validated full books (including drain)")
    if result.get("mode") == "batch":
        axes[0].plot(rates, [stage["complete_refreshes_per_second_including_drain"] for stage in stages],
                     "o-", label=f"Complete {len(result['assets'])}-book refreshes/s")
    for stage in stages:
        if stage["stop_reason"]:
            x, y = stage["target_rps"], stage["full_books_per_second_including_drain"]
            axes[0].scatter([x], [y], color="crimson", marker="x", s=100, zorder=5)
            axes[0].annotate(f"Stopped: {stage['http_statuses']}", (x, y),
                             xytext=(-180, -35), textcoords="offset points", color="crimson", fontsize=8)
    axes[0].set(xlabel="Target requests / second", ylabel="Requests or full books / second", title="Throughput")
    for field, label in (("p50_ms", "Median"), ("p95_ms", "p95"), ("p99_ms", "p99")):
        axes[1].plot(rates, [stage[field] for stage in stages], "o-", label=label)
    axes[1].set(xlabel="Target requests / second", ylabel="HTTP response time (ms)", title="Latency")
    for ax in axes:
        ax.grid(alpha=0.2)
        ax.legend(fontsize=8)
    fig.suptitle("Polymarket full-L2 REST benchmark\n" + result["question"], fontsize=12)
    fig.savefig(output / "benchmark.png", dpi=160)
    plt.close(fig)


async def benchmark(args):
    output = args.output / datetime.now(timezone.utc).strftime("run_%Y%m%dT%H%M%SZ")
    output.mkdir(parents=True, exist_ok=False)
    is_batch = args.batch
    budget = batch_budget(args.probe_published_batch_limit) if is_batch else RequestBudget()
    result = {"started_at_utc": datetime.now(timezone.utc).isoformat(),
              "question": "Selected outcome", "assets": [], "stages": [],
              "mode": "batch" if is_batch else "single",
              "probe_published_batch_limit": bool(args.probe_published_batch_limit),
              "published_limit": {"requests": 500 if is_batch else LIMIT, "window_seconds": WINDOW},
              "effective_limit": {"requests": budget.limit, "window_seconds": WINDOW},
              "max_in_flight": args.max_in_flight,
              "python_executable": __import__("sys").executable}
    manifest = []
    # Discovery is low-rate; its /book reads are included in the shared local budget.
    if args.manifest:
        with args.manifest.open(newline="") as handle:
            manifest = list(csv.DictReader(handle))
        assets = [item["asset_id"] for item in manifest]
        if any(not asset.isascii() or not asset.isdecimal() for asset in assets):
            raise ValueError("Manifest asset IDs must be decimal strings")
        result["question"] = f"{len(assets)} selected outcome books"
    elif args.token_id:
        assets = args.token_id
        manifest = [{"asset_id": asset, "question": "Selected outcome", "outcome": "Selected"} for asset in assets]
    else:
        import requests
        with requests.Session() as session:
            assets = []
            for market in app.market_candidates(session, args.slug):
                if market.get("enableOrderBook") and not market.get("closed") and market.get("acceptingOrders") is not False:
                    try:
                        pairs = app.outcome_ids(market)
                    except ValueError:
                        if args.slug:
                            raise
                        continue
                    for label, asset in pairs[:1] if is_batch else pairs:
                        if asset not in assets:
                            assets.append(asset)
                            manifest.append({"asset_id": asset, "question": market["question"], "outcome": label})
                    if not is_batch or len(assets) >= args.book_count:
                        result["question"] = f"{len(assets)} distinct outcome books" if is_batch else market["question"]
                        break
            else:
                raise ValueError("No active market found")
    if len(assets) != len(set(assets)):
        raise ValueError("Asset IDs must be distinct")
    if is_batch and len(assets) != args.book_count:
        raise ValueError("Selected asset count must match --book-count")
    result["assets"] = assets
    result["manifest"] = manifest
    with (output / "manifest.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(manifest[0]))
        writer.writeheader()
        writer.writerows(manifest)
    rows, signatures = [], {}
    limits = httpx.Limits(max_connections=args.max_in_flight, max_keepalive_connections=args.max_in_flight)
    async with httpx.AsyncClient(limits=limits, timeout=httpx.Timeout(5.0, connect=5.0),
                                 follow_redirects=False, headers={"Accept-Encoding": "gzip"}, trust_env=True) as client:
        if is_batch:
            await budget.acquire()
            response = await client.post(f"{app.CLOB}/books", json=[{"token_id": asset} for asset in assets])
            response.raise_for_status()
            baseline = validate_batch(response.json(), assets)
        else:
            baseline = []
            for asset in assets:
                await budget.acquire()
                response = await client.get(f"{app.CLOB}/book", params={"token_id": asset})
                response.raise_for_status()
                baseline.append(validate_payload(response.json(), asset))
        for baseline_index, (book, signature) in enumerate(baseline):
            raw = book.raw
            signatures[(str(raw["asset_id"]), raw["hash"])] = signature
            if baseline_index < 10:
                print(f"Baseline {raw['asset_id']}: {len(book.bids)} bid + {len(book.asks)} ask levels", flush=True)
        if len(baseline) > 10:
            print(f"Validated {len(baseline)} baseline books; all IDs are recorded in manifest.csv.", flush=True)
        with gzip.open(output / "books.jsonl.gz", "wt", encoding="utf-8", compresslevel=1) as archive:
            for index, rate in enumerate(args.rates):
                duration = args.peak_seconds if index == len(args.rates) - 1 else args.stage_seconds
                print(f"Testing {rate:g} requests/second for {duration:g} seconds...", flush=True)
                stage, measurements = await run_stage(client, assets, rate, duration, budget, archive, signatures,
                                                       batch=is_batch, max_in_flight=args.max_in_flight)
                result["stages"].append(stage)
                rows.extend(measurements)
                save_results(output, result, rows)
                print(json.dumps({key: value for key, value in stage.items() if key != "per_asset"}), flush=True)
                if stage["stop_reason"]:
                    break
    plot_results(output, result)
    if is_batch:
        export_latest_batch(output, result)
    print(f"Report: {(output / 'report.md').resolve()}", flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--slug", help="Market slug; default: discover a liquid market")
    selection.add_argument("--token-id", action="append", help="Repeat for multiple outcome IDs")
    selection.add_argument("--manifest", type=Path, help="Reuse a saved manifest.csv to refresh the same books")
    parser.add_argument("--batch", action="store_true", help="POST /books with all assets in every request")
    parser.add_argument("--probe-published-batch-limit", action="store_true",
                        help="Explicit bounded probe using the published 500/10s budget; default remains the conservative 50/10s")
    parser.add_argument("--book-count", type=int, default=10, help="Distinct outcomes for batch mode; default 10 from ten markets")
    parser.add_argument("--max-in-flight", type=int, default=MAX_IN_FLIGHT,
                        help="Stop before exceeding this many outstanding requests (maximum 64)")
    parser.add_argument("--rates", type=float, nargs="+", default=None)
    parser.add_argument("--stage-seconds", type=float, default=5)
    parser.add_argument("--peak-seconds", type=float, default=15)
    parser.add_argument("--output", type=Path, default=Path("benchmark_results"))
    args = parser.parse_args()
    if args.batch and args.slug:
        parser.error("Batch discovery uses multiple markets; select IDs with repeated --token-id instead of --slug")
    if args.probe_published_batch_limit and not args.batch:
        parser.error("--probe-published-batch-limit requires --batch")
    if not 1 <= args.book_count <= 500:
        parser.error("--book-count must be between 1 and 500")
    if not 1 <= args.max_in_flight <= MAX_IN_FLIGHT:
        parser.error("--max-in-flight must be between 1 and 64")
    args.rates = args.rates or ([1, 2, 4, 5] if args.batch else [10, 25, 50, 100, 150])
    max_rate = (PUBLISHED_BATCH_LIMIT if args.probe_published_batch_limit else BATCH_LIMIT) / WINDOW if args.batch else MAX_RATE
    if any(not 0 < rate <= max_rate for rate in args.rates):
        parser.error(f"Rates must be positive and at most {max_rate:g} requests/second for this endpoint")
    if args.rates != sorted(set(args.rates)):
        parser.error("Rates must be distinct and increasing")
    if not 0 < args.stage_seconds <= 30 or not 0 < args.peak_seconds <= 30:
        parser.error("Stage and peak durations must be at most 30 seconds")
    asyncio.run(benchmark(args))


if __name__ == "__main__":
    main()
