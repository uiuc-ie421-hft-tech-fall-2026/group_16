"""Hayashi–Yoshida lead–lag between Binance trades and the Polymarket Up midpoint (analysis plan S8, S9).

The estimator needs no shock detector. For each interval (a, b] between consecutive observations of the
lagging series, the overlapping increment of the leading series shifted by θ telescopes to
X(first trade at or after b − θ) − X(last trade at or before a − θ). A positive θ means the first series
leads. Every peak is an apparent lag: it moves one-for-one with any offset between the venue clocks.
"""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from datetime import date
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from tools.fetch_speed_bump_data import days
from .lead_lag import GAP, stream_markets
from .lead_lag_results import BLUE, DRAWS, MUTED, NAVY, SEED, TEAL, setup_axes, subtitle
from .tape import SECOND, integer_columns, load_markets, load_trades, read_agg_trades, trade_archive

HOUR = 3600 * SECOND
MS = 1000
LAGS_MS = np.arange(-500, 501, 5)
PAIRS = {
    "spot_to_polymarket": ("Binance spot trade prices lead the Polymarket Up mid (pre-specified)", "spot", "polymarket"),
    "perp_prints_to_polymarket": ("Binance perpetual trade prices lead the Polymarket Up mid (like for like)",
                                  "um_prints", "polymarket"),
    "perp_to_polymarket": ("Binance perpetual side-based midpoint leads the Polymarket Up mid (sensitivity)",
                           "um", "polymarket"),
    "perp_to_spot": ("Binance perpetual side-based midpoint leads Binance spot trade prices", "um", "spot"),
}


def book_top(table, side):
    """Best price with positive size from full snapshots; NaN where a row has no such level."""
    prices = table[f"{side}_prices"].combine_chunks()
    sizes = table[f"{side}_sizes"].combine_chunks()
    flat_p = pc.list_flatten(prices).to_numpy(zero_copy_only=False)
    flat_s = pc.list_flatten(sizes).to_numpy(zero_copy_only=False)
    parent = pc.list_parent_indices(prices).to_numpy()
    keep = flat_s > 0
    if side == "bid":
        top = np.full(len(table), -np.inf)
        np.maximum.at(top, parent[keep], flat_p[keep])
    else:
        top = np.full(len(table), np.inf)
        np.minimum.at(top, parent[keep], flat_p[keep])
    return np.where(np.isfinite(top), top, np.nan)


def market_quotes(table, market):
    """Source time and published-touch midpoint (NaN when invalid) for each source timestamp group."""
    table = integer_columns(table, ("timestamp", "local_timestamp")).sort_by(
        [("timestamp", "ascending"), ("local_timestamp", "ascending")])
    kind = pc.cast(table["event_type"], pa.string())
    is_book = pc.equal(kind, "book").to_numpy(zero_copy_only=False)
    is_change = pc.equal(kind, "price_change").to_numpy(zero_copy_only=False)
    bid = table["best_bid"].to_numpy(zero_copy_only=False).astype(float)
    ask = table["best_ask"].to_numpy(zero_copy_only=False).astype(float)
    if is_book.any():
        bid = np.where(is_book, book_top(table, "bid"), bid)
        ask = np.where(is_book, book_top(table, "ask"), ask)
    keep = is_book | is_change
    ts = table["timestamp"].to_numpy()[keep]
    bid, ask = bid[keep], ask[keep]
    if not len(ts):
        return ts, np.asarray([], dtype=float)
    last = np.r_[ts[1:] != ts[:-1], True]
    ts, bid, ask = ts[last], bid[last], ask[last]
    valid = np.isfinite(bid) & np.isfinite(ask) & (bid > 0) & (bid < ask) & (ask < 1)
    mid = np.where(valid, (bid + ask) / 2, np.nan)
    inside = (ts >= market.start) & (ts < market.end)
    return ts[inside], mid[inside]


def intervals(ts, values, max_gap=GAP):
    """Changes between consecutive valid observations at most `max_gap` apart, plus covered segments."""
    ok = np.isfinite(values[1:]) & np.isfinite(values[:-1]) & (ts[1:] - ts[:-1] <= max_gap)
    a, b = ts[:-1][ok], ts[1:][ok]
    dy = (values[1:] - values[:-1])[ok]
    moved = np.abs(dy) > 1e-12
    # A covered segment is a run of linked observations; its ends bound where the series was observed.
    starts = np.flatnonzero(ok & ~np.r_[False, ok[:-1]])
    ends = np.flatnonzero(ok & ~np.r_[ok[1:], False])
    return a[moved], b[moved], dy[moved], ts[:-1][starts], ts[1:][ends]


def polymarket_series(root, day, markets):
    by_slug = {m.slug: m for m in markets}
    parts = []
    for slug, table in stream_markets(root / f"l2-{day}.parquet", by_slug):
        ts, mid = market_quotes(table, by_slug[slug])
        if len(ts) > 1:
            parts.append(intervals(ts, mid))
    return tuple(np.concatenate([p[i] for p in parts]) for i in range(5))


def trade_series(times, prices):
    """Trade-to-trade log-price changes of a Binance tape, with the whole day as one covered segment."""
    logp = np.log(prices)
    a, b, dy = times[:-1], times[1:], np.diff(logp)
    moved = dy != 0
    return a[moved], b[moved], dy[moved], times[:1], times[-1:]


def hy_by_hour(tx, lx, a, b, dy, lags_us, block=HOUR):
    """Per-block (default hourly) Hayashi–Yoshida covariance of the lagging changes with the shifted leader."""
    hours = b // block
    unique, slot = np.unique(hours, return_inverse=True)
    out = np.zeros((len(unique), len(lags_us)))
    for k, lag in enumerate(lags_us):
        lo = np.searchsorted(tx, a - lag, side="right") - 1
        hi = np.searchsorted(tx, b - lag, side="left")
        ok = (lo >= 0) & (hi < len(tx))
        contribution = np.zeros(len(dy))
        contribution[ok] = dy[ok] * (lx[hi[ok]] - lx[lo[ok]])
        out[:, k] = np.bincount(slot, weights=contribution, minlength=len(unique))
    return unique, out


def realized_by_hour(times, values, seg_start, seg_end, block=HOUR):
    """Per-block (default hourly) sum of squared consecutive changes whose end falls inside a covered segment."""
    change = np.diff(values)
    end = times[1:]
    idx = np.searchsorted(seg_start, end, side="right") - 1
    inside = (idx >= 0) & (end <= seg_end[np.clip(idx, 0, None)])
    hours = end[inside] // block
    unique, slot = np.unique(hours, return_inverse=True)
    return unique, np.bincount(slot, weights=change[inside] ** 2, minlength=len(unique))


def analyze_day(task):
    root, day, markets, perp = task
    lags_us = LAGS_MS * MS
    spot_t, spot_p = load_trades(root, day)
    tapes = {"spot": (spot_t, np.log(spot_p))}
    if perp:
        perp_t, perp_p = load_trades(root, day, venue="um")
        tapes["um"] = (perp_t, np.log(perp_p))
        print_t, print_p = read_agg_trades(trade_archive(root, day, venue="um"), day)
        tapes["um_prints"] = (print_t, np.log(print_p))
    a, b, dy, seg_start, seg_end = polymarket_series(root, day, markets)
    lagging = {"polymarket": (a, b, dy, seg_start, seg_end)}
    lagging["spot"] = trade_series(spot_t, spot_p)
    result = {"day": day, "pairs": {}, "polymarket_changes": int(len(dy))}
    for name, (_, lead, lag) in PAIRS.items():
        if lead not in tapes:
            continue
        tx, lx = tapes[lead]
        la, lb, ldy, lseg_start, lseg_end = lagging[lag]
        hours, cov = hy_by_hour(tx, lx, la, lb, ldy, lags_us)
        rx_hours, rx = realized_by_hour(tx, lx, lseg_start, lseg_end)
        uy, slot = np.unique(lb // HOUR, return_inverse=True)
        ry = np.bincount(slot, weights=ldy ** 2, minlength=len(uy))
        result["pairs"][name] = {"cov": dict(zip(hours.tolist(), cov.tolist())),
                                 "rv_lead": dict(zip(rx_hours.tolist(), rx.tolist())),
                                 "rv_lag": dict(zip(uy.tolist(), ry.tolist()))}
    print(f"{day}: {len(dy):,} Polymarket midpoint changes", file=sys.stderr, flush=True)
    return result


def correlation(cov, rv_lead, rv_lag):
    with np.errstate(invalid="ignore", divide="ignore"):
        return cov / np.sqrt(rv_lead * rv_lag)[..., None]


def llr(rho):
    positive = (rho[..., LAGS_MS > 0] ** 2).sum(axis=-1)
    negative = (rho[..., LAGS_MS < 0] ** 2).sum(axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return positive / negative


def interval(draws):
    draws = np.asarray(draws, dtype=float)
    if not np.isfinite(draws).any():
        return None
    return [float(x) for x in np.nanpercentile(draws, (2.5, 97.5))]


def summarize_pair(parts):
    hours = sorted(set().union(*(set(p["cov"]) for p in parts)))
    cov = np.asarray([[*sum((np.asarray(p["cov"][h]) for p in parts if h in p["cov"]),
                            np.zeros(len(LAGS_MS)))] for h in hours])
    rv_lead = np.asarray([sum(p["rv_lead"].get(h, 0.0) for p in parts) for h in hours])
    rv_lag = np.asarray([sum(p["rv_lag"].get(h, 0.0) for p in parts) for h in hours])
    rho = correlation(cov.sum(0)[None], rv_lead.sum(keepdims=True), rv_lag.sum(keepdims=True))[0]
    rng = np.random.default_rng(SEED)
    picks = rng.integers(len(hours), size=(DRAWS, len(hours)))
    mult = np.stack([np.bincount(p, minlength=len(hours)) for p in picks]).astype(float)
    rho_draws = correlation(mult @ cov, mult @ rv_lead, mult @ rv_lag)
    peak = int(np.nanargmax(rho))
    peak_draws = LAGS_MS[np.nanargmax(rho_draws, axis=1)]
    return {
        "hours": len(hours), "lags_ms": LAGS_MS.tolist(), "correlation": rho.tolist(),
        "ci_low": np.nanpercentile(rho_draws, 2.5, axis=0).tolist(),
        "ci_high": np.nanpercentile(rho_draws, 97.5, axis=0).tolist(),
        "peak_lag_ms": int(LAGS_MS[peak]), "peak_lag_ci_95": interval(peak_draws),
        "peak_correlation": float(rho[peak]), "correlation_at_zero": float(rho[LAGS_MS == 0][0]),
        "lead_lag_ratio": float(llr(rho)), "lead_lag_ratio_ci_95": interval(llr(rho_draws)),
    }


def signed(value):
    return ("−" if value < 0 else "+") + f"{abs(value):,.0f}"


def plot(file, summary):
    fig, axes = plt.subplots(1, 3, figsize=(16, 5.0))
    fig.subplots_adjust(top=.76, bottom=.21, left=.05, right=.99, wspace=.24)
    d0, d1 = date.fromisoformat(summary["dates"][0]), date.fromisoformat(summary["dates"][-1])
    subtitle(fig, "A detector-free estimate also puts Binance first",
             f"Hayashi–Yoshida correlation by lag  |  {d0:%b} {d0.day}–{d1.day}, {d1.year}  |  "
             "Positive lag: the first series leads  |  Binance and Polymarket timestamps as recorded")
    panels = (
        (axes[0], (("spot_to_polymarket", BLUE, "Spot", "-", 8),
                   ("perp_prints_to_polymarket", TEAL, "Perpetual", "-", -40)),
         "A. Trade prices for both venues → Polymarket", True),
        (axes[1], (("perp_prints_to_polymarket", TEAL, "Trade prices", "--", -40),
                   ("perp_to_polymarket", TEAL, "Side-based midpoint", "-", 8)),
         "B. The perpetual sampled two ways → Polymarket", True),
        (axes[2], (("perp_to_spot", TEAL, "Perpetual midpoint → spot trades", "-", 8),),
         "C. Binance perpetual → Binance spot", False),
    )
    for ax, series, title, relative in panels:
        setup_axes(ax, "Correlation ÷ its own peak" if relative else "Hayashi–Yoshida correlation")
        ax.set_title(title, loc="left", color=NAVY, fontsize=10.5, pad=12)
        for key, color, name, style, _ in series:
            row = summary["pairs"].get(key)
            if not row:
                continue
            x = np.asarray(row["lags_ms"])
            scale = row["peak_correlation"] if relative else 1.0
            ax.fill_between(x, np.asarray(row["ci_low"]) / scale, np.asarray(row["ci_high"]) / scale, color=color,
                            alpha=.13, linewidth=0)
            peak = row["peak_lag_ms"]
            low, high = row["peak_lag_ci_95"]
            text = f"{name}: peak {signed(peak)} ms [{signed(low)}, {signed(high)}]"
            ax.plot(x, np.asarray(row["correlation"]) / scale, color=color, lw=2, ls=style,
                    label=text if relative else None)
            ax.plot([peak], [row["peak_correlation"] / scale], "o", color=color, markersize=8,
                    markeredgecolor="white", markeredgewidth=2)
            if not relative:
                ratio, ratio_ci = row["lead_lag_ratio"], row["lead_lag_ratio_ci_95"]
                ax.text(.97, .95, f"Peak {signed(peak)} ms [{signed(low)}, {signed(high)}]\nLead–lag ratio "
                        f"{ratio:.2f} [{ratio_ci[0]:.2f}, {ratio_ci[1]:.2f}]\nNo clear leader at this resolution",
                        transform=ax.transAxes, ha="right", va="top", fontsize=8.3, color=NAVY)
        ax.axvline(0, color=MUTED, linestyle=":", lw=1)
        ax.axhline(0, color=MUTED, lw=.7)
        ax.set_xlabel("Lag θ (ms)")
        if relative:
            ax.set_ylim(0, 1.45)
            ax.legend(loc="upper left", frameon=False, fontsize=8.2, labelcolor=NAVY, handlelength=2.6)
    fig.text(.055, .065, "A and B divide each curve by its own peak so shapes compare: bounce in perpetual trade prices "
             "lowers the correlation level, not the timing. Side-based midpoint: average of the last buyer- and "
             "seller-initiated prints;", color=MUTED, fontsize=8)
    fig.text(.055, .035, "its gaps where one side is stale widen the curve. Bands: pointwise 95% intervals from "
             "resampling UTC hours; peak intervals in brackets. Peaks are apparent lags that move one-for-one with "
             "any clock offset between venues.", color=MUTED, fontsize=8)
    fig.savefig(file, dpi=170, facecolor="white")
    plt.close(fig)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("data/local/speed-bump/raw"))
    parser.add_argument("--out", type=Path, default=Path("reports/btc-lead-lag/analysis"))
    parser.add_argument("--first", default="2026-08-14")
    parser.add_argument("--last", default="2026-08-21")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--replot", action="store_true", help="Redraw the figure from --out/hy-summary.json")
    args = parser.parse_args()
    if args.replot:
        plot(args.out / "appendix-hy-lead-lag.png", json.loads((args.out / "hy-summary.json").read_text()))
        return
    dates = list(days(args.first, args.last))
    markets = sorted(load_markets(args.raw), key=lambda m: m.start)
    tasks = []
    for day in dates:
        first = int(np.datetime64(day, "us").astype(np.int64))
        todays = [m for m in markets if first <= m.start < first + 86400 * SECOND]
        tasks.append((args.raw, day, todays, trade_archive(args.raw, day, venue="um").exists()))
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(analyze_day, tasks))
    summary = {"dates": dates, "basis": "Binance trade time and Polymarket source time as recorded",
               "lags_ms": [int(LAGS_MS[0]), int(LAGS_MS[-1]), int(LAGS_MS[1] - LAGS_MS[0])],
               "bootstrap": {"unit": "UTC hour", "draws": DRAWS, "seed": SEED},
               "polymarket_changes": sum(r["polymarket_changes"] for r in results), "pairs": {}}
    for name, (label, _, _) in PAIRS.items():
        parts = [r["pairs"][name] for r in results if name in r["pairs"]]
        if parts:
            summary["pairs"][name] = {"description": label} | summarize_pair(parts)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "hy-summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    plot(args.out / "appendix-hy-lead-lag.png", summary)
    for name, row in summary["pairs"].items():
        print(f"{name}: peak {row['peak_lag_ms']:+d} ms {row['peak_lag_ci_95']}, rho {row['peak_correlation']:.3f}, "
              f"LLR {row['lead_lag_ratio']:.2f} {row['lead_lag_ratio_ci_95']}")


if __name__ == "__main__":
    main()
