"""Audit the August BTC replay against native archive timestamps."""

from argparse import ArgumentParser
from bisect import bisect_left, bisect_right
from collections import Counter
import csv
from datetime import datetime, timezone
from decimal import Decimal
import io
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pyarrow.parquet as pq

from tools.fetch_speed_bump_data import digest
from .lead_lag import THRESHOLD_BPS
from .tape import (
    PRICE_UNIT, SECOND, STEP, book_states, exact, integer_columns, load_markets, load_oracle,
    load_reference, parquet_by_market, trades,
)

ORACLE_STREAM = "chainlink_streams_twap60s"
ORACLE_TIMES = ("observationsTimestamp", "validFromTimestamp", "receiveMicrosecondTimestamp")
POLY_TIMES = ("timestamp", "local_timestamp")
BINANCE_COLUMNS = ("agg_trade_id", "price", "quantity", "first_trade_id", "last_trade_id",
                   "trade_time_us", "buyer_is_maker", "best_match")
DEFAULT_ROOT = Path("data/local/speed-bump")


def utc(us):
    seconds, micros = divmod(us, SECOND)
    return datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=micros).isoformat()


def distribution(values):
    values = np.asarray(values, dtype=np.int64)
    return {
        "min_us": int(values.min()), "median_us": float(np.median(values)),
        "p95_us": float(np.percentile(values, 95)), "p99_us": float(np.percentile(values, 99)),
        "max_us": int(values.max()), "negative_rows": int(np.count_nonzero(values < 0)),
    }


def timestamp_pairs(source, received):
    source = np.asarray(source, dtype=np.int64)
    received = np.asarray(received, dtype=np.int64)
    return {
        "rows": len(source),
        "source_not_ms_aligned": int(np.count_nonzero(source % 1000)),
        "source_not_second_aligned": int(np.count_nonzero(source % SECOND)),
        "receipt_not_ms_aligned": int(np.count_nonzero(received % 1000)),
        "receipt_minus_source": distribution(received - source),
    }


def parquet_inventory(root, manifest):
    result = {}
    for day in manifest["dates"]:
        result[day] = {}
        for stream, fields in (("l2", POLY_TIMES), ("trades", POLY_TIMES), (ORACLE_STREAM, ORACLE_TIMES)):
            parquet = pq.ParquetFile(root / f"{stream}-{day}.parquet")
            result[day][stream] = parquet.metadata.num_rows
            for field in fields:
                if str(parquet.schema_arrow.field(field).type) != "timestamp[us]":
                    raise ValueError(f"Unexpected timestamp type for {stream} {day} {field}")
        with (root / f"BTCUSDT-aggTrades-{day}.zip").open("rb") as archive:
            if not archive.read(4).startswith(b"PK"):
                raise ValueError(f"Invalid Binance archive for {day}")
    return result


def binance_inputs(path, timestamps):
    """Find the native records used by the price grid, retaining aggregate IDs."""
    selected = {}
    with ZipFile(path) as archive, archive.open(path.stem + ".csv") as member:
        for fields in csv.reader(io.TextIOWrapper(member, encoding="ascii")):
            ts = int(fields[5])
            if ts in timestamps:
                raw = dict(zip(BINANCE_COLUMNS, fields, strict=True))
                raw["trade_time_us"] = ts
                selected[ts] = raw
    if selected.keys() != timestamps:
        raise ValueError("Missing native aggregate trade at a grid endpoint")
    return selected


def pm_stats(rows):
    source, received = zip(*((row["timestamp"], row["local_timestamp"]) for row in rows), strict=True)
    same_time = Counter(source)
    return timestamp_pairs(source, received) | {
        "event_types": dict(Counter(row["event_type"] for row in rows)),
        "source_groups": len(same_time),
        "source_groups_with_multiple_rows": sum(count > 1 for count in same_time.values()),
    }


def quote_event(label, state, grouped_rows, trigger):
    evidence = sorted((r for r in grouped_rows if r["timestamp"] == state.ts),
                      key=lambda r: r["local_timestamp"])
    raw_rows = []
    for row in evidence:
        if row["event_type"] == "book":
            bid = max(row["bid_prices"], default=None)
            ask = min(row["ask_prices"], default=None)
        else:
            bid, ask = row["best_bid"], row["best_ask"]
        raw_rows.append({
            "kind": row["event_type"], "source_us": row["timestamp"],
            "receipt_us": row["local_timestamp"], "bid": bid, "ask": ask,
            "changed_side": row["pc_side"], "changed_price": row["pc_price"],
            "new_size": row["pc_size"],
        })
    bid, ask = state.bids[0][0], state.asks[0][0]
    # Check the final venue row in the group when it carries both top prices.
    final = raw_rows[-1]
    raw_touch_matches = (Decimal(str(final["bid"])) == bid and Decimal(str(final["ask"])) == ask
                         if final["bid"] is not None and final["ask"] is not None else None)
    return {
        "label": label, "clock": "polymarket_event", "source_us": state.ts, "source_utc": utc(state.ts),
        "source_minus_binance_grid_us": state.ts - trigger,
        "pmdata_last_row_receipt_us": state.received, "pmdata_last_row_receipt_utc": utc(state.received),
        "bid": str(bid), "ask": str(ask), "mid": str(state.mid), "tick": str(state.tick),
        "raw_final_touch_matches": raw_touch_matches, "raw_rows": raw_rows,
    }


def archived_case(root, clip):
    trigger = clip["jump_us"]
    day = utc(trigger)[:10]
    market = next(m for m in load_markets(root) if m.slug == clip["market"])
    l2 = parquet_by_market(root, "l2", day, {market.slug})[market.slug]
    trade_rows = parquet_by_market(root, "trades", day, {market.slug})[market.slug]
    touch_recheck = Counter({"empty_ask_encoded_at_1": 0, "two_sided_agreement": 0,
                             "two_sided_disagreement": 0, "other_invalid_touch": 0})

    def classify_touch(_ts, packets, book, _tick):
        row = packets[-1]
        if (not book.trusted or row["event_type"] != "price_change" or not row["best_bid"]
                or not row["best_ask"]):
            return
        bid = exact(row["best_bid"], PRICE_UNIT)
        ask = exact(row["best_ask"], PRICE_UNIT)
        if ask == 1 and book.best_ask() is None:
            touch_recheck["empty_ask_encoded_at_1"] += 1
        elif 0 < bid < ask < 1:
            field = "two_sided_agreement" if (bid, ask) == (book.best_bid(), book.best_ask()) else (
                "two_sided_disagreement")
            touch_recheck[field] += 1
        else:
            touch_recheck["other_invalid_touch"] += 1

    states, checks = book_states(market, l2, observe_group=classify_touch)
    reference = load_reference(root, day)
    shock = next(j for j in reference.jumps(THRESHOLD_BPS) if j.ts == trigger)
    archive = root / f"BTCUSDT-aggTrades-{day}.zip"
    endpoints = (trigger - 2 * STEP, trigger)
    input_times = [grid - int(reference.age[reference.index(grid)]) for grid in endpoints]
    native = binance_inputs(archive, set(input_times))
    inputs = []
    for grid, ts in zip(endpoints, input_times, strict=True):
        row = native[ts]
        if float(row["price"]) != reference.at(grid):
            raise ValueError("Native Binance price did not match the grid price")
        inputs.append(row | {"clock": "binance_trade", "trade_time_utc": utc(ts), "grid_us": grid,
                             "grid_utc": utc(grid), "trade_age_us": grid - ts})

    times = [s.ts for s in states]
    left = bisect_left(times, trigger)
    right = bisect_right(times, min(trigger + SECOND, market.end - 1))
    if not left or states[left - 1].mid is None:
        raise ValueError("No valid two-sided quote before the chosen trigger")
    before = states[left - 1]
    observed = []
    for state in states[left:right]:
        if state.mid is None:
            break
        observed.append(state)
    first = next(s for s in observed if (s.mid - before.mid) * shock.direction > 0)
    full_tick = next(s for s in observed if (s.mid - before.mid) * shock.direction >= before.tick)
    quotes = [quote_event(label, s, l2, trigger) for label, s in (
        ("pre_trigger_mid", before), ("first_signed_mid_move", first), ("first_full_tick", full_tick),
    )]
    print_trade = next(t for t in trades(market, trade_rows)
                       if trigger <= t.ts < market.end and t.direction == shock.direction)
    display_full_tick = next(s[0] for s in clip["states"]
                             if s[0] >= trigger and s[1] and s[2] and s[3]
                             and (Decimal(str(s[2][0][0])) + Decimal(str(s[3][0][0]))
                                  - 2 * before.mid) * shock.direction >= 2 * before.tick)

    oracle_file = root / f"{ORACLE_STREAM}-{day}.parquet"
    oracle = integer_columns(pq.read_table(oracle_file, columns=list(ORACLE_TIMES)), ORACLE_TIMES)
    obs, valid, received = (oracle[name].to_numpy() for name in ORACLE_TIMES)
    by_observation = load_oracle(root, day)
    opening_ts = max(ts for ts in by_observation if ts <= market.start)
    opening_receipt, opening_price = by_observation[opening_ts]
    opening_row = next(row for row in oracle.to_pylist()
                       if row[ORACLE_TIMES[0]] == opening_ts and row[ORACLE_TIMES[2]] == opening_receipt)
    return {
        "market": market.slug, "start_utc": utc(market.start), "end_utc": utc(market.end),
        "trigger": {"clock": "derived_binance_trade_grid", "ts_us": trigger, "utc": utc(trigger),
                    "grid_step_us": STEP, "lookback_us": 2 * STEP, "bps": shock.bps, "inputs": inputs},
        "quotes": quotes,
        "first_aligned_print": {
            "clock": "polymarket_event", "source_us": print_trade.ts, "source_utc": utc(print_trade.ts),
            "pmdata_receipt_us": print_trade.received, "pmdata_receipt_utc": utc(print_trade.received),
            "source_minus_binance_grid_us": print_trade.ts - trigger, "up_price": str(print_trade.price),
            "up_direction": print_trade.direction, "size": str(print_trade.size),
        },
        "display_first_full_tick_us": display_full_tick,
        "display_minus_unthinned_response_us": display_full_tick - full_tick.ts,
        "focal_contract": {"l2": pm_stats(l2), "prints": pm_stats(trade_rows), "replay_checks": dict(checks),
                           "touch_recheck": dict(touch_recheck)},
        "chainlink_daily_partition": timestamp_pairs(obs, received) | {
            "observation_minus_valid_from": distribution(obs - valid),
            "opening_report": opening_row | {"price_usd": str(opening_price)},
        },
    }


def capture_check(path):
    frames = Counter()
    utc_clock, mono_clock, trade_to_event = [], [], []
    with path.open() as source:
        for line in source:
            row = json.loads(line)
            frames[row["source"]] += 1
            if row["source"] == "binance" and row["message"].get("e") == "aggTrade":
                message = row["message"]
                utc_clock.append(row["receive_utc_us"])
                mono_clock.append(row["receive_monotonic_ns"])
                trade_to_event.append((int(message["E"]) - int(message["T"])) * 1000)
    return {
        "frames": dict(frames), "binance_rows_with_e_t_and_both_receipt_clocks": len(trade_to_event),
        "binance_event_minus_trade": distribution(trade_to_event),
        "binance_capture_wall_minus_monotonic_elapsed_us":
            (utc_clock[-1] - utc_clock[0]) - (mono_clock[-1] - mono_clock[0]) / 1000,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=DEFAULT_ROOT / "raw")
    parser.add_argument("--clip", type=Path, default=DEFAULT_ROOT / "run/reference-clip.json")
    parser.add_argument("--capture", type=Path, help="Optional saved dual-feed recording, separate from August")
    parser.add_argument("--out", type=Path, help="Write the JSON evidence here instead of stdout")
    args = parser.parse_args()
    manifest = json.loads((args.raw / "manifest-2026-08-14-2026-08-21.json").read_text())
    clip = json.loads(args.clip.read_text())
    case = archived_case(args.raw, clip)
    day = case["start_utc"][:10]
    verified = {}
    for item in manifest["files"]:
        name = item["name"]
        if name == "markets.parquet" or name.endswith((f"{day}.parquet", f"{day}.zip")):
            verified[name] = digest(args.raw / name) == item["sha256"]
    if not verified or not all(verified.values()):
        raise ValueError(f"Focal archive files failed manifest hash checks: {verified}")
    report = {
        "archive_release": manifest["release"], "daily_raw_partition_rows": parquet_inventory(args.raw, manifest),
        "focal_inputs_match_manifest_sha256": verified, "episode": case,
    }
    if args.capture:
        report["separate_saved_capture"] = capture_check(args.capture)
    result = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if args.out:
        args.out.write_text(result)
    else:
        print(result, end="")


if __name__ == "__main__":
    main()
