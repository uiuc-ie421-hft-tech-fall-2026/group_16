"""Aggregate the August lead–lag observations and render research figures."""

from collections import Counter
import json
import math

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np

from .lead_lag import HORIZONS_MS, HOUR, OFFSETS_MS, PROFILE_MS

DRAWS = 2000
SEED = 421
NAVY = "#16263f"
BLUE = "#125d9f"
ORANGE = "#a85426"
TEAL = "#00806a"          # Binance perpetual; validated with BLUE, ORANGE and GREY (all pairs)
MUTED = "#5f6d7b"
GRID = "#e4e9ef"
CREAM = "#f9fafc"
PRIMARY = "source_top"
STRICT = "l2_agreement_only"


def block_ci(blocks):
    """Resample occupied UTC hours, with all the shocks in each hour kept together."""
    values = np.asarray(list(blocks.values()), dtype=float)
    if len(values) < 2:
        return None
    rng = np.random.default_rng(SEED)
    draws = rng.integers(len(values), size=(DRAWS, len(values)))
    totals = values[draws].sum(axis=1)
    lower, upper = np.percentile(totals[:, 1:] / totals[:, :1], (2.5, 97.5), axis=0)
    return np.column_stack((lower, upper)).tolist()


def response_stats(rows, horizon, prefix=""):
    col = f"{prefix}response_{horizon}ms"
    labels = [r for r in rows if r[col] is not None]
    eligible = sum(r[f"{prefix}baseline_status"] == "eligible" for r in rows)
    blocks = {}
    for row in labels:
        b = blocks.setdefault(row["shock_us"] // HOUR, [0, 0])
        b[0] += 1
        b[1] += row[col]
    ci = block_ci(blocks)
    hits = sum(r[col] for r in labels)
    return {
        "candidates": len(rows), "eligible_baselines": eligible, "scored": len(labels),
        "responded": hits, "nonresponse": len(labels) - hits, "censored_with_baseline": eligible - len(labels),
        "scored_share": hits / len(labels) if labels else None,
        "hour_blocks": len(blocks), "ci_95": ci[0] if ci else None,
        "eligible_bounds": [hits / eligible, (hits + eligible - len(labels)) / eligible] if eligible else None,
        "unknown_reasons": dict(Counter(r[f"{prefix}censor_reason"] for r in rows if r[col] is None)),
    }


def profile(paths):
    blocks = {}
    for ts, path in paths:
        b = blocks.setdefault(ts // HOUR, np.zeros(len(PROFILE_MS) + 1))
        b[0] += 1
        b[1:] += path
    if not blocks:
        return {"events": 0, "hour_blocks": 0, "time_ms": PROFILE_MS, "signed_mean_cents": [], "ci_95": None}
    sums = np.sum(list(blocks.values()), axis=0)
    return {"events": len(paths), "hour_blocks": len(blocks), "time_ms": PROFILE_MS,
            "signed_mean_cents": (sums[1:] / sums[0]).tolist(), "ci_95": block_ci(blocks)}


def summarize(rows, paths):
    by_shift = {offset: [r for r in rows if r["polymarket_shift_ms"] == offset] for offset in OFFSETS_MS}
    base = by_shift[0]
    if len(rows) != len(base) * len(OFFSETS_MS):
        raise ValueError("Every shock must have one row per clock scenario")
    common = set.intersection(*({r["shock_us"] for r in items if r["response_250ms"] is not None}
                                for items in by_shift.values()))
    both_book = [r for r in base if r["response_250ms"] is not None and r["agree_response_250ms"] is not None]
    matched_book = {"source_top": response_stats(both_book, 250),
                    "l2_agreement_only": response_stats(both_book, 250, "agree_"),
                    "different_labels": sum(r["response_250ms"] != r["agree_response_250ms"] for r in both_book)}
    expiry = {label: response_stats([r for r in base if r["expiry_ms"] is not None
                                    and (r["expiry_ms"] < 60000) == early], 250)
              for label, early in (("under_60s", True), ("60s_or_more", False))}
    by_day = {day: response_stats([r for r in base if r["day_utc"] == day], 250)
              for day in sorted({row["day_utc"] for row in base})}
    return {
        "timestamp_basis": {"spot": "Binance T on a 50 ms derived shock grid",
                            "quote": "Polymarket public source time",
                            "shift_sign": "positive adds time to Polymarket's source timestamps"},
        "shocks": len(base), "contracts_with_shocks": len({r["market_slug"] for r in base if r["market_slug"]}),
        "events_with_mismatch_in_window": sum(r["window_mismatched_quote_groups"] > 0 for r in base),
        "quote_group_counts": {quality: sum(r[f"window_{quality}_quote_groups"] for r in base)
                               for quality in ("agreed", "mismatched", "unverified")} |
                              {"invalid_touch": sum(r["window_invalid_touch_groups"] for r in base)},
        "bootstrap": {"hours_utc": True, "draws": DRAWS, "seed": SEED},
        "by_horizon": {mode: {str(h): response_stats(base, h, prefix) for h in HORIZONS_MS}
                       for mode, prefix in ((PRIMARY, ""), (STRICT, "agree_"))},
        "signed_midpoint_profile": profile(paths),
        "by_shift": {
            str(offset): {
                PRIMARY: response_stats(items, 250),
                STRICT: response_stats(items, 250, "agree_"),
                "fixed_source_top_cohort": response_stats([r for r in items if r["shock_us"] in common], 250),
            } for offset, items in by_shift.items()
        },
        "matched_book_check_at_250ms": matched_book,
        "expiry_split_at_250ms": expiry, "by_day_at_250ms": by_day,
    }


def subtitle(fig, title, line):
    fig.text(.09, .95, title, fontsize=17, weight="bold", color=NAVY)
    fig.text(.09, .891, line, fontsize=9, color=MUTED)


def setup_axes(ax, ylabel):
    ax.set_facecolor(CREAM)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["bottom", "left"]].set_color(GRID)
    ax.grid(axis="y", color=GRID, linewidth=.8)
    ax.set_axisbelow(True)
    ax.set_ylabel(ylabel, color=NAVY)
    ax.tick_params(colors=MUTED, labelsize=9)


def series(ax, x, stats, color, label, *, dashed=False):
    y = np.asarray([s["scored_share"] if s["scored_share"] is not None else np.nan for s in stats])
    bounds = np.asarray([s["ci_95"] or (np.nan, np.nan) for s in stats])
    ax.fill_between(x, bounds[:, 0], bounds[:, 1], color=color, alpha=.12, linewidth=0)
    ax.plot(x, y, color=color, label=label, marker="o", markersize=5, lw=2, ls="--" if dashed else "-")


VENUE_SHOCKS = {"spot": "BTC spot shock", "um": "BTC perpetual-futures shock"}


def plot_response(file, summary):
    profile_row = summary["signed_midpoint_profile"]
    shock = VENUE_SHOCKS[summary.get("venue", "spot")]
    fig, (path, share) = plt.subplots(1, 2, figsize=(11, 4.75))
    fig.subplots_adjust(top=.77, bottom=.22, left=.09, right=.97, wspace=.31)
    subtitle(fig, f"How Polymarket quotes move around a {shock}",
             "BTC Up/Down 5-minute contracts  |  August 2026  |  Binance and Polymarket source time")
    setup_axes(path, "Mean signed midpoint change (¢)")
    setup_axes(share, "Fraction of scored shocks")
    path.set_title("A. Quoted odds around the trigger", loc="left", color=NAVY, fontsize=11, pad=14)
    share.set_title("B. First full-tick response", loc="left", color=NAVY, fontsize=11, pad=14)
    path.axvline(0, color=MUTED, linestyle="--", lw=1)
    path.axhline(0, color=MUTED, lw=.7)
    if profile_row["events"]:
        t = profile_row["time_ms"]
        y = profile_row["signed_mean_cents"]
        if profile_row["ci_95"]:
            ci = np.asarray(profile_row["ci_95"])
            path.fill_between(t, ci[:, 0], ci[:, 1], color=BLUE, alpha=.15, linewidth=0)
        path.plot(t, y, color=BLUE, linewidth=2)
    path.set_xlabel("Time from Binance shock trigger (ms)")
    path.set_xticks([-1000, -500, 0, 500, 1000])
    share.set_xlabel("Response deadline (ms)")
    share.set_xticks(HORIZONS_MS)
    share.set_ylim(0, 1)
    share.yaxis.set_major_formatter(PercentFormatter(1))
    for mode, color, label in ((PRIMARY, BLUE, "Published best bid and ask"),
                                (STRICT, ORANGE, "Require reconstructed book to agree")):
        series(share, HORIZONS_MS, [summary["by_horizon"][mode][str(h)] for h in HORIZONS_MS],
               color, label, dashed=mode == STRICT)
    share.legend(loc="lower right", frameon=False, fontsize=8)
    fig.text(.09, .065, f"Panel A uses {profile_row['events']:,} complete paths. Bands show pointwise 95% "
             "intervals from resampling UTC hours.", color=MUTED, fontsize=8)
    fig.text(.09, .034, f"A positive signed move is in the same direction as the {shock.split()[1]} shock. "
             "Panel B uses all known outcomes at each deadline.", color=MUTED, fontsize=8)
    fig.savefig(file, dpi=170, facecolor="white")
    plt.close(fig)


def plot_shifts(file, summary):
    fig, (ax, coverage) = plt.subplots(2, 1, figsize=(9.8, 6.1), height_ratios=(2.5, 1), sharex=True)
    fig.subplots_adjust(top=.8, bottom=.16, left=.11, right=.96, hspace=.33)
    subtitle(fig, "The estimated response depends on clock alignment",
             "250 ms quote-response deadline  |  Positive shifts move Polymarket updates later")
    setup_axes(ax, "Response by 250 ms")
    setup_axes(coverage, "Scored shocks")
    offsets = OFFSETS_MS
    by_shift = summary["by_shift"]
    observed = [by_shift[str(s)][PRIMARY] for s in offsets]
    fixed = [by_shift[str(s)]["fixed_source_top_cohort"] for s in offsets]
    series(ax, offsets, observed, BLUE, "Available observations")
    series(ax, offsets, fixed, ORANGE, "Same shocks at all five shifts", dashed=True)
    ax.axvline(0, color=MUTED, linestyle=":", lw=1)
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    values = [bound for v in observed + fixed
              for bound in (v["ci_95"] or [v["scored_share"]]) if bound is not None]
    if values:
        low = max(0, math.floor((min(values) - .06) * 20) / 20)
        high = min(1, math.ceil((max(values) + .035) * 20) / 20)
        ax.set_ylim(low, high)
    ax.legend(loc="lower left", frameon=False, fontsize=9)
    counts = [v["scored"] for v in observed]
    bars = coverage.bar(offsets, counts, width=22, color=BLUE, alpha=.9)
    coverage.bar_label(bars, labels=[f"{n:,}" for n in counts], padding=2, fontsize=8, color=MUTED)
    if max(counts):
        coverage.set_ylim(0, max(counts) * 1.22)
    coverage.plot(offsets, [v["scored"] for v in fixed], color=ORANGE, lw=2, linestyle="--")
    coverage.set_xticks(offsets)
    coverage.set_xlabel("Shift added to Polymarket event timestamps (ms)")
    fig.text(.11, .045, "The baseline and response are recalculated at each shift. "
             "The actual clock error remains unknown.", color=MUTED, fontsize=8)
    fig.savefig(file, dpi=170, facecolor="white")
    plt.close(fig)


def save_results(out, rows, paths, venue="spot"):
    summary = summarize(rows, paths)
    if venue != "spot":                       # the spot summary keeps its original keys
        summary["venue"] = venue
    (out / "event-study-summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    plot_response(out / "quote-response.png", summary)
    plot_shifts(out / "clock-shift.png", summary)
