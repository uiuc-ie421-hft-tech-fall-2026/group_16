"""Draw the paper's figures from the chart data of the original report.

The report's page functions run against the hash-checked evidence files with a recorder in place of the PDF
canvas. Every series drawn here is therefore the one printed in signal-and-delay.pdf. Only the arrival-time
rows of the falsification figure are read from the evidence directly, because that report gives their
verdicts without the estimates.

TeX with Computer Modern is required. Names select figures; without any, all twelve are drawn:
    .venv/bin/python -I -B reports/paper/figures.py [name ...]
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
import sys

import matplotlib as mpl

mpl.use("pdf")
from matplotlib import pyplot as plt
from matplotlib.backends.backend_pdf import PdfFile

OUT = Path(__file__).resolve().parent / "figures"
ROOT = OUT.parents[2]
sys.path.insert(0, str(ROOT))
try:
    import reportlab  # noqa: F401
except ModuleNotFoundError:  # it draws the original PDF, which is not touched here
    from unittest.mock import MagicMock

    for name in ("", ".lib", ".lib.colors", ".lib.pagesizes", ".pdfbase", ".pdfbase.ttfonts", ".pdfgen", ".pdfgen.canvas"):
        sys.modules["reportlab" + name] = MagicMock()
    sys.modules["reportlab.lib.pagesizes"].letter = (612, 792)
from tools.signal_lab import report


def subset_tag(glyphs):
    """Name a font subset by its glyphs. Matplotlib's own tag changes on every run, and so would every file."""
    digest = sha256(" ".join(sorted(map(str, glyphs))).encode()).digest()
    return "".join(chr(65 + byte % 26) for byte in digest[:6]) + "+"


PdfFile._get_subset_prefix = staticmethod(subset_tag)

WIDTH = 6.5  # inches, the text width of the paper, so nothing is rescaled
SAMPLES = ("August 8--13", "August 14--21", "October 17 -- November 8")
SOLID, DASHED, DOTTED = "-", (0, (5, 2)), (0, (5, 1.4, 1, 1.4))
BAND = dict(color="0.86", lw=0)
ZERO = dict(color="0.45", lw=0.6)


class Recorder:
    """Keep the arguments of every chart call, by page, and ignore text and tables."""

    def __init__(self):
        self.number, self.found = 0, {}

    def page(self, *_):
        self.number += 1

    cover = page

    def keep(self, _title, *args, **_):
        self.found.setdefault(self.number, []).append(args)

    chart = steps = dates = forest = lanes = keep

    def skip(self, *_, **__):
        pass

    call = grid = h = items = link = note = p = table = skip


def source():
    report.SRC = ROOT / report.SRC
    evidence = report.inputs()
    canvas = Recorder()
    for page in report.PAGES:
        page(canvas, evidence)
    return canvas.found, evidence


def axes(fig, left, bottom, width, height):
    """Axes placed in inches from the lower left corner of the figure."""
    w, h = fig.get_size_inches()
    return fig.add_axes([left / w, bottom / h, width / w, height / h])


def ticks(ax, x=None, y=None, every=None):
    plain = lambda v: f"${v:,g}$".replace(",", "{,}")
    if x is not None:
        ax.set_xticks(x, [plain(v) for v in x])
        ax.set_xlim(x[0], x[-1])
    if y is not None:
        ax.set_yticks(y, [plain(v) for v in y])
        ax.set_ylim(y[0], y[-1])


def inside(ax, *values):
    """Refuse to clip a series."""
    lo, hi = ax.get_ylim()
    if any(min(v) < lo or max(v) > hi for v in values):
        raise ValueError("A series leaves the axes")


def save(fig, name):
    fig.savefig(OUT / f"{name}.pdf", metadata={"CreationDate": None, "ModDate": None})
    plt.close(fig)
    print(name, flush=True)


def response(charts, _):
    """Average move after a shock less its controls, by period."""
    curves = charts[1][0][0]
    fig = plt.figure(figsize=(WIDTH, 2.65))
    ax = axes(fig, 0.5, 0.42, 5.82, 2.13)
    ticks(ax, [-500, 0, 500, 1000, 1500, 2000, 2500, 3000], [-2, 0, 2, 4, 6, 8, 10, 12])
    ax.set_ylim(-2, 12.7)
    ax.axhline(0, **ZERO)
    ax.axvline(0, **ZERO)
    labels = ("August 8--17, hold of 250 ms", "August 17--21, hold of 50 ms", "October 17 -- November 8, hold of 150 ms")
    places = (12.1, 3.85, 7.85)
    for (_, x, y, _, lo, hi), style, label, at in zip(curves, (SOLID, DASHED, DOTTED), labels, places, strict=True):
        inside(ax, y, lo, hi)
        ax.fill_between(x, lo, hi, color="black", alpha=0.11, lw=0)
        ax.plot(x, y, color="black", ls=style, lw=1.15)
        ax.text(2960, at, label, ha="right", va="center")
    ax.set_xlabel("Time after the shock on venue stamps (ms)")
    ax.set_ylabel("Move (cents)")
    save(fig, "response")


def dated(fig, groups, left, bottom, height, y, label, marker, gap=0.14):
    """One dot per day, with panels as wide as their number of days."""
    unit = (WIDTH - 0.08 - left - gap * (len(groups) - 1)) / sum(len(days) for _, days, _ in groups)
    for i, (name, days, every) in enumerate(groups):
        ax = axes(fig, left, bottom, unit * len(days), height)
        ticks(ax, y=y)
        ax.set_xlim(-0.6, len(days) - 0.4)
        ax.set_xticks(range(0, len(days), every), [d[0] for d in days[::every]])
        ax.set_title(name, fontsize=9, pad=5)
        if i:
            ax.tick_params(axis="y", left=False, labelleft=False)
            ax.spines["left"].set_visible(False)
        else:
            ax.set_ylabel(label)
        if y[0] < 0:
            ax.axhline(0, **ZERO)
        for j, (day, value, paint) in enumerate(days):
            inside(ax, [value])
            ax.vlines(j, 0, value, color="0.72", lw=0.8)
            ax.plot(j, value, clip_on=False, **marker(day, paint))
        left += unit * len(days) + gap


DOT = dict(marker="o", ms=3.9, color="black", mew=0.8)
OPEN = {**DOT, "mfc": "white"}
TRIANGLE = {**DOT, "marker": "^", "ms": 4.4}


def daily(charts, _):
    """Average matched move by day."""
    groups = charts[5][0][0]
    groups = [(name, days, every) for name, (_, days, every) in zip(SAMPLES, groups, strict=True)]
    fig = plt.figure(figsize=(WIDTH, 1.95))
    dated(fig, groups, 0.5, 0.25, 1.42, [0, 2, 4, 6, 8, 10], "Matched move (cents)", lambda *_: DOT)
    save(fig, "daily")


def medians(charts, _):
    """Median time to the first matching quote by day."""
    groups = [("August 8--21", *charts[10][0][0][0][1:]), ("October 17 -- November 8", *charts[10][0][0][1][1:])]
    mark = {report.BLUE: DOT, report.GREEN: OPEN, report.ORANGE: TRIANGLE}
    fig = plt.figure(figsize=(WIDTH, 2.1))
    dated(fig, groups, 0.56, 0.25, 1.36, [0, 100, 200, 300, 400, 500, 600], "Median time (ms)", lambda _, paint: mark[paint])
    key = [plt.Line2D([], [], ls="none", label=f"Hold of {ms} ms", **m) for ms, m in ((250, DOT), (50, OPEN), (150, TRIANGLE))]
    fig.legend(handles=key, loc="upper center", bbox_to_anchor=(0.53, 1.0), ncol=3, frameon=False, borderaxespad=0.1, handletextpad=0.2, columnspacing=2)
    save(fig, "medians")


def histories(charts, _):
    """One recorded pair under two clock histories."""
    rows, links, x, *_ = charts[3][0]
    names = ("Trade, if the clocks agree", "Trade, if Binance's clock\nis 30 ms slow", "Polymarket quote")
    fig = plt.figure(figsize=(WIDTH, 1.5))
    ax = axes(fig, 1.72, 0.4, 4.4, 1.05)
    ticks(ax, x)
    ax.set_ylim(2.45, -0.75)
    ax.set_yticks(range(3), names)
    ax.tick_params(axis="y", length=0, pad=12)
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("Time (ms), counted from the recorded stamp of the trade")
    for (i, start), (_, end), _ in links:
        ax.plot([start, end], [i, i], color="black", lw=0.9, zorder=2)
    for i, (_, events) in enumerate(rows):
        for (at, label, *_), fill in zip(events, ("black", "white"), strict=True):
            ax.plot(at, i, marker="o", ms=4.6, color="black", mfc=fill, mew=0.8, clip_on=False, zorder=3)
            beside = i == 2 and fill == "white"  # the quote's line is too short for two labels above it
            ax.annotate(label.replace("happens", "trade"), (at, i), xytext=(6, 0) if beside else (0, 5), textcoords="offset points",
                        ha="left" if beside else "center", va="center" if beside else "bottom", fontsize=8.5)
    save(fig, "histories")


def stairs(ax, edges, filled, outlined):
    """Two distributions: one as a gray area, one as a black outline."""
    inside(ax, filled, outlined)
    ax.stairs(filled, edges, fill=True, color="0.80", lw=0)
    ax.stairs(filled, edges, color="0.55", lw=0.6)
    ax.stairs(outlined, edges, color="black", lw=1.1)


def pairs(charts, _):
    """Gap between the same two messages on two clocks."""
    edges, series, x, y, *_ = charts[12][0]
    stamps, arrivals = series[0][1], series[1][1]
    fig = plt.figure(figsize=(WIDTH, 2.2))
    ax = axes(fig, 0.6, 0.42, 5.72, 1.72)
    ticks(ax, x, y)
    ax.set_xlim(edges[0], edges[-1])
    ax.set_ylim(0, 1110)
    stairs(ax, edges, arrivals, stamps)
    ax.axvline(0, color="black", lw=0.7, ls=(0, (2, 2)))
    ax.text(-12, 1060, "quote first", ha="right", va="center")
    ax.text(12, 1060, "trade first", ha="left", va="center")
    ax.annotate("venue stamps", (325, 745), xytext=(430, 850), va="center", arrowprops=dict(arrowstyle="-", lw=0.5))
    ax.annotate("arrivals at the server", (-75, 590), xytext=(-150, 730), ha="center", va="center", arrowprops=dict(arrowstyle="-", lw=0.5))
    ax.set_xlabel("Quote time minus trade time (ms)")
    ax.set_ylabel("Pairs per 50 ms")
    save(fig, "pairs")


def small_multiples(fig, curves, x, y, height, xlabel, ylabel, order=(1, 0, 2)):
    """One panel per sample, with a band. The report lists August 14-21 first; the paper is chronological."""
    width, gap = 1.74, 0.3
    out = []
    for i, (name, k) in enumerate(zip(SAMPLES, order, strict=True)):
        _, at, value, _, lo, hi = curves[k]
        ax = axes(fig, 0.5 + i * (width + gap), 0.42, width, height)
        ticks(ax, x, y)
        inside(ax, value, lo, hi)
        ax.fill_between(at, lo, hi, **BAND)
        ax.plot(at, value, color="black", lw=1.15)
        ax.axhline(0, **ZERO)
        ax.set_title(name, fontsize=9, pad=5)
        if i:
            ax.tick_params(axis="y", labelleft=False)
        else:
            ax.set_ylabel(ylabel)
        if i == 1:
            ax.set_xlabel(xlabel)
        out.append((ax, at, value, lo, hi))
    return out


def worst(charts, _):
    """Least favorable matched move against the size of the clock error."""
    curves, x, y, *_ = charts[6][0]
    fig = plt.figure(figsize=(WIDTH, 2.3))
    for ax, at, _, lo, _ in small_multiples(fig, curves, [0, 50, 100, 150, 200], y, 1.62, "Largest clock error allowed in either direction, $e$ (ms)", "Matched move (cents)"):
        limit = next(t for t, v in zip(at, lo) if v <= 0)
        ax.plot([limit, limit], [0, 0.7], color="black", lw=0.6)
        ax.text(limit, 0.8, f"{limit} ms", ha="center", va="bottom", fontsize=8.5)
    save(fig, "worst")


def settings(charts, _):
    """Excess hit rate under every setting, sorted."""
    curves, x, y, *_ = charts[7][0]
    fig = plt.figure(figsize=(WIDTH, 2.1))
    ax = axes(fig, 0.5, 0.42, 5.82, 1.6)
    ticks(ax, x, y)
    look = (dict(color="black", ls=SOLID), dict(color="black", ls=DASHED), dict(color="0.55", ls=SOLID))
    names = ("August 14--21", "August 8--13", "August 14--21, futures trades")
    for (_, at, value, _), style, name in zip(curves, look, names, strict=True):
        inside(ax, value)
        ax.plot(at, value, lw=1.15, label=name, **style)
    ax.legend(loc="lower right", frameon=False, handlelength=2.6, borderaxespad=0.2)
    ax.set_xlabel("Rank among 756 settings")
    ax.set_ylabel("Excess (points)")
    save(fig, "settings")


def checks(charts, evidence):
    """Falsification checks, with each estimate, its interval and the verdict of the fixed rule."""
    groups, _, x, *_ = charts[8][0]
    august = evidence["challenge"]["samples"]
    tests = [
        {t["name"]: t for t in rows}
        for rows in (august["replication"]["falsification"]["tests"], august["main"]["falsification"]["tests"], *(evidence["recorder"][c]["checks"]["tests"] for c in ("venue", "arrival")))
    ]
    names = ("August 8--13", "August 14--21", "Autumn, stamps", "Autumn, arrivals")
    titles = ("500 to 250 ms before", "10 s before", "10 s after", "Quote move, then Bitcoin")
    group, sample, known, left, width, number, verdict = 0.04, 1.57, 3.05, 3.2, 1.36, 4.65, 6.46  # inches
    row, gap = 0.158, 0.1
    height = 16 * row + 3 * gap
    fig = plt.figure(figsize=(WIDTH, height + 0.72))
    ax = axes(fig, left, 0.42, width, height)
    ax.set_xlim(-5.5, 13)
    ax.set_xticks([-5, 0, 5, 10], ["$-5$", "$0$", "$5$", "$10$"])
    ax.set_ylim(height, 0)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.axvspan(-5, 5, color="0.91", lw=0)
    ax.axvline(0, **ZERO)
    ax.set_xlabel("Excess (points)")

    def put(inches, y, text, align="left", **kw):
        ax.text((inches - left) / width, y, text, transform=ax.get_yaxis_transform(), ha=align, fontsize=8.5, **kw)

    for at, text, align in ((group, "Window or direction", "left"), (sample, "Sample", "left"), (known, "Known", "right"), (number, "Estimate (95\\% interval)", "left"), (verdict, "Verdict", "right")):
        put(at, -0.09, text, align, va="bottom")
    ax.plot([(0.02 - left) / width, (6.48 - left) / width], [-0.04, -0.04], transform=ax.get_yaxis_transform(), color="black", lw=0.5, clip_on=False)
    for g, ((key, _), title) in enumerate(zip(report.CHECKS, titles, strict=True)):
        for i, (name, found) in enumerate(zip(names, tests, strict=True)):
            t = found[key]
            point, low, high = t["pointwise"]
            drawn = groups[g][1][(1, 0, 2, None)[i]] if i < 3 else None
            if drawn and drawn != (low, point, high):
                raise ValueError("The report drew another estimate")
            y = g * (4 * row + gap) + (i + 0.5) * row
            if not -5.5 < low <= point <= high < 13:
                raise ValueError("An interval leaves the axes")
            ax.plot([low, high], [y, y], color="black", lw=0.9)
            ax.plot(point, y, marker="o", ms=3.6, color="black", mfc="black" if i < 3 else "white", mew=0.8)
            d = 1 if high - low >= 1 else 2
            sign = lambda v, n: f"${v:+.{n}f}$"
            plain = lambda v, n: f"${v:.{n}f}$"
            text = f"{sign(point, 2)} ({plain(low, d)} to {plain(high, d)})"
            if i == 0:
                put(group, y, title, va="center")
            put(sample, y, name, va="center")
            put(known, y, f"{t['real'][2]:,}", "right", va="center")
            put(number, y, text, va="center")
            put(verdict, y, "pass" if t["screen"] else "fail", "right", va="center")
    save(fig, "checks")


def cut(charts, _):
    """The change of August 17: the same comparison on other dates, and the pace of the response."""
    (groups, y, *_), (curves, x, share, *_) = charts[9]
    days = groups[0][1]
    fig = plt.figure(figsize=(WIDTH, 2.3))
    ax = axes(fig, 0.62, 0.42, 2.5, 1.6)
    ax.set_yticks([-200, -100, 0, 100, 200], ["$-200$", "$-100$", "$0$", "$100$", "$200$"])
    ax.set_ylim(-210, 210)
    ax.set_xlim(-0.6, len(days) - 0.4)
    ax.set_xticks(range(0, len(days), 2), [d[0] for d in days[::2]])
    ax.axhline(0, **ZERO)
    for j, (day, value, _) in enumerate(days):
        inside(ax, [value])
        ax.vlines(j, 0, value, color="0.72", lw=0.8)
        ax.plot(j, value, **(DOT if day == "8/17" else OPEN))
        if day == "8/17":
            ax.annotate("August 17", (j, value), xytext=(0, 5), textcoords="offset points", ha="center", va="bottom", fontsize=8.5)
    ax.set_ylabel("Fall in the median (ms)")
    ax.set_xlabel("Date compared at 11:00 UTC")
    ax.set_title("(a) The same comparison on each date", fontsize=9, pad=5)
    ax = axes(fig, 3.85, 0.42, 2.45, 1.6)
    ticks(ax, x, share)
    ax.axhline(100, color="0.45", lw=0.6, ls=(0, (2, 2)))
    for (_, at, value, _), style in zip(curves, (SOLID, DASHED), strict=True):
        inside(ax, value)
        ax.plot(at, value, color="black", ls=style, lw=1.15)
    ax.text(150, 88, "hold of\n50 ms", ha="right", va="center", fontsize=8.5)
    ax.text(395, 52, "hold of\n250 ms", ha="left", va="center", fontsize=8.5)
    ax.set_ylabel("Share of 3 s move (\\%)")
    ax.set_xlabel("Time after the shock (ms)")
    ax.set_title("(b) The pace of the response", fontsize=9, pad=5)
    save(fig, "cut")


def stamps(charts, _):
    """Gap between the two stamps that one trade leaves on Polymarket."""
    edges, series, x, y, *_ = charts[11][0]
    august, autumn = series[0][1], series[1][1]
    fig = plt.figure(figsize=(WIDTH, 2.1))
    ax = axes(fig, 0.5, 0.42, 5.82, 1.6)
    ticks(ax, x, y)
    stairs(ax, edges, august, autumn)
    ax.axvline(0, color="black", lw=0.7, ls=(0, (2, 2)))
    ax.annotate("autumn", (30, 5.2), xytext=(62, 6.2), va="center", arrowprops=dict(arrowstyle="-", lw=0.5))
    ax.annotate("August", (150, 1.1), xytext=(185, 2.6), va="center", arrowprops=dict(arrowstyle="-", lw=0.5))
    ax.set_xlabel("Stamp of the trade report minus stamp of the quote change (ms)")
    ax.set_ylabel("Matches per 100 reports")
    save(fig, "stamps")


def distance(charts, _):
    """Excess of quotes too quick for fiber, as Polymarket's stamps are moved later."""
    curves, x, y, *_ = charts[14][0]
    fig = plt.figure(figsize=(WIDTH, 2.15))
    small_multiples(fig, curves, x, y, 1.47, "Time added to every Polymarket stamp (ms)", "Excess (points)")
    save(fig, "distance")


def floors(charts, _):
    """Fastest quote deliveries minute by minute in two blocks."""
    curves, x, y, *_ = charts[15][0]
    fig = plt.figure(figsize=(WIDTH, 1.95))
    ax = axes(fig, 0.5, 0.42, 5.82, 1.45)
    ticks(ax, [0, 20, 40, 60, 80, 100, 120], y)
    for (_, at, value, _), style, label, where in zip(curves, (SOLID, DASHED), ("October 19, 04:00 to 06:00", "November 7, 04:00 to 06:00"), (38.0, 6.0), strict=True):
        inside(ax, value)
        ax.plot(at, value, color="black", ls=style, lw=1.05)
        ax.text(118, where, label, ha="right", va="center", fontsize=8.5)
    ax.set_xlabel("Minutes after 04:00 UTC")
    ax.set_ylabel("Arrival $-$ stamp (ms)")
    save(fig, "floors")


FIGURES = (response, daily, medians, histories, pairs, worst, settings, checks, cut, stamps, distance, floors)


def draw(name):
    figure = next(f for f in FIGURES if f.__name__ == name)
    mpl.rcParams.update({
        "text.usetex": True, "font.family": "serif", "font.serif": ["Computer Modern Roman"],
        "font.size": 9, "axes.labelsize": 9, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "legend.fontsize": 8.5,
        "axes.spines.right": False, "axes.spines.top": False, "axes.linewidth": 0.6, "axes.labelpad": 3,
        "xtick.major.size": 2.5, "ytick.major.size": 2.5, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
        "path.simplify": False,
    })
    figure(*source())


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(draw, sys.argv[1:] or [f.__name__ for f in FIGURES]))
