"""Measure full-L2 batches with separate validation/recording worker processes.

Workers do local computation only. One network scheduler owns all requests and
the shared published rate budget. Raw successful bodies are preserved as gzip.
"""
import argparse
import asyncio
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import gzip
import json
import multiprocessing
from pathlib import Path
import time

import httpx

import batch_sweep as sweep
import benchmark_orderbook as bench
import hft_research as research


def warm_worker():
    time.sleep(.2)
    return True


def process_body(body, assets, path, submitted):
    start = time.monotonic()
    raw = json.loads(body)
    if not isinstance(raw, list) or any(not isinstance(item, dict) for item in raw):
        raise ValueError("Malformed batch response")
    ids = {str(item.get("asset_id")) for item in raw}
    missing = sorted(set(assets) - ids)
    if missing:
        return {"missing": missing, "valid": False}
    parsed = bench.validate_batch(raw, assets)
    validated = time.monotonic()
    with gzip.open(path, "wb", compresslevel=1) as handle:
        handle.write(body)
    return {"valid": True, "missing": [], "book_count": len(parsed),
            "levels": sum(len(book.bids) + len(book.asks) for book, _ in parsed),
            "worker_queue_ms": (start - submitted) * 1000,
            "worker_validate_ms": (validated - start) * 1000,
            "worker_archive_ms": (time.monotonic() - validated) * 1000}


async def measure(client, pool, selected, rate, seconds, budget, folder):
    folder.mkdir()
    (folder / "raw").mkdir()
    research.write_csv(folder / "manifest.csv", selected)
    assets = [r["asset_id"] for r in selected]
    rows, pending, reason, missing = [], set(), [], set()
    start = time.monotonic()
    due, peak = start, 0
    loop = asyncio.get_running_loop()

    async def fetch(index):
        sent = time.monotonic()
        row = {"index": index, "valid": False, "status": 0, "error": ""}
        try:
            response = await client.post(f"{bench.app.CLOB}/books", json=[{"token_id": a} for a in assets])
            row.update(status=response.status_code, http_ms=(time.monotonic() - sent) * 1000,
                       decoded_bytes=len(response.content), wire_body_bytes=response.num_bytes_downloaded)
            if response.status_code != 200:
                row["error_body"] = response.text[:1000]
            response.raise_for_status()
            processed = await loop.run_in_executor(pool, process_body, response.content, assets,
                                                  folder / "raw" / f"{index:06d}.json.gz", time.monotonic())
            row.update(processed)
            missing.update(processed["missing"])
            if not processed["valid"]:
                reason.append("Missing books")
            row.update(ready_ms=(time.monotonic() - sent) * 1000, ready_offset=time.monotonic() - start)
            if row["ready_ms"] > 3000:
                reason.append("Request-to-recorded latency exceeded 3 seconds")
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"
            reason.append(row["error"])
        finally:
            rows.append(row)

    index = 0
    while due < start + seconds and not reason:
        await asyncio.sleep(max(0, due - time.monotonic()))
        if reason or time.monotonic() >= start + seconds:
            break
        if len(pending) >= 64:
            reason.append("Reached 64 outstanding network/worker tasks")
            break
        await budget.acquire()
        if reason or time.monotonic() >= start + seconds:
            break
        task = asyncio.create_task(fetch(index))
        pending.add(task)
        task.add_done_callback(pending.discard)
        peak = max(peak, len(pending))
        index += 1
        now = time.monotonic()
        due = now + 1 / rate if now - due >= 1 / rate else due + 1 / rate
    if not reason:
        await asyncio.sleep(max(0, start + seconds - time.monotonic()))
    dispatch = time.monotonic() - start
    if pending:
        await asyncio.gather(*list(pending))
    elapsed = time.monotonic() - start
    valid = [r for r in rows if r["valid"]]
    result = {"batch_size": len(assets), "target_rps": rate, "duration_seconds": seconds,
              "issued": len(rows), "valid_responses": len(valid), "valid_full_books": len(valid) * len(assets),
              "dispatch_seconds": dispatch, "elapsed_including_drain_seconds": elapsed,
              "actual_issue_rps": len(rows) / dispatch,
              "complete_refreshes_per_second_including_drain": len(valid) / elapsed,
              "full_books_per_second_including_drain": len(valid) * len(assets) / elapsed,
              "stop_reason": reason[0] if reason else None, "peak_in_flight": peak,
              "missing_asset_ids": sorted(missing), "clean": not reason and len(valid) == len(rows),
              "folder": str(folder), "http_statuses": {str(code): sum(r["status"] == code for r in rows) for code in {r["status"] for r in rows}},
              "decoded_MB_per_second": sum(r.get("decoded_bytes", 0) for r in rows) / 1e6 / elapsed,
              "wire_body_MB_per_second": sum(r.get("wire_body_bytes", 0) for r in rows) / 1e6 / elapsed,
              "mean_levels_per_book": sum(r["levels"] for r in valid) / max(1, len(valid) * len(assets))}
    for field in ["http_ms", "ready_ms", "worker_queue_ms", "worker_validate_ms", "worker_archive_ms"]:
        for p, fraction in [("p50", .5), ("p95", .95), ("p99", .99)]:
            result[f"{field}_{p}"] = bench.percentile([r[field] for r in valid], fraction)
    result["achieved_target"] = result["clean"] and result["actual_issue_rps"] >= .95 * rate
    research.write_csv(folder / "requests.csv", rows)
    (folder / "summary.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result), flush=True)
    return result


async def run(args):
    records = research.read_manifest(args.manifest)
    reserve = research.read_manifest(args.reserve)
    helper_args = argparse.Namespace(output=args.output, resume=False)
    helper = sweep.Sweep(helper_args, reserve)
    helper.used.update(r["asset_id"] for r in records)
    stages = []
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        loop = asyncio.get_running_loop()
        await asyncio.gather(*(loop.run_in_executor(pool, warm_worker) for _ in range(args.workers)))
        async with httpx.AsyncClient(timeout=10, limits=httpx.Limits(max_connections=64, max_keepalive_connections=64),
                                     headers={"Accept-Encoding": "gzip"}, trust_env=True) as client:
            for size in args.sizes:
                selected = records[:size]
                trials = []
                async def attempt(rate, seconds, kind):
                    for retry in range(8):
                        folder = args.output / f"stage_{len(stages)+1:03d}_{size}books_{rate:g}hz_{kind}"
                        result = await measure(client, pool, selected, rate, seconds, helper.budget, folder)
                        result.update(kind=kind, workers=args.workers)
                        stages.append(result)
                        (args.output / "summary.json").write_text(json.dumps(stages, indent=2))
                        research.write_csv(args.output / "results.csv", stages)
                        if "429" in result["http_statuses"]:
                            await asyncio.sleep(60)
                            return result
                        if result["missing_asset_ids"]:
                            await helper.repair(client, selected, set(result["missing_asset_ids"]))
                            continue
                        return result
                    raise RuntimeError("Repeated book replacement exhaustion")
                for rate in args.rates:
                    s = await attempt(rate, args.seconds, "explore")
                    trials.append(s)
                    if not s["achieved_target"]:
                        break
                successful = [s for s in trials if s["achieved_target"]]
                if successful:
                    best = successful[-1]
                    await attempt(best["target_rps"], args.confirm_seconds, "confirm")
                records[:size] = selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--reserve", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--sizes", nargs="+", type=int, default=[100, 250, 500])
    parser.add_argument("--rates", nargs="+", type=float, default=[10, 20, 30, 40])
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--seconds", type=float, default=12)
    parser.add_argument("--confirm-seconds", type=float, default=30)
    args = parser.parse_args()
    if any(not 1 <= s <= 500 for s in args.sizes) or any(not 0 < r <= 40 for r in args.rates):
        parser.error("sizes must be 1..500 and rates (0,40]")
    if not 1 <= args.workers <= 16 or not 0 < args.seconds <= 60 or not 0 < args.confirm_seconds <= 60:
        parser.error("workers 1..16, durations (0,60]")
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "config.json").write_text(json.dumps({k: str(v) if isinstance(v, Path) else v for k,v in vars(args).items()}, indent=2))
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
