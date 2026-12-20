"""Write a fit's outputs: a summary, per-window estimates, the cleaned tape and a diagnostics figure."""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np
import pandas as pd

# The lead–lag paper's palette (tools/speed_bump/lead_lag_results.py). The three feed hues pass the dataviz
# validator together (light mode). NAVY marks the receiver's clock and GREY an independent reference line;
# both are neutral on purpose, so neither reads as a feed.
NAVY, BLUE, ORANGE, TEAL, GREY = "#16263f", "#125d9f", "#a85426", "#00806a", "#8a96a3"
MUTED, GRID, CREAM = "#5f6d7b", "#e4e9ef", "#f9fafc"
SERIES = (BLUE, ORANGE, TEAL)     # more stamped feeds than this are left out of the figure, never recoloured


def setup(ax, title, ylabel):
    ax.set_facecolor(CREAM)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["bottom", "left"]].set_color(GRID)
    ax.grid(axis="y", color=GRID, linewidth=.8)
    ax.set_axisbelow(True)
    ax.set_title(title, loc="left", fontsize=10.5, color=NAVY, weight="bold", pad=6)
    ax.set_ylabel(ylabel, color=NAVY, fontsize=9)
    ax.tick_params(colors=MUTED, labelsize=8.5)


def end_label(ax, x, y, text, color):
    finite = np.flatnonzero(np.isfinite(y))
    if len(finite):
        i = finite[-1]
        ax.plot([x[i]], [y[i]], "o", color=color, markersize=4)
        ax.annotate(text, (x[i], y[i]), xytext=(6, 0), textcoords="offset points", va="center",
                    fontsize=8.5, color=NAVY)


def headline(fit):
    s = fit.summary()
    parts = []
    r = s["receiver"]
    if r.get("drift_range_ms") is not None:
        steps = len(r["steps"])
        parts.append(f"common range {r['drift_range_ms']:.0f} ms"
                     + (f", {steps} step{'s' * (steps != 1)}" if steps else ", no steps"))
    for name, p in s["pairs"].items():
        if p["stability_p5_p95_ms"] is not None:
            parts.append(f"floor gap p5–p95 width {p['stability_p5_p95_ms']:.1f} ms")
    late = [f"{n} {f['late_share']:.1%}" for n, f in s["feeds"].items() if f.get("late_share") is not None]
    if late:
        parts.append(f"all messages above floor by >{fit.assumptions.late_ms:g} ms  " + ", ".join(late))
    return " · ".join(parts) or "Receipt stamps only. No inference about common movement or excess delay."


def plot(fit, path, title, reference=None):
    """Four panels on one time axis: floors and bounds, receiver drift, venue residuals, late share.

    reference, if given, is (window series in ms, label): an independent estimate of the receiver's drift
    drawn under the model's."""
    w = fit.windows
    x = fit.window_starts().tz_localize(None).to_numpy() + np.timedelta64(fit.window_ns // 2, "ns")
    feeds = fit.stamped[:len(SERIES)]
    color = dict(zip(feeds, SERIES))
    late_ms = fit.assumptions.late_ms
    fig, axes = plt.subplots(4, 1, figsize=(11, 12.5), sharex=True,
                             gridspec_kw={"height_ratios": [1.35, 1, 1, .9], "hspace": .38})
    fig.subplots_adjust(top=.9, bottom=.09)
    fig.patch.set_facecolor("white")
    fig.text(.07, .965, title, fontsize=16, weight="bold", color=NAVY)
    fig.text(.07, .945, headline(fit), fontsize=9, color=MUTED)

    ax = axes[0]
    two_sided = bool(feeds) and all(np.isfinite(w[f"delta_lo_{f}"]).any() for f in feeds)
    setup(ax, "A  Floor of receipt − venue stamp per window" +
          (" and assumed bounds on receiver − venue clock (dashed)" if two_sided else ""), "ms")
    for f in feeds:
        ax.plot(x, w[f"floor_{f}"], color=color[f], lw=1.4, label=f)
        if two_sided:
            for edge in ("lo", "hi"):
                ax.plot(x, w[f"delta_{edge}_{f}"], color=color[f], lw=.9, ls=(0, (4, 3)))
        end_label(ax, x, w[f"floor_{f}"].to_numpy(dtype=float), f, color[f])
    ax.axhline(0, color=MUTED, lw=.8, ls=":")
    handles, labels = ax.get_legend_handles_labels()
    if feeds:
        fig.legend(handles, labels, loc="upper left", bbox_to_anchor=(.07, .935), ncols=len(feeds), frameon=False,
                   fontsize=9, labelcolor=NAVY, handlelength=2.2)

    ax = axes[1]
    setup(ax, "B  Common movement of the floors relative to their median", "ms")
    if reference is not None:
        series, label = reference
        ax.plot(x, series, color=GREY, lw=2.4, label=label)
    ax.plot(x, w["common_ms"], color=NAVY, lw=1.3, label="model: common movement of the stamped floors")
    for s in fit.steps:
        i = s["window"]
        ax.annotate(f"{s['size_ms']:+.0f} ms step", (x[i], w["common_ms"].iloc[i]), xytext=(4, 10),
                    textcoords="offset points", fontsize=8, color=NAVY,
                    arrowprops={"arrowstyle": "-", "color": MUTED, "lw": .8})
    ax.legend(loc="best", frameon=False, fontsize=8.5, labelcolor=NAVY)

    ax = axes[2]
    setup(ax, "C  Each floor after removing common movement and its own level", "ms")
    for f in feeds:
        ax.plot(x, w[f"resid_{f}"], color=color[f], lw=1.1, label=f)
    ax.axhline(0, color=MUTED, lw=.8, ls=":")

    ax = axes[3]
    setup(ax, f"D  Share more than {late_ms:g} ms above the floor, excluding regressing stamps", "share")
    for f in feeds:
        ax.plot(x, w[f"late_fresh_share_{f}"], color=color[f], lw=1.1, label=f)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.set_ylim(bottom=0)

    span = (x[-1] - x[0]) / np.timedelta64(1, "h")
    if span > 8:
        major, minor = mdates.HourLocator(interval=2), mdates.HourLocator()
    elif span > 3:
        major, minor = mdates.HourLocator(), mdates.MinuteLocator(byminute=[30])
    else:
        major, minor = mdates.MinuteLocator(byminute=[0, 30]), mdates.MinuteLocator(byminute=range(0, 60, 10))
    axes[-1].xaxis.set_major_locator(major)
    axes[-1].xaxis.set_minor_locator(minor)
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    axes[-1].set_xlabel(f"receipt time on the receiver's clock as recorded, UTC, {pd.Timestamp(x[0]):%Y-%m-%d}",
                        color=NAVY, fontsize=9)
    a = fit.assumptions
    speed = "light in vacuum" if a.propagation_index == 1 else f"light at refractive index {a.propagation_index:g}"
    note = (f"Receipt minus venue stamp combines clock offset and delivery delay. Each {a.window_s:g} s floor uses "
            f"quantile {a.quantile:g} of distinct timestamp pairs.\n"
            "Common changes can reflect receiver drift or shared congestion. These centered fits use future data.\n")
    if two_sided:
        note += (f"Geographic scenario uses {speed} and a fast-path cap of "
                 f"{a.route_factor:g} × fiber time + {a.processing_ms:g} ms unless a feed overrides it.")
    else:
        note += "A stable gap between floors cannot by itself identify a clock difference."
    fig.text(.07, .035, note, fontsize=8, color=MUTED, va="top")
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def write(fit, out, title, inputs=None, reference=None, tape=True):
    """summary.json, windows.csv, tape.parquet (unless tape is False) and diagnostics.png in out."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    summary = fit.summary()
    if inputs:
        summary["inputs"] = inputs
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    windows = fit.windows.copy()
    windows.insert(0, "start_utc", fit.window_starts())
    windows.to_csv(out / "windows.csv", float_format="%.3f")
    if tape:
        fit.tape().to_parquet(out / "tape.parquet", index=False)
    plot(fit, out / "diagnostics.png", title, reference)
    return summary
