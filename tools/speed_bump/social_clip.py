"""Render a silent 4:5 MP4 from the real replay clip and measured study results."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from functools import cache
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1350, 24
BG, PANEL, WHITE, MUTED = "#10131a", "#1a2230", "#f3f7ff", "#bdcae0"
MINT, BLUE, GOLD, PINK = "#5ee5c3", "#a8c4ff", "#ffd27d", "#f8a2bd"
EDGE = "#3a4860"


@cache
def font(size, bold=False):
    names = (["/System/Library/Fonts/Supplemental/Arial Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"] if bold else
             ["/System/Library/Fonts/Supplemental/Arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"])
    return ImageFont.truetype(next(name for name in names if Path(name).is_file()), size)


def text(d, x, y, value, size=40, color=WHITE, bold=False):
    d.text((x, y), value, font=font(size, bold), fill=color, spacing=max(5, size // 6))


def base(scene, elapsed, total):
    image = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(image)
    text(d, 54, 58, "IE 421  /  MARKET MICROSTRUCTURE", 27, MINT, True)
    d.line((54, 116, W - 54, 116), fill=EDGE, width=2)
    d.rounded_rectangle((54, H - 73, W - 54, H - 61), radius=6, fill=EDGE)
    d.rounded_rectangle((54, H - 73, 54 + max(12, (W - 108) * elapsed / total), H - 61), radius=6, fill=MINT)
    text(d, 54, H - 48, scene, 24, MUTED)
    return image, d


def opening(d):
    text(d, 54, 206, "Who reaches the\nquote first?", 110, WHITE, True)
    text(d, 58, 545, "250 → 50 ms", 148, MINT, True)
    text(d, 60, 750, "Polymarket shortened a delay\nfor aggressive orders.", 49)
    text(d, 60, 957, "What should the market maker do\nwhen BTC suddenly moves?", 43, MUTED)


def replay(d, clip, elapsed):
    text(d, 54, 158, "One shock. Two policies.", 69, WHITE, True)
    date = datetime.fromtimestamp(clip["jump_us"] / 1e6, timezone.utc).strftime("%B %d, %Y")
    text(d, 56, 244, "Recorded Polymarket book  /  " + date, 34, MUTED)
    left, top, right, bottom = 104, 362, 1014, 730
    d.rounded_rectangle((54, 313, 1026, 799), 18, fill=PANEL, outline=EDGE, width=2)
    start, stop, shock = (clip[k] for k in ("window_start_us", "window_end_us", "jump_us"))
    cursor = int(start + (stop - start) * max(0.0, min(1.0, elapsed / 11.4)))
    mid = [(t, (bids[0][0] + asks[0][0]) / 2)
           for t, ok, bids, asks in clip["states"] if ok and bids and asks]
    value = [(t, p) for t, _, p in clip["reference"] if p is not None]
    observed = [price for _, price in mid + value] + [x[1] for x in clip["prints"]]
    lo, hi = max(0, min(observed) - .025), min(1, max(observed) + .025)

    def x(t):
        return left + (right - left) * (max(start, min(stop, t)) - start) / (stop - start)

    def y(p):
        return bottom - (bottom - top) * (p - lo) / (hi - lo)

    for i in range(4):
        p = lo + (hi - lo) * i / 3
        d.line((left, y(p), right, y(p)), width=2, fill=EDGE)
        text(d, 61, y(p) - 13, f"{p * 100:.0f}¢", 23, MUTED)
    d.line((x(shock), top, x(shock), bottom), fill=WHITE, width=2)
    for points, col in ((mid, BLUE), (value, GOLD)):
        history = [(x(t), y(p)) for t, p in points if t <= cursor]
        if len(history) > 1:
            d.line(history, fill=col, width=5)
    for t, p, quantity, direction in clip["prints"]:
        if t <= cursor:
            radius = 4 if quantity < 10 else 6
            xp, yp = x(t), y(p)
            d.ellipse((xp-radius, yp-radius, xp+radius, yp+radius), fill=MINT if direction > 0 else PINK)
    d.line((x(cursor), top, x(cursor), bottom), fill=MINT, width=3)
    text(d, 66, 751, "Midpoint", 28, BLUE, True)
    text(d, 290, 751, "Estimated fair value", 28, GOLD, True)
    text(d, 796, 751, f"{(cursor - shock) / 1e6:+.2f} s", 28, MINT, True)
    for index, (policy, label) in enumerate((("jump", "Fixed jump rule"), ("stale", "Fair-value gate"))):
        x0 = 54 + index * 495
        d.rounded_rectangle((x0, 822, x0 + 478, 1138), radius=18, fill=PANEL, outline=EDGE, width=2)
        text(d, x0 + 20, 846, label, 37, WHITE, True)
        checks = [e for e in clip["policies"][policy]["events"] if e["kind"] == "shock_check" and e["ts_us"] == shock]
        if cursor < shock or not checks:
            text(d, x0 + 20, 942, "Waiting for shock", 37, MUTED)
            continue
        check = checks[0]
        side = "bid" if check["side"] == 1 else "ask"
        text(d, x0 + 20, 917, ("Cancel " if check["should_cancel"] else "Keep ") + side, 55,
             PINK if check["should_cancel"] else MINT, True)
        price, fair = check.get("price"), check.get("fair")
        if price and fair is not None:
            text(d, x0 + 20, 997, f"Quote {float(price) * 100:.0f}¢  /  fair {fair * 100:.1f}¢", 31, MUTED)
        else:
            text(d, x0 + 20, 997, "No exposed price recorded", 29, MUTED)
        shares = sum(float(e["qty"]) for e in clip["policies"][policy]["events"]
                     if e["kind"] == "fill" and e["side"] == check["side"] and
                     shock <= e["ts_us"] <= min(cursor, shock + 500_000))
        text(d, x0 + 20, 1060, f"Virtual fills in first 0.5 s: {shares:.1f}", 27, MUTED)
    text(d, 54, 1172, "Virtual decisions · 100 ms delay · touch-based fills", 31, MUTED)


def results(d, data):
    text(d, 54, 167, "Did the new rule help?", 73, WHITE, True)
    all_rows = {(r["fill_mode"], r["cancel_ms"], r["policy"]): r for r in data["held_out"]}
    paired = [(mode, ms, all_rows[(mode, ms, "stale")]["net_settlement_pnl"] -
               all_rows[(mode, ms, "jump")]["net_settlement_pnl"])
              for ms in (25, 100, 250) for mode in ("touch", "queue")
              if all_rows.get((mode, ms, "stale"), {}).get("markets")]
    wins = sum(value > 0 for _, _, value in paired)
    text(d, 54, 288, f"{wins} of {len(paired)}", 123, GOLD, True)
    text(d, 60, 434, "settings improved in held-out replay.", 42, MUTED)
    center, scale = 606, 280 / max(1.0, max((abs(v) for _, _, v in paired), default=0))
    for i, (mode, ms, value) in enumerate(paired):
        y = 558 + i * 77
        d.line((center, y, center, y + 52), fill=EDGE, width=2)
        text(d, 59, y + 5, f"{ms} ms  {mode}", 34)
        a, b = sorted((center, center + value * scale))
        d.rounded_rectangle((a, y + 10, b, y + 43), radius=8, fill=MINT if value > 0 else PINK)
        text(d, 907, y + 6, f"{value:+.2f}", 34, WHITE, True)
    text(d, 55, 1050, "Change in simulated settlement P&L (USD)", 29, MUTED)
    text(d, 55, 1140, "The result depends on how fills are modeled.", 35, WHITE, True)


def ending(d, data):
    text(d, 54, 199, "Keep the fixed rule.", 89, WHITE, True)
    text(d, 58, 365, "The most useful result was knowing\nwhich change to leave out.", 48, MUTED)
    n, markets = data["audit"]["book_rows"], data["audit"]["markets_reconstructed"]
    text(d, 56, 670, f"{n / 1e6:.1f}M L2 rows", 78, MINT, True)
    text(d, 59, 770, f"{markets} reconstructed contracts", 47, BLUE)
    text(d, 60, 936, "Python replay  /  C++ decision parity", 35, WHITE, True)
    text(d, 60, 1005, "Demo, methods, and data checks in the post", 31, MUTED)
    text(d, 58, 1150, "Market data: PMData (CC BY 4.0) and Binance", 27, MUTED)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("data/local/speed-bump/run"))
    parser.add_argument("--out", type=Path, default=Path("data/local/speed-bump/polymarket-linkedin.mp4"))
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    study = json.loads((args.run / "summary.json").read_text())
    clip = json.loads((args.run / "reference-clip.json").read_text())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(".partial.mp4")
    duration = 29
    command = [args.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
               "-preset", "fast", "-crf", "20", "-movflags", "+faststart", str(tmp)]
    still = {}
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for i in range(FPS * duration):
            t = i / FPS
            scene = "The rule change" if t < 5 else "The recorded shock" if t < 17 else "The held-out check" if t < 24 else "The desk decision"
            if scene == "The recorded shock":
                image, draw = base(scene, t, duration)
                replay(draw, clip, t - 5)
            else:
                if scene not in still:
                    image, draw = base(scene, t, duration)
                    if scene == "The rule change":
                        opening(draw)
                    elif scene == "The held-out check":
                        results(draw, study)
                    else:
                        ending(draw, study)
                    still[scene] = image
                image = still[scene].copy()
                draw = ImageDraw.Draw(image)
                draw.rounded_rectangle((54, H - 73, W - 54, H - 61), radius=6, fill=EDGE)
                draw.rounded_rectangle((54, H - 73, 54 + max(12, (W - 108) * t / duration), H - 61), radius=6, fill=MINT)
            encoder.stdin.write(image.tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise SystemExit("Video encoder failed")
    tmp.replace(args.out)
    print(args.out)


if __name__ == "__main__":
    main()
