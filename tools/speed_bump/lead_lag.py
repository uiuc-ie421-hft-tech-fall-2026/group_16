"""Build source-time quote observations from the local August archives."""

from argparse import ArgumentParser
from bisect import bisect_left, bisect_right
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
from dataclasses import dataclass
from decimal import Decimal
import gzip
import io
import json
import math
from pathlib import Path
import sys

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from tools.fetch_speed_bump_data import days
from .run import THRESHOLD_BPS
from .tape import PRICE_UNIT, SECOND, STEP, book_states, exact, integer_columns, load_markets, load_reference

OFFSETS_MS = (-100, -50, 0, 50, 100)
HORIZONS_MS = (100, 250, 500, 1000)
PROFILE_MS = tuple(range(-1000, 1001, 50))
# Raw quote windows kept for re-anchored path analyses (analysis plan S4).
WINDOW_BEFORE, WINDOW_AFTER = 1_300_000, 1_100_000
DAY = 86400 * SECOND
HOUR = 3600 * SECOND
GAP = 2 * SECOND
DEFAULT_TICK = Decimal("0.01")
# Pre-specified placebo design (reports/btc-lead-lag/analysis-plan.md, S1).
PLACEBO_PER_SHOCK = 3
PLACEBO_SEED = 421
PLACEBO_GAP = 5 * SECOND
QUIET_BPS = 0.5
FIELDS = (
    "market_slug", "timestamp", "local_timestamp", "event_type", "bid_prices", "bid_sizes",
    "ask_prices", "ask_sizes", "best_bid", "best_ask", "pc_price", "pc_size", "pc_side", "new_tick_size",
)


@dataclass(frozen=True)
class Quote:
    ts: int
    receipt: int | None
    bid: Decimal | None
    ask: Decimal | None
    quality: str

    @property
    def mid(self):
        return (self.bid + self.ask) / 2 if self.quality not in ("invalid_touch", "silence") else None

    def usable(self, agreement_only):
        return self.mid is not None and (not agreement_only or self.quality == "agree")


def stream_markets(file, wanted):
    """Read one market at a time from the archive's contiguous slug partitions."""
    parquet = pq.ParquetFile(file, read_dictionary=["market_slug", "event_type"])
    active, parts, emitted = None, [], set()
    for batch in parquet.iter_batches(batch_size=131072, columns=list(FIELDS)):
        slugs = batch.column("market_slug")
        codes = slugs.indices.to_numpy()
        changes = np.flatnonzero(codes[1:] != codes[:-1]) + 1
        bounds = [0, *changes, len(codes)]
        for start, end in zip(bounds, bounds[1:]):
            slug = slugs.dictionary[int(codes[start])].as_py()
            if slug != active:
                if parts:
                    emitted.add(active)
                    yield active, pa.Table.from_batches(parts)
                active, parts = slug, []
            if slug in wanted:
                if slug in emitted:
                    raise ValueError(f"Noncontiguous market rows in {file}: {slug}")
                parts.append(batch.slice(int(start), int(end - start)))
    if parts:
        yield active, pa.Table.from_batches(parts)


def top_prices(row):
    if row["event_type"] == "book":
        prices = []
        for side, touch in (("bid", max), ("ask", min)):
            levels = zip(row[f"{side}_prices"], row[f"{side}_sizes"], strict=True)
            prices.append(touch((p for p, size in levels if size > 0), default=None))
    else:
        prices = [row["best_bid"], row["best_ask"]]
    return tuple(exact(p, PRICE_UNIT) if p is not None else None for p in prices)


def window_quotes(market, source, initial_tick):
    """Keep source top prices and attach an independent reconstructed-book comparison."""
    quotes = []

    def record(ts, packets, book, _tick):
        if ts < market.start:
            return
        row = next((r for r in reversed(packets) if r["event_type"] in ("book", "price_change")), None)
        if row is None:
            return
        if quotes and ts - quotes[-1].ts > GAP:
            quotes.append(Quote(quotes[-1].ts + GAP, None, None, None, "silence"))
        bid, ask = top_prices(row)
        if bid is None or ask is None or not 0 < bid < ask < 1:
            quality = "invalid_touch"
        elif not book.trusted:
            quality = "unverified"
        elif (bid, ask) == (book.best_bid(), book.best_ask()):
            quality = "agree"
        else:
            quality = "mismatch"
        quotes.append(Quote(ts, row["local_timestamp"], bid, ask, quality))

    book_states(market, source, initial_tick=initial_tick, observe_group=record)
    if quotes:
        quotes.append(Quote(quotes[-1].ts + GAP, None, None, None, "silence"))
    return quotes


def labels_for(prefix, lag, status, stop, raw_trigger):
    """A move at or before a horizon is known; a non-move needs observation through the horizon."""
    labels = {}
    for h in HORIZONS_MS:
        horizon = h * 1000
        if lag is not None and lag <= horizon:
            labels[f"{prefix}_{h}ms"] = 1
        elif status == "eligible" and stop >= raw_trigger + horizon:
            labels[f"{prefix}_{h}ms"] = 0
        else:
            labels[f"{prefix}_{h}ms"] = None
    return labels


def measure(quotes, times, market_end, raw_trigger, tick, direction, agreement_only=False):
    """Find the first valid response and keep censoring separate from nonresponse."""
    base_idx = bisect_left(times, raw_trigger) - 1
    baseline = quotes[base_idx] if base_idx >= 0 else None
    until = min(raw_trigger + SECOND, market_end - 1)
    lag, response, censor, stop = None, None, None, until
    contrary = None
    if baseline is None or not baseline.usable(agreement_only):
        status = "missing_baseline" if baseline is None else f"baseline_{baseline.quality}"
        censor, stop = status, raw_trigger
    else:
        status = "eligible"
        end_idx = bisect_right(times, until)
        for quote in quotes[base_idx + 1:end_idx]:
            if not quote.usable(agreement_only):
                censor, stop = quote.quality, quote.ts - 1
                break
            move = direction * (quote.mid - baseline.mid)
            if lag is None and move >= tick:
                lag, response = quote.ts - raw_trigger, quote
            if contrary is None and move <= -tick:
                contrary = quote.ts - raw_trigger
        if censor is None and until < raw_trigger + SECOND:
            censor = "expiry"
    return {
        "baseline_status": status, "baseline_source_us": baseline.ts if baseline else None,
        "baseline_receipt_us": baseline.receipt if baseline else None,
        "baseline_quality": baseline.quality if baseline else None,
        "baseline_mid_cents": float(baseline.mid * 100) if baseline and baseline.mid is not None else None,
        "first_response_lag_us": lag, "first_response_source_us": response.ts if response else None,
        "first_response_receipt_us": response.receipt if response else None,
        "response_mid_cents": float(response.mid * 100) if response else None,
        "response_quality": response.quality if response else None,
        "last_observed_rel_us": stop - raw_trigger, "censor_reason": censor,
    } | labels_for("response", lag, status, stop, raw_trigger) | {
        "first_contrary_lag_us": contrary,
    } | labels_for("contrary", contrary, status, stop, raw_trigger)


def odds_path(quotes, times, market, ts, direction, grid=PROFILE_MS):
    """Use the same continuously observed shock sample at all profile times."""
    start, end = ts - SECOND, ts + SECOND
    left, right = bisect_left(times, start) - 1, bisect_right(times, end)
    if start < market.start or end >= market.end or left < 0:
        return None
    window = quotes[left:right]
    if any(q.mid is None for q in window):
        return None
    origin = window[0].mid
    return [float(100 * direction * (quotes[bisect_right(times, ts + ms * 1000) - 1].mid - origin))
            for ms in grid]


def shock_metadata(day, jump, reference, market):
    i = reference.index(jump.ts)
    return {
        "day_utc": day, "shock_us": jump.ts, "shock_direction": jump.direction,
        "shock_bps": jump.bps, "btc_price_usdt": float(reference.price[i]),
        "btc_trade_time_us": jump.ts - int(reference.age[i]),
        "market_slug": market.slug if market else None, "market_end_us": market.end if market else None,
        "expiry_ms": (market.end - jump.ts) // 1000 if market else None,
    }


def grid_return(reference, ts):
    """The detector's 100 ms log return at a grid time, or None when either price is stale."""
    i = reference.index(ts)
    if i is None or i < 2 or reference.age[i] > 2 * STEP or reference.age[i - 2] > 2 * STEP:
        return None
    return float(math.log(reference.price[i] / reference.price[i - 2]) * 10_000)


def placebo_draws(day, markets, shocks):
    """Draw seeded grid times in each shocked contract, at least 5 s from every detected shock."""
    rng = np.random.default_rng([PLACEBO_SEED, int(day.replace("-", ""))])
    shock_times = np.asarray(sorted(j.ts for j, _ in shocks), dtype=np.int64)
    draws = []
    for slug in sorted(markets):
        market, jobs = markets[slug]
        grid = np.arange(market.start + SECOND, market.end, STEP, dtype=np.int64)
        idx = np.searchsorted(shock_times, grid)
        left = np.abs(grid - shock_times[np.clip(idx - 1, 0, len(shock_times) - 1)])
        right = np.abs(shock_times[np.clip(idx, 0, len(shock_times) - 1)] - grid)
        eligible = grid[np.minimum(left, right) >= PLACEBO_GAP]
        wanted = min(len(eligible), PLACEBO_PER_SHOCK * len(jobs))
        if not wanted:
            continue
        chosen = np.sort(rng.choice(eligible, size=wanted, replace=False))
        sources = [jump for jump, _ in sorted(jobs, key=lambda item: item[0].ts) for _ in range(PLACEBO_PER_SHOCK)]
        order = rng.permutation(len(sources))[:wanted]
        draws.extend((market, int(ts), sources[k]) for ts, k in zip(chosen, order))
    return draws


def quote_window(quotes, times, ts):
    """Relative source times and midpoints in cents (NaN when unusable), starting from the as-of quote."""
    lo = max(bisect_right(times, ts - WINDOW_BEFORE) - 1, 0)
    hi = bisect_right(times, ts + WINDOW_AFTER)
    chosen = quotes[lo:hi]
    return ([q.ts - ts for q in chosen],
            [float(q.mid * 100) if q.mid is not None else math.nan for q in chosen])


def placebo_metadata(day, ts, source, reference, market):
    i = reference.index(ts)
    bps = grid_return(reference, ts)
    return {
        "day_utc": day, "placebo_us": ts, "source_shock_us": source.ts, "shock_direction": source.direction,
        "source_shock_bps": source.bps, "placebo_bps_100ms": bps,
        "placebo_quiet": bps is not None and abs(bps) < QUIET_BPS,
        "btc_trade_time_us": ts - int(reference.age[i]) if i is not None else None,
        "market_slug": market.slug, "market_end_us": market.end, "expiry_ms": (market.end - ts) // 1000,
    }


def tick_at(trigger, tick_times, tick_sizes):
    i = bisect_left(tick_times, trigger) - 1
    return tick_sizes[i] if i >= 0 else DEFAULT_TICK


def evaluate_shock(metadata, market, jump, quotes, tick_times, tick_sizes):
    times = [q.ts for q in quotes]
    observed = Counter(q.quality for q in quotes
                       if abs(q.ts - jump.ts) <= SECOND + max(OFFSETS_MS) * 1000 and q.quality != "silence")
    rows = []
    for offset in OFFSETS_MS:
        shift = offset * 1000
        trigger = jump.ts - shift
        tick = tick_at(trigger, tick_times, tick_sizes)
        # Preserve the nominal expiry and the end of the native quote tape under the shift.
        # The raw trigger can fall just beyond the contract's native end for negative shifts.
        expiry = min(market.end, market.end - shift) if market else trigger
        if trigger >= expiry:
            scoring = [measure([], [], expiry, trigger, tick, jump.direction) for _ in range(2)]
            for result in scoring:
                reason = "outside_shifted_session" if market else "missing_market"
                result["baseline_status"] = result["censor_reason"] = reason
        else:
            scoring = [measure(quotes, times, expiry, trigger, tick, jump.direction, strict)
                       for strict in (False, True)]
        rows.append(metadata | {
            "polymarket_shift_ms": offset, "polymarket_baseline_tick_cents": float(tick * 100),
            "window_agreed_quote_groups": observed["agree"],
            "window_mismatched_quote_groups": observed["mismatch"],
            "window_unverified_quote_groups": observed["unverified"],
            "window_invalid_touch_groups": observed["invalid_touch"],
        } | scoring[0] | {f"agree_{k}": v for k, v in scoring[1].items()})
    return rows


def evaluate_placebo(metadata, market, ts, direction, quotes, tick_times, tick_sizes):
    """Score a placebo time exactly like an unshifted shock."""
    times = [q.ts for q in quotes]
    tick = tick_at(ts, tick_times, tick_sizes)
    scoring = [measure(quotes, times, market.end, ts, tick, direction, strict) for strict in (False, True)]
    return metadata | {"polymarket_baseline_tick_cents": float(tick * 100)} | scoring[0] | {
        f"agree_{k}": v for k, v in scoring[1].items()}


def window_source(source, timestamps, snapshots, ts):
    """Rows from the last full snapshot before the padded window through its end."""
    pad = SECOND + max(OFFSETS_MS) * 1000
    earliest = ts - pad - GAP
    snap_idx = bisect_right(snapshots, earliest) - 1
    begin = int(snapshots[snap_idx]) if snap_idx >= 0 else earliest
    lo, hi = bisect_left(timestamps, begin), bisect_right(timestamps, ts + pad)
    return source.slice(lo, hi - lo).to_pylist(), begin


def analyze_day(task):
    root, day, markets, venue = task
    ref = load_reference(root, day, venue=venue)
    shocks = list(ref.jumps(THRESHOLD_BPS))
    starts = [m.start for m in markets]
    by_slug = {}
    rows, paths, placebo_rows = [], [], []
    windows = {"shock": [], "placebo": []}
    for jump in shocks:
        i = bisect_right(starts, jump.ts) - 1
        market = markets[i] if i >= 0 and jump.ts < markets[i].end else None
        metadata = shock_metadata(day, jump, ref, market)
        if market is None:
            rows.extend(evaluate_shock(metadata, None, jump, [], [], []))
        else:
            by_slug.setdefault(market.slug, (market, []))[1].append((jump, metadata))

    placebo_by_slug = {}
    for market, ts, source in placebo_draws(day, by_slug, [(j, None) for j in shocks]):
        placebo_by_slug.setdefault(market.slug, []).append((ts, source))

    for slug, source in stream_markets(root / f"l2-{day}.parquet", by_slug):
        market, jobs = by_slug.pop(slug)
        source = integer_columns(source, ("timestamp", "local_timestamp")).sort_by(
            [("timestamp", "ascending"), ("local_timestamp", "ascending")])
        timestamps = source["timestamp"].to_numpy()
        snapshots = timestamps[np.asarray(pa.compute.equal(source["event_type"], "book"))]
        ticks = source.filter(pa.compute.equal(source["event_type"], "tick_size_change")).select(
            ["timestamp", "new_tick_size"]).to_pylist()
        tick_times = [t["timestamp"] for t in ticks if t["new_tick_size"]]
        tick_sizes = [Decimal(t["new_tick_size"]) for t in ticks if t["new_tick_size"]]

        def quotes_near(ts):
            window, begin = window_source(source, timestamps, snapshots, ts)
            tick_idx = bisect_left(tick_times, begin) - 1
            seed_tick = tick_sizes[tick_idx] if tick_idx >= 0 else DEFAULT_TICK
            quotes = window_quotes(market, window, seed_tick)
            return quotes, [q.ts for q in quotes]

        for jump, metadata in jobs:
            quotes, times = quotes_near(jump.ts)
            rows.extend(evaluate_shock(metadata, market, jump, quotes, tick_times, tick_sizes))
            path = odds_path(quotes, times, market, jump.ts, jump.direction)
            if path is not None:
                paths.append((jump.ts, path))
            windows["shock"].append((jump.ts, jump.direction, market.start, market.end,
                                     *quote_window(quotes, times, jump.ts)))
        for ts, origin in placebo_by_slug.get(slug, []):
            quotes, times = quotes_near(ts)
            metadata = placebo_metadata(day, ts, origin, ref, market)
            placebo_rows.append(evaluate_placebo(metadata, market, ts, origin.direction, quotes,
                                                 tick_times, tick_sizes))
            windows["placebo"].append((ts, origin.direction, market.start, market.end,
                                       *quote_window(quotes, times, ts)))

    for market, jobs in by_slug.values():
        for jump, metadata in jobs:
            rows.extend(evaluate_shock(metadata, market, jump, [], [], []))
    return rows, paths, placebo_rows, windows


def write_events(path, rows):
    with path.open("wb") as stream, gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as text:
            writer = csv.DictWriter(text, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)


def write_windows(path, windows):
    """Store each event's quote window as ragged arrays: a local intermediate, not a report."""
    path.parent.mkdir(parents=True, exist_ok=True)
    arrays = {}
    for kind, items in windows.items():
        items = sorted(items, key=lambda item: item[0])
        sizes = [len(item[4]) for item in items]
        arrays |= {
            f"{kind}_us": np.asarray([item[0] for item in items], dtype=np.int64),
            f"{kind}_direction": np.asarray([item[1] for item in items], dtype=np.int8),
            f"{kind}_market_start": np.asarray([item[2] for item in items], dtype=np.int64),
            f"{kind}_market_end": np.asarray([item[3] for item in items], dtype=np.int64),
            f"{kind}_offsets": np.r_[0, np.cumsum(sizes)].astype(np.int64),
            f"{kind}_rel_us": np.asarray([t for item in items for t in item[4]], dtype=np.int64),
            f"{kind}_mid_cents": np.asarray([m for item in items for m in item[5]], dtype=np.float64),
        }
    np.savez_compressed(path, **arrays)


def main():
    from .lead_lag_results import save_results

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("data/local/speed-bump/raw"))
    parser.add_argument("--out", type=Path, default=Path("reports/btc-lead-lag"))
    parser.add_argument("--work", type=Path, default=Path("data/local/btc-lead-lag"),
                        help="Directory for local intermediates such as the 10 ms quote paths")
    parser.add_argument("--first", default="2026-08-14")
    parser.add_argument("--last", default="2026-08-21")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--venue", choices=("spot", "um"), default="spot",
                        help="Binance tape for the shock detector: spot (frozen) or the USD-M perpetual")
    args = parser.parse_args()
    dates = list(days(args.first, args.last))
    markets = sorted(load_markets(args.raw), key=lambda m: m.start)
    tasks = []
    for day in dates:
        first = int(np.datetime64(day, "us").astype(np.int64))
        tasks.append((args.raw, day, [m for m in markets if first <= m.start < first + DAY], args.venue))
    rows, paths, placebo_rows = [], [], []
    windows = {"shock": [], "placebo": []}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for day, result in zip(dates, pool.map(analyze_day, tasks), strict=True):
            observations, profiles, placebo_day, windows_day = result
            rows.extend(observations)
            paths.extend(profiles)
            placebo_rows.extend(placebo_day)
            for kind in windows:
                windows[kind].extend(windows_day[kind])
            print(f"{day}: {len(observations) // len(OFFSETS_MS):,} shocks, {len(profiles):,} complete paths, "
                  f"{len(placebo_day):,} placebo times", file=sys.stderr, flush=True)
    rows.sort(key=lambda r: (r["shock_us"], r["polymarket_shift_ms"]))
    placebo_rows.sort(key=lambda r: r["placebo_us"])
    if not rows:
        parser.error("The selected archive dates contain no spot shocks")
    args.out.mkdir(parents=True, exist_ok=True)
    write_events(args.out / "events.csv.gz", rows)
    if placebo_rows:
        write_events(args.out / "placebo.csv.gz", placebo_rows)
    label = f"{args.venue}-{dates[0]}_{dates[-1]}"
    write_windows(args.work / f"windows-{label}.npz", windows)
    (args.work / f"run-{label}.json").write_text(json.dumps({
        "dates": dates, "venue": args.venue, "out": str(args.out), "shocks": len(rows) // len(OFFSETS_MS),
        "placebo_times": len(placebo_rows), "shock_windows": len(windows["shock"]),
        "placebo_windows": len(windows["placebo"]), "profile_paths": len(paths),
    }, indent=2) + "\n")
    save_results(args.out, rows, paths, args.venue)


if __name__ == "__main__":
    main()
