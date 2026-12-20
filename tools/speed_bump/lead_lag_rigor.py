"""Pre-specified analyses S1–S7 of the lead–lag study (reports/btc-lead-lag/analysis-plan.md).

Inputs are the shock and placebo files from tools.speed_bump.lead_lag, its local quote windows and the raw
archives. Every lag uses the recorded venue clocks unless a clock-offset scenario is named. A positive offset
adds time to Polymarket's source timestamps, as in the frozen event study.
"""

from argparse import ArgumentParser
from collections import Counter
import csv
from dataclasses import dataclass, field
from datetime import date
import gzip
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .lead_lag_results import BLUE, CREAM, DRAWS, GRID, MUTED, NAVY, ORANGE, SEED, TEAL, setup_axes, subtitle
from .study import anchor_prices, fair_value
from .tape import CUTOFF, SECOND, load_markets, load_oracle, load_reference, load_trades

HOUR = 3600 * SECOND
MS = 1000
EPS = 1e-6
CHUNK = 250
HORIZONS_MS = (50, 100, 250, 500, 1000)
KM_GRID_MS = np.arange(0, 1001)
KM_REPORT_STEP = 5
PATH_GRID_MS = np.arange(-1000, 1001, 10)
SHIFT_GRID_MS = tuple(range(-100, 101, 10))
FROZEN_SHIFTS_MS = (-100, -50, 0, 50, 100)
LOOKBACK = 100 * MS
PRE_WINDOW = 500 * MS        # exploratory clean-onset check: Binance flat before the detection window
CLEAN_BPS = 0.5
DOSE_EDGES = (0.5, 1, 2, 4)
SIZE_SUBSETS = (2.5, 4.0)
CALM_LAST_DAY = "2026-08-18"
ANCHORS = ("trigger", "last_trade", "onset")
GREY = "#8a96a3"
# Approximate metro coordinates for the reported hosting regions. Third-party reports, not venue statements.
SITES = {"Tokyo": (35.68, 139.77), "London": (51.51, -0.13), "N. Virginia": (39.04, -77.49)}
ROUTES = (("Tokyo", "London"), ("Tokyo", "N. Virginia"))
FIBER_INDEX = 1.47
LIGHT_KM_S = 299_792.458
EARTH_KM = 6371.0


# ----------------------------------------------------------------------------- inputs


def parse(value):
    if value == "":
        return None
    if value in ("True", "False"):
        return value == "True"
    for kind in (int, float):
        try:
            return kind(value)
        except ValueError:
            pass
    return value


def read_rows(path):
    with gzip.open(path, "rt", newline="") as stream:
        return [{k: parse(v) for k, v in row.items()} for row in csv.DictReader(stream)]


@dataclass
class Event:
    kind: str                     # "shock" or "placebo"
    ts: int                       # trigger (shock) or drawn grid time (placebo), Binance clock
    day: str
    direction: int
    tick: float                   # baseline tick in cents at the unshifted trigger
    last_trade: int | None        # last Binance trade at or before ts
    slug: str | None
    expiry_ms: int | None
    bps: float | None
    quiet: bool
    rows: dict                    # shift (ms) -> event-study row
    window: tuple | None
    onset: int | None = None
    dose: float | None = None
    with_print: bool | None = None
    pre_move_bps: float | None = None
    results: dict = field(default_factory=dict)

    @property
    def hour(self):
        return self.ts // HOUR

    @property
    def row(self):
        return self.rows[0]

    def anchor(self, name):
        """Anchor time relative to ts. Placebo onsets after ts are clamped to ts."""
        if name == "trigger":
            return 0
        if name == "last_trade":
            return (self.last_trade - self.ts) if self.last_trade is not None else None
        return (min(self.onset, self.ts) - self.ts) if self.onset is not None else None


def window_map(npz, kind):
    ts, offsets = npz[f"{kind}_us"], npz[f"{kind}_offsets"]
    rel, mid = npz[f"{kind}_rel_us"], npz[f"{kind}_mid_cents"]
    start, end = npz[f"{kind}_market_start"], npz[f"{kind}_market_end"]
    return {int(t): (rel[offsets[i]:offsets[i + 1]], mid[offsets[i]:offsets[i + 1]],
                     int(start[i]) - int(t), int(end[i]) - int(t)) for i, t in enumerate(ts)}


def load_events(work, labels):
    events, metas = [], []
    for label in labels:
        meta = json.loads((work / f"run-{label}.json").read_text())
        out = Path(meta["out"])
        npz = np.load(work / f"windows-{label}.npz")
        shock_windows, placebo_windows = window_map(npz, "shock"), window_map(npz, "placebo")
        by_shock = {}
        for row in read_rows(out / "events.csv.gz"):
            by_shock.setdefault(row["shock_us"], {})[row["polymarket_shift_ms"]] = row
        for ts, rows in sorted(by_shock.items()):
            base = rows[0]
            events.append(Event("shock", ts, base["day_utc"], base["shock_direction"],
                                base["polymarket_baseline_tick_cents"], base["btc_trade_time_us"],
                                base["market_slug"], base["expiry_ms"], base["shock_bps"], False, rows,
                                shock_windows.get(ts)))
        for row in read_rows(out / "placebo.csv.gz"):
            ts = row["placebo_us"]
            events.append(Event("placebo", ts, row["day_utc"], row["shock_direction"],
                                row["polymarket_baseline_tick_cents"], row["btc_trade_time_us"],
                                row["market_slug"], row["expiry_ms"], row["placebo_bps_100ms"],
                                bool(row["placebo_quiet"]), {0: row}, placebo_windows.get(ts)))
        metas.append(meta)
    return events, metas


# ----------------------------------------------------------------------------- measurement


def row_result(row):
    if row["baseline_status"] != "eligible":
        return None
    return row["first_response_lag_us"], row["first_contrary_lag_us"], row["last_observed_rel_us"]


def remeasure(window, anchor, tick, direction, shift=0):
    """Apply lead_lag.measure()'s rules to a stored quote window.

    The trigger sits at `anchor` µs from the event time on the Binance clock. A clock offset `shift` moves
    it to anchor − shift in Polymarket time and the effective expiry to min(end, end − shift), as in
    lead_lag.evaluate_shock(). Returns (lag, contrary lag, observed through) in µs, or None without a
    usable baseline.
    """
    if window is None or anchor is None:
        return None
    rel, mid, _, end_rel = window
    trigger = anchor - shift
    expiry = min(end_rel, end_rel - shift)
    if trigger >= expiry:
        return None
    b = int(np.searchsorted(rel, trigger, side="left")) - 1
    if b < 0 or not np.isfinite(mid[b]):
        return None
    until = min(trigger + SECOND, expiry - 1)
    e = int(np.searchsorted(rel, until, side="right"))
    seg_rel, seg_mid = rel[b + 1:e], mid[b + 1:e]
    bad = np.flatnonzero(~np.isfinite(seg_mid))
    n = int(bad[0]) if len(bad) else len(seg_mid)
    stop = int(seg_rel[n]) - 1 if len(bad) else until
    move = direction * (seg_mid[:n] - mid[b])
    hit = np.flatnonzero(move >= tick - EPS)
    contra = np.flatnonzero(move <= -tick + EPS)
    return (int(seg_rel[hit[0]]) - trigger if len(hit) else None,
            int(seg_rel[contra[0]]) - trigger if len(contra) else None,
            stop - trigger)


def label(result, horizon_us):
    if result is None:
        return np.nan
    lag, _, observed = result
    if lag is not None and lag <= horizon_us:
        return 1.0
    return 0.0 if observed >= horizon_us else np.nan


def first_move_same(result, horizon_us):
    """1 if the first one-tick move by the horizon goes the shock's way, 0 if against it."""
    if result is None:
        return np.nan
    lag, contrary, _ = result
    same = lag is not None and lag <= horizon_us
    opposite = contrary is not None and contrary <= horizon_us
    if not same and not opposite:
        return np.nan
    if same and opposite:
        return 1.0 if lag < contrary else 0.0
    return 1.0 if same else 0.0


def any_move(result, horizon_us):
    if result is None:
        return np.nan
    lag, contrary, observed = result
    moved = min(x for x in (lag, contrary, math.inf) if x is not None)
    if moved <= horizon_us:
        return 1.0
    return 0.0 if observed >= horizon_us else np.nan


# ----------------------------------------------------------------------------- inference


def finite(value):
    return None if value is None or not np.isfinite(value) else float(value)


def interval(draws):
    draws = np.asarray(draws, dtype=float)
    if not np.isfinite(draws).any():
        return None
    low, high = np.nanpercentile(draws, (2.5, 97.5))
    return [float(low), float(high)]


@dataclass
class Share:
    point: float
    draws: np.ndarray
    scored: int
    hits: int

    def summary(self):
        return {"share": finite(self.point), "ci_95": interval(self.draws), "scored": self.scored,
                "hits": self.hits}


def excess(real, placebo):
    return {"real": real.summary(), "placebo": placebo.summary(),
            "excess": finite(real.point - placebo.point), "excess_ci_95": interval(real.draws - placebo.draws)}


class Resampler:
    """Resample occupied UTC hours with replacement. Shocks and placebo times share every draw."""

    def __init__(self, hours):
        self.hours = np.unique(np.asarray(list(hours), dtype=np.int64))
        rng = np.random.default_rng(SEED)
        picks = rng.integers(len(self.hours), size=(DRAWS, len(self.hours)))
        self.mult = np.stack([np.bincount(p, minlength=len(self.hours)) for p in picks]).astype(float)

    def position(self, hours):
        return np.searchsorted(self.hours, np.asarray(hours, dtype=np.int64))

    def totals(self, hours, values):
        out = np.zeros(len(self.hours))
        np.add.at(out, self.position(hours), values)
        return out

    def share(self, events, values):
        values = np.asarray(values, dtype=float)
        hours = np.asarray([e.hour for e in events], dtype=np.int64)
        known = ~np.isnan(values)
        hits = self.totals(hours[known], values[known])
        scored = self.totals(hours[known], np.ones(int(known.sum())))
        with np.errstate(invalid="ignore", divide="ignore"):
            draws = (self.mult @ hits) / (self.mult @ scored)
            point = hits.sum() / scored.sum()
        return Share(point, draws, int(scored.sum()), int(hits.sum()))

    def columns(self, events):
        return self.position([e.hour for e in events])


def km_cdf(times, events, grid_us, mult=None, columns=None):
    """Kaplan–Meier cumulative response 1 − S(t) on a grid. Events precede censorings at tied times.

    With `mult` (draws × hours) and each event's hour column, returns one curve per bootstrap draw.
    """
    times = np.asarray(times, dtype=np.int64)
    events = np.asarray(events, dtype=float)
    order = np.lexsort((1 - events, times))
    times, events = times[order], events[order]
    idx = np.searchsorted(times, grid_us, side="right") - 1
    safe = np.clip(idx, 0, None)

    def curves(w):
        w = w[:, order]
        at_risk = np.cumsum(w[:, ::-1], axis=1)[:, ::-1]
        with np.errstate(divide="ignore", invalid="ignore"):
            hazard = np.where(at_risk > 0, w * events / at_risk, 0.0)
        survival = np.cumprod(1 - hazard, axis=1)
        return 1 - np.where(idx >= 0, survival[:, safe], 1.0)

    if mult is None:
        return curves(np.ones((1, len(times))))[0]
    return np.vstack([curves(mult[i:i + CHUNK][:, columns]) for i in range(0, len(mult), CHUNK)])


def crossing(cdf, grid_ms, level=0.5):
    cdf = np.atleast_2d(cdf)
    hit = cdf >= level
    return np.where(hit.any(axis=1), grid_ms[np.argmax(hit, axis=1)], np.nan)


def km_inputs(events, results):
    pairs = [(e, r) for e, r in zip(events, results) if r is not None]
    times = [r[0] if r[0] is not None else max(r[2], 0) for _, r in pairs]
    flags = [1.0 if r[0] is not None else 0.0 for _, r in pairs]
    return [e for e, _ in pairs], times, flags


def km_group(resampler, events, results):
    kept, times, flags = km_inputs(events, results)
    grid_us = KM_GRID_MS * MS
    point = km_cdf(times, flags, grid_us)
    draws = km_cdf(times, flags, grid_us, resampler.mult, resampler.columns(kept))
    return {"n": len(kept), "responses": int(sum(flags)), "point": point, "draws": draws}


def km_report(real, placebo):
    step = slice(None, None, KM_REPORT_STEP)
    out = {"grid_ms": KM_GRID_MS[step].tolist()}
    for name, group in (("real", real), ("placebo", placebo)):
        if group is None:
            continue
        low, high = np.nanpercentile(group["draws"], (2.5, 97.5), axis=0)
        median = crossing(group["point"], KM_GRID_MS)[0]
        out[name] = {
            "events": group["n"], "responses_by_1s": group["responses"],
            "cumulative_response": group["point"][step].tolist(),
            "ci_low": low[step].tolist(), "ci_high": high[step].tolist(),
            "median_ms": finite(median), "median_ci_95": interval(crossing(group["draws"], KM_GRID_MS)),
            "at_ms": {str(h): {"cumulative": float(group["point"][h]),
                               "ci_95": interval(group["draws"][:, h])} for h in HORIZONS_MS},
        }
    if real is not None and placebo is not None:
        out["excess_at_ms"] = {str(h): {"excess": float(real["point"][h] - placebo["point"][h]),
                                        "ci_95": interval(real["draws"][:, h] - placebo["draws"][:, h])}
                               for h in HORIZONS_MS}
    return out


# ----------------------------------------------------------------------------- per-day inputs


def onset_time(times, ts):
    i = int(np.searchsorted(times, ts - LOOKBACK, side="right"))
    return int(times[i]) if i < len(times) else None


def binance_path(times, prices, anchor, direction):
    grid = anchor + PATH_GRID_MS * MS
    idx = np.searchsorted(times, grid, side="right") - 1
    if idx[0] < 0:
        return None
    p = prices[idx]
    return direction * 1e4 * np.log(p / p[0])


def quote_path(window, anchor_rel, direction):
    rel, mid, start_rel, end_rel = window
    grid = anchor_rel + PATH_GRID_MS * MS
    if grid[0] < start_rel or grid[-1] >= end_rel:
        return None
    left = int(np.searchsorted(rel, grid[0], side="right")) - 1
    right = int(np.searchsorted(rel, grid[-1], side="right"))
    if left < 0 or not np.isfinite(mid[left:right]).all():
        return None
    values = mid[np.searchsorted(rel, grid, side="right") - 1]
    return direction * (values - values[0])


def print_index(root, day):
    """Public trade times (ms) by contract, from the PMData trades file."""
    table = pq.read_table(root / f"trades-{day}.parquet", columns=["market_slug", "timestamp"])
    slugs = np.asarray(table["market_slug"].to_pylist(), dtype=object)
    ms = pc.cast(table["timestamp"], pa.int64()).to_numpy() // MS
    names, codes = np.unique(slugs, return_inverse=True)
    order = np.lexsort((ms, codes))
    codes, ms = codes[order], ms[order]
    cuts = np.flatnonzero(np.diff(codes)) + 1
    starts, ends = np.r_[0, cuts], np.r_[cuts, len(codes)]
    return {names[codes[s]]: ms[s:e] for s, e in zip(starts, ends)}


def attach_day_inputs(events, raw, venue):
    """Onsets, two-clock paths, fair-value doses and print labels, one UTC day at a time."""
    markets = {m.slug: m for m in load_markets(raw)}
    paths = {anchor: {"shock": [], "placebo": []} for anchor in ANCHORS}
    for day in sorted({e.day for e in events}):
        todays = [e for e in events if e.day == day]
        times, prices = load_trades(raw, day, venue=venue)
        spot = load_reference(raw, day)
        oracle = load_oracle(raw, day)
        prints = print_index(raw, day)
        anchors_by_slug = {}
        for event in todays:
            event.onset = onset_time(times, event.ts)
            ends = np.searchsorted(times, [event.ts - LOOKBACK - PRE_WINDOW, event.ts - LOOKBACK], side="right") - 1
            if ends[0] >= 0:
                event.pre_move_bps = float(1e4 * math.log(prices[ends[1]] / prices[ends[0]]))
            response = event.row["first_response_source_us"]
            if response is not None and event.slug in prints:
                trades_ms = prints[event.slug]
                i = int(np.searchsorted(trades_ms, response // MS))
                event.with_print = bool(i < len(trades_ms) and trades_ms[i] == response // MS)
            elif response is not None:
                event.with_print = False
            market = markets.get(event.slug)
            if event.kind == "shock" and market is not None:
                if event.slug not in anchors_by_slug:
                    anchors_by_slug[event.slug] = anchor_prices(market, oracle, spot)
                strike, _, basis, _ = anchors_by_slug[event.slug]
                now = fair_value(spot, market, event.ts, strike, basis)
                before = fair_value(spot, market, event.ts - LOOKBACK, strike, basis)
                if now is not None and before is not None:
                    event.dose = event.direction * (now - before) / (event.tick / 100)
            if event.window is None:
                continue
            for name in ANCHORS:
                rel = event.anchor(name)
                if rel is None:
                    continue
                quote = quote_path(event.window, rel, event.direction)
                if quote is None:
                    continue
                spot_path = binance_path(times, prices, event.ts + rel, event.direction)
                if spot_path is not None:
                    paths[name][event.kind].append((event, spot_path, quote))
        print(f"{day}: inputs attached for {len(todays):,} events", flush=True)
    return paths


# ----------------------------------------------------------------------------- analyses


def half_time(paths):
    paths = np.atleast_2d(paths)
    level = paths[:, -1:]
    with np.errstate(divide="ignore", invalid="ignore"):
        y = paths / level
    hit = y >= 0.5
    k = np.argmax(hit, axis=1)
    ok = hit.any(axis=1) & (level[:, 0] > 0)
    k0 = np.clip(k - 1, 0, None)
    rows = np.arange(len(y))
    x0, x1, y0, y1 = PATH_GRID_MS[k0], PATH_GRID_MS[k], y[rows, k0], y[rows, k]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(k > 0, x0 + (0.5 - y0) * (x1 - x0) / (y1 - y0), PATH_GRID_MS[0])
    return np.where(ok, t, np.nan)


def path_means(resampler, items):
    pos = resampler.position([e.hour for e, _, _ in items])
    counts = np.bincount(pos, minlength=len(resampler.hours)).astype(float)
    out = {}
    for key, column in (("binance", 1), ("quote", 2)):
        sums = np.zeros((len(resampler.hours), len(PATH_GRID_MS)))
        np.add.at(sums, pos, np.asarray([item[column] for item in items]))
        with np.errstate(invalid="ignore", divide="ignore"):
            out[key] = (sums.sum(0) / counts.sum(), (resampler.mult @ sums) / (resampler.mult @ counts)[:, None])
    return out


def path_report(resampler, groups):
    real, placebo = groups["shock"], groups["placebo"]
    if not real:
        return None
    means = path_means(resampler, real)
    out = {"grid_ms": PATH_GRID_MS.tolist(), "events": len(real), "placebo_events": len(placebo)}
    halves = {}
    for key, unit in (("binance", "bps"), ("quote", "cents")):
        point, draws = means[key]
        level, level_draws = point[-1], draws[:, -1:]
        with np.errstate(invalid="ignore", divide="ignore"):
            normalized = draws / level_draws
        low, high = np.nanpercentile(normalized, (2.5, 97.5), axis=0)
        halves[key] = (half_time(point)[0], half_time(draws))
        out[key] = {"unit": unit, "mean": point.tolist(), "level_at_1s": float(level),
                    "level_ci_95": interval(level_draws[:, 0]), "normalized": (point / level).tolist(),
                    "normalized_ci_low": low.tolist(), "normalized_ci_high": high.tolist(),
                    "half_move_ms": finite(halves[key][0]), "half_move_ci_95": interval(halves[key][1])}
    out["quote_minus_binance_half_move_ms"] = {
        "estimate": finite(halves["quote"][0] - halves["binance"][0]),
        "ci_95": interval(halves["quote"][1] - halves["binance"][1])}
    if placebo:
        placebo_means = path_means(resampler, placebo)
        for key in ("binance", "quote"):
            point, draws = placebo_means[key]
            scale = out[key]["level_at_1s"]
            low, high = np.nanpercentile(draws / scale, (2.5, 97.5), axis=0)
            out[f"placebo_{key}"] = {"mean": point.tolist(), "normalized": (point / scale).tolist(),
                                     "normalized_ci_low": low.tolist(), "normalized_ci_high": high.tolist()}
    return out


def great_circle_km(a, b):
    (lat1, lon1), (lat2, lon2) = ((math.radians(x), math.radians(y)) for x, y in (a, b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_KM * math.asin(math.sqrt(h))


def fiber_bounds():
    out = {}
    for a, b in ROUTES:
        km = great_circle_km(SITES[a], SITES[b])
        out[f"{a}–{b}"] = {"great_circle_km": round(km, 1),
                           "one_way_ms": round(km / (LIGHT_KM_S / FIBER_INDEX) * 1000, 2)}
    return out


def remeasure_all(events):
    for event in events:
        for name in ANCHORS:
            rel = event.anchor(name)
            for shift in SHIFT_GRID_MS:
                event.results[(name, shift)] = remeasure(event.window, rel, event.tick, event.direction,
                                                         shift * MS)


def consistency(events):
    """The stored windows must reproduce the event study's own results exactly."""
    checked, mismatched, examples = 0, 0, []
    for event in events:
        if event.window is None:
            continue
        for shift, row in event.rows.items():
            mine = remeasure(event.window, 0, row["polymarket_baseline_tick_cents"], event.direction, shift * MS)
            theirs = row_result(row)
            checked += 1
            if mine != theirs:
                mismatched += 1
                if len(examples) < 5:
                    examples.append({"kind": event.kind, "ts": event.ts, "shift_ms": shift,
                                     "stored": theirs, "remeasured": mine})
    return {"comparisons": checked, "mismatches": mismatched, "examples": examples}


def horizon_table(resampler, real, placebo, quiet, result_of):
    out = {}
    for h in HORIZONS_MS:
        hu = h * MS
        r = resampler.share(real, [label(result_of(e), hu) for e in real])
        p = resampler.share(placebo, [label(result_of(e), hu) for e in placebo])
        q = resampler.share(quiet, [label(result_of(e), hu) for e in quiet])
        out[str(h)] = excess(r, p) | {"quiet_placebo": q.summary(),
                                      "excess_over_quiet": finite(r.point - q.point),
                                      "excess_over_quiet_ci_95": interval(r.draws - q.draws)}
    return out


def direction_table(resampler, real, placebo, result_of):
    out = {}
    for h in HORIZONS_MS:
        hu = h * MS
        out[str(h)] = {
            "first_move_with_shock": excess(
                resampler.share(real, [first_move_same(result_of(e), hu) for e in real]),
                resampler.share(placebo, [first_move_same(result_of(e), hu) for e in placebo])),
            "any_one_tick_move": excess(
                resampler.share(real, [any_move(result_of(e), hu) for e in real]),
                resampler.share(placebo, [any_move(result_of(e), hu) for e in placebo])),
        }
    return out


def subgroup(resampler, real, placebo, keep_real, keep_placebo=None, horizon=250):
    hu = horizon * MS
    reals = [e for e in real if keep_real(e)]
    placebos = [e for e in placebo if (keep_placebo or keep_real)(e)]
    r = resampler.share(reals, [label(row_result(e.row), hu) for e in reals])
    p = resampler.share(placebos, [label(row_result(e.row), hu) for e in placebos])
    median, median_ci = None, None
    if any(row_result(e.row) is not None for e in reals):
        group = km_group(resampler, reals, [row_result(e.row) for e in reals])
        median = finite(crossing(group["point"], KM_GRID_MS)[0])
        median_ci = interval(crossing(group["draws"], KM_GRID_MS))
    return excess(r, p) | {"shocks": len(reals), "placebo_times": len(placebos), "km_median_ms": median,
                           "km_median_ci_95": median_ci}


def regime(event):
    delay = "250 ms taker delay" if event.ts < CUTOFF else "50 ms taker delay"
    volatility = "calm days" if event.day <= CALM_LAST_DAY else "rally days"
    return f"{delay}, {volatility}"


def dose_bin(dose):
    labels = ("< 0.5", "0.5–1", "1–2", "2–4", "≥ 4")
    return labels[int(np.searchsorted(DOSE_EDGES, dose, side="right"))]


def fiber_table(resampler, real, placebo, bounds):
    out = {}
    for route, bound in bounds.items():
        hu = int(round(bound["one_way_ms"] * MS))
        by_anchor = {}
        for name in ANCHORS:
            r = resampler.share(real, [label(e.results[(name, 0)], hu) for e in real])
            p = resampler.share(placebo, [label(e.results[(name, 0)], hu) for e in placebo])
            responders = [e for e in real if label(e.results[(name, 0)], SECOND) == 1]
            fast = [label(e.results[(name, 0)], hu) for e in responders]
            by_anchor[name] = excess(r, p) | {
                "share_of_responses_by_1s": resampler.share(responders, fast).summary()}
        curve = {}
        for name in ("onset", "last_trade"):
            curve[name] = []
            for shift in SHIFT_GRID_MS:
                r = resampler.share(real, [label(e.results[(name, shift)], hu) for e in real])
                p = resampler.share(placebo, [label(e.results[(name, shift)], hu) for e in placebo])
                curve[name].append({"shift_ms": shift} | excess(r, p))
        out[route] = {"bound_ms": bound["one_way_ms"], "by_anchor_at_recorded_clocks": by_anchor,
                      "excess_by_clock_offset": curve}
    return out


def shift_table(resampler, real, placebo):
    p = resampler.share(placebo, [label(e.results[("trigger", 0)], 250 * MS) for e in placebo])
    rows = []
    for shift in SHIFT_GRID_MS:
        r = resampler.share(real, [label(e.results[("trigger", shift)], 250 * MS) for e in real])
        rows.append({"shift_ms": shift} | excess(r, p))
    return rows


def summarize(events, metas, paths):
    real = [e for e in events if e.kind == "shock"]
    placebo = [e for e in events if e.kind == "placebo"]
    quiet = [e for e in placebo if e.quiet]
    resampler = Resampler(e.hour for e in events)
    by_row = lambda e: row_result(e.row)  # noqa: E731
    bounds = fiber_bounds()
    km_real = km_group(resampler, real, [by_row(e) for e in real])
    km_placebo = km_group(resampler, placebo, [by_row(e) for e in placebo])
    anchored_km = {}
    for name in ("last_trade", "onset"):
        anchored_km[name] = km_report(km_group(resampler, real, [e.results[(name, 0)] for e in real]),
                                      km_group(resampler, placebo, [e.results[(name, 0)] for e in placebo]))
    doses = [e for e in real if e.dose is not None]
    dose_rows = {}
    for name in ("< 0.5", "0.5–1", "1–2", "2–4", "≥ 4"):
        members = {id(e) for e in doses if dose_bin(e.dose) == name}
        dose_rows[name] = subgroup(resampler, real, placebo, lambda e: id(e) in members, lambda e: True)
        dose_rows[name]["median_dose_ticks"] = finite(np.median([e.dose for e in doses if id(e) in members])) \
            if members else None
    responders = [e for e in events if e.row["first_response_source_us"] is not None and e.with_print is not None]
    print_share = {kind: resampler.share([e for e in responders if e.kind == kind],
                                         [float(e.with_print) for e in responders if e.kind == kind]).summary()
                   for kind in ("shock", "placebo")}
    print_by_regime = {}
    for cell in sorted({regime(e) for e in real}):
        members = [e for e in responders if e.kind == "shock" and regime(e) == cell]
        print_by_regime[cell] = resampler.share(members, [float(e.with_print) for e in members]).summary()
    clean = lambda e: e.pre_move_bps is not None and abs(e.pre_move_bps) < CLEAN_BPS  # noqa: E731
    clean_real, clean_placebo = [e for e in real if clean(e)], [e for e in placebo if clean(e)]
    onset_gap = [e.ts - e.onset for e in real if e.onset is not None]
    trade_gap = [e.ts - e.last_trade for e in real if e.last_trade is not None]
    return {
        "basis": {
            "clocks": "Binance trade time and Polymarket source time as recorded, unless an offset is named",
            "offset_sign": "positive adds time to Polymarket's source timestamps",
            "response": "first Up midpoint move of at least one baseline tick in the shock direction",
            "bootstrap": {"unit": "UTC hour, real and placebo resampled together", "draws": DRAWS, "seed": SEED},
            "pre_specified": "reports/btc-lead-lag/analysis-plan.md",
        },
        "runs": [{k: m[k] for k in ("dates", "venue", "shocks", "placebo_times")} for m in metas],
        "counts": {"shocks": len(real), "placebo_times": len(placebo), "quiet_placebo_times": len(quiet),
                   "shocks_with_window": sum(e.window is not None for e in real),
                   "placebo_with_window": sum(e.window is not None for e in placebo),
                   "hours": len(resampler.hours)},
        "window_consistency": consistency(events),
        "anchor_gaps_us": {
            "trigger_minus_onset": {"median": finite(np.median(onset_gap)) if onset_gap else None,
                                    "p90": finite(np.percentile(onset_gap, 90)) if onset_gap else None},
            "trigger_minus_last_trade": {"median": finite(np.median(trade_gap)) if trade_gap else None,
                                         "p90": finite(np.percentile(trade_gap, 90)) if trade_gap else None},
        },
        "response_by_horizon": horizon_table(resampler, real, placebo, quiet, by_row),
        "direction": direction_table(resampler, real, placebo, by_row),
        "kaplan_meier_from_trigger": km_report(km_real, km_placebo),
        "kaplan_meier_from_other_anchors": anchored_km,
        "clock_offsets_at_250ms": shift_table(resampler, real, placebo),
        "paths": {name: path_report(resampler, paths[name]) for name in ANCHORS},
        "dose_response_at_250ms": dose_rows,
        "dose_coverage": {"shocks_with_dose": len(doses), "shocks": len(real)},
        "shock_size_at_250ms": {f"abs_bps_at_least_{s}": subgroup(resampler, real, placebo,
                                                                  lambda e, s=s: abs(e.bps) >= s,
                                                                  lambda e: True)
                                for s in SIZE_SUBSETS},
        "contract_matched_at_250ms": subgroup(resampler, real, placebo,
                                              lambda e, kept=frozenset(p.slug for p in placebo): e.slug in kept,
                                              lambda e: True),
        "placebo_draws": {"target_per_shock": 3, "achieved_per_shock": len(placebo) / len(real) if real else None,
                          "contracts_with_shocks": len({e.slug for e in real if e.slug}),
                          "contracts_with_placebo": len({e.slug for e in placebo})},
        "regimes_at_250ms": {cell: subgroup(resampler, real, placebo, lambda e, c=cell: regime(e) == c)
                             for cell in sorted({regime(e) for e in real})},
        "expiry_at_250ms": {
            name: subgroup(resampler, real, placebo,
                           lambda e, early=early: e.expiry_ms is not None and (e.expiry_ms < 60000) == early)
            for name, early in (("under_60s", True), ("60s_or_more", False))},
        "response_with_print": {"share_with_same_ms_print": print_share, "shocks_by_regime": print_by_regime},
        "speed_of_light": {"sites": SITES, "fiber_refractive_index": FIBER_INDEX, "bounds": bounds,
                           "tests": fiber_table(resampler, real, placebo, bounds)},
        "exploratory_after_freeze": {
            "clean_onset": {
                "rule": f"Binance moved less than {CLEAN_BPS} bp in the {PRE_WINDOW // MS} ms before the 100 ms "
                        "detection window; the same rule applies to placebo times",
                "shocks": len(clean_real), "placebo_times": len(clean_placebo),
                "tests": fiber_table(resampler, clean_real, clean_placebo, bounds) if clean_real else None,
                "km_from_onset": km_report(
                    km_group(resampler, clean_real, [e.results[("onset", 0)] for e in clean_real]),
                    km_group(resampler, clean_placebo, [e.results[("onset", 0)] for e in clean_placebo]))
                if clean_real and clean_placebo else None,
            },
        },
    }


# ----------------------------------------------------------------------------- figures


def venue_name(summary):
    venues = {run.get("venue", "spot") for run in summary["runs"]}
    return {"spot": "spot", "um": "perpetual"}[venues.pop()] if len(venues) == 1 else "mixed"


def sample_label(summary):
    dates = sorted(d for run in summary["runs"] for d in run["dates"])
    first, last = date.fromisoformat(dates[0]), date.fromisoformat(dates[-1])
    return f"{first:%b} {first.day}–{last.day}, {last.year}" if first.month == last.month else \
        f"{first:%b} {first.day} – {last:%b} {last.day}, {last.year}"


def signed(value, digits=0):
    """Signed number with a typographic minus, for figure text."""
    return ("−" if value < 0 else "+") + f"{abs(value):,.{digits}f}"


def band(ax, x, low, high, color, alpha=.16):
    ax.fill_between(x, low, high, color=color, alpha=alpha, linewidth=0)


def plot_figure1(file, summary):
    paths = summary["paths"]["trigger"]
    km = summary["kaplan_meier_from_trigger"]
    fig, (left, right) = plt.subplots(1, 2, figsize=(11.5, 5))
    fig.subplots_adjust(top=.78, bottom=.2, left=.08, right=.97, wspace=.28)
    subtitle(fig, f"Polymarket quotes follow Binance {venue_name(summary)} shocks far above chance",
             f"BTC Up/Down 5-minute contracts  |  {sample_label(summary)}  |  "
             "Binance and Polymarket timestamps as recorded")
    setup_axes(left, "Share of the move reached by +1 s")
    setup_axes(right, "Shocks with a one-tick response")
    left.set_title("A. Average signed move around the trigger", loc="left", color=NAVY, fontsize=11, pad=12)
    right.set_title("B. Time to first one-tick quote response", loc="left", color=NAVY, fontsize=11, pad=12)
    x = np.asarray(paths["grid_ms"])
    view = (x >= -400) & (x <= 1000)
    perpetual = venue_name(summary) == "perpetual"
    binance = (TEAL, "Binance\nperpetual") if perpetual else (BLUE, "Binance")
    for key, color, name in (("binance", *binance), ("quote", ORANGE, "Polymarket Up midpoint")):
        row = paths[key]
        band(left, x[view], np.asarray(row["normalized_ci_low"])[view],
             np.asarray(row["normalized_ci_high"])[view], color)
        left.plot(x[view], np.asarray(row["normalized"])[view], color=color, lw=2)
        half = row["half_move_ms"]
        left.plot([half], [.5], marker="o", markersize=8, color=color, markeredgecolor="white", markeredgewidth=2)
        if key == "binance":
            left.annotate(f"{name}\nhalf of move at\n{signed(half)} ms", (half, .5), xytext=(-385, .56),
                          textcoords="data", ha="left", fontsize=8.5, color=NAVY,
                          arrowprops={"arrowstyle": "-", "color": MUTED, "lw": .8})
        else:
            left.annotate(f"{name}\nhalf of move at {signed(half)} ms", (half, .5), xytext=(12, -10),
                          textcoords="offset points", ha="left", fontsize=8.5, color=NAVY)
    placebo = paths.get("placebo_quote")
    if placebo:
        band(left, x[view], np.asarray(placebo["normalized_ci_low"])[view],
             np.asarray(placebo["normalized_ci_high"])[view], GREY, alpha=.35)
        left.annotate("Polymarket at placebo times", (x[view][-1], np.asarray(placebo["normalized"])[view][-1]),
                      xytext=(-6, 6), textcoords="offset points", ha="right", fontsize=8.5, color=MUTED)
    left.axvline(0, color=MUTED, linestyle="--", lw=1)
    left.axhline(0, color=MUTED, lw=.7)
    left.set_xlabel("Time from Binance shock trigger (ms)")
    left.yaxis.set_major_formatter(PercentFormatter(1))
    grid = np.asarray(km["grid_ms"])
    for key, color, name in (("real", ORANGE, "After Binance shocks"), ("placebo", GREY, "Placebo times")):
        row = km[key]
        band(right, grid, row["ci_low"], row["ci_high"], color, alpha=.2 if key == "real" else .35)
        right.plot(grid, row["cumulative_response"], color=color, lw=2)
        y = row["cumulative_response"][-1]
        right.annotate(name, (grid[-1], y), xytext=(-4, 7), textcoords="offset points", ha="right",
                       fontsize=8.5, color=NAVY)
    real, placebo_km = km["real"], km["placebo"]
    at = km["excess_at_ms"]["250"]
    right.axvline(250, color=MUTED, linestyle=":", lw=1)
    right.annotate(f"By 250 ms: {real['at_ms']['250']['cumulative']:.0%} vs "
                   f"{placebo_km['at_ms']['250']['cumulative']:.0%}\nexcess {at['excess'] * 100:.0f} points "
                   f"(95% CI {at['ci_95'][0] * 100:.0f}–{at['ci_95'][1] * 100:.0f})", (250, .52), xytext=(10, 0),
                   textcoords="offset points", fontsize=8.5, color=NAVY)
    if real["median_ms"] is not None:
        right.plot([real["median_ms"]], [.5], marker="o", markersize=8, color=ORANGE, markeredgecolor="white",
                   markeredgewidth=2)
        ci = real["median_ci_95"] or (np.nan, np.nan)
        right.annotate(f"median {real['median_ms']:.0f} ms\n(95% CI {ci[0]:.0f}–{ci[1]:.0f})",
                       (real["median_ms"], .5), xytext=(10, -30), textcoords="offset points", fontsize=8.5,
                       color=NAVY)
    right.set_ylim(0, 1)
    right.set_xlim(0, 1000)
    right.yaxis.set_major_formatter(PercentFormatter(1))
    right.set_xlabel("Time from Binance shock trigger (ms)")
    counts = summary["counts"]
    fig.text(.08, .065, f"Panel A: {paths['events']:,} shocks with complete one-second paths on both sides; "
             f"placebo band from {paths['placebo_events']:,} matched placebo times. "
             "Panel B: Kaplan–Meier estimates with censoring.", color=MUTED, fontsize=8)
    fig.text(.08, .035, f"{counts['shocks']:,} shocks and {counts['placebo_times']:,} placebo times. "
             "Bands are pointwise 95% intervals from resampling UTC hours.", color=MUTED, fontsize=8)
    fig.savefig(file, dpi=170, facecolor="white")
    plt.close(fig)


def plot_figure2(file, summary):
    shifts = summary["clock_offsets_at_250ms"]
    route, test = next(iter(summary["speed_of_light"]["tests"].items()))
    fig, (left, right) = plt.subplots(1, 2, figsize=(11.5, 5))
    fig.subplots_adjust(top=.78, bottom=.2, left=.08, right=.97, wspace=.28)
    subtitle(fig, "Clock offsets change when the response appears, not whether it exists",
             f"BTC Up/Down 5-minute contracts  |  {sample_label(summary)}  |  "
             "Positive offsets add time to Polymarket's timestamps")
    setup_axes(left, "Shocks with a response by 250 ms")
    setup_axes(right, "Excess share, shocks minus placebo")
    left.set_title("A. Response by 250 ms under assumed clock offsets", loc="left", color=NAVY, fontsize=11,
                   pad=12)
    right.set_title(f"B. Responses within {route} fiber time", loc="left", color=NAVY, fontsize=11, pad=12)
    x = np.asarray([row["shift_ms"] for row in shifts])
    real = np.asarray([row["real"]["share"] for row in shifts])
    real_ci = np.asarray([row["real"]["ci_95"] for row in shifts])
    placebo = shifts[0]["placebo"]
    band(left, x, real_ci[:, 0], real_ci[:, 1], ORANGE)
    left.plot(x, real, color=ORANGE, lw=2, marker="o", markersize=4)
    left.axhspan(placebo["ci_95"][0], placebo["ci_95"][1], color=GREY, alpha=.35, linewidth=0)
    left.axhline(placebo["share"], color=GREY, lw=1.5)
    left.annotate("After Binance shocks", (x[0], real[0]), xytext=(2, 12), textcoords="offset points",
                  ha="left", fontsize=8.5, color=NAVY)
    left.annotate("Placebo times", (x[-1], placebo["share"]), xytext=(-4, 6), textcoords="offset points",
                  ha="right", fontsize=8.5, color=MUTED)
    left.axvline(0, color=MUTED, linestyle=":", lw=1)
    left.set_ylim(0, 1)
    left.yaxis.set_major_formatter(PercentFormatter(1))
    left.set_xlabel("Assumed offset added to Polymarket time (ms)")
    for name, style, text in (("onset", "-", "From first trade of the 100 ms move"),
                              ("last_trade", "--", "From last trade before the trigger")):
        rows = test["excess_by_clock_offset"][name]
        xs = np.asarray([r["shift_ms"] for r in rows])
        ys = np.asarray([r["excess"] for r in rows])
        ci = np.asarray([r["excess_ci_95"] for r in rows])
        if name == "onset":
            band(right, xs, ci[:, 0], ci[:, 1], ORANGE, alpha=.16)
        right.plot(xs, ys, color=ORANGE, lw=2, ls=style)
        right.annotate(text, (xs[0], ys[0]), xytext=(8, 2 if name == "last_trade" else -22),
                       textcoords="offset points", ha="left", fontsize=8.5, color=NAVY)
    right.axhline(0, color=MUTED, lw=.9)
    right.axvline(0, color=MUTED, linestyle=":", lw=1)
    right.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    right.set_xlabel("Assumed offset added to Polymarket time (ms)")
    fig.text(.08, .065, f"Panel B counts one-tick responses within {test['bound_ms']:.1f} ms of the Binance "
             f"anchor, the minimum one-way fiber time over the {route} great circle (n = 1.47). "
             "Band: onset anchor.", color=MUTED, fontsize=8)
    fig.text(.08, .035, "Hosting locations are third-party reports. A positive excess limits the clock offset "
             "and information path together; it does not identify either. Bands: 95% hour-block intervals.",
             color=MUTED, fontsize=8)
    fig.savefig(file, dpi=170, facecolor="white")
    plt.close(fig)


def plot_dose(file, summary):
    rows = summary["dose_response_at_250ms"]
    names = [n for n in rows if rows[n]["real"]["scored"]]
    fig, (left, right) = plt.subplots(1, 2, figsize=(11.5, 4.6))
    fig.subplots_adjust(top=.76, bottom=.22, left=.08, right=.97, wspace=.28)
    subtitle(fig, "Bigger moves in theoretical value draw more and faster responses",
             f"{sample_label(summary)}  |  Change in model fair value across the 100 ms detection window, "
             "in baseline ticks")
    setup_axes(left, "Shocks with a response by 250 ms")
    setup_axes(right, "Kaplan–Meier median response (ms)")
    left.set_title("A. Response share", loc="left", color=NAVY, fontsize=11, pad=12)
    right.set_title("B. Median time to response", loc="left", color=NAVY, fontsize=11, pad=12)
    x = np.arange(len(names))
    share = [rows[n]["real"]["share"] for n in names]
    ci = np.asarray([rows[n]["real"]["ci_95"] or (np.nan, np.nan) for n in names])
    left.errorbar(x, share, yerr=[np.subtract(share, ci[:, 0]), np.subtract(ci[:, 1], share)], fmt="o",
                  color=ORANGE, ecolor=ORANGE, elinewidth=1.5, capsize=0, markersize=8,
                  markeredgecolor="white", markeredgewidth=2)
    placebo = rows[names[0]]["placebo"]
    left.axhspan(placebo["ci_95"][0], placebo["ci_95"][1], color=GREY, alpha=.35, linewidth=0)
    left.axhline(placebo["share"], color=GREY, lw=1.5)
    left.annotate("Placebo times", (x[-1], placebo["share"]), xytext=(0, 6), textcoords="offset points",
                  ha="right", fontsize=8.5, color=MUTED)
    for i, n in enumerate(names):
        left.annotate(f"n={rows[n]['real']['scored']:,}", (i, 0.02), ha="center", fontsize=8, color=MUTED)
    left.set_ylim(0, 1)
    left.yaxis.set_major_formatter(PercentFormatter(1))
    medians = np.asarray([rows[n]["km_median_ms"] if rows[n]["km_median_ms"] is not None else np.nan
                          for n in names])
    mci = np.asarray([rows[n]["km_median_ci_95"] or (np.nan, np.nan) for n in names])
    right.errorbar(x, medians, yerr=[medians - mci[:, 0], mci[:, 1] - medians], fmt="o", color=ORANGE,
                   ecolor=ORANGE, elinewidth=1.5, capsize=0, markersize=8, markeredgecolor="white",
                   markeredgewidth=2)
    for ax in (left, right):
        ax.set_xticks(x, names)
        ax.set_xlabel("Expected move in ticks")
    top = np.nanmax(np.r_[medians, mci[:, 1]]) if np.isfinite(medians).any() else 100
    right.set_ylim(0, max(top * 1.1, 100))
    source = "" if venue_name(summary) == "spot" else " Fair value always uses Binance spot, also for these shocks."
    fig.text(.08, .05, "Fair value: a digital on the final 60 s average, Brownian approximation with trailing "
             "realized volatility; strike from the Chainlink opening reference." + source, color=MUTED, fontsize=8)
    fig.savefig(file, dpi=170, facecolor="white")
    plt.close(fig)


# ----------------------------------------------------------------------------- entry point


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("data/local/speed-bump/raw"))
    parser.add_argument("--work", type=Path, default=Path("data/local/btc-lead-lag"))
    parser.add_argument("--runs", nargs="+", default=["spot-2026-08-14_2026-08-21"],
                        help="Run labels written by tools.speed_bump.lead_lag, pooled together")
    parser.add_argument("--out", type=Path, default=Path("reports/btc-lead-lag/analysis"))
    parser.add_argument("--replot", action="store_true", help="Redraw the figures from --out/rigor-summary.json")
    args = parser.parse_args()
    if args.replot:
        summary = json.loads((args.out / "rigor-summary.json").read_text())
        plot_figure1(args.out / "figure1-response.png", summary)
        plot_figure2(args.out / "figure2-clocks.png", summary)
        plot_dose(args.out / "appendix-dose-response.png", summary)
        return
    events, metas = load_events(args.work, args.runs)
    venues = {m["venue"] for m in metas}
    if len(venues) != 1:
        parser.error("Pool runs from one Binance venue at a time")
    paths = attach_day_inputs(events, args.raw, venues.pop())
    remeasure_all(events)
    summary = summarize(events, metas, paths)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "rigor-summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    plot_figure1(args.out / "figure1-response.png", summary)
    plot_figure2(args.out / "figure2-clocks.png", summary)
    plot_dose(args.out / "appendix-dose-response.png", summary)
    check = summary["window_consistency"]
    print(f"window consistency: {check['mismatches']} mismatches in {check['comparisons']:,} comparisons")


if __name__ == "__main__":
    main()
