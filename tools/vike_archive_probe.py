#!/usr/bin/env python3
"""Inventory Vike's Polymarket archive and inspect bounded local downloads."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import statistics
import sys
from typing import Any, Iterable

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import requests


ARCHIVE = "https://data.vike.io/archive"
STREAMS = ("book_events", "trades", "l1_quotes")
TIME_COLUMNS = ("ts", "timestamp", "local_ts")


def mib(value: int) -> str:
    return f"{value / (1024 * 1024):,.1f} MiB"


def get_json(url: str, timeout: int = 60) -> dict[str, Any]:
    response = requests.get(url, timeout=timeout)
    response.raise_for_status()
    return response.json()


def read_manifest(path: Path | None) -> dict[str, Any]:
    if path:
        return json.loads(path.read_text())
    return get_json(f"{ARCHIVE}/manifest.json")


def day_records(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    days = sorted(manifest.get("dates", []), key=lambda item: item["date"])
    if not days:
        raise ValueError("manifest has no date partitions")
    return days


def missing_dates(days: Iterable[dict[str, Any]]) -> list[str]:
    parsed = [date.fromisoformat(day["date"]) for day in days]
    present = set(parsed)
    cursor = parsed[0]
    result = []
    while cursor <= parsed[-1]:
        if cursor not in present:
            result.append(cursor.isoformat())
        cursor = date.fromordinal(cursor.toordinal() + 1)
    return result


def summarize_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    days = day_records(manifest)
    result: dict[str, Any] = {
        "generated_at": manifest.get("generated_at"),
        "partitioning": manifest.get("partitioning"),
        "license": manifest.get("license"),
        "first_date": days[0]["date"],
        "last_date": days[-1]["date"],
        "partition_days": len(days),
        "missing_dates": missing_dates(days),
        "streams": {},
    }
    for stream in STREAMS:
        entries = [day["streams"][stream] for day in days if stream in day.get("streams", {})]
        byte_values = [int(item["bytes"]) for item in entries if item.get("bytes") is not None]
        row_values = [int(item["rows"]) for item in entries if item.get("rows") is not None]
        latest_day = next((day for day in reversed(days) if stream in day.get("streams", {})), None)
        result["streams"][stream] = {
            "partition_days": len(entries),
            "days_with_byte_counts": len(byte_values),
            "days_with_row_counts": len(row_values),
            "total_bytes": sum(byte_values),
            "total_rows": sum(row_values),
            "daily_bytes_min": min(byte_values) if byte_values else None,
            "daily_bytes_median": int(statistics.median(byte_values)) if byte_values else None,
            "daily_bytes_max": max(byte_values) if byte_values else None,
            "daily_rows_min": min(row_values) if row_values else None,
            "daily_rows_median": int(statistics.median(row_values)) if row_values else None,
            "daily_rows_max": max(row_values) if row_values else None,
            "latest": ({"date": latest_day["date"], **latest_day["streams"][stream]}
                       if latest_day else None),
        }
    family_groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in manifest.get("families", []):
        family_groups.setdefault((item["asset"], item["tenor"]), []).append(item)
    result["families"] = []
    for (asset, tenor), entries in sorted(family_groups.items()):
        ordered = sorted(entries, key=lambda item: item["date"])
        streams = {}
        for stream in STREAMS:
            metadata = [item["streams"][stream] for item in ordered
                        if stream in item.get("streams", {})]
            byte_values = [int(item["bytes"]) for item in metadata if item.get("bytes") is not None]
            row_values = [int(item["rows"]) for item in metadata if item.get("rows") is not None]
            streams[stream] = {
                "partitions": len(metadata),
                "total_bytes": sum(byte_values),
                "total_rows": sum(row_values),
                "daily_bytes_median": int(statistics.median(byte_values)) if byte_values else None,
                "daily_rows_median": int(statistics.median(row_values)) if row_values else None,
            }
        result["families"].append({
            "asset": asset,
            "tenor": tenor,
            "first_date": ordered[0]["date"],
            "last_date": ordered[-1]["date"],
            "partition_records": len(ordered),
            "streams": streams,
        })
    return result


def print_manifest(summary: dict[str, Any]) -> None:
    print(
        f"archive: {summary['first_date']} .. {summary['last_date']} "
        f"({summary['partition_days']} daily partitions, "
        f"{len(summary['missing_dates'])} missing calendar days)"
    )
    if summary.get("generated_at"):
        print(f"manifest generated: {summary['generated_at']}")
    for name, stream in summary["streams"].items():
        median_bytes = stream["daily_bytes_median"]
        median_rows = stream["daily_rows_median"]
        print(
            f"{name:12} {stream['partition_days']:4} days  "
            f"total={mib(stream['total_bytes'])} rows={stream['total_rows']:,}  "
            f"daily median={mib(median_bytes) if median_bytes is not None else 'unknown'} "
            f"({f'{median_rows:,}' if median_rows is not None else 'unknown'} rows; "
            f"row counts known for {stream['days_with_row_counts']}/{stream['partition_days']} days)"
        )
    print("family partitions:")
    for family in summary["families"]:
        book = family["streams"]["book_events"]
        print(
            f"  {family['asset']}/{family['tenor']:<5} "
            f"{family['first_date']}..{family['last_date']}  "
            f"book days={book['partitions']:3} "
            f"median={mib(book['daily_bytes_median']) if book['daily_bytes_median'] is not None else 'unknown'}"
        )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def scalar_min_max(path: Path, name: str) -> tuple[Any, Any] | None:
    parquet = pq.ParquetFile(path)
    if name not in parquet.schema_arrow.names:
        return None
    low = high = None
    for batch in parquet.iter_batches(columns=[name], batch_size=262_144):
        column = batch.column(0)
        if column.null_count == len(column):
            continue
        batch_low = pc.min(column).as_py()
        batch_high = pc.max(column).as_py()
        low = batch_low if low is None or batch_low < low else low
        high = batch_high if high is None or batch_high > high else high
    return low, high


def distinct_count(path: Path, name: str) -> int | None:
    parquet = pq.ParquetFile(path)
    if name not in parquet.schema_arrow.names:
        return None
    values: set[Any] = set()
    for batch in parquet.iter_batches(columns=[name], batch_size=262_144):
        values.update(value for value in batch.column(0).to_pylist() if value is not None)
    return len(values)


def value_counts(path: Path, name: str) -> dict[str, int] | None:
    parquet = pq.ParquetFile(path)
    if name not in parquet.schema_arrow.names:
        return None
    counts: Counter[str] = Counter()
    for batch in parquet.iter_batches(columns=[name], batch_size=262_144):
        counts.update(
            value.decode(errors="replace") if isinstance(value, bytes) else str(value)
            for value in batch.column(0).to_pylist()
            if value is not None
        )
    return dict(counts.most_common())


def render_time(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, int):
        seconds = value / 1000 if value > 10_000_000_000 else value
        return datetime.fromtimestamp(seconds, timezone.utc).isoformat()
    return str(value)


def inspect_parquet(path: Path) -> dict[str, Any]:
    parquet = pq.ParquetFile(path)
    times = {}
    primary_bounds = None
    for column in TIME_COLUMNS:
        bounds = scalar_min_max(path, column)
        if bounds:
            times[column] = {"min": render_time(bounds[0]), "max": render_time(bounds[1])}
            if primary_bounds is None and column in ("ts", "timestamp"):
                primary_bounds = bounds
    duration_seconds = None
    if primary_bounds and all(isinstance(value, (int, float)) for value in primary_bounds):
        scale = 1000 if max(primary_bounds) > 10_000_000_000 else 1
        duration_seconds = (primary_bounds[1] - primary_bounds[0]) / scale
    rows = parquet.metadata.num_rows
    return {
        "path": str(path.resolve()),
        "bytes": path.stat().st_size,
        "sha256": sha256(path),
        "rows": rows,
        "row_groups": parquet.metadata.num_row_groups,
        "columns": parquet.schema_arrow.names,
        "condition_count": distinct_count(path, "condition_id"),
        "token_count": distinct_count(path, "token_id"),
        "event_types": value_counts(path, "event_type"),
        "time_bounds": times,
        "duration_seconds": duration_seconds,
        "rows_per_second": rows / duration_seconds if duration_seconds else None,
    }


def download(url: str, target: Path, expected: int | None, max_bytes: int, api_key: str | None) -> Path:
    if expected and expected > max_bytes:
        raise ValueError(
            f"refusing {mib(expected)} download above --max-bytes={max_bytes}; "
            "increase the bound explicitly"
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    headers = {"X-API-KEY": api_key} if api_key else {}
    with requests.get(url, headers=headers, stream=True, timeout=600) as response:
        response.raise_for_status()
        declared = response.headers.get("Content-Length")
        if declared and int(declared) > max_bytes:
            raise ValueError(f"server declared {mib(int(declared))}, above --max-bytes")
        written = 0
        with partial.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1 << 20):
                written += len(chunk)
                if written > max_bytes:
                    raise ValueError(f"download crossed --max-bytes after {mib(written)}")
                handle.write(chunk)
    if expected is not None and written != expected:
        raise ValueError(f"downloaded {written} bytes; manifest expected {expected}")
    partial.replace(target)
    return target


def choose_day(days: list[dict[str, Any]], selector: str) -> dict[str, Any]:
    if selector == "newest":
        return days[-1]
    if selector == "oldest":
        return days[0]
    for day in days:
        if day["date"] == selector:
            return day
    raise ValueError(f"date {selector!r} is absent from the manifest")


def choose_family_day(manifest: dict[str, Any], family: str, selector: str) -> dict[str, Any]:
    try:
        asset, tenor = family.split("/", 1)
    except ValueError as error:
        raise ValueError("--family must look like btc/5m") from error
    allowed = set("abcdefghijklmnopqrstuvwxyz0123456789_-")
    if not asset or not tenor or not set(asset) <= allowed or not set(tenor) <= allowed:
        raise ValueError("--family contains unsupported path characters")
    entries = sorted(
        (item for item in manifest.get("families", [])
         if item["asset"] == asset and item["tenor"] == tenor),
        key=lambda item: item["date"],
    )
    if not entries:
        raise ValueError(f"family {family!r} is absent from the manifest")
    selected = choose_day(entries, selector)
    return {**selected, "asset": asset, "tenor": tenor}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-file", type=Path, help="read a saved manifest instead of the network")
    parser.add_argument("--inspect-only", action="store_true",
                        help="skip the manifest request and only inspect --inspect files")
    parser.add_argument("--save-manifest", type=Path, help="save the fetched manifest")
    parser.add_argument("--json-output", type=Path, help="write inventory and inspections as JSON")
    parser.add_argument("--inspect", type=Path, action="append", default=[], help="inspect a local Parquet file")
    parser.add_argument("--download-sample", action="append", choices=STREAMS, default=[])
    parser.add_argument("--download-date", help="newest, oldest, or YYYY-MM-DD")
    parser.add_argument("--family", help="optional family partition, for example btc/5m")
    parser.add_argument("--stream", action="append", choices=STREAMS, default=[])
    parser.add_argument("--output-dir", type=Path, default=Path("data/local/vike"))
    parser.add_argument("--max-bytes", type=int, default=250 * 1024 * 1024,
                        help="per-file safety limit (default: 250 MiB)")
    args = parser.parse_args()

    try:
        if args.family and not args.download_date:
            raise ValueError("--family requires --download-date")
        if args.inspect_only and (args.download_sample or args.download_date or args.save_manifest):
            raise ValueError("--inspect-only cannot be combined with manifest or download actions")
        manifest = None if args.inspect_only else read_manifest(args.manifest_file)
        if manifest is not None and args.save_manifest:
            args.save_manifest.parent.mkdir(parents=True, exist_ok=True)
            args.save_manifest.write_text(json.dumps(manifest, indent=2) + "\n")
        summary = summarize_manifest(manifest) if manifest is not None else None
        if summary is not None:
            print_manifest(summary)
        inspected = [inspect_parquet(path) for path in args.inspect]

        for stream in args.download_sample:
            target = args.output_dir / "samples" / f"{stream}.parquet"
            path = download(f"{ARCHIVE}/samples/{stream}.parquet", target, None,
                            args.max_bytes, None)
            inspected.append(inspect_parquet(path))

        if args.download_date:
            assert manifest is not None
            api_key = os.environ.get("VIKE_API_KEY")
            if not api_key:
                raise ValueError("VIKE_API_KEY is required for full daily partitions")
            selected = (choose_family_day(manifest, args.family, args.download_date)
                        if args.family else choose_day(day_records(manifest), args.download_date))
            streams = args.stream or ["trades"]
            for stream in streams:
                metadata = selected.get("streams", {}).get(stream)
                if not metadata:
                    raise ValueError(f"{stream} is absent on {selected['date']}")
                if args.family:
                    family_path = f"asset={selected['asset']}/tenor={selected['tenor']}"
                    target = (args.output_dir / family_path / selected["date"] /
                              f"{stream}.parquet")
                    url = (f"{ARCHIVE}/venue=polymarket/{family_path}/"
                           f"date={selected['date']}/{stream}.parquet")
                else:
                    target = args.output_dir / selected["date"] / f"{stream}.parquet"
                    url = f"{ARCHIVE}/venue=polymarket/date={selected['date']}/{stream}.parquet"
                path = download(url, target, int(metadata["bytes"]), args.max_bytes, api_key)
                inspected.append(inspect_parquet(path))

        for item in inspected:
            rate = (f", {item['rows_per_second']:,.1f} rows/s"
                    if item["rows_per_second"] is not None else "")
            print(
                f"file: {item['path']}\n"
                f"  {mib(item['bytes'])}, {item['rows']:,} rows, "
                f"conditions={item['condition_count']}, tokens={item['token_count']}{rate}\n"
                f"  time={json.dumps(item['time_bounds'], sort_keys=True)}"
            )
        report = {"manifest": summary, "files": inspected}
        if args.json_output:
            args.json_output.parent.mkdir(parents=True, exist_ok=True)
            args.json_output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        return 0
    except (OSError, ValueError, requests.RequestException, json.JSONDecodeError, pa.ArrowException) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
