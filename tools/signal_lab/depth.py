"""Build four historical BTC depth replays from the pinned archive, offline.

Run from the repository root with .venv/bin/python -m tools.signal_lab.depth.
All quote, trade and grid times retain their original clock domains.
"""

from argparse import ArgumentParser
from bisect import bisect_left, bisect_right
from collections import Counter
import csv
from dataclasses import dataclass
from decimal import Decimal
import gzip
from itertools import groupby
import json
import math
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pyarrow as pa
import pyarrow.csv as arrow_csv

from tools.fetch_speed_bump_data import RELEASE, digest
from tools.speed_bump.tape import (
    AGG_COLUMNS,
    ONE,
    PRICE_UNIT,
    SECOND,
    ZERO,
    book_states,
    exact,
    iso,
    load_markets,
    load_oracle,
    parquet_by_market,
    trades,
)

RAW = Path("data/local/speed-bump/raw")
REPORT = Path("reports/btc-lead-lag")
DAY = "2026-08-20"
MS = 1_000
FRAME_MS = 250
BINS = 10
CENT = Decimal("0.01")
GAP = 2 * SECOND
LEFT, RIGHT = -SECOND, 1_500_000

# Deliberately contrast cases. None of the study estimates are calculated on this subset.
CASES = (
    (
        1787220600,
        9_650,
        "Audited drop",
        "The Up midpoint first falls half a tick, then a full tick. The apparent time depends on the clock.",
    ),
    (
        1787240700,
        146_400,
        "Upward shock",
        "A two-sided book near 50¢ reprices upward. Zoom in to separate the quote move from the next print.",
    ),
    (
        1787249100,
        143_900,
        "Reversal",
        "The first full tick goes against the BTC move. The aligned move misses the 250 ms deadline.",
    ),
    (
        1787225400,
        221_550,
        "One-sided book",
        "A missing ask leaves no midpoint at the trigger. The outcome is unknown, even though BTC moved.",
    ),
)

COLUMNS = {
    "frames": [
        "time_ms",
        "bid_cents",
        "ask_cents",
        "btc_usdt",
        "bid_depth",
        "ask_depth",
        "tick_cents",
        "print_count",
        "print_shares",
        "book_age_ms",
        "btc_age_us",
        "status",
    ],
    "book": [
        "relative_us",
        "bid_cents",
        "ask_cents",
        "receipt_relative_us",
        "tick_cents",
        "bid_depth",
        "ask_depth",
        "status",
    ],
    "btc": ["relative_us", "usdt_price", "aggregate_id", "btc_quantity"],
    "prints": ["relative_us", "up_cents", "shares", "up_sign", "receipt_relative_us"],
    "shocks": ["time_ms", "bps", "response_ms", "status"],
}


def number(d):
    """Keep exact integers compact while retaining fractional share sizes."""
    return int(d) if d == int(d) else float(d)


def cents(price):
    return number(price * 100) if price is not None else None


def depth_bins(levels, best, sign):
    """Shares [0, 1), [1, 2), ... cents from best. No side is distinct from zero depth."""
    if best is None:
        return None
    result = [ZERO] * BINS
    for price, quantity in levels.items():
        distance = sign * (best - price)
        if distance < 0 or quantity < 0:
            raise ValueError("Inconsistent level or negative size")
        if distance < CENT * BINS:
            result[int(distance // CENT)] += quantity
    return [number(q) for q in result]


@dataclass(frozen=True)
class Sample:
    source: int
    receipt: int | None
    bid: int | float | None
    ask: int | float | None
    tick: int | float
    bids: list | None
    asks: list | None
    status: str

    def at(self, when):
        if when < self.source:
            raise ValueError("A future quote cannot label this frame")
        if when - self.source >= GAP:
            return Sample(self.source, self.receipt, None, None, self.tick, None, None, "stale")
        return self

    def row(self, trigger):
        return [
            self.source - trigger,
            self.bid,
            self.ask,
            None if self.receipt is None else self.receipt - trigger,
            self.tick,
            self.bids,
            self.asks,
            self.status,
        ]


def _reported(row, name, sentinel):
    value = row.get(name)
    if value is None:
        return None
    p = exact(value, PRICE_UNIT)
    return None if p == sentinel else p


def _scaled(value, scale):
    integer = round(value * scale)
    if abs(value * scale - integer) > 1e-5 or integer < 0:
        raise ValueError(f"Unsupported fixed-point value {value}")
    return integer


def check_replay(market, rows, samples):
    """Rebuild saved levels by a second path using integer prices and microshares.

    A snapshot refresh can change the prior book. Count these revisions in source
    order without rewriting prior frames or presuming that a packet was lost.
    """
    book, previous = None, None
    checked = comparisons = changed = changed_near = changed_best = 0
    ordered = sorted(rows, key=lambda r: (r["timestamp"], r["local_timestamp"]))
    for ts, group in groupby(ordered, key=lambda r: r["timestamp"]):
        if ts >= market.end:
            break
        if previous is not None and ts - previous > GAP:
            book = None
        previous = ts
        for row in group:
            if row["event_type"] == "book":
                new = tuple(
                    {
                        _scaled(p, 10_000): _scaled(q, 1_000_000)
                        for p, q in zip(row[key + "_prices"], row[key + "_sizes"], strict=True)
                        if q
                    }
                    for key in ("bid", "ask")
                )
                if book is not None and ts >= market.start:
                    comparisons += 1
                    if new != book:
                        changed += 1
                        best_changed = near_changed = False
                        for old, fresh, best in zip(book, new, (max, min), strict=True):
                            top = best(old, default=None)
                            if top != best(fresh, default=None):
                                best_changed = near_changed = True
                            elif top is not None:
                                near_changed |= any(
                                    old.get(p) != fresh.get(p)
                                    for p in old.keys() | fresh.keys()
                                    if abs(p - top) < 100 * BINS
                                )
                        changed_near += near_changed
                        changed_best += best_changed
                book = new
            elif row["event_type"] == "price_change" and book is not None:
                side = book[{"BUY": 0, "SELL": 1}[row["pc_side"].upper()]]
                price = _scaled(row["pc_price"], 10_000)
                quantity = _scaled(row["pc_size"], 1_000_000)
                if quantity:
                    side[price] = quantity
                else:
                    side.pop(price, None)
        sample = samples.get(ts)
        if sample is None or sample.status not in {"ok", "bid_only", "ask_only", "empty"}:
            continue
        if book is None:
            raise ValueError("Sample published before a valid snapshot")
        for side, best, touch, depth in zip(
            book, (max, min), (sample.bid, sample.ask), (sample.bids, sample.asks), strict=True
        ):
            top = best(side, default=None)
            if (None if top is None else top / 100) != touch:
                raise ValueError(f"Independent touch check failed at {ts}")
            if top is not None:
                bins = [0] * BINS
                for p, q in side.items():
                    index = abs(p - top) // 100
                    if index < BINS:
                        bins[index] += q
                if [q / 1_000_000 for q in bins] != depth:
                    raise ValueError(f"Independent depth check failed at {ts}")
        checked += 1
    return {
        "checked_depth_groups": checked,
        "snapshot_comparisons": comparisons,
        "snapshot_level_changes": changed,
        "snapshot_near_changes": changed_near,
        "snapshot_best_changes": changed_best,
    }


def replay(market, rows, frame_times, trigger):
    """Reconstruct the entire market, retaining the as-of frames and all zoom groups."""
    times = sorted({r["timestamp"] for r in rows if r["timestamp"] < market.end})
    if not times:
        raise ValueError(f"No pre-expiry L2 rows for {market.slug}")
    indices = [bisect_right(times, t) - 1 for t in frame_times]
    selected = {times[i] for i in indices if i >= 0}
    left, right = trigger + LEFT, trigger + RIGHT
    zoom_times = times[max(0, bisect_left(times, left) - 1) : bisect_right(times, right)]
    selected.update(zoom_times)
    samples, ticks = {}, []
    audit = Counter(
        {
            f"groups_{name}": 0
            for name in ("ok", "bid_only", "ask_only", "empty", "crossed", "untrusted", "mismatch")
        }
    )
    quarantine = False
    previous_ts = None
    previous_tick = None

    def observe(ts, packets, book, tick):
        nonlocal previous_ts, previous_tick, quarantine
        in_session = ts >= market.start
        if in_session:
            audit["groups"] += 1
            audit["l2_rows"] += len(packets)
            audit["tied_groups"] += len(packets) > 1
            audit["receipt_ties_within_group"] += len(packets) - len(
                {p["local_timestamp"] for p in packets}
            )
            audit["negative_receipt_differences"] += sum(p["local_timestamp"] < ts for p in packets)
            audit["gaps_over_2s"] += previous_ts is not None and ts - previous_ts > GAP
            if previous_tick is not None and tick != previous_tick:
                ticks.append([(ts - market.start) // MS, cents(tick)])
        previous_ts, previous_tick = ts, tick
        if any(p["event_type"] == "book" for p in packets):
            quarantine = False
            if in_session:
                audit["snapshots"] += sum(p["event_type"] == "book" for p in packets)
        bid = book.best_bid() if book.trusted else None
        ask = book.best_ask() if book.trusted else None
        status = None
        if not book.trusted:
            status = "untrusted"
        elif bid is not None and ask is not None and bid >= ask:
            status = "crossed"
            quarantine = True
        elif any(p is not None and not ZERO < p < ONE for p in (bid, ask)):
            raise ValueError("Out-of-range book level")
        else:
            final = next(
                (p for p in reversed(packets) if p["event_type"] in ("book", "price_change")), None
            )
            if final is not None and final["event_type"] == "price_change":
                expected = (_reported(final, "best_bid", ZERO), _reported(final, "best_ask", ONE))
                if in_session:
                    audit["published_checks"] += 1
                    audit["boundary_groups"] += None in expected
                if (bid, ask) != expected:
                    status = "mismatch"
                    quarantine = True
            if status is None:
                if quarantine:
                    status = "untrusted"
                elif bid is not None and ask is not None:
                    status = "ok"
                elif bid is not None:
                    status = "bid_only"
                elif ask is not None:
                    status = "ask_only"
                else:
                    status = "empty"
        if in_session:
            audit["groups_" + status] += 1
        if ts in selected:
            if status in {"untrusted", "crossed", "mismatch"}:
                bid = ask = None
            samples[ts] = Sample(
                ts,
                packets[-1]["local_timestamp"],
                cents(bid),
                cents(ask),
                cents(tick),
                depth_bins(book.bids, bid, 1),
                depth_bins(book.asks, ask, -1),
                status,
            )

    states, _ = book_states(market, rows, observe_group=observe)
    last = next((s for s in reversed(states) if s.ts < trigger), None)
    audit["last_top5_state_relative_us"] = None if last is None else last.ts - trigger
    overview = [
        (samples[times[i]].at(t) if i >= 0 else None) for t, i in zip(frame_times, indices, strict=True)
    ]
    zoom = []
    for ts in zoom_times:
        if zoom and zoom[-1][0] + trigger + GAP < ts:
            zoom.append([zoom[-1][0] + GAP, None, None, None, zoom[-1][4], None, None, "stale"])
        zoom.append(samples[ts].row(trigger))
    if zoom and zoom[-1][0] + GAP <= RIGHT:
        zoom.append([zoom[-1][0] + GAP, None, None, None, zoom[-1][4], None, None, "stale"])
    return overview, zoom, dict(audit) | check_replay(market, rows, samples), ticks


def read_spot(root, day):
    archive = root / f"BTCUSDT-aggTrades-{day}.zip"
    expected = (root / (archive.name + ".CHECKSUM")).read_text().split()[0].lower()
    if digest(archive) != expected:
        raise ValueError("Binance archive checksum mismatch")
    with ZipFile(archive) as z, z.open(archive.stem + ".csv") as infile:
        table = arrow_csv.read_csv(
            infile,
            read_options=arrow_csv.ReadOptions(column_names=list(AGG_COLUMNS)),
            convert_options=arrow_csv.ConvertOptions(
                include_columns=["ts", "price", "id", "size"],
                column_types={
                    "ts": pa.int64(),
                    "price": pa.float64(),
                    "id": pa.int64(),
                    "size": pa.float64(),
                },
            ),
        )
    ts, price, agg_id, qty = [table[col].to_numpy() for col in ("ts", "price", "id", "size")]
    if not len(ts) or iso(int(ts[0]))[:10] != day or iso(int(ts[-1]))[:10] != day:
        raise ValueError("Expected Binance spot in microseconds for one UTC day")
    if np.any(np.diff(ts) < 0) or np.any(np.diff(agg_id) <= 0):
        raise ValueError("Unexpected Binance ordering")
    return ts, price, agg_id, qty


def spot_rows(arrays, trigger):
    ts, price, agg_id, qty = arrays
    start = max(0, np.searchsorted(ts, trigger + LEFT, side="left") - 1)
    end = np.searchsorted(ts, trigger + RIGHT, side="right")
    return [
        [int(ts[i]) - trigger, float(price[i]), int(agg_id[i]), float(qty[i])] for i in range(start, end)
    ]


def frames(market, grid, overview, reference, prints):
    times, price, _, _ = reference
    out, cursor = [], 0
    for t, book, i in zip(grid, overview, np.searchsorted(times, grid, side="right") - 1, strict=True):
        old, amount = cursor, ZERO
        while cursor < len(prints) and prints[cursor].ts <= t:
            amount += prints[cursor].size
            cursor += 1
        age_us = int(t - times[i]) if i >= 0 else None
        spot = float(price[i]) if i >= 0 and age_us <= GAP else None
        if book is None:
            out.append(
                [
                    (t - market.start) // MS,
                    None,
                    None,
                    spot,
                    None,
                    None,
                    None,
                    cursor - old,
                    number(amount),
                    None,
                    age_us,
                    "untrusted",
                ]
            )
        else:
            out.append(
                [
                    (t - market.start) // MS,
                    book.bid,
                    book.ask,
                    spot,
                    book.bids,
                    book.asks,
                    book.tick,
                    cursor - old,
                    number(amount),
                    (t - book.source) / MS,
                    age_us,
                    book.status,
                ]
            )
    if cursor != len(prints):
        raise ValueError("Some prints fall after the terminal sample")
    return out


def observed_moves(book, direction):
    """Strict pre-trigger baseline. Stop at the first invalid book or after one second."""
    previous = next((row for row in reversed(book) if row[0] < 0), None)
    if previous is None or previous[7] != "ok":
        return None, None, None
    baseline = (previous[1] + previous[2]) / 2
    aligned = contrary = None
    for row in book:
        if row[0] < 0:
            continue
        if row[0] > SECOND or row[7] != "ok":
            break
        move = direction * ((row[1] + row[2]) / 2 - baseline)
        if aligned is None and move >= previous[4] - 1e-8:
            aligned = row[0] // MS
        if contrary is None and move <= -previous[4] + 1e-8:
            contrary = row[0] // MS
    return baseline, aligned, contrary


def _lag(row, field):
    return int(row[field]) // MS if row[field] else None


def _score(row):
    if row["response_250ms"] == "":
        return "unknown"
    return "hit" if int(row["response_250ms"]) else "miss"


def build_market(root, market, case, reference, oracle, events):
    _, trigger_ms, label, note = case
    trigger = market.start + trigger_ms * MS
    event = next(row for row in events if int(row["shock_us"]) == trigger)
    direction = int(event["shock_direction"])
    rows = parquet_by_market(root, "l2", DAY, {market.slug})[market.slug]
    print_rows = parquet_by_market(root, "trades", DAY, {market.slug})[market.slug]
    if any(r["timestamp"] % MS for r in rows + print_rows):
        raise ValueError("The final frame assumes millisecond-aligned Polymarket timestamps")
    prints = trades(market, print_rows)
    grid = [*range(market.start, market.end, FRAME_MS * MS), market.end - MS]
    overview, book, audit, ticks = replay(market, rows, grid, trigger)
    series = frames(market, grid, overview, reference, prints)
    spot = spot_rows(reference, trigger)
    if not spot or not book or spot[0][0] >= LEFT or book[0][0] >= LEFT:
        raise ValueError("Missing strictly earlier zoom predecessor")
    inputs = [next(r for r in reversed(spot) if r[0] <= t) for t in (-100_000, 0)]
    bps = math.log(inputs[1][1] / inputs[0][1]) * 10_000
    if (
        abs(bps - float(event["shock_bps"])) > 1e-7
        or inputs[1][0] + trigger != int(event["btc_trade_time_us"])
        or any(t - r[0] > 100_000 for t, r in zip((-100_000, 0), inputs, strict=True))
    ):
        raise ValueError("Shock cannot be recovered from Binance inputs")
    baseline, response, contrary = observed_moves(book, direction)
    expected = (
        float(event["baseline_mid_cents"]) if event["baseline_mid_cents"] else None,
        _lag(event, "first_response_lag_us"),
        _lag(event, "first_contrary_lag_us"),
    )
    before = next(r for r in reversed(book) if r[0] < 0)
    if (baseline, response, contrary) != expected or before[4] != float(
        event["polymarket_baseline_tick_cents"]
    ):
        raise ValueError(f"Full-depth replay disagrees with the event table for {market.slug}")
    if before[0] + trigger != int(event["baseline_source_us"]) or before[3] + trigger != int(
        event["baseline_receipt_us"]
    ):
        raise ValueError("Zoom baseline does not match event evidence")
    if response is not None:
        aligned = next(r for r in book if r[0] == response * MS)
        if aligned[3] + trigger != int(event["first_response_receipt_us"]):
            raise ValueError("Zoom response receipt does not match event evidence")
    first_any = next((t for t in prints if t.ts >= trigger), None)
    first_print = next((t for t in prints if t.ts >= trigger and t.direction == direction), None)
    opening, closing = oracle[market.start], oracle[market.end]
    audit.update(
        frame_status=dict(Counter(frame[-1] for frame in series)),
        last_quote_group_relative_us=before[0],
        last_quote_receipt_relative_us=before[3],
        event_table_match=True,
        input_agg_ids=[r[2] for r in inputs],
        opening_report_receipt_ms=(opening[0] - market.start) / MS,
        closing_report_receipt_ms=(closing[0] - market.end) / MS,
        btc_frames_without_fresh_trade=sum(r[3] is None for r in series),
    )
    return {
        "slug": market.slug,
        "label": label,
        "note": note,
        "start_ms": market.start // MS,
        "duration_ms": (market.end - market.start) // MS,
        "winner": {1: "Up", 0: "Down", None: None}[market.winner],
        "opening_reference_usd": round(float(opening[1]), 6),
        "closing_reference_usd": round(float(closing[1]), 6),
        "trigger_ms": trigger_ms,
        "shock_bps": bps,
        "tick_cents": before[4],
        "response_ms": response,
        "first_contrary_ms": contrary,
        "baseline_mid_cents": baseline,
        "status_250ms": _score(event),
        "first_print_ms": None if first_print is None else (first_print.ts - trigger) // MS,
        "first_any_print_ms": None if first_any is None else (first_any.ts - trigger) // MS,
        "print_count": len(prints),
        "print_shares": number(sum((t.size for t in prints), ZERO)),
        "l2_rows": audit["l2_rows"],
        "tick_changes": ticks,
        "shocks": [
            [
                (int(r["shock_us"]) - market.start) // MS,
                float(r["shock_bps"]),
                _lag(r, "first_response_lag_us"),
                _score(r),
            ]
            for r in events
        ],
        "audit": audit,
        "frames": series,
        "zoom": {
            "book": book,
            "btc": spot,
            "prints": [
                [t.ts - trigger, cents(t.price), number(t.size), t.direction, t.received - trigger]
                for t in prints
                if LEFT <= t.ts - trigger <= RIGHT
            ],
        },
    }


def build(root=RAW, report=REPORT):
    manifest = json.loads((root / "manifest-2026-08-14-2026-08-21.json").read_text())
    if manifest["release"] != RELEASE:
        raise ValueError("Unexpected PMData release")
    names = {
        "markets.parquet",
        f"l2-{DAY}.parquet",
        f"trades-{DAY}.parquet",
        f"chainlink_streams_twap60s-{DAY}.parquet",
        f"BTCUSDT-aggTrades-{DAY}.zip",
    }
    hashes = {row["name"]: row["sha256"] for row in manifest["files"] if row["name"] in names}
    if set(hashes) != names or any(digest(root / f) != h for f, h in hashes.items()):
        raise ValueError("Source manifest checksum mismatch or missing source")
    reference = read_spot(root, DAY)
    oracle = load_oracle(root, DAY)
    markets = {m.start // SECOND: m for m in load_markets(root)}
    with gzip.open(report / "events.csv.gz", "rt", newline="") as stream:
        rows = [
            r for r in csv.DictReader(stream) if r["day_utc"] == DAY and r["polymarket_shift_ms"] == "0"
        ]
    hashes["events.csv.gz"] = digest(report / "events.csv.gz")
    result = {
        "schema": "btc-depth-v1",
        "columns": COLUMNS,
        "frame_ms": FRAME_MS,
        "bins": BINS,
        "bin_cents": 1,
        "zoom_bounds_us": [LEFT, RIGHT],
        "print_interval": "(previous frame, frame] including time zero in the first frame",
        "clock": "Polymarket source events and Binance aggregate trade times, aligned as recorded",
        "reference": "Chainlink BTC/USD 60-second TWAP by observation time, ex post",
        "archive_release": RELEASE,
        "sha256": hashes,
        "markets": [],
    }
    for case in CASES:
        market = markets[case[0]]
        events = sorted(
            (r for r in rows if r["market_slug"] == market.slug), key=lambda r: int(r["shock_us"])
        )
        data = build_market(root, market, case, reference, oracle, events)
        result["markets"].append(data)
        print(market.slug, data["status_250ms"], data["response_ms"], data["audit"], flush=True)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=RAW)
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--out", type=Path, default=REPORT / "evidence/depth.json")
    args = parser.parse_args()
    data = build(args.raw, args.report)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n")
    print(f"{args.out} ({args.out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
