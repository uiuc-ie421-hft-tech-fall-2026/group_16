"""Sequential full-L2 batch size/rate experiment with audited book replacement.

Run in conda env ubs. Uses one shared 500-request/10-second budget, stops
on throttling, and waits 60 seconds before the next stage after HTTP 429.
All complete successful raw responses are retained. Unavailable assets are
replaced between attempts; incomplete attempts remain visible in the results.
"""
import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
import gzip
import json
import math
from pathlib import Path
import random
import sys
import time

import httpx

import benchmark_orderbook as bench
import hft_research as research


def missing_assets(rows):
    return set().union(*(set(json.loads(row.get("missing_asset_ids") or "[]")) for row in rows))


def stage_metrics(stage, rows, cpu_seconds, lag):
    valid = sorted((r for r in rows if r["valid_full_payload"]), key=lambda r: r["ready_offset_seconds"])
    gaps = [(b["ready_offset_seconds"] - a["ready_offset_seconds"]) * 1000
            for a, b in zip(valid, valid[1:])]
    total = sum(len(r["book_measurements"]) for r in valid)
    seen, newest, changes, regressions, ages, levels = {}, {}, 0, 0, [], []
    for row in valid:
        for book in row["book_measurements"]:
            asset = book["asset_id"]
            if asset in seen and seen[asset] != book["content_sha256"]:
                changes += 1
            seen[asset] = book["content_sha256"]
            stamp = int(book["book_timestamp"] or 0)
            if stamp:
                regressions += stamp < newest.get(asset, 0)
                newest[asset] = max(stamp, newest.get(asset, 0))
                ages.append(row["received_at_epoch_ms"] - stamp)
            levels.append(book["bids"] + book["asks"])
    elapsed = stage["elapsed_including_drain_seconds"]
    stage.update(
        process_cpu_seconds=cpu_seconds, process_cpu_one_core_fraction=cpu_seconds / elapsed,
        ready_p50_ms=bench.percentile([r["ready_latency_ms"] for r in valid], .5),
        ready_p95_ms=bench.percentile([r["ready_latency_ms"] for r in valid], .95),
        ready_p99_ms=bench.percentile([r["ready_latency_ms"] for r in valid], .99),
        decode_validate_p95_ms=bench.percentile([r["decode_validate_ms"] for r in valid], .95),
        archive_p95_ms=bench.percentile([r["archive_ms"] for r in valid], .95),
        event_loop_lag_p95_ms=bench.percentile(lag, .95), event_loop_lag_max_ms=max(lag, default=0),
        arrival_gap_p50_ms=bench.percentile(gaps, .5), arrival_gap_p95_ms=bench.percentile(gaps, .95),
        arrival_gap_max_ms=max(gaps, default=0),
        decoded_MB_per_second=stage["decoded_megabytes"] / elapsed,
        wire_body_MB_per_second=sum(r.get("wire_body_bytes", 0) for r in rows) / 1e6 / elapsed,
        mean_levels_per_book=sum(levels) / max(1, len(levels)),
        max_levels_per_book=max(levels, default=0),
        changed_content_observations=changes,
        changed_content_fraction=changes / max(1, total - len(seen)),
        timestamp_regressions=regressions,
        book_timestamp_age_p50_ms=bench.percentile(ages, .5),
        book_timestamp_age_p95_ms=bench.percentile(ages, .95),
        complete_fraction=len(valid) / max(1, len(rows)))
    return stage


def clean(stage):
    return not stage["stop_reason"] and stage["issued"] == stage["valid_responses"]


def achieved(stage):
    return clean(stage) and stage["actual_issue_rps"] >= .95 * stage["target_rps"]


class Sweep:
    def __init__(self, args, records):
        self.args, self.records = args, records
        self.budget = bench.RequestBudget(limit=500)
        self.used, self.retired = set(), set()
        self.pool = iter(records)
        self.audit, self.stages = [], []
        self.counter = 0
        if args.resume:
            self.stages = json.loads((args.output / "summary.json").read_text())
            self.counter = max([int(p.name.split("_")[1]) for p in args.output.glob("stage_*")] or [0])
            audit = args.output / "replacement_audit.json"
            self.audit = json.loads(audit.read_text()) if audit.exists() else []
            for item in self.audit:
                if item["event"] == "replacement":
                    self.retired.add(item["old"]["asset_id"])

    async def next_book(self, client):
        for record in self.pool:
            asset = record["asset_id"]
            if asset in self.used or asset in self.retired:
                continue
            # Setup uses POST too, keeping setup and measured calls under one budget.
            await self.budget.acquire()
            response = await client.post(f"{bench.app.CLOB}/books", json=[{"token_id": asset}])
            if response.status_code == 429:
                self.audit.append({"event": "preflight_429", "utc": datetime.now(timezone.utc).isoformat()})
                print("Preflight HTTP 429; cooling down 60s", flush=True)
                await asyncio.sleep(60)
                raise RuntimeError("Preflight throttled; rerun after cooldown")
            response.raise_for_status()
            raw = response.json()
            if not raw:
                self.retired.add(asset)
                self.audit.append({"event": "preflight_unavailable", **record})
                continue
            bench.validate_batch(raw, [asset])
            self.used.add(asset)
            return record
        raise RuntimeError("Replacement universe exhausted")

    async def repair(self, client, selected, missing):
        for index, old in enumerate(selected):
            if old["asset_id"] not in missing:
                continue
            self.retired.add(old["asset_id"])
            replacement = await self.next_book(client)
            selected[index] = replacement
            self.audit.append({"event": "replacement", "utc": datetime.now(timezone.utc).isoformat(),
                               "old": old, "new": replacement})
            print(f"Replaced unavailable book: {old['question']} -> {replacement['question']}", flush=True)
        (self.args.output / "replacement_audit.json").write_text(json.dumps(self.audit, indent=2))

    async def measure(self, client, selected, rate, seconds, kind):
        for retry in range(8):
            self.counter += 1
            folder = self.args.output / f"stage_{self.counter:03d}_{len(selected)}books_{rate:g}hz_{kind}"
            folder.mkdir()
            research.write_csv(folder / "manifest.csv", selected)
            assets = [r["asset_id"] for r in selected]
            lag, monitoring = [], True

            async def monitor():
                while monitoring:
                    start = time.monotonic()
                    await asyncio.sleep(.01)
                    lag.append(max(0, time.monotonic() - start - .01) * 1000)

            watcher = asyncio.create_task(monitor())
            print(f"Stage {self.counter}: {len(assets)} books, target {rate:g}Hz, {seconds:g}s, {kind}", flush=True)
            cpu = time.process_time()
            try:
                with gzip.open(folder / "books.jsonl.gz", "wt", compresslevel=1) as archive:
                    stage, rows = await bench.run_stage(client, assets, rate, seconds, self.budget,
                                                       archive, {}, batch=True, max_in_flight=32)
            finally:
                monitoring = False
                await watcher
            stage_metrics(stage, rows, time.process_time() - cpu, lag)
            stage.update(kind=kind, attempt=retry, folder=str(folder), clean=clean(stage),
                         achieved_target=achieved(stage))
            research.write_csv(folder / "requests.csv", [{k: v for k, v in r.items() if k != "book_measurements"} for r in rows])
            # Per-book evidence is already in the raw archives; retain compact metrics.
            (folder / "summary.json").write_text(json.dumps(stage, indent=2))
            self.stages.append(stage)
            (self.args.output / "summary.json").write_text(json.dumps(self.stages, indent=2))
            research.write_csv(self.args.output / "results.csv", [{k:v for k,v in s.items() if k != "per_asset"} for s in self.stages])
            print(json.dumps({k: stage[k] for k in ("actual_issue_rps", "complete_refreshes_per_second_including_drain",
                  "p95_ms", "ready_p95_ms", "process_cpu_one_core_fraction", "stop_reason")}), flush=True)
            if "429" in stage["http_statuses"]:
                print("HTTP 429; cooling down 60s before any next request", flush=True)
                await asyncio.sleep(60)
                return stage
            missing = missing_assets(rows)
            if missing:
                await self.repair(client, selected, missing)
                continue
            return stage
        raise RuntimeError("Too many consecutive universe repairs")

    async def run(self):
        async with httpx.AsyncClient(timeout=10, limits=httpx.Limits(max_connections=32, max_keepalive_connections=32),
                                     headers={"Accept-Encoding": "gzip"}, trust_env=True) as client:
            # Validate in groups, rather than making hundreds of singleton calls.
            selected = []
            starting = research.read_manifest(self.args.output / "initial_manifest.csv") if self.args.resume else self.records
            if self.args.resume:
                for item in self.audit:
                    if item["event"] == "replacement":
                        starting = [item["new"] if r["asset_id"] == item["old"]["asset_id"] else r for r in starting]
            for start in range(0, max(self.args.sizes), 100):
                block = starting[start:min(start + 100, max(self.args.sizes))]
                selected.extend(block)
                self.used.update(r["asset_id"] for r in block)
            for start in range(0, len(selected), 100):
                block = selected[start:start + 100]
                await self.budget.acquire()
                response = await client.post(f"{bench.app.CLOB}/books", json=[{"token_id": r["asset_id"]} for r in block])
                response.raise_for_status()
                raw = response.json()
                ids = {r["asset_id"] for r in raw}
                await self.repair(client, selected, {r["asset_id"] for r in block} - ids)
                for item in raw:
                    bench.validate_payload(item, item["asset_id"])
            research.write_csv(self.args.output / "initial_manifest.csv", selected)
            cap = 50
            for old in self.stages:
                if "429" in old["http_statuses"]:
                    previous_good = [s["target_rps"] for s in self.stages
                                     if s["batch_size"] == old["batch_size"] and achieved(s)]
                    cap = min(cap, max(previous_good or [5]))
            for size in self.args.sizes:
                subset = selected[:size]
                previous = [s for s in self.stages if s["batch_size"] == size]
                if any(s["kind"].startswith("confirm") and achieved(s) for s in previous):
                    continue
                trials = [s for s in previous if s["kind"] == "explore"]
                for rate in self.args.rates:
                    if rate > cap:
                        continue
                    if any(s["target_rps"] == rate and not s["stop_reason"] for s in trials):
                        continue
                    stage = await self.measure(client, subset, rate, self.args.seconds, "explore")
                    selected[:size] = subset
                    trials.append(stage)
                    if "429" in stage["http_statuses"]:
                        cap = max([s["target_rps"] for s in trials if achieved(s)] or [5])
                        break
                    if not clean(stage) or not achieved(stage):
                        break
                candidates = [s for s in trials if clean(s)]
                if not candidates:
                    continue
                best = max(candidates, key=lambda s: s["complete_refreshes_per_second_including_drain"])
                confirm_rate = min(best["target_rps"], max(1, math.floor(best["actual_issue_rps"] * .95))) if not achieved(best) else best["target_rps"]
                confirm = await self.measure(client, subset, confirm_rate, self.args.confirm_seconds, "confirm")
                # If a longer run fails or cannot hold the target, verify a lower rate.
                if not achieved(confirm):
                    fallback = max(1, math.floor(min(confirm_rate * .8, confirm["actual_issue_rps"] * .85)))
                    await self.measure(client, subset, fallback, self.args.confirm_seconds, "confirm_fallback")
                selected[:size] = subset
            research.write_csv(self.args.output / "final_manifest.csv", selected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("batch_sweep_results"))
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--resume", action="store_true", help="Resume saved stages in an existing output directory")
    parser.add_argument("--sizes", type=int, nargs="+", default=[1, 10, 25, 50, 100, 250, 500])
    parser.add_argument("--rates", type=float, nargs="+", default=[5, 10, 20, 30, 40, 45, 50])
    parser.add_argument("--seconds", type=float, default=12)
    parser.add_argument("--confirm-seconds", type=float, default=30)
    args = parser.parse_args()
    if any(not 1 <= s <= 500 for s in args.sizes) or args.sizes != sorted(set(args.sizes)):
        parser.error("sizes must be distinct increasing counts in 1..500")
    if any(not 0 < r <= 50 for r in args.rates) or args.rates != sorted(set(args.rates)):
        parser.error("rates must be distinct increasing values in (0,50]")
    if not 0 < args.seconds <= 60 or not 0 < args.confirm_seconds <= 60:
        parser.error("stage durations must be in (0,60]")
    args.output.mkdir(parents=True, exist_ok=args.resume)
    if args.manifest:
        records = research.read_manifest(args.manifest)
    else:
        universe = args.output / "universe"
        universe.mkdir(exist_ok=args.resume)
        if not args.resume:
            research.discover(universe, 1200)
        records = research.read_manifest(universe / "manifest.csv")
        # Use one nested sample throughout, spreading depth/category across sizes.
        random.Random(20261030).shuffle(records)
    if len({r["asset_id"] for r in records}) != len(records) or len(records) < max(args.sizes):
        raise ValueError("Need enough distinct book IDs in manifest")
    config = {**vars(args), "output": str(args.output), "manifest": str(args.manifest),
              "python": sys.executable, "started_utc": datetime.now(timezone.utc).isoformat(),
              "request_budget": "500 POST /books calls / sliding 10 seconds including setup",
              "max_in_flight": 32, "discovery_seed": 20261030}
    if not args.resume:
        (args.output / "config.json").write_text(json.dumps(config, indent=2))
    asyncio.run(Sweep(args, records).run())


if __name__ == "__main__":
    main()
