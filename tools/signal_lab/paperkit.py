"""Page layout and charts for the Signal & Delay paper. report.py supplies the words and numbers.

Everything drawn on a page also goes into a Markdown copy. A line that is too wide, a chart whose axis
leaves out a value, or a page that runs past its bottom margin stops the build.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
import re
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

W, H = letter
L, R = 43, 569
WIDTH = R - L
BOTTOM = 745
INK = "#172532"
BODY = "#293946"
MUTED = "#566778"
LIGHT = "#dce5e8"
PALE = "#f0f6f6"
WHITE = "#ffffff"
BLACK = "#10151c"
ACCENT = "#00765f"
MARK = "#c34b22"
MINT = "#28c99c"
# Three series colors, checked for contrast and for color-blind separation on white.
BLUE, GREEN, ORANGE = "#2a78d6", "#00876c", "#d9541e"
WASH = {BLUE: "#e3eefb", GREEN: "#dcf1ec", ORANGE: "#fbe7dd"}


def fonts(folder=None):
    candidates = [Path(folder)] if folder else []
    candidates += list(Path(".venv").glob("lib/python*/site-packages/matplotlib/mpl-data/fonts/ttf"))
    candidates.extend([Path("/usr/share/fonts/truetype/dejavu"), Path("/Library/Fonts")])
    try:
        import matplotlib

        candidates.append(Path(matplotlib.get_data_path()) / "fonts" / "ttf")
    except ImportError:
        pass
    files = {"Reg": "DejaVuSans.ttf", "Bold": "DejaVuSans-Bold.ttf", "Mono": "DejaVuSansMono.ttf"}
    folder = next((root for root in candidates if all((root / f).is_file() for f in files.values())), None)
    if not folder:
        raise ValueError("Supply --fonts with a DejaVu Sans font folder")
    for tag, file in files.items():
        fm.registerFont(TTFont(tag, str(folder / file)))


def number(x, d=2):
    """Halves round away from zero, as browsers do, so the paper and the site print the same figures."""
    x = Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-d), ROUND_HALF_UP)
    return f"{x:,.{d}f}".replace("-", "−")


def signed(x, d=2):
    return ("+" if x > 0 else "") + number(x, d)


def pc(x, d=1):
    return number(100 * x, d) + "%"


def interval(z, d=2):
    """The last two entries of an (estimate, low, high) triple."""
    return number(z[-2], d) + " to " + number(z[-1], d)


def fwidth(s, f, size):
    return fm.stringWidth(s, f, size)


def wrapped(s, width, f, size):
    """Lines no wider than width. A number and its unit stay together."""
    lines, line = [], ""
    for w in re.sub(r"(?<=\d) (?=(?:ms|s|points|days)\b)", "\u00a0", s).split(" "):
        if not w:
            continue
        v = line + " " + w if line else w
        if fwidth(v, f, size) > width:
            if not line:
                raise ValueError("Unbreakable word " + w)
            lines.append(line)
            line = w
        else:
            line = v
    return [t.replace("\u00a0", " ") for t in ([*lines, line] if line else lines)]


class Paper:
    def __init__(self, path, total, title, subject):
        self.base, self.total = path, total
        self.c = Canvas(str(path.with_suffix(".pdf")), pagesize=letter, invariant=1, pageCompression=1)
        self.c.setTitle(title)
        self.c.setAuthor("IE 421 • High-Frequency Trading Technology")
        self.c.setSubject(subject)
        self.c.setCreator("Signal & Delay research report generator")
        self.md, self.heights = [], []
        self.n, self.y = 0, 0

    # Primitives. Coordinates run down from the top of the page.
    def label(self, x, y, s, size=10, f="Reg", color=INK, align="left", limit=None):
        s = str(s)
        if limit and fwidth(s, f, size) > limit + 0.4:
            raise ValueError(f"Page {self.n} too wide ({fwidth(s, f, size):.1f} > {limit:.1f}): {s}")
        self.c.setFont(f, size)
        self.c.setFillColor(HexColor(color))
        draw = {"left": self.c.drawString, "right": self.c.drawRightString, "center": self.c.drawCentredString}[align]
        draw(x, H - y, s)

    def box(self, x, y, w, h, color):
        self.c.setFillColor(HexColor(color))
        self.c.rect(x, H - y - h, w, h, fill=1, stroke=0)

    def line(self, x1, y1, x2, y2, color=LIGHT, stroke=0.7, dash=None):
        self.c.setLineWidth(stroke)
        self.c.setStrokeColor(HexColor(color))
        if dash:
            self.c.setDash(*dash)
        self.c.line(x1, H - y1, x2, H - y2)
        self.c.setDash()

    def dot(self, x, y, r, color, ring=False):
        if ring:
            self.c.setFillColor(HexColor(WHITE))
            self.c.circle(x, H - y, r + 1.1, fill=1, stroke=0)
        self.c.setFillColor(HexColor(color))
        self.c.circle(x, H - y, r, fill=1, stroke=0)

    def path(self, coords, color, width=1, fill=None):
        p = self.c.beginPath()
        p.moveTo(coords[0][0], H - coords[0][1])
        for x, y in coords[1:]:
            p.lineTo(x, H - y)
        self.c.setLineWidth(width)
        self.c.setLineJoin(1)
        self.c.setStrokeColor(HexColor(color))
        if fill:
            p.close()
            self.c.setFillColor(HexColor(fill))
        self.c.drawPath(p, stroke=0 if fill else 1, fill=int(bool(fill)))

    def multiline(self, x, y, content, width, size=10.15, leading=14.9, color=BODY, face="Reg"):
        for line in wrapped(content, width, face, size):
            self.label(x, y + size, line, size, face, color)
            y += leading
        return y

    # Page furniture.
    def header(self, dark):
        self.path([(L, 27), (L + 4, 27), (L + 7, 21), (L + 11, 34), (L + 14, 25), (L + 20, 25)], "#ff7840", 2.3)
        self.label(L + 28, 30, "SIGNAL & DELAY", 9.3, "Bold", WHITE if dark else INK)
        self.label(R, 30, "IE 421   /   MARKET MICROSTRUCTURE   /   DEC 2026", 8.0, "Mono", "#c0cbd4" if dark else MUTED, "right")
        self.line(L, 43, R, 43, "#38454d" if dark else LIGHT)

    def start(self, title):
        if self.n:
            self.finish()
        self.n += 1
        self.c.bookmarkPage("p" + str(self.n))
        self.c.addOutlineEntry(title, "p" + str(self.n), 0, False)

    def cover(self, title, subtitle, small, byline):
        name, question = title.split(" | ")
        self.start(title)
        text = wrapped(subtitle, WIDTH - 15, "Reg", 10.75)
        depth = 158 + 15.6 * len(text) + 22
        self.box(0, 0, W, depth, BLACK)
        self.header(True)
        self.label(L, 78, name, 30, "Bold", WHITE)
        self.label(L, 106, question, 19.5, "Reg", WHITE)
        self.label(L, 131, small, 13.0, "Reg", MINT)
        self.multiline(L, 149, subtitle, WIDTH - 15, 10.75, 15.6, "#d0dce2")
        self.label(L, depth - 14, byline.upper(), 8.5, "Mono", MINT, limit=WIDTH)
        self.y = depth + 18
        self.md.extend(["# " + title + "\n", subtitle + "\n", byline + "\n"])

    def page(self, section, title, subtitle):
        self.start(title)
        self.header(False)
        self.label(L, 65, section.upper(), 8.8, "Mono", MARK)
        size = min(22.5, WIDTH / fwidth(title, "Bold", 1))
        self.label(L, 94, title, size, "Bold", INK, limit=WIDTH)
        self.y = self.multiline(L, 105, subtitle, WIDTH, 10.9, 15.5, MUTED) + 14
        self.md.extend(["## " + title + "\n", subtitle + "\n"])

    def finish(self):
        self.heights.append(round(self.y))
        if self.y > BOTTOM:
            print(f"OVERFLOW {self.n} by {self.y - BOTTOM:.1f}")
        self.line(L, 751, R, 751, LIGHT)
        self.label(L, 770, "SIGNAL & DELAY    /    BTC QUOTES AND CLOCK UNCERTAINTY", 8, "Mono", MUTED)
        self.label(R, 770, f"{self.n:02d}   /   {self.total:02d}", 8.5, "Mono", ACCENT, "right")
        self.c.showPage()

    def save(self):
        self.finish()
        if len(self.heights) != self.total or max(self.heights) > BOTTOM:
            raise ValueError("Check page heights " + str(self.heights))
        self.c.save()
        self.base.with_suffix(".md").write_text("\n".join(self.md))
        print("Content ends in points from page top", self.heights)

    # Text blocks.
    def h(self, s):
        self.y += 3
        self.label(L, self.y + 12, s, 12.1, "Bold", INK, limit=WIDTH)
        self.y += 20
        self.md.append("### " + s + "\n")

    def p(self, s):
        self.y = self.multiline(L, self.y, s, WIDTH) + 10
        self.md.append(s + "\n")

    def note(self, s):
        self.y = self.multiline(L, self.y, s, WIDTH, 8.7, 12.7, MUTED) + 10
        self.md.append("*" + s + "*\n")

    def call(self, s):
        lines = wrapped(s, WIDTH - 28, "Reg", 10.1)
        height = 14.6 * len(lines) + 17
        self.box(L, self.y, WIDTH, height, PALE)
        self.box(L, self.y, 2.3, height, ACCENT)
        self.multiline(L + 14, self.y + 7, s, WIDTH - 28, 10.1, 14.6, INK)
        self.y += height + 12
        self.md.append("> " + s + "\n")

    def items(self, rows, gap=6):
        """Numbered points: a bold lead on its own line, then its explanation."""
        for i, (lead, text) in enumerate(rows, 1):
            self.label(L, self.y + 10, str(i), 10.2, "Mono", MARK)
            self.label(L + 20, self.y + 10, lead, 10.2, "Bold", INK, limit=WIDTH - 20)
            self.y = self.multiline(L + 20, self.y + 14.2, text, WIDTH - 20, 9.6, 13.5) + gap
            self.md.append(f"{i}. **{lead}** {text}")
        self.y += 10 - gap
        self.md.append("")

    def table(self, headers, rows, widths=None, highlight=-1, sz=9.0, dy=21):
        if not widths:
            columns = list(zip(headers, *rows, strict=True))
            widths = [max(fwidth(str(v), "Bold" if i == 0 else "Reg", sz) for i, v in enumerate(col)) + 16 for col in columns]
            margin = (WIDTH - sum(widths)) / len(widths)
            widths = [q + margin for q in widths]
        if abs(sum(widths) - WIDTH) > 0.1:
            raise ValueError(f"table width {widths}")
        self.md.append("| " + " | ".join(headers) + " |")
        self.md.append("|" + "---|" * len(headers))
        for i, row in enumerate([headers, *rows]):
            if len(row) != len(widths):
                raise ValueError("Mismatched columns")
            y = self.y + dy * i
            accent = i == highlight + 1 and i > 0
            if not i:
                self.box(L, y, WIDTH, dy, INK)
            elif accent:
                self.box(L, y, WIDTH, dy, "#e6f3f0")
            else:
                self.line(L, y + dy, R, y + dy, LIGHT, 0.45)
            if i:
                self.md.append("| " + " | ".join(str(t) for t in row) + " |")
            x = L
            for j, (text, dx) in enumerate(zip(row, widths)):
                face = "Bold" if not i or accent else "Reg"
                size = sz if i else sz - 0.25
                self.label(
                    x + 7 if not j else x + dx - 7, y + dy / 2 + 0.33 * size, text, size, face,
                    WHITE if not i else ACCENT if accent else BODY, "left" if j == 0 else "right", dx - 11,
                )
                x += dx
        self.md.append("")
        self.y += dy * (1 + len(rows)) + 10

    def grid(self, headers, rows, widths, sz=8.6, leading=12.2, pad=5.5):
        """A table whose cells wrap. Text is left-aligned and the first column is bold."""
        if abs(sum(widths) - WIDTH) > 0.1:
            raise ValueError("grid width")
        edges = [L + sum(widths[:i]) for i in range(len(widths))]
        self.md.append("| " + " | ".join(headers) + " |")
        self.md.append("|" + "---|" * len(headers))
        self.box(L, self.y, WIDTH, 19, INK)
        for x, dx, text in zip(edges, widths, headers, strict=True):
            self.label(x + 7, self.y + 12.7, text, sz, "Bold", WHITE, limit=dx - 10)
        self.y += 19
        for row in rows:
            cells = [wrapped(t, dx - 12, "Bold" if not j else "Reg", sz) for j, (t, dx) in enumerate(zip(row, widths, strict=True))]
            depth = leading * max(map(len, cells)) + 2 * pad
            for j, (x, lines) in enumerate(zip(edges, cells)):
                for k, text in enumerate(lines):
                    self.label(x + 7, self.y + pad + sz + leading * k - 0.6, text, sz, "Bold" if not j else "Reg", INK if not j else BODY)
            self.y += depth
            self.line(L, self.y, R, self.y, LIGHT, 0.45)
            self.md.append("| " + " | ".join(row) + " |")
        self.md.append("")
        self.y += 10

    def link(self, name, desc, url):
        self.label(L, self.y + 10, name, 9.5, "Bold", ACCENT, limit=WIDTH)
        self.c.linkURL(url, (L, H - self.y - 14, R, H - self.y + 1), relative=0, thickness=0)
        self.y = self.multiline(L, self.y + 15, desc, WIDTH, 9.0, 12.6, MUTED) + 8
        self.md.append(f"[{name}]({url}) — {desc}\n")

    # Charts. Each returns with self.y below its caption.
    def chart_title(self, title, names):
        self.label(L, self.y + 10, title, 10.5, "Bold", INK, limit=WIDTH)
        self.md.append("**" + title + "**\n")
        self.y += 21
        if not names:
            return
        x = L
        for name, color in names:
            self.line(x, self.y + 2, x + 12, self.y + 2, color, 2.2)
            self.label(x + 17, self.y + 5, name, 8.45, "Reg", BODY)
            x += 34 + fwidth(name, "Reg", 8.45)
        if x > R + 17:
            raise ValueError("Legend overflow")
        self.y += 16

    def axes(self, x0, x1, y0, y1, X, Y, xticks, yticks, unit=""):
        for v in yticks:
            zero = abs(v) < 1e-9
            self.label(x0 - 7, Y(v) + 2.6, f"{v:,g}".replace("-", "−") + unit, 8.2, "Mono", MUTED, "right")
            self.line(x0, Y(v), x1, Y(v), "#95a8b1" if zero else LIGHT, 0.9 if zero else 0.55)
        for v in xticks:
            at, text = v if isinstance(v, tuple) else (v, f"{v:,}".replace("-", "−"))
            self.label(X(at), y1 + 13, text, 8.2, "Mono", MUTED, "center")

    def chart(self, title, curves, xticks, yticks, caption, height=133, guides=(), unit="", xrange=None, spans=(), points=False):
        """Lines with optional 95% shading. curves: (name, xs, ys, color[, lows, highs])."""
        self.chart_title(title, [(c[0], c[3]) for c in curves] if len(curves) > 1 else None)
        x0, x1, y0, y1 = L + 33, R - 12, self.y + 6, self.y + 6 + height
        lo, hi = xrange or (min(c[1][0] for c in curves), max(c[1][-1] for c in curves))
        X = lambda v: x0 + (v - lo) * (x1 - x0) / (hi - lo)
        Y = lambda v: y1 - (v - yticks[0]) / (yticks[-1] - yticks[0]) * height
        for a, b, color in spans:
            self.box(X(a), y0, X(b) - X(a), height, color)
        for c in curves:
            if len(c) > 4:
                edge = [(X(t), Y(v)) for t, v in zip(c[1], c[5])] + [(X(t), Y(v)) for t, v in zip(c[1], c[4])][::-1]
                self.path(edge, c[3], fill=WASH[c[3]])
        self.axes(x0, x1, y0, y1, X, Y, xticks, yticks, unit)
        for at, text in guides:
            self.line(X(at), y0, X(at), y1, MUTED, 0.9, (3, 2.5))
            if text:
                self.label(X(at) + 4, y0 + 8, text, 8.2, "Reg", MUTED)
        for c in curves:
            name, xs, ys, color = c[:4]
            values = [*ys, *(c[4] if len(c) > 4 else ()), *(c[5] if len(c) > 4 else ())]
            if len(xs) != len(ys) or min(values) < yticks[0] - 0.01 or max(values) > yticks[-1] + 0.01:
                raise ValueError(f"Axis excludes {name}: {min(values)} to {max(values)}")
            self.path([(X(t), Y(v)) for t, v in zip(xs, ys)], color, 1.8)
            if points:
                for t, v in zip(xs, ys):
                    self.dot(X(t), Y(v), 2.7, color, ring=True)
        self.y = y1 + 21
        self.note(caption)

    def steps(self, title, edges, series, xticks, yticks, caption, height=120, guides=(), unit=""):
        """Outlined histograms that share their bins. series: (name, counts, color)."""
        self.chart_title(title, [(n, c) for n, _, c in series])
        x0, x1, y0, y1 = L + 33, R - 12, self.y + 6, self.y + 6 + height
        X = lambda v: x0 + (v - edges[0]) * (x1 - x0) / (edges[-1] - edges[0])
        Y = lambda v: y1 - (v - yticks[0]) / (yticks[-1] - yticks[0]) * height
        self.axes(x0, x1, y0, y1, X, Y, xticks, yticks, unit)
        for at, text in guides:
            self.line(X(at), y0, X(at), y1, MUTED, 0.9, (3, 2.5))
            if text:
                self.label(X(at) + 4, y0 + 8, text, 8.2, "Reg", MUTED)
        for name, counts, color in series:
            if len(counts) != len(edges) - 1 or max(counts) > yticks[-1] or min(counts) < yticks[0]:
                raise ValueError(f"Axis excludes {name}: {min(counts)} to {max(counts)}")
            line = [(X(edges[0]), Y(0))]
            for a, b, v in zip(edges[:-1], edges[1:], counts):
                line += [(X(a), Y(v)), (X(b), Y(v))]
            self.path([*line, (X(edges[-1]), Y(0))], color, 1.6)
        self.y = y1 + 21
        self.note(caption)

    def dates(self, title, groups, yticks, caption, height=112, unit="", guides=(), names=None):
        """One dot per day in separate panels. groups: (name, [(label, value, color)...], every)."""
        self.chart_title(title, names)
        gap, x0, x1 = 30, L + 33, R - 12
        y0, y1 = self.y + 14, self.y + 14 + height
        total = sum(len(rows) for _, rows, _ in groups)
        step = (x1 - x0 - gap * (len(groups) - 1)) / total
        Y = lambda v: y1 - (v - yticks[0]) / (yticks[-1] - yticks[0]) * height
        left = x0
        for i, (name, rows, every) in enumerate(groups):
            right = left + step * len(rows)
            for v in yticks:
                zero = abs(v) < 1e-9
                self.line(left, Y(v), right, Y(v), "#95a8b1" if zero else LIGHT, 0.9 if zero else 0.55)
                if not i:
                    self.label(x0 - 7, Y(v) + 2.6, f"{v:,g}".replace("-", "−") + unit, 8.2, "Mono", MUTED, "right")
            self.label(left, y0 - 5, name, 8.6, "Bold", BODY)
            for where, text in guides:
                if where[0] == i:
                    at = left + step * where[1]
                    self.line(at, y0, at, y1, MUTED, 0.9, (3, 2.5))
                    self.label(at + 4, y0 + 8, text, 8.2, "Reg", MUTED)
            for k, (text, value, color) in enumerate(rows):
                x = left + step * (k + 0.5)
                if not yticks[0] <= value <= yticks[-1]:
                    raise ValueError(f"Axis excludes {text}: {value}")
                self.line(x, Y(max(0, yticks[0])), x, Y(value), WASH[color], 3)
                self.dot(x, Y(value), 3.1, color)
                if k % every == 0:
                    self.label(x, y1 + 13, text, 8.0, "Mono", MUTED, "center")
            left = right + gap
        self.y = y1 + 21
        self.note(caption)

    def forest(self, title, rows, names, xticks, caption, zone=None, dy=13, left=118):
        """Estimates with 95% intervals. rows: (label, [(low, estimate, high) per name]). names: (text, color)."""
        self.chart_title(title, names)
        x0, x1, mid = L + left, R - 108, self.y + 3
        height = sum(dy * len(v) + 9 for _, v in rows)
        X = lambda v: x0 + (v - xticks[0]) * (x1 - x0) / (xticks[-1] - xticks[0])
        if zone:
            self.box(X(zone[0]), mid, X(zone[1]) - X(zone[0]), height, "#eef3f4")
        for v in xticks:
            self.line(X(v), mid, X(v), mid + height, "#95a8b1" if v == 0 else LIGHT, 0.9 if v == 0 else 0.55)
            self.label(X(v), mid + height + 12, f"{v:g}".replace("-", "−"), 8.2, "Mono", MUTED, "center")
        y = mid
        for text, values in rows:
            self.label(L, y + dy * len(values) / 2 + 8, text, 9.2, "Bold", INK, limit=x0 - L - 6)
            for (low, estimate, high), (_, color) in zip(values, names, strict=True):
                at = y + dy * 0.5 + 4.5
                if low < xticks[0] or high > xticks[-1]:
                    raise ValueError(f"Axis excludes {text}")
                self.line(X(low), at, X(high), at, color, 1.6)
                self.dot(X(estimate), at, 2.9, color)
                places = 1 if high - low >= 1 else 2
                self.label(R, at + 3, f"{signed(estimate, 2)}  ({number(low, places)} to {number(high, places)})", 8.0, "Reg", BODY, "right")
                y += dy
            y += 9
        self.y = mid + height + 21
        self.note(caption)

    def lanes(self, title, lanes, links, xticks, caption, dy=30, left=118):
        """Events on parallel time lines. lanes: (name, [(time, text, color, side)]). links: ((lane, time), (lane, time), color)."""
        self.chart_title(title, None)
        x0, x1, top = L + left, R - 14, self.y + 8
        X = lambda v: x0 + (v - xticks[0]) * (x1 - x0) / (xticks[-1] - xticks[0])
        Y = lambda i: top + dy * i + 6
        for v in xticks:
            self.line(X(v), top - 4, X(v), Y(len(lanes) - 1) + 10, LIGHT, 0.55)
            self.label(X(v), Y(len(lanes) - 1) + 24, f"{v:g}".replace("-", "−"), 8.2, "Mono", MUTED, "center")
        for i, (name, _) in enumerate(lanes):
            self.label(L, Y(i) + 3.2, name, 9.2, "Bold", INK, limit=x0 - L - 6)
            self.line(x0, Y(i), x1, Y(i), "#b9c6cb", 0.9)
        for (a, s), (b, t), color in links:
            self.line(X(s), Y(a), X(t), Y(b), color, 1.5)
        for i, (_, events) in enumerate(lanes):
            for at, text, color, side in events:
                self.dot(X(at), Y(i), 4, color, ring=True)
                self.label(X(at) + (6 if side == "left" else -6), Y(i) - 4.5, text, 8.6, "Reg", BODY, side)
        self.y = Y(len(lanes) - 1) + 33
        self.note(caption)
