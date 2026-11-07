#!/usr/bin/env python3
"""Stream a Vike book-events Parquet file and profile capture quality/cadence."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq


@dataclass
class Series:
    condition_id: str = ""
    first_ts: int | None = None
    last_ts: int | None = None
    rows: int = 0
    events: Counter[str] = field(default_factory=Counter)
    statuses: Counter[str] = field(default_factory=Counter)
    previous_seq: int | None = None
    seq_transitions: int = 0
    repeated_seq_rows: int = 0
    backward_seq: int = 0
    seq_jump_count: int = 0
    seq_missing_estimate: int = 0
    previous_ts: int | None = None
    timestamp_inversions: int = 0
    largest_timestamp_reversal_ms: int = 0
    snapshot_times: list[int] = field(default_factory=list)
    open_gap_ts: int | None = None
    gap_durations_ms: list[int] = field(default_factory=list)


def quantiles(values: list[int] | np.ndarray) -> dict[str, float | int | None]:
    array = np.asarray(values, dtype=np.int64)
    if not len(array):
        return {key: None for key in ("count", "min", "median", "p95", "p99", "max")}
    return {
        "count": int(len(array)),
        "min": int(array.min()),
        "median": float(np.median(array)),
        "p95": float(np.percentile(array, 95)),
        "p99": float(np.percentile(array, 99)),
        "max": int(array.max()),
    }


def rate(rows: int, first: int | None, last: int | None) -> float | None:
    if first is None or last is None or last <= first:
        return None
    return rows / ((last - first) / 1000)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    parquet = pq.ParquetFile(args.input)
    required = ["token_id", "condition_id", "ts", "local_ts", "seq", "event_type", "status"]
    missing = sorted(set(required) - set(parquet.schema_arrow.names))
    if missing:
        parser.error(f"missing columns: {', '.join(missing)}")

    tokens: dict[str, Series] = defaultdict(Series)
    conditions: dict[str, dict[str, Any]] = {}
    latencies: list[np.ndarray] = []
    global_events: Counter[str] = Counter()
    global_statuses: Counter[str] = Counter()

    for batch in parquet.iter_batches(columns=required, batch_size=262_144):
        data = batch.to_pydict()
        ts_array = np.asarray(data["ts"], dtype=np.int64)
        local_array = np.asarray(data["local_ts"], dtype=np.int64)
        latencies.append(local_array - ts_array)
        for token, condition, ts, seq, event, status in zip(
            data["token_id"], data["condition_id"], data["ts"], data["seq"],
            data["event_type"], data["status"]
        ):
            series = tokens[token]
            series.condition_id = condition
            series.first_ts = ts if series.first_ts is None else min(series.first_ts, ts)
            series.last_ts = ts if series.last_ts is None else max(series.last_ts, ts)
            series.rows += 1
            series.events[event] += 1
            global_events[event] += 1
            if series.previous_ts is not None and ts < series.previous_ts:
                series.timestamp_inversions += 1
                series.largest_timestamp_reversal_ms = max(
                    series.largest_timestamp_reversal_ms, series.previous_ts - ts
                )
            series.previous_ts = ts

            condition_stats = conditions.setdefault(condition, {
                "first_ts": ts, "last_ts": ts, "rows": 0, "tokens": set(),
                "events": Counter(),
            })
            condition_stats["first_ts"] = min(condition_stats["first_ts"], ts)
            condition_stats["last_ts"] = max(condition_stats["last_ts"], ts)
            condition_stats["rows"] += 1
            condition_stats["tokens"].add(token)
            condition_stats["events"][event] += 1

            if status:
                series.statuses[status] += 1
                global_statuses[status] += 1
                if status == "gap_start":
                    series.open_gap_ts = ts
                elif status == "live_resume" and series.open_gap_ts is not None:
                    series.gap_durations_ms.append(ts - series.open_gap_ts)
                    series.open_gap_ts = None

            if event == "book":
                series.snapshot_times.append(ts)

            if seq:
                if series.previous_seq is None:
                    series.previous_seq = seq
                elif seq == series.previous_seq:
                    series.repeated_seq_rows += 1
                else:
                    series.seq_transitions += 1
                    delta = seq - series.previous_seq
                    if delta < 0:
                        series.backward_seq += 1
                    elif delta > 1:
                        series.seq_jump_count += 1
                        series.seq_missing_estimate += delta - 1
                    series.previous_seq = seq

    latency = np.concatenate(latencies) if latencies else np.array([], dtype=np.int64)
    token_rows = []
    for token, series in sorted(tokens.items()):
        ordered_snapshots = np.sort(np.asarray(series.snapshot_times, dtype=np.int64))
        snapshot_intervals = np.diff(ordered_snapshots) if len(ordered_snapshots) > 1 else []
        duration_seconds = ((series.last_ts - series.first_ts) / 1000
                            if series.first_ts is not None and series.last_ts is not None else None)
        gap_total_ms = sum(series.gap_durations_ms)
        token_rows.append({
            "token_id": token,
            "condition_id": series.condition_id,
            "first_ts": series.first_ts,
            "last_ts": series.last_ts,
            "duration_seconds": duration_seconds,
            "rows": series.rows,
            "rows_per_second": rate(series.rows, series.first_ts, series.last_ts),
            "events": dict(series.events),
            "statuses": dict(series.statuses),
            "snapshot_interval_ms": quantiles(snapshot_intervals),
            "gap_duration_ms": quantiles(series.gap_durations_ms),
            "closed_gap_total_ms": gap_total_ms,
            "closed_gap_fraction": (gap_total_ms / (duration_seconds * 1000)
                                    if duration_seconds else None),
            "timestamp_order": {
                "inversions": series.timestamp_inversions,
                "largest_reversal_ms": series.largest_timestamp_reversal_ms,
            },
            "sequence": {
                "transitions": series.seq_transitions,
                "repeated_rows": series.repeated_seq_rows,
                "backward_transitions": series.backward_seq,
                "jump_transitions": series.seq_jump_count,
                "missing_sequence_estimate": series.seq_missing_estimate,
            },
            "terminal_gap_open": series.open_gap_ts is not None,
        })

    condition_rows = []
    for condition, item in sorted(conditions.items(), key=lambda pair: pair[1]["first_ts"]):
        condition_rows.append({
            "condition_id": condition,
            "first_ts": item["first_ts"],
            "last_ts": item["last_ts"],
            "duration_seconds": (item["last_ts"] - item["first_ts"]) / 1000,
            "rows": item["rows"],
            "rows_per_second": rate(item["rows"], item["first_ts"], item["last_ts"]),
            "token_count": len(item["tokens"]),
            "events": dict(item["events"]),
        })

    all_snapshot_intervals = [
        int(value)
        for series in tokens.values()
        for value in (np.diff(np.sort(np.asarray(series.snapshot_times, dtype=np.int64)))
                      if len(series.snapshot_times) > 1 else [])
    ]
    all_gap_durations = [value for series in tokens.values() for value in series.gap_durations_ms]
    report = {
        "path": str(args.input.resolve()),
        "bytes": args.input.stat().st_size,
        "rows": parquet.metadata.num_rows,
        "conditions": len(conditions),
        "tokens": len(tokens),
        "events": dict(global_events),
        "statuses": dict(global_statuses),
        "capture_latency_ms": quantiles(latency),
        "capture_latency_outliers": {
            "over_1s": int(np.count_nonzero(latency > 1_000)),
            "over_10s": int(np.count_nonzero(latency > 10_000)),
            "over_60s": int(np.count_nonzero(latency > 60_000)),
            "over_1s_fraction": (float(np.count_nonzero(latency > 1_000) / len(latency))
                                 if len(latency) else None),
        },
        "snapshot_interval_ms": quantiles(all_snapshot_intervals),
        "gap_duration_ms": quantiles(all_gap_durations),
        "tokens_with_terminal_open_gap": sum(item["terminal_gap_open"] for item in token_rows),
        "timestamp_order_totals": {
            "inversions": sum(item["timestamp_order"]["inversions"] for item in token_rows),
            "largest_reversal_ms": max(
                (item["timestamp_order"]["largest_reversal_ms"] for item in token_rows),
                default=0,
            ),
        },
        "sequence_totals": {
            key: sum(item["sequence"][key] for item in token_rows)
            for key in ("transitions", "repeated_rows", "backward_transitions",
                        "jump_transitions", "missing_sequence_estimate")
        },
        "per_condition": condition_rows,
        "per_token": token_rows,
    }
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered)
    else:
        print(rendered, end="")
    print(
        f"{report['rows']:,} rows; {report['conditions']} conditions; {report['tokens']} tokens; "
        f"events={dict(global_events)}; latency_ms={report['capture_latency_ms']}; "
        f"snapshot_interval_ms={report['snapshot_interval_ms']}; statuses={dict(global_statuses)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
