"""Build an offline replay and vertical video from the audited August episode."""

from argparse import ArgumentParser
from base64 import b64encode
import csv
from functools import cache
import gzip
import json
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont

from .lead_lag import DEFAULT_TICK, window_quotes
from .tape import load_markets, parquet_by_market, trades

W, H, FPS, SECONDS = 1080, 1350, 24, 42
BG, PANEL, INK, MUTED = "#0d1725", "#142237", "#f4f5f0", "#afbccb"
RULE, BLUE, GOLD, TEAL = "#34475e", "#75b9ff", "#ffcc79", "#83e1c8"
ROOT = Path("reports/btc-lead-lag")
STOPS = (-145, 255)


def study_numbers(reports):
    """Headline placebo, timing and fiber-bound results from the August 14–21 rigor run."""
    rigor = json.loads((reports / "analysis/rigor-summary.json").read_text())
    at250, km = rigor["response_by_horizon"]["250"], rigor["kaplan_meier_from_trigger"]["real"]
    fiber = rigor["speed_of_light"]["tests"]["Tokyo–London"]
    onset = fiber["by_anchor_at_recorded_clocks"]["onset"]
    return {"shocks": rigor["counts"]["shocks"], "real": at250["real"]["share"], "placebo": at250["placebo"]["share"],
            "excess": at250["excess"], "excess_ci": at250["excess_ci_95"],
            "median_ms": km["median_ms"], "median_ci": km["median_ci_95"],
            "fiber_ms": fiber["bound_ms"], "fiber_excess": onset["excess"], "fiber_excess_ci": onset["excess_ci_95"]}


def load_demo(reports, run):
    audit = json.loads((reports / "timestamp-audit.json").read_text())["episode"]
    summary = json.loads((reports / "event-study-summary.json").read_text())
    t, slug = audit["trigger"]["ts_us"], audit["market"]
    market = next(m for m in load_markets(run / "raw") if m.slug == slug)
    day = audit["start_utc"][:10]
    raw = parquet_by_market(run / "raw", "l2", day, {slug})[slug]
    quote_tape = window_quotes(market, raw, DEFAULT_TICK)
    raw_prints = parquet_by_market(run / "raw", "trades", day, {slug})[slug]
    clip = json.loads((run / "run/reference-clip.json").read_text())
    if clip["market"] != slug or clip["jump_us"] != t:
        raise ValueError("Recorded spot clip does not match the audited event")
    with gzip.open(reports / "events.csv.gz", "rt", newline="") as file:
        cases = {row["polymarket_shift_ms"]: row for row in csv.DictReader(file)
                 if row["shock_us"] == str(t) and row["market_slug"] == slug}
    full = audit["quotes"][-1]
    exact = next(q for q in quote_tape if q.ts == full["source_us"])
    if str(exact.mid) != full["mid"] or exact.receipt != full["pmdata_last_row_receipt_us"]:
        raise ValueError("The unthinned quote differs from the audited quote")
    if int(cases["0"]["first_response_source_us"]) != full["source_us"]:
        raise ValueError("The audited full-tick quote differs from the pooled event table")
    return {
        "start": STOPS[0], "end": STOPS[1], "audit": audit,
        "quotes": [[(q.ts - t) / 1000, float(q.mid * 100) if q.mid is not None else None]
                   for q in quote_tape if t - 320000 <= q.ts <= t + 420000],
        "spot": [[(ts - t) / 1000, p] for ts, p, _ in clip["reference"]
                 if p is not None and t - 200000 <= ts <= t + 300000],
        "prints": [[(p.ts - t) / 1000, float(p.price * 100), p.direction]
                   for p in trades(market, raw_prints) if t - 320000 <= p.ts <= t + 420000],
        "cases": {shift: {"baseline": float(row["baseline_mid_cents"]),
                          "result": row["response_250ms"],
                          "lag": int(row["first_response_lag_us"]) / 1000 if row["first_response_lag_us"] else None}
                  for shift, row in cases.items()},
        "shocks": summary["shocks"],
        "shares": {shift: s["source_top"]["scored_share"] for shift, s in summary["by_shift"].items()},
        "fixed": summary["by_shift"]["0"]["fixed_source_top_cohort"]["scored"],
        "study": {**study_numbers(reports), "contracts": summary["contracts_with_shocks"]},
    }


@cache
def font(size, style):
    base = Path("/System/Library/Fonts")
    paths = {
        "medium": (base / "Avenir Next.ttc", 5, "DejaVuSans.ttf"),
        "bold": (base / "Avenir Next.ttc", 0, "DejaVuSans-Bold.ttf"),
        "mono": (base / "Menlo.ttc", 0, "DejaVuSansMono.ttf"),
    }
    file, index, fallback = paths[style]
    return ImageFont.truetype(str(file), size, index=index) if file.is_file() else ImageFont.truetype(fallback, size)


def label(d, xy, value, size, color=INK, style="medium", anchor="lt"):
    for i, line in enumerate(value.splitlines()):
        d.text((xy[0], xy[1] + i * (size + 8)), line, font=font(size, style), fill=color, anchor=anchor)


def panel(d, box):
    d.rounded_rectangle(box, radius=22, fill=PANEL, outline=RULE, width=2)


def frame_shell(index, name):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    label(d, (64, 58), "IE 421 / MARKET MICROSTRUCTURE", 23, TEAL, "mono")
    label(d, (1016, 58), f"0{index} / 05", 23, MUTED, "mono", "rt")
    d.line((64, 110, 1016, 110), fill=RULE, width=2)
    label(d, (64, H - 55), name, 23, MUTED, "mono")
    return im, d


def signed_ms(value):
    return f"{value:+g}".replace("-", "−") + " ms"


def intro(d, demo):
    lag = demo["cases"]["0"]["lag"]
    label(d, (64, 200), "One BTC shock.\nTwo clocks.", 99, style="bold")
    label(d, (67, 495), "Can the same quote move appear before\nand after the trigger?", 39, MUTED)
    panel(d, (64, 690, 1016, 991))
    label(d, (96, 726), "POLYMARKET MIDPOINT MOVE", 23, MUTED, "mono")
    label(d, (96, 802), signed_ms(lag), 87, GOLD, "bold")
    d.line(((485, 857), (549, 857)), fill=MUTED, width=5)
    d.line(((534, 842), (549, 857), (534, 872)), fill=MUTED, width=5)
    label(d, (987, 802), signed_ms(lag - 100), 87, BLUE, "bold", "rt")
    label(d, (99, 925), "RECORDED TIMES", 21, MUTED, "mono")
    label(d, (987, 925), "HYPOTHETICAL SHIFT", 21, MUTED, "mono", "rt")
    label(d, (69, 1080), "20 AUG 2026  /  10:10 UTC", 27, TEAL, "mono")


def stepped(points, cursor, x, y):
    result = []
    for t, value in points:
        if t > cursor:
            break
        if value is None:
            continue
        if result:
            result.append((x(t), result[-1][1]))
        result.append((x(t), y(value)))
    if result:
        result.append((x(cursor), result[-1][1]))
    return result


def replay_frame(d, demo, elapsed):
    t0, t1 = STOPS
    cursor = min(t1, t0 + (elapsed / 10.8) * (t1 - t0))
    x = lambda t: 118 + (t - t0) / (t1 - t0) * 850
    label(d, (64, 155), "Replay the source records", 62, style="bold")
    label(d, (67, 242), "Times shown relative to the Python trigger", 31, MUTED)
    panel(d, (64, 315, 1016, 855))
    label(d, (92, 341), "BINANCE SPOT  /  50 ms sampling grid", 27, BLUE, "bold")
    label(d, (92, 552), "POLYMARKET  /  published Up midpoint", 27, GOLD, "bold")
    d.line((97, 515, 978, 515), fill=RULE, width=2)
    y_spot = lambda p: 446 - (p - 71809) * 3.1
    y_quote = lambda p: 706 - (p - 37.0) * 40
    for seconds in (-100, 0, 100, 200):
        color = MUTED if seconds == 0 else RULE
        d.line((x(seconds), 386, x(seconds), 751), fill=color, width=2)
        label(d, (x(seconds), 779), f"{seconds:+d}".replace("-", "−"), 24, MUTED, "mono", "mt")
    d.line((x(cursor), 380, x(cursor), 752), fill=TEAL, width=2)
    for values, y, color in ((demo["spot"], y_spot, BLUE), (demo["quotes"], y_quote, GOLD)):
        points = stepped([(t, v) for t, v in values if t >= t0], cursor, x, y)
        if len(points) > 1:
            d.line(points, fill=color, width=5)
    for t, p, sign in demo["prints"]:
        if t0 <= t <= cursor and 36.8 <= p <= 39.3:
            d.ellipse((x(t)-4, y_quote(p)-4, x(t)+4, y_quote(p)+4), fill=TEAL)
    latest = demo["audit"]["trigger"]["inputs"][-1]
    raw = (latest["trade_time_us"] - demo["audit"]["trigger"]["ts_us"]) / 1000
    if cursor >= raw:
        px, py = x(raw), y_spot(float(latest["price"]))
        d.ellipse((px - 6, py - 6, px + 6, py + 6), fill=BLUE, outline=PANEL, width=2)
    if cursor >= 72:
        px, py = x(72), y_quote(37.5)
        d.ellipse((px - 7, py - 7, px + 7, py + 7), fill=GOLD, outline=PANEL, width=2)
    label(d, (982, 812), "ms", 22, MUTED, "mono", "rt")
    stages = [
        (0, BLUE, "0 ms  /  PYTHON TRIGGER", "BTC spot fell 2.128 basis points."),
        (72, GOLD, "+72 ms  /  VENUE QUOTE", "Midpoint moves from 38.5¢ to 37.5¢."),
        (200, TEAL, "+200 ms  /  VENUE PRINT", "First subsequent aligned trade print."),
    ]
    for i, (ts, color, mark, description) in enumerate(stages):
        yy = 891 + i * 100
        active = cursor >= ts
        label(d, (67, yy), mark, 23, color if active else RULE, "mono")
        if active:
            label(d, (67, yy + 36), description, 32)
    if cursor >= 0:
        label(d, (67, 1170), "Binance latest trade  10:10:09.643098 UTC", 24, MUTED, "mono")
    if cursor >= 72:
        label(d, (67, 1200), "PMData quote receipt  10:10:09.727356 UTC", 24, MUTED, "mono")


def scenario(d, demo, elapsed):
    lag = demo["cases"]["0"]["lag"]
    predicted = lag - 100
    label(d, (64, 157), "Shift one clock", 77, style="bold")
    label(d, (68, 259), "Add −100 ms to Polymarket’s venue times", 34, MUTED)
    x = lambda t: 126 + (t + 125) / 260 * 823
    amount = min(1, max(0, (elapsed - 1.4) / 1.8))
    if amount >= 1:
        held = predicted
    else:
        held = lag - 100 * amount
    for y, v, title, color in ((378, lag, "RECORDED ALIGNMENT", GOLD),
                                (650, held, "HYPOTHETICAL ALIGNMENT", BLUE)):
        panel(d, (64, y, 1016, y + 225))
        label(d, (91, y + 27), title, 24, MUTED, "mono")
        d.line((x(-125), y + 129, x(135), y + 129), fill=RULE, width=3)
        d.line((x(0), y + 104, x(0), y + 155), fill=INK, width=3)
        d.ellipse((x(v) - 10, y + 119, x(v) + 10, y + 139), fill=color)
        if abs(v) >= 12:
            label(d, (x(v), y + 76), signed_ms(round(v)), 33, color, "bold", "mt")
        label(d, (x(0), y + 170), "Python trigger", 22, MUTED, "medium", "mt")
    if amount == 1:
        label(d, (68, 945), "Same quote update. Different ordering.", 36, style="bold")
        label(d, (68, 1015), "At −100 ms the recalculated baseline is 37.5¢.\nNo new full-tick move qualifies by +250 ms.", 34, MUTED)


def pooled(im, d, demo, chart):
    percentages = list(demo["shares"].values())
    label(d, (64, 155), "The result moves, too.", 73, style="bold")
    label(d, (67, 267), f"{min(percentages):.1%}–{max(percentages):.1%}", 92, GOLD, "bold")
    label(d, (67, 378), "Same-direction full-tick response by 250 ms", 34, MUTED)
    panel(d, (64, 488, 1016, 982))
    label(d, (93, 520), "POOLED CLOCK-SHIFT FIGURE", 22, MUTED, "mono")
    im.paste(chart, (102, 573))
    for i, shift in enumerate((-100, -50, 0, 50, 100)):
        label(d, (185 + 178 * i, 858), str(shift).replace("-", "−"), 26, INK, "mono", "mt")
    label(d, (539, 910), "Shift added to Polymarket timestamps (ms)", 27, MUTED, anchor="mt")
    label(d, (67, 1043), f"{demo['shocks']:,} BTC shocks  /  August 14–21", 37, TEAL, "bold")
    label(d, (67, 1110), f"Similar pattern across the same {demo['fixed']:,} shocks.", 33, MUTED)


def close(d, demo):
    study = demo["study"]
    label(d, (64, 165), "Real signal.\nApparent lag.", 92, style="bold")
    for i, (value, desc, color) in enumerate((
        (f"{study['real']:.0%} vs {study['placebo']:.0%}",
         f"Same-direction tick by 250 ms after {study['shocks']:,} Binance\nshocks, against matched placebo times", GOLD),
        (f"{study['median_ms']:.0f} ms",
         "Median response on venue clocks.\nAny offset between the clocks shifts it.", BLUE),
        (f"{study['fiber_ms']:.1f} ms",
         f"Tokyo–London fiber minimum. {study['fiber_excess'] * 100:.1f} points more\nshocks than placebo times responded faster.", TEAL),
    )):
        y = 430 + i * 215
        d.line((66, y, 1013, y), fill=RULE, width=2)
        label(d, (67, y + 26), value, 66, color, "bold")
        label(d, (67, y + 112), desc, 30, MUTED)
    label(d, (67, 1105), "So the clocks, the information source or the\nreported hosting must differ from the simple story.", 30, INK)


def build_mp4(out, demo, source_chart, encoder):
    # Crop the published upper panel below its title and above its legend.
    with Image.open(source_chart) as original:
        w, h = original.size
        bounds = tuple(round(v * n) for v, n in zip((.109, .198, .96, .498), (w, h, w, h), strict=True))
        chart = original.convert("RGB").crop(bounds).resize((876, 260), Image.Resampling.LANCZOS)
    with TemporaryDirectory(prefix="ie421-demo-", dir=out.parent) as temp:
        video = Path(temp) / "demo.mp4"
        command = [encoder, "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                   "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264", "-preset", "fast",
                   "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video)]
        scenes = [(0, "The timestamp question"), (4.7, "Audited August 20 event"), (16.5, "Clock-shift scenario"),
                  (25, "Pooled August clock-shift study"), (33.5, "Placebo-controlled August study")]
        stills = {}
        with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
            for i in range(FPS * SECONDS):
                now = i / FPS
                scene = max(j for j, (start, _) in enumerate(scenes) if now >= start)
                start, name = scenes[scene]
                if scene in stills:
                    image = stills[scene].copy()
                    draw = ImageDraw.Draw(image)
                else:
                    image, draw = frame_shell(scene + 1, name)
                    if scene == 0:
                        intro(draw, demo)
                    elif scene == 1:
                        replay_frame(draw, demo, now - start)
                    elif scene == 2:
                        scenario(draw, demo, now - start)
                    elif scene == 3:
                        pooled(image, draw, demo, chart)
                    else:
                        close(draw, demo)
                    if scene in (0, 3, 4):
                        stills[scene] = image.copy()
                draw.line((64, H - 86, 1016, H - 86), fill=RULE, width=4)
                draw.line((64, H - 86, 64 + 952 * (i + 1) / (FPS * SECONDS), H - 86), fill=TEAL, width=4)
                process.stdin.write(image.tobytes())
            process.stdin.close()
            if process.wait():
                raise RuntimeError("H.264 encoder failed")
        video.replace(out)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, default=ROOT)
    parser.add_argument("--run", type=Path, default=Path("data/local/speed-bump"))
    parser.add_argument("--ffmpeg")
    parser.add_argument("--html-only", action="store_true")
    args = parser.parse_args()
    data = load_demo(args.reports, args.run)
    chart = args.reports / "clock-shift.png"
    template = Path(__file__).with_name("lead_lag_replay.html").read_text()
    embedded = lambda name: b64encode((args.reports / "analysis" / name).read_bytes()).decode("ascii")
    html = (template.replace("__DEMO_DATA__", json.dumps(data, separators=(",", ":")))
            .replace("__RESPONSE_CHART__", embedded("figure1-response.png"))
            .replace("__CLOCK_CHART__", embedded("figure2-clocks.png")))
    (args.reports / "labeled-replay.html").write_text(html)
    if not args.html_only:
        encoder = args.ffmpeg or which("ffmpeg")
        if not encoder:
            from imageio_ffmpeg import get_ffmpeg_exe
            encoder = get_ffmpeg_exe()
        build_mp4(args.reports / "linkedin-demo.mp4", data, chart, encoder)


if __name__ == "__main__":
    main()
