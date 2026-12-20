"""Measure what the public tape shows after the same class of BTC shocks."""

from bisect import bisect_left, bisect_right
from collections import Counter
from statistics import mean
import math

import numpy as np

from .tape import CUTOFF, SECOND, STEP, iso

HORIZON = 3 * SECOND
ANALYSIS_WINDOW = 36 * 3600 * SECOND
OFFSETS = (-100_000, -50_000, 0, 50_000, 100_000)
PLACEBOS = (-24 * 3600 * SECOND, 0, 24 * 3600 * SECOND)


def fair_value(reference, market, ts, strike, basis):
    """Approximate the final 60-second mean with known past prices and future spot."""
    price = reference.at(ts)
    if ts >= market.end or price is None or strike is None or basis is None:
        return None
    tau = (market.end - ts) / SECOND
    remaining = min(tau, 60)
    known = 60 - remaining
    anchor = price
    if known > STEP / SECOND:
        past_average = reference.mean(market.end - 60 * SECOND, ts)
        if past_average is None:
            return None
        anchor = (known * past_average + remaining * price) / 60
    # A Brownian approximation gives the variance of the average of the unknown interval.
    variance_time = (remaining ** 2 * (tau - remaining) + remaining ** 3 / 3) / 60 ** 2
    sigma = float(reference.sigma[(ts - reference.start) // SECOND])
    sd = price * basis * sigma * math.sqrt(variance_time)
    return (1 + math.erf((anchor * basis - float(strike)) / (math.sqrt(2) * sd))) / 2 if sd else None


def anchor_prices(market, oracle, reference):
    candidates = sorted(oracle)
    ends = []
    for when in (market.start, market.end):
        idx = bisect_right(candidates, when) - 1
        ends.append(oracle[candidates[idx]] if idx >= 0 and when - candidates[idx] <= 3 * SECOND else None)
    opening, closing = ends
    strike = opening[1] if opening else None
    # Do not use the opening anchor until the recorder actually received it.
    ready = max(market.start, opening[0]) if opening else None
    local_mean = reference.mean(market.start - 60 * SECOND, market.start)
    basis = float(strike) / local_mean if strike is not None and local_mean else None
    return strike, ready, basis, closing[1] if closing else None


def asof(states, times, ts, strict=False):
    index = (bisect_left if strict else bisect_right)(times, ts) - 1
    return states[index] if index >= 0 else None


def move_observation(market, states, trades, jump, offset=0):
    signal = jump.ts + offset
    end = signal + HORIZON
    if not market.start + 10 * SECOND <= signal and signal < market.end:
        return None
    if end > market.end - 10 * SECOND:
        return None
    times = [s.ts for s in states]
    before = asof(states, times, signal, strict=True)
    if before is None or before.mid is None or not 0.10 <= float(before.mid) <= 0.90:
        return None
    relevant = states[bisect_left(times, signal):bisect_right(times, end)]
    if any(not s.trusted for s in relevant):
        return None
    up = jump.direction > 0
    touch = before.asks[0][0] if up else before.bids[0][0]
    if up:
        retreats = next((s for s in relevant if not s.asks or s.asks[0][0] > touch), None)
    else:
        retreats = next((s for s in relevant if not s.bids or s.bids[0][0] < touch), None)
    print_trade = next((t for t in trades if signal <= t.ts <= end and t.direction == jump.direction), None)
    lag_trade = None if print_trade is None else (print_trade.ts - signal) / 1000
    lag_quote = None if retreats is None else (retreats.ts - signal) / 1000
    market_at_trade = asof(states, times, print_trade.ts, strict=True) if print_trade else None
    mark = asof(states, times, print_trade.ts + SECOND) if print_trade else None
    midpoint_change = None
    if mark and market_at_trade and mark.mid is not None and market_at_trade.mid is not None:
        if all(s.trusted for s in states[bisect_left(times, print_trade.ts):bisect_right(times, print_trade.ts + SECOND)]):
            midpoint_change = float((mark.mid - market_at_trade.mid) * print_trade.direction)
    if lag_trade is None and lag_quote is None:
        first = "neither"
    elif lag_trade is None or (lag_quote is not None and lag_quote < lag_trade):
        first = "quote"
    elif lag_quote is None or lag_trade < lag_quote:
        first = "trade"
    else:
        first = "tie"
    return {"market": market.slug, "ts_us": signal, "source_jump_us": jump.ts, "offset_us": offset,
            "bps": round(jump.bps, 4), "first": first, "trade_ms": lag_trade, "quote_ms": lag_quote,
            "market_age_s": (signal - market.start) / SECOND, "pre_mid": float(before.mid),
            "signed_1s_mid_move": midpoint_change}


def profile(rows):
    n = len(rows)
    ordered = Counter(row["first"] for row in rows)
    signed = [row["signed_1s_mid_move"] for row in rows if row["signed_1s_mid_move"] is not None]
    cdf = {}
    for limit in (50, 100, 150, 250, 500, 1000, 3000):
        cdf[str(limit)] = {
            kind: sum(row[key] is not None and row[key] <= limit for row in rows) / n if n else None
            for kind, key in (("trade", "trade_ms"), ("quote", "quote_ms"))
        }
    return {"observations": n, "markets": len({r["market"] for r in rows}),
            "first": {k: ordered[k] for k in ("quote", "trade", "tie", "neither")},
            "cdf": cdf, "mean_signed_1s_mid_move": mean(signed) if signed else None,
            "markout_observations": len(signed)}


def comparison(rows, cutoff, band, *, min_abs_bps=0):
    # Common support is explicit: use only age, prob, and jump-size cells represented on both sides.
    counts = [Counter(), Counter()]
    cells = [{}, {}]
    for record in rows:
        ts = record["ts_us"]
        if abs(ts - cutoff) >= band or abs(ts - cutoff) < 10 * SECOND or abs(record["bps"]) < min_abs_bps:
            continue
        side = int(ts >= cutoff)
        cell = (int(record["market_age_s"] // 60), min(3, int(record["pre_mid"] * 4)),
                int(abs(record["bps"]) >= 10))
        counts[side][cell] += 1
        cells[side].setdefault(cell, []).append(record)
    supported = sorted(counts[0].keys() & counts[1].keys())
    weights = {cell: min(counts[0][cell], counts[1][cell]) for cell in supported}
    denominator = sum(weights.values())

    def weighted_change(predicate):
        if not denominator:
            return None
        return sum(weights[cell] * (mean(predicate(r) for r in cells[1][cell])
                                    - mean(predicate(r) for r in cells[0][cell]))
                   for cell in supported) / denominator

    a = [r for group in cells[0].values() for r in group]
    b = [r for group in cells[1].values() for r in group]
    return {"cutoff_utc": iso(cutoff), "window_hours_each_side": band / SECOND / 3600,
            "before": profile(a), "after": profile(b), "matched_cells": len(supported),
            "matched_weight_per_side": denominator,
            "matched_change_trade_first": weighted_change(lambda r: r["first"] == "trade"),
            "matched_change_aligned_trade_by_250ms": weighted_change(
                lambda r: r["trade_ms"] is not None and r["trade_ms"] <= 250)}


def summarize(rows):
    main = [r for r in rows if r["offset_us"] == 0]
    gaps = [r for r in main if "stale_ticks" in r and iso(r["ts_us"])[:10] < "2026-08-20"]
    return {
        "main": comparison(main, CUTOFF, ANALYSIS_WINDOW),
        "wider_window": comparison(main, CUTOFF, 60 * 3600 * SECOND),
        "jump_size_sensitivity": {str(bps): comparison(main, CUTOFF, ANALYSIS_WINDOW, min_abs_bps=bps)
                                  for bps in (2.5, 5.0)},
        "clock_sensitivity": {str(o // 1000): comparison([r for r in rows if r["offset_us"] == o],
                                                          CUTOFF, ANALYSIS_WINDOW) for o in OFFSETS},
        "placebos": [comparison(main, CUTOFF + shift, 12 * 3600 * SECOND)
                     for shift in PLACEBOS if shift],
        "daily": {day: profile([r for r in main if iso(r["ts_us"])[:10] == day])
                  for day in sorted({iso(r["ts_us"])[:10] for r in main})},
        "development_staleness": {
            name: profile([r for r in gaps if low <= r["stale_ticks"] < high])
            for name, low, high in (("under_1_tick", -math.inf, 1), ("1_to_3_ticks", 1, 3),
                                    ("at_least_3_ticks", 3, math.inf))
        },
    }


def calibration(samples):
    if not samples:
        return {}
    actual, p, benchmark = map(np.asarray, zip(*samples))

    def metrics(probability):
        bounded = np.clip(probability, 1e-6, 1 - 1e-6)
        return {"brier": float(np.mean((probability - actual) ** 2)),
                "log_loss": float(-np.mean(actual * np.log(bounded) + (1 - actual) * np.log(1 - bounded)))}

    return {"markets": len(samples), "spot_model": metrics(p), "market_mid": metrics(benchmark)}
