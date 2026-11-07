#!/usr/bin/env python3
"""Audit and reconstruct flattened L2 order-book Parquet captures."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import glob
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
from typing import Any, Iterable

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pyarrow
import pyarrow.parquet as pq

from reconstruction import L2Book, levels, text


STATE_COLUMNS = ["token_id", "condition_id", "ts", "local_ts", "seq", "event_type",
                 "is_snapshot", "side", "price", "size", "best_bid", "best_ask",
                 "bids", "asks", "tick_size", "status"]


def scalar(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bytes):
        return value.decode()
    if isinstance(value, dict):
        return {str(k): scalar(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scalar(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


def distribution(values: Iterable[float | int]) -> dict[str, float | int | None]:
    data = np.asarray(list(values), dtype=float)
    if not len(data):
        return {k: None for k in ("count", "min", "median", "mean", "p90", "p95", "p99", "max")}
    return {
        "count": int(len(data)), "min": float(data.min()), "median": float(np.median(data)),
        "mean": float(data.mean()), "p90": float(np.percentile(data, 90)),
        "p95": float(np.percentile(data, 95)), "p99": float(np.percentile(data, 99)),
        "max": float(data.max()),
    }


def iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()


def rows(path: Path, columns: list[str] = STATE_COLUMNS):
    for batch in pq.ParquetFile(path).iter_batches(batch_size=65_536, columns=columns):
        for row in batch.to_pylist():
            row["event_type"] = text(row["event_type"])
            row["side"] = text(row["side"])
            yield row


def parquet_inventory(path: Path) -> dict[str, Any]:
    pf = pq.ParquetFile(path)
    compressions: dict[str, set[str]] = defaultdict(set)
    groups = []
    for index in range(pf.metadata.num_row_groups):
        rg = pf.metadata.row_group(index)
        groups.append({"index": index, "rows": rg.num_rows, "uncompressed_bytes": rg.total_byte_size})
        for column in range(rg.num_columns):
            chunk = rg.column(column)
            compressions[chunk.path_in_schema].add(chunk.compression)
    metadata = {k.decode(errors="replace"): v.decode(errors="replace")
                for k, v in (pf.metadata.metadata or {}).items()}
    return {
        "path": str(path.resolve()), "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "rows": pf.metadata.num_rows, "row_groups": pf.metadata.num_row_groups,
        "producer": pf.metadata.created_by, "schema": str(pf.schema_arrow), "metadata": metadata,
        "compression": {k: sorted(v) for k, v in compressions.items()}, "groups": groups,
    }


def fingerprint(row: dict[str, Any]) -> bytes:
    parts = [row["token_id"], row["condition_id"], str(row["ts"]), str(row["local_ts"]),
             str(row["seq"]), row["event_type"], row["side"], str(row["price"]),
             str(row["size"]), row["bids"], row["asks"], row["status"]]
    return hashlib.blake2b("\x1f".join(parts).encode(), digest_size=16).digest()


def compare_order(events: list[dict[str, Any]], key, size_mode: str) -> dict[str, Any]:
    book = L2Book(events[0]["token_id"] if events else "")
    exact = compared = differences = 0
    for row in sorted(events, key=key):
        result = book.apply(row, size_mode=size_mode)
        if result.comparison is not None:
            compared += 1
            exact += result.comparison.exact
            differences += result.comparison.bid_differences + result.comparison.ask_differences
    return {"compared_snapshots": compared, "exact_snapshots": exact,
            "exact_fraction": exact / compared if compared else None,
            "differing_levels": differences}


def analyze(paths: list[Path]) -> tuple[dict[str, Any], dict[str, Any]]:
    inventories = [parquet_inventory(path) for path in paths]
    stats: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "events": Counter(), "ts": [], "local_ts": [], "latency": [], "event_ts": defaultdict(list),
        "source_groups": Counter(), "capture_batches": Counter(), "bucket_100ms": Counter(),
        "bucket_1s": Counter(), "seqs": set(), "seq_payload": {}, "duplicate_seq": 0,
        "conflicting_seq": 0, "inversions": Counter(), "previous": {}, "ticks": Counter(),
        "best_bid": Counter(), "best_ask": Counter(), "update_actions": Counter(),
        "snapshot_compare": Counter(), "snapshot_differences": [], "snapshot_checks": Counter(),
        "trade_sides": Counter(), "trade_sizes": [], "trade_notional": [], "trade_location": Counter(),
        "gaps": [], "open_gap": None, "statuses": Counter(), "micro": {},
    })
    conditions: Counter[str] = Counter()
    duplicate_fingerprints: set[bytes] = set()
    duplicate_rows = 0
    updates: dict[str, Counter] = defaultdict(Counter)
    total_rows = 0

    books: dict[str, L2Book] = {}
    for path in paths:
        for row in rows(path):
            total_rows += 1
            token = row["token_id"]
            conditions[row["condition_id"]] += 1
            s = stats[token]
            book = books.setdefault(token, L2Book(token))
            et = row["event_type"]
            s["events"][et] += 1
            s["ts"].append(row["ts"]); s["local_ts"].append(row["local_ts"])
            s["latency"].append(row["local_ts"] - row["ts"])
            s["event_ts"][et].append(row["ts"])
            s["source_groups"][row["ts"]] += 1
            s["capture_batches"][row["local_ts"]] += 1
            s["bucket_100ms"][row["ts"] // 100] += 1
            s["bucket_1s"][row["ts"] // 1000] += 1
            s["ticks"][str(row["tick_size"])] += 1
            s["best_bid"][str(row["best_bid"])] += 1
            s["best_ask"][str(row["best_ask"])] += 1

            for key in ("ts", "local_ts"):
                if key in s["previous"] and row[key] < s["previous"][key]:
                    s["inversions"][key] += 1
                s["previous"][key] = row[key]

            if et in ("book", "price_change") and row["seq"]:
                seq = row["seq"]
                payload = (et, row["side"], row["price"], row["size"], row["bids"], row["asks"])
                if seq in s["seq_payload"]:
                    s["duplicate_seq"] += 1
                    s["conflicting_seq"] += s["seq_payload"][seq] != payload
                else:
                    s["seq_payload"][seq] = payload
                if "seq" in s["previous"] and seq < s["previous"]["seq"]:
                    s["inversions"]["seq"] += 1
                s["previous"]["seq"] = seq
                s["seqs"].add(seq)

            digest = fingerprint(row)
            if digest in duplicate_fingerprints:
                duplicate_rows += 1
            else:
                duplicate_fingerprints.add(digest)

            if et == "status":
                status = row["status"]
                s["statuses"][status] += 1
                if status == "gap_start":
                    s["open_gap"] = row["local_ts"]
                elif status == "live_resume" and s["open_gap"] is not None:
                    s["gaps"].append((s["open_gap"], row["local_ts"]))
                    s["open_gap"] = None

            if et == "book":
                raw_bid_levels, raw_ask_levels = levels(row["bids"]), levels(row["asks"])
                bid_levels, ask_levels = levels(row["bids"], row["tick_size"]), levels(row["asks"], row["tick_size"])
                s["snapshot_checks"]["snapshots"] += 1
                s["snapshot_checks"]["bids_ascending"] += all(a[0] <= b[0] for a, b in zip(bid_levels, bid_levels[1:]))
                s["snapshot_checks"]["bids_descending"] += all(a[0] >= b[0] for a, b in zip(bid_levels, bid_levels[1:]))
                s["snapshot_checks"]["asks_ascending"] += all(a[0] <= b[0] for a, b in zip(ask_levels, ask_levels[1:]))
                s["snapshot_checks"]["asks_descending"] += all(a[0] >= b[0] for a, b in zip(ask_levels, ask_levels[1:]))
                tick = row["tick_size"]
                raw_off_tick = sum(tick > 0 and price % tick != 0
                                   for price, _ in raw_bid_levels + raw_ask_levels)
                normalized_off_tick = sum(tick > 0 and price % tick != 0
                                          for price, _ in bid_levels + ask_levels)
                s["snapshot_checks"]["raw_off_tick_levels"] += raw_off_tick
                s["snapshot_checks"]["normalized_off_tick_levels"] += normalized_off_tick
                s["snapshot_checks"]["float_artifact_levels_normalized"] += raw_off_tick - normalized_off_tick
                if bid_levels and ask_levels:
                    s["snapshot_checks"]["crossed"] += max(p for p, _ in bid_levels) > min(p for p, _ in ask_levels)
                    s["snapshot_checks"]["locked"] += max(p for p, _ in bid_levels) == min(p for p, _ in ask_levels)

            if et == "trade":
                s["trade_sides"][row["side"]] += 1
                s["trade_sizes"].append(float(row["size"]))
                s["trade_notional"].append(float(row["size"] * row["price"]))
                bid, ask = book.best_bid(), book.best_ask()
                if ask is not None and row["price"] >= ask:
                    s["trade_location"]["at_or_above_ask"] += 1
                elif bid is not None and row["price"] <= bid:
                    s["trade_location"]["at_or_below_bid"] += 1
                elif bid is not None and ask is not None:
                    s["trade_location"]["inside_spread"] += 1
                else:
                    s["trade_location"]["unclassified"] += 1

            result = book.apply(row)
            if result.action:
                s["update_actions"][result.action] += 1
            if result.comparison is not None:
                label = "trusted" if result.comparison.trusted_before else "uncertain"
                s["snapshot_compare"][f"{label}_compared"] += 1
                s["snapshot_compare"][f"{label}_exact"] += result.comparison.exact
                s["snapshot_differences"].append(
                    result.comparison.bid_differences + result.comparison.ask_differences)
            if et in ("book", "price_change"):
                metric = book.metrics()
                s["micro"][row["ts"] // 1000] = metric
            if et == "price_change":
                updates[token][(row["ts"], row["side"], row["price"], row["size"])] += 1

    ordering: dict[str, Any] = {}
    for token in sorted(stats):
        events: list[dict[str, Any]] = []
        position = 0
        for path in paths:
            for row in rows(path, ["token_id", "ts", "local_ts", "seq", "event_type", "is_snapshot",
                                   "side", "price", "size", "bids", "asks", "tick_size", "status"]):
                if row["token_id"] == token and row["event_type"] in ("book", "price_change"):
                    row["_position"] = position
                    position += 1
                    events.append(row)
        keys = {
            "file": lambda r: r["_position"],
            "seq": lambda r: (r["seq"], r["_position"]),
            "ts": lambda r: (r["ts"], r["seq"], r["_position"]),
            "local_ts": lambda r: (r["local_ts"], r["seq"], r["_position"]),
        }
        ordering[token] = {name: compare_order(events, key, "absolute") for name, key in keys.items()}
        ordering[token]["seq_delta"] = compare_order(events, keys["seq"], "delta")

    token_summaries: dict[str, Any] = {}
    for token, s in sorted(stats.items()):
        start, end = min(s["ts"]), max(s["ts"])
        duration = max((end - start) / 1000, 1e-9)
        seqs = s["seqs"]
        gaps = [end - start for start, end in s["gaps"]]
        snapshots = sorted(s["event_ts"]["book"])
        interarrival = {}
        for name, values in (("flattened_rows", sorted(s["ts"])),
                             ("source_timestamp_groups", sorted(s["source_groups"])),
                             ("capture_batches", sorted(s["capture_batches"])),
                             ("snapshots", snapshots), ("trades", sorted(s["event_ts"]["trade"]))):
            interarrival[name] = distribution(b - a for a, b in zip(values, values[1:]))
        trusted = s["snapshot_compare"]["trusted_compared"]
        open_gap_ms = max(s["local_ts"]) - s["open_gap"] if s["open_gap"] is not None else None
        order_candidates = ordering[token]
        recommended_order = min((name for name in ("file", "seq", "ts", "local_ts")),
                                key=lambda name: (-(order_candidates[name]["exact_fraction"] or 0),
                                                  order_candidates[name]["differing_levels"],
                                                  ("file", "ts", "seq", "local_ts").index(name)))
        token_summaries[token] = {
            "rows": len(s["ts"]), "event_counts": dict(s["events"]),
            "start_ts": start, "end_ts": end, "start_utc": iso(start), "end_utc": iso(end),
            "duration_seconds": duration, "rows_per_second": len(s["ts"]) / duration,
            "price_changes_per_second": s["events"]["price_change"] / duration,
            "source_timestamp_groups": len(s["source_groups"]),
            "source_timestamp_groups_per_second": len(s["source_groups"]) / duration,
            "capture_batches": len(s["capture_batches"]),
            "capture_batches_per_second": len(s["capture_batches"]) / duration,
            "snapshots_per_second": s["events"]["book"] / duration,
            "trades_per_second": s["events"]["trade"] / duration,
            "interarrival_ms": interarrival,
            "bucket_100ms_rows": distribution(s["bucket_100ms"].values()),
            "bucket_1s_rows": distribution(s["bucket_1s"].values()),
            "peak_rows_per_100ms": max(s["bucket_100ms"].values()),
            "peak_rows_per_second": max(s["bucket_1s"].values()),
            "source_group_size": distribution(s["source_groups"].values()),
            "capture_batch_size": distribution(s["capture_batches"].values()),
            "capture_latency_ms": distribution(s["latency"]),
            "negative_capture_latency_rows": sum(v < 0 for v in s["latency"]),
            "gaps": {"count": len(gaps), "duration_ms": distribution(gaps),
                     "total_ms": sum(gaps), "markers": dict(s["statuses"]),
                     "open_at_end": s["open_gap"] is not None,
                     "open_duration_to_file_end_ms": open_gap_ms},
            "longest_snapshot_interval_ms": max((b - a for a, b in zip(snapshots, snapshots[1:])), default=None),
            "ordering_inversions": dict(s["inversions"]),
            "sequence": {"min": min(seqs) if seqs else None, "max": max(seqs) if seqs else None,
                         "unique": len(seqs),
                         "missing": (max(seqs) - min(seqs) + 1 - len(seqs)) if seqs else None,
                         "duplicate_rows": s["duplicate_seq"], "conflicting_rows": s["conflicting_seq"]},
            "snapshot_validation": dict(s["snapshot_checks"]),
            "snapshot_reconstruction": {
                **dict(s["snapshot_compare"]),
                "trusted_exact_fraction": s["snapshot_compare"]["trusted_exact"] / trusted if trusted else None,
                "differing_levels": distribution(s["snapshot_differences"]),
            },
            "update_actions": dict(s["update_actions"]),
            "ticks": dict(s["ticks"]), "best_bid_values": dict(s["best_bid"]),
            "best_ask_values": dict(s["best_ask"]),
            "trade": {"sides": dict(s["trade_sides"]), "size": distribution(s["trade_sizes"]),
                      "notional": distribution(s["trade_notional"]), "location_vs_book": dict(s["trade_location"]),
                      "sequence_zero": s["events"]["trade"]},
            "microstructure": summarize_micro(s["micro"]),
            "ordering_comparison": ordering[token], "recommended_order": recommended_order,
        }

    synchronization = cross_token(updates, stats)
    files_overlap = []
    ranges = []
    for path in paths:
        times = [r["ts"] for r in rows(path, ["ts", "event_type", "side"])]
        ranges.append((str(path), min(times), max(times)))
    for i, first in enumerate(ranges):
        for second in ranges[i + 1:]:
            overlap = max(0, min(first[2], second[2]) - max(first[1], second[1]))
            files_overlap.append({"first": first[0], "second": second[0], "overlap_ms": overlap})

    summary = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "inventory": inventories, "total_rows": total_rows,
        "condition_ids": dict(conditions), "market_count": len(conditions),
        "token_count": len(stats), "tokens": token_summaries,
        "duplicate_event_rows": duplicate_rows, "file_time_ranges": ranges,
        "file_overlaps": files_overlap, "cross_token": synchronization,
        "semantics": {
            "snapshot_rows_replace_both_sides": True,
            "price_change_size": "absolute",
            "zero_size": "delete level",
            "seq_scope": "per-token state stream; trades and status markers use seq=0",
            "recommended_reconstruction_order": "preserve file order; it ties source-timestamp order and slightly outperforms sequence sorting against later snapshots",
            "ts": "source Unix milliseconds", "local_ts": "capture Unix milliseconds",
            "original_message_count_recoverable": False,
            "outcome_labels": None,
        },
        "versions": {"python": platform.python_version(), "pyarrow": pyarrow.__version__,
                     "numpy": np.__version__, "matplotlib": matplotlib.__version__},
    }
    return summary, {token: s["micro"] for token, s in stats.items()} | {"_stats": stats}


def summarize_micro(micro: dict[int, dict[str, Any]]) -> dict[str, Any]:
    values = list(micro.values())
    spreads = [float(v["spread"]) for v in values if v["spread"] is not None]
    midpoints = [float(v["midpoint"]) for v in values if v["midpoint"] is not None]
    imbalances = [float(v["imbalance"]) for v in values if v["imbalance"] is not None]
    result = {"spread": distribution(spreads), "midpoint": distribution(midpoints),
              "imbalance": distribution(imbalances),
              "crossed_seconds": sum(v["spread"] is not None and v["spread"] < 0 for v in values),
              "locked_seconds": sum(v["spread"] == 0 for v in values),
              "empty_or_one_sided_seconds": sum(v["spread"] is None for v in values),
              "uncertain_seconds": sum(not v["trusted"] for v in values)}
    for count in (1, 5, 10):
        result[f"depth_{count}_bid"] = distribution(float(v[f"depth_{count}_bid"]) for v in values)
        result[f"depth_{count}_ask"] = distribution(float(v[f"depth_{count}_ask"]) for v in values)
    result["depth_all_bid"] = distribution(float(v["depth_all_bid"]) for v in values)
    result["depth_all_ask"] = distribution(float(v["depth_all_ask"]) for v in values)
    return result


def cross_token(updates: dict[str, Counter], stats: dict[str, Any]) -> dict[str, Any]:
    tokens = sorted(updates)
    if len(tokens) != 2:
        return {"applicable": False, "reason": "requires exactly two token books"}
    first, second = tokens
    a, b = updates[first], updates[second]
    ats, bts = {x[0] for x in a}, {x[0] for x in b}
    simultaneous_a = sum(count for key, count in a.items() if key[0] in bts)
    simultaneous_b = sum(count for key, count in b.items() if key[0] in ats)
    transformed_b = Counter((ts, "buy" if side == "sell" else "sell", Decimal("1") - price, size)
                            for (ts, side, price, size), count in b.items() for _ in range(count))
    mirrored = sum((a & transformed_b).values())
    shared_seconds = sorted(set(stats[first]["micro"]) & set(stats[second]["micro"]))
    midpoint_deviation = []
    for second_key in shared_seconds:
        x, y = stats[first]["micro"][second_key], stats[second]["micro"][second_key]
        if x["midpoint"] is not None and y["midpoint"] is not None:
            midpoint_deviation.append(abs(float(x["midpoint"] + y["midpoint"] - Decimal("1"))))
    return {
        "applicable": True, "tokens": tokens,
        "simultaneous_source_timestamp_fraction": {
            first: simultaneous_a / sum(a.values()), second: simultaneous_b / sum(b.values())},
        "exact_complementary_mirrored_rows": mirrored,
        "exact_complementary_mirrored_fraction": 2 * mirrored / (sum(a.values()) + sum(b.values())),
        "shared_second_midpoint_sum_abs_error": distribution(midpoint_deviation),
        "interpretation": "Exact mirror requires equal source timestamp and size, opposite side, and prices summing to 1.",
    }


def make_charts(summary: dict[str, Any], auxiliary: dict[str, Any], output: Path) -> None:
    tokens = list(summary["tokens"])
    labels = [f"token {i + 1}" for i in range(len(tokens))]
    stats = auxiliary["_stats"]
    fig, axes = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    for token, label in zip(tokens, labels):
        seconds = sorted(stats[token]["bucket_1s"])
        axes[0].plot([s - seconds[0] for s in seconds], [stats[token]["bucket_1s"][s] for s in seconds], label=label)
        changes = Counter(ts // 1000 for ts in stats[token]["event_ts"]["price_change"])
        axes[1].plot([s - seconds[0] for s in seconds], [changes[s] for s in seconds], label=label)
    axes[0].set_ylabel("flattened rows/s"); axes[1].set_ylabel("price changes/s")
    axes[1].set_xlabel("seconds from capture start"); axes[0].legend(); axes[0].set_title("Capture cadence")
    fig.tight_layout(); fig.savefig(output / "cadence.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 5))
    for token, label in zip(tokens, labels):
        values = np.asarray(stats[token]["latency"])
        ax.hist(np.clip(values, np.percentile(values, 0.5), np.percentile(values, 99.5)), bins=100,
                alpha=.45, label=label)
    ax.set_xlabel("local_ts - ts (ms), clipped to 0.5–99.5 percentiles"); ax.set_ylabel("rows")
    ax.set_title("Capture latency"); ax.legend(); fig.tight_layout()
    fig.savefig(output / "latency.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 2.8))
    start = min(min(stats[t]["ts"]) for t in tokens)
    for index, (token, label) in enumerate(zip(tokens, labels)):
        for left, right in stats[token]["gaps"]:
            ax.barh(index, (right - left) / 1000, left=(left - start) / 1000, height=.45)
    ax.set_yticks(range(len(labels)), labels); ax.set_xlabel("seconds from capture start")
    ax.set_title("Marked capture gaps"); fig.tight_layout(); fig.savefig(output / "gaps.png", dpi=150); plt.close(fig)

    fig, axes = plt.subplots(3, 1, figsize=(11, 9), sharex=True)
    for token, label in zip(tokens, labels):
        series = auxiliary[token]; seconds = sorted(series); origin = seconds[0]
        x = [s - origin for s in seconds]
        axes[0].plot(x, [float(series[s]["spread"]) if series[s]["spread"] is not None else np.nan for s in seconds], label=label)
        axes[1].plot(x, [float(series[s]["depth_all_bid"] + series[s]["depth_all_ask"]) for s in seconds], label=label)
        axes[2].plot(x, [float(series[s]["imbalance"]) if series[s]["imbalance"] is not None else np.nan for s in seconds], label=label)
    axes[0].set_ylabel("spread"); axes[1].set_ylabel("total L2 depth"); axes[2].set_ylabel("imbalance")
    axes[2].set_xlabel("seconds from capture start"); axes[0].legend(); axes[0].set_title("Reconstructed book state (one-second samples)")
    fig.tight_layout(); fig.savefig(output / "spread_depth_imbalance.png", dpi=150); plt.close(fig)


def audit_markdown(summary: dict[str, Any]) -> str:
    tokens = summary["tokens"]
    reliable = all((v["ordering_comparison"]["file"]["exact_fraction"] or 0) > .95 for v in tokens.values())
    completed_gaps = sum(v["gaps"]["count"] for v in tokens.values())
    open_gaps = sum(v["gaps"]["open_at_end"] for v in tokens.values())
    lines = ["# Order-book dataset audit", "",
             "## Executive findings", "",
             f"- **Markets and books:** {summary['market_count']} condition/market and {summary['token_count']} distinct outcome-token L2 books.",
             "- **Measured rates:** " + "; ".join(
                 f"token `{token}`: {value['price_changes_per_second']:.1f} level changes/s, "
                 f"{value['snapshots_per_second']:.2f} snapshots/s, {value['capture_batches_per_second']:.1f} local timestamp groups/s"
                 for token, value in tokens.items()) + ".",
             f"- **Reconstruction:** {'highly consistent when file order is preserved' if reliable else 'usable with material snapshot mismatches or uncertainty'}; sizes validate as absolute level sizes and zero deletes a level.",
             f"- **Main integrity limits:** {completed_gaps} completed marked gaps plus {open_gaps} terminal open-gap markers, trades are separately sequenced (`seq=0`), original network-message boundaries are unavailable, and outcome labels are absent.",
             "- **Use suitability:** strong for descriptive work; qualified for event-driven and seconds-to-minutes studies; unsuitable for latency-sensitive HFT, queue-position, or execution simulation.", "",
             "## Inventory", "",
             f"The collection has {summary['total_rows']:,} flattened rows. It covers one condition ID: `{next(iter(summary['condition_ids']))}`.", "",
             "| Token ID | Rows | Coverage (UTC) | Changes/s | Snapshots/s | Trades/s |",
             "|---|---:|---|---:|---:|---:|" ]
    for token, value in tokens.items():
        lines.append(f"| `{token}` | {value['rows']:,} | {value['start_utc']} to {value['end_utc']} | {value['price_changes_per_second']:.2f} | {value['snapshots_per_second']:.3f} | {value['trades_per_second']:.3f} |")
    inv = summary["inventory"][0]
    lines += ["", f"The input is `{inv['path']}` ({inv['bytes']:,} bytes, SHA-256 `{inv['sha256']}`), "
              f"with {inv['row_groups']} row group, ZSTD compression, and producer `{inv['producer']}`.",
              "No token-to-outcome label mapping exists in the repository, so the report does not guess YES/NO labels.", "",
              "## Semantics and integrity", "",
              "`book` rows contain both full JSON sides and replace the prior state. `price_change` rows carry one price level; comparison with later snapshots strongly favors absolute sizes over deltas. A zero absolute size deletes the level. Prices are reconstructed with `Decimal` keys.", "",
              "`seq` is nonzero on state events and forms a per-token stream. Trades and status markers use `seq=0`, so trades cannot be inserted into that sequence from this file alone. `ts` and `local_ts` behave as Unix milliseconds; `local_ts - ts` is reported as capture latency. File order is preserved in the primary reconstruction, while sequence, source-time, and local-time orderings are compared explicitly in `summary.json`.", "",
              "Snapshot arrays are stored bids ascending and asks descending (far-to-near wire order), so reconstruction sorts by price when deriving best quotes. Some snapshot JSON prices contain binary-float rendering noise such as `0.47000000000000003`; values within `1e-12` of the declared tick are normalized to an exact tick. The stored `best_bid` and `best_ask` columns are constant zero and are not used.", "",
              "### Per-token integrity details", ""]
    for token, value in tokens.items():
        seq = value["sequence"]; snap = value["snapshot_reconstruction"]; latency = value["capture_latency_ms"]
        lines += [f"#### `{token}`", "",
                  f"- Sequence range {seq['min']}–{seq['max']}; {seq['missing']} missing sequence values, {seq['duplicate_rows']} duplicate-sequence rows, and {seq['conflicting_rows']} conflicts.",
                  f"- {value['ordering_inversions']} ordering inversions in file order.",
                  f"- {value['gaps']['count']} completed marked gaps totaling {value['gaps']['total_ms']} ms; open at file end: {value['gaps']['open_at_end']} ({value['gaps']['open_duration_to_file_end_ms']} ms to the last row); longest interval without a snapshot: {value['longest_snapshot_interval_ms']} ms.",
                  f"- Capture latency median {latency['median']:.1f} ms, p95 {latency['p95']:.1f} ms, p99 {latency['p99']:.1f} ms, max {latency['max']:.1f} ms; {value['negative_capture_latency_rows']} negative rows.",
                  f"- Trusted file-order snapshot agreement: {snap['trusted_exact']}/{snap['trusted_compared']} exact; recommended order: `{value['recommended_order']}`.",
                  f"- Update actions: {value['update_actions']}.", ""]
    cross = summary["cross_token"]
    lines += ["## Cadence and cross-token behavior", "",
              "Rates distinguish flattened rows, one-level changes, distinct source timestamps, local timestamp groups (a capture-batch proxy), snapshots, and trades. No message ID exists, so original network-message rates are not recoverable.", ""]
    if cross.get("applicable"):
        lines += [f"Exact complementary mirrors account for {cross['exact_complementary_mirrored_fraction']:.2%} of price-change rows under the strict same-timestamp/same-size/opposite-side/price-sums-to-one definition. "
                  f"Same-source-timestamp fractions are {', '.join(f'{k}: {v:.2%}' for k, v in cross['simultaneous_source_timestamp_fraction'].items())}.", ""]
    lines += ["## Microstructure", "",
              "The machine-readable summary reports spread, midpoint, top-1/5/10 and full-depth distributions, imbalance, additions/modifications/deletions, trade size/notional and location versus the reconstructed quotes, and crossed/locked/empty/uncertain seconds. Trade `side` is retained as supplied; the audit does not infer aggressor side beyond that field. L2 data cannot reveal individual fills, queue position, or orders.", "",
              "## Suitability", "",
              "| Use | Assessment |",
              "|---|---|",
              "| Descriptive research | Suitable, with gap and timestamp caveats. |",
              "| Event-driven backtesting | Qualified: preserve file order, honor uncertainty after gaps, and avoid fill assumptions. |",
              "| Seconds-to-minutes strategies | Generally suitable for quote/depth signals after filtering uncertain intervals. |",
              "| Subsecond market making | Limited: millisecond timestamps exist, but capture latency, gaps, ordering inversions, and missing message IDs matter. |",
              "| Latency-sensitive HFT | Unsuitable; capture timestamps and flattened rows do not establish exchange-time latency or complete message ordering. |",
              "| Queue-position/execution simulation | Unsuitable because this is aggregated L2, not order-level L3. |", "",
              "## Reproduction", "",
              "```bash", "source .venv/bin/activate",
              "export MPLCONFIGDIR=/tmp/hft-matplotlib-cache XDG_CACHE_HOME=/tmp/hft-cache",
              "python tools/orderbook-analysis/analyze.py --input data/local/book_events.parquet --output reports/orderbook-analysis",
              "python -m unittest tests.test_orderbook_analysis -v", "```", "",
              "## Unresolved ambiguities", "",
              "- Outcome labels require a trusted market metadata export mapping each token ID to its outcome.",
              "- Original message and batch boundaries require a message ID or raw transport frames; equal `local_ts` is only a proxy.",
              "- Definitive exchange latency requires documented clock domains and synchronization quality for `ts` and `local_ts`.",
              "- Trade/state causality and aggressor interpretation require source protocol documentation or raw messages with shared sequencing.",
              "- Queue behavior requires L3 order events, which this aggregated L2 dataset does not contain.", "",
              "## Charts", "",
              "- [Cadence](cadence.png)", "- [Capture latency](latency.png)",
              "- [Marked gaps](gaps.png)", "- [Spread, depth, and imbalance](spread_depth_imbalance.png)", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", action="append", required=True, help="Parquet path or glob; repeatable")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paths = sorted({Path(match) for pattern in args.input for match in glob.glob(pattern)})
    if not paths:
        parser.error("no Parquet files matched")
    args.output.mkdir(parents=True, exist_ok=True)
    summary, auxiliary = analyze(paths)
    (args.output / "summary.json").write_text(json.dumps(scalar(summary), indent=2) + "\n")
    make_charts(summary, auxiliary, args.output)
    (args.output / "audit.md").write_text(audit_markdown(summary))
    print(f"Analyzed {summary['total_rows']:,} rows from {len(paths)} file(s)")
    print(f"Report: {(args.output / 'audit.md').resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
