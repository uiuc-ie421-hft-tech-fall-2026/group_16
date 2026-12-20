"""Readers that turn recorded data into Feeds: the autumn 2026 recording, a run of our own recorder, any CSV."""

import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .model import Feed

SLEEP_JUMP_NS = 10**9      # wall minus monotonic time moving this much means the laptop slept


def nanoseconds(column):
    """Timestamps (text, datetimes or integer ns) as int64 ns since the epoch, plus a missing mask."""
    if pd.api.types.is_integer_dtype(column):
        if (column > np.iinfo(np.int64).max).any():
            raise ValueError(f"{column.name}: timestamp exceeds signed int64 nanoseconds")
        stamps = column.to_numpy(dtype=np.int64, na_value=np.iinfo(np.int64).min)
        return stamps, stamps == np.iinfo(np.int64).min
    if pd.api.types.is_float_dtype(column) and column.notna().any():
        raise ValueError(f"{column.name}: floating timestamps cannot preserve epoch nanoseconds")
    t = pd.to_datetime(column, utc=True, format="mixed").dt.tz_localize(None).astype("datetime64[ns]")
    missing = t.isna().to_numpy()
    return t.to_numpy().view(np.int64), missing


def receipts(column):
    stamps, missing = nanoseconds(column)
    if missing.any():
        raise ValueError(f"{column.name}: {int(missing.sum())} missing receipt timestamps")
    return stamps


def recorder_block(folder, day, hour=0, hours=2):
    """Binance trades and Polymarket quotes from part of one UTC day of the autumn 2026 recording.

    tools/signal_lab/recorder_fetch.py downloads the files. One server stamped both feeds with its own clock
    and kept whole milliseconds. Rows that share a receipt and a venue stamp count as one message, and
    messages received in the same millisecond are ordered by venue stamp."""
    first = pd.Timestamp(day, tz="UTC").value // 1_000_000 + round(hour * 3_600_000)
    last = first + round(hours * 3_600_000)
    window = [("receivedTimestampMs", ">=", first), ("receivedTimestampMs", "<", last)]
    parts = {"binance": ("btc", []), "polymarket": ("polymarket", [("eventType", "==", "price_change")])}
    feeds, notes = [], {}
    for name, (subfolder, kind) in parts.items():
        raw = pq.read_table(Path(folder) / subfolder / f"{day}.parquet", filters=window + kind,
                            columns=["receivedTimestampMs", "exchangeTimestampMs"])
        stamps = np.unique(np.column_stack([c.to_numpy() for c in raw.columns]), axis=0) * 1_000_000
        feeds.append(Feed(name, stamps[:, 0], stamps[:, 1]))
        notes[name] = {"rows": raw.num_rows, "messages": len(stamps),
                       "rule": "distinct (receipt, venue stamp) pairs, both in whole ms"}
    return feeds, notes


def live_run(folder, binance_stamp="T"):
    """Binance aggTrade and Polymarket events from one recorder run of tools/speed_bump/live_recorder.

    Returns feeds on two receipt clocks: "wall", the laptop's UTC clock, and "monotonic", its monotonic
    clock anchored to UTC at the first record, which no clock adjustment can move. Reading stops at the
    first sleep, after which the monotonic clock no longer counts elapsed time. Also returns wall minus
    anchored monotonic receipt for every message: how the wall clock moved, a check on the model's drift."""
    folder = Path(folder)
    meta_path = folder / "meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    files = meta.get("files") or sorted(p.name for p in folder.glob("capture-*.jsonl.gz"))
    columns = {name: {"wall": [], "mono": [], "venue": []} for name in ("binance", "polymarket")}
    anchor, slept, records = None, None, 0
    for name in files:
        with gzip.open(folder / name, "rt", encoding="utf-8") as stream:
            for line in stream:
                record = json.loads(line)
                wall = record["receive_utc_us"] * 1000
                if anchor is None:
                    anchor = (wall, record["receive_monotonic_ns"])
                mono = anchor[0] + record["receive_monotonic_ns"] - anchor[1]
                if abs(wall - mono) > SLEEP_JUMP_NS:
                    slept = wall
                    break
                records += 1
                message = record["message"]
                if record["source"] == "binance":
                    if isinstance(message, dict) and message.get("e") == "aggTrade":
                        stamps = [int(message[binance_stamp]) * 1_000_000]
                        target = columns["binance"]
                    else:
                        continue
                else:
                    events = message if isinstance(message, list) else [message]
                    stamps = [int(e["timestamp"]) * 1_000_000 for e in events
                              if isinstance(e, dict) and "timestamp" in e]
                    target = columns["polymarket"]
                for stamp in stamps:
                    target["wall"].append(wall)
                    target["mono"].append(mono)
                    target["venue"].append(stamp)
        if slept is not None:
            break
    feeds = {"wall": [], "monotonic": []}
    check = []
    for name, c in columns.items():
        wall, mono, venue = (np.asarray(c[k], dtype=np.int64) for k in ("wall", "mono", "venue"))
        feeds["wall"].append(Feed(name, wall, venue))
        feeds["monotonic"].append(Feed(name, mono, venue))
        check.append(pd.DataFrame({"wall_ns": wall, "mono_ns": mono}))
    notes = {"run": folder.name, "binance_stamp": binance_stamp, "records_read": records,
             "stopped_at_first_sleep_utc": None if slept is None else pd.Timestamp(slept, tz="UTC").isoformat(),
             "messages": {name: len(c["venue"]) for name, c in columns.items()}}
    return feeds, notes, pd.concat(check, ignore_index=True).sort_values("wall_ns", ignore_index=True)


def table(path, feed="feed", recv="recv", venue="venue"):
    """Any CSV or Parquet file with a feed column, a receipt column and an optional venue-stamp column.

    Timestamps may be ISO text or integer nanoseconds. Rows with no venue stamp make a receipt-only feed
    when the whole feed lacks them, and are dropped otherwise."""
    path = Path(path)
    if path.suffix == ".parquet":
        raw = pd.read_parquet(path, dtype_backend="numpy_nullable")
    else:
        raw = pd.read_csv(path, engine="pyarrow", dtype_backend="numpy_nullable")
    raw["_row"] = np.arange(len(raw))
    raw["_recv"] = receipts(raw[recv])
    if raw[feed].isna().any():
        raise ValueError(f"{feed}: missing feed labels")
    if venue in raw:
        raw["_venue"], missing = nanoseconds(raw[venue])
    else:
        raw["_venue"], missing = 0, np.ones(len(raw), dtype=bool)
    raw["_stamped"] = ~missing
    feeds = []
    for name, part in raw.groupby(feed, sort=True):
        if part["_stamped"].any():
            part = part[part["_stamped"]]
            feeds.append(Feed(str(name), part["_recv"].to_numpy(), part["_venue"].to_numpy(),
                              rows=part["_row"].to_numpy()))
        else:
            feeds.append(Feed(str(name), part["_recv"].to_numpy(), rows=part["_row"].to_numpy()))
    return feeds
