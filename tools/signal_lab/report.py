"""Write the Signal & Delay paper as PDF and Markdown from the verified evidence files.

Each function is one page with one message. Numbers come from reports/btc-lead-lag/evidence/, whose hashes
must match the manifest. Layout and chart code is in paperkit.py.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from . import paperkit
from .paperkit import BLUE, GREEN, MUTED, ORANGE, Paper, interval, number, pc, signed

ROOT = Path("reports/btc-lead-lag")
SRC = ROOT / "evidence"
OUT = ROOT / "signal-and-delay"
paperkit.WASH[MUTED] = "#e6ecef"


def load(name):
    return json.loads((SRC / f"{name}.json").read_text())


def inputs():
    manifest = load("provenance")
    for key, expected in manifest["evidence"].items():
        if sha256((SRC / f"{key}.json").read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unverified estimate {key}")
    out = {k: load(k) for k in manifest["evidence"]}
    out["manifest"] = manifest
    return out


def col(rows, i):
    return [r[i] for r in rows]


def count(n):
    return f"{n:,}"


def band(z, unit="", d=2):
    """An estimate with its 95% interval in brackets."""
    return f"{signed(z[0], d)}{unit} ({interval(z, d)})"


def days(rows, value, color, key="day"):
    """Points for a chart of one value per day, labelled by date."""
    out = []
    for r in rows:
        month, day = (int(x) for x in r[key][5:10].split("-"))
        paint = color(r) if callable(color) else color
        out.append((f"{month}/{day}", value(r), paint))
    return out


def cover(p, E):
    main, fall = E["stress"]["main"]["checks"]["paired"]["zero"], E["recorder"]["venue"]["matched"]["paired"]["zero"]
    p.cover(
        "Signal & Delay | What survives clock ambiguity?",
        "When Bitcoin jumps on Binance, Polymarket’s five-minute Bitcoin quotes tend to move the same way within a second. This holds in August and again in autumn. How fast they follow, and sometimes which moved first, depends on whose clock you read.",
        "Binance trades, Polymarket quotes and the clocks between them",
        "IE 421 · High-Frequency Trading Technology · Final project · December 2026",
    )
    s = E["delay"]["shape"]
    curves = [
        (name, s["grid_ms"], s["periods"][k]["cents"], color, s["periods"][k]["cents_lo"], s["periods"][k]["cents_hi"])
        for name, k, color in (("Aug 8–17, orders held 250 ms", "250_all", BLUE), ("Aug 17–21, held 50 ms", "50_all", GREEN), ("Oct 17–Nov 8, held 150 ms", "150", ORANGE))
    ]
    p.chart(
        "How far Polymarket’s price moves after a Bitcoin shock, in cents",
        curves,
        [-500, 0, 500, 1000, 1500, 2000, 2500, 3000],
        [-2, 0, 2, 4, 6, 8, 10, 12],
        "Milliseconds after the Binance trade, on the venues’ own clocks. Lines show the average move in Bitcoin’s direction, less the move at quiet moments in the same contract, with 95% shading. Heights depend on the days sampled.",
        112,
    )
    lost = [x["breaks"]["adverse"]["no_positive_lower"] - 5 for x in (E["stress"]["main"]["paired_stress"], E["recorder"]["venue"]["timing"])]
    p.items(
        [
            ("The link repeats.", f"Within 250 ms of a shock, quotes move {number(main[0])}¢ more than at quiet moments in August and {number(fall[0])}¢ more in autumn. The average is positive on all 37 days (page 5)."),
            ("It survives sizeable clock errors.", f"Give every matched group its own worst-case clock error. The effect stays clearly above zero for errors up to {lost[0]} ms in August’s main sample and {lost[1]} ms in autumn (page 6)."),
            ("Its speed has no single answer.", "Quotes sped up the day Polymarket shortened its hold on incoming orders. In autumn, with a hold in between, they were slower than in either August period. The prediction written down beforehand was wrong (pages 9 and 10)."),
            ("Even the order can depend on the clock.", f"One server logged both feeds. In {number(E['order']['pairs']['quote_first'][0], 0)}% of pairs that the venue stamps put trade first, the quote reached it first (page 12)."),
        ],
        gap=4,
    )
    p.call("Main result. Quotes follow trades in both seasons, and these clocks cannot fix the exact lag. Report a lag with the clock used, the message timed and the clock error it can survive.")


def sources(p, E):
    s, fall = E["settlement"]["periods"], E["recorder"]["venue"]
    august = E["followup"]["main"]["checks"]["forward"]["real"][0] + E["followup"]["replication"]["checks"]["forward"]["real"][0]
    p.page(
        "Data",
        "Two public records, 37 days",
        "One archive covers both sides of a rule change. One recorder puts both markets on a single clock. Neither can do the other’s job.",
    )
    p.grid(
        ["", "August 8–21, 2026", "October 17 – November 8, 2026"],
        [
            ["Polymarket quotes", "PMData archive: every order-book change [1]", "Public recording: every change with its best prices [2]"],
            ["Binance trades", "Binance’s own daily files [3]", "Logged by the same server as the quotes"],
            ["Clocks", "Each venue’s own stamps", "Each venue’s stamps, plus one arrival clock for both"],
            ["Used for", "The August 17 rule change, the long list of checks", "Repeating the result, arrival order, forecasts, the clock alarm"],
            ["Cannot show", "Which message a trader would have seen first", "Where the server was, or the effect of a rule change"],
            ["Bitcoin shocks", f"{count(august)} over 14 days", f"{count(fall['shocks'])} over 23 days"],
        ],
        [104, 196, 226],
    )
    p.h("The contract")
    p.p(
        "Each contract asks whether Bitcoin will finish a five-minute window at or above where it started. The Up side pays $1 if it does, so its price in cents reads roughly as a probability. Both prices are averages of a Chainlink feed. A move in the final minute therefore counts only in part."
    )
    p.h("Rules that changed along the way [4]")
    p.grid(
        ["UTC date", "Change", "Place in the data"],
        [
            ["Aug 7", "Contracts settle on a 30-second average", "Before the August data"],
            ["Aug 14, 00:00", "Contracts settle on a 60-second average", "Splits August into two samples"],
            ["Aug 17, 11:00", "Hold on incoming taker orders cut from 250 to 50 ms", "Inside the second August sample"],
            ["Sep 4, 14:00", "Hold raised to 150 ms", "Between the two records"],
        ],
        [92, 262, 172],
        pad=3.6,
    )
    p.h("The settlement rule shows up in the prices")
    rows = []
    for k, name in (("0", "Last Binance trade"), ("30", "30-second average"), ("60", "60-second average")):
        rows.append([name] + [f"{x['disagree'][k]} of {count(x['contracts'])}" for x in s])
    p.table(["Binance price compared with the recorded winner", "Aug 8–13, wrong", "Aug 14–21, wrong"], rows, widths=[266, 130, 130], dy=19)
    p.p(
        "Averaging Binance over exactly the window the rule names gives the fewest mismatches, and the best window switches on August 14. The prices confirm the dates in the change notes. Dai, Jia and Yu report the same dates [8]."
    )


def stamps(p, E):
    x = E["order"]["example"]
    p.page(
        "Clocks",
        "A timestamp gap is not a delay",
        "The gap between two venues’ stamps mixes real time with clock error. The gap between two arrivals mixes real time with delivery time. Neither is the delay itself.",
    )
    p.grid(
        ["Recorded time", "Written by", "What this paper takes it to mark"],
        [
            ["Binance trade stamp", "Binance", "The trade. Binance calls it the trade time"],
            ["Polymarket quote stamp", "Polymarket", "A change in the order book"],
            ["Polymarket trade stamp", "Polymarket", "A trade report. Its distance from the quote stamp changed between August and October (page 11)"],
            ["Arrival time", "The recording server", "A message’s arrival, on one clock for both feeds"],
        ],
        [146, 124, 256],
    )
    p.call(
        "Gap between venue stamps = real time between the events + error between the two venue clocks + difference in what the two stamps mark."
    )
    p.p(
        "A constant clock error shifts every gap by the same amount, so collecting more data cannot average it away. Arrival times avoid the venue clocks and bring a new problem: the two messages took different routes. Neither venue publishes how accurate its clock is, and Polymarket does not say at which step it writes a stamp. So this paper reads both kinds of gap and asks how much error each result can bear."
    )
    p.h("One pair of messages, two histories")
    a, b = x["histories"]
    arrive, quote = a["trade_delay_ms"], x["quote_stamp_gap_ms"]
    late = -b["binance_ahead_ms"]
    p.lanes(
        "October 17, 02:08:06 UTC: a Binance trade and the quote change that followed it, in ms",
        [
            ("Trade, if the clocks agree", [(0, "happens at 0", ORANGE, "left"), (arrive, f"arrives at {arrive:g}", ORANGE, "right")]),
            (f"Trade, if Binance is {late} ms slow", [(late, f"happens at {late}", ORANGE, "left"), (arrive, f"arrives at {arrive:g}", ORANGE, "right")]),
            ("Polymarket quote", [(quote, f"changes at {quote:g}", BLUE, "right"), (quote + a["quote_delay_ms"], f"arrives at {quote + a['quote_delay_ms']:g}", BLUE, "left")]),
        ],
        [((0, 0), (0, arrive), ORANGE), ((1, late), (1, arrive), ORANGE), ((2, quote), (2, quote + a["quote_delay_ms"]), BLUE)],
        [0, 20, 40, 60, 80, 100, 120, 140, 160],
        "Dots mark when each event happened and when its message reached the server, in real time, if each stamp is written as its event happens. Both histories produce exactly the timestamps in the file.",
        left=182,
    )
    p.p(
        f"The file says the quote was stamped {quote:g} ms after the trade and arrived {-x['arrival_gap_ms']:g} ms before it. If the two venue clocks agree, the trade came first by {a['true_gap_ms']:g} ms. If Binance’s clock runs {late} ms slow, the quote came first by {-b['true_gap_ms']:g} ms. The file fits both, so nothing in it can choose."
    )
    p.p(
        "This is why the rest of the paper asks two separate questions. Do quotes and trades move together more than chance allows? And how much can be said about the time between them?"
    )


def design(p, E):
    f, fall = E["followup"], E["recorder"]["venue"]
    m = E["depth"]["markets"][0]
    p.page(
        "Method",
        "Compare each shock with quiet moments in the same contract",
        "Quotes move all the time. The question is whether they move more than usual, and in Bitcoin’s direction, right after a shock.",
    )
    p.items(
        [
            ("Find shocks.", "Every 50 ms, compare the latest Binance trade price with the one 100 ms earlier. A move of at least 1.5 basis points (0.015%) is a shock. The detector then waits five seconds."),
            ("Pick controls.", "Draw three random moments from the same contract, each at least five seconds from any shock. They borrow the shock’s direction. Every number below is a shock’s value less its controls’ value."),
            ("Ask whether the quote moved.", "A hit is a move of at least one price tick in the shock’s direction within 250 ms. A quote that disappears or goes silent first leaves the outcome unknown (page 7)."),
            ("Ask how far it moved.", "Take the move from just before the shock to 250 ms after it. Subtract the move over the quarter second that ended 250 ms before the shock, so that a trend already under way does not count. A matched set needs unbroken quotes around the shock and at least one control."),
            ("State the uncertainty.", "Events in the same hour share one market. Intervals therefore redraw whole hours, 2,000 times."),
        ],
        gap=5,
    )
    p.h("Hits after shocks and after controls")
    rows = []
    for name, shocks, real, control, pp in (
        ("Aug 14–21", f["main"]["checks"]["forward"]["real"][0], *(f["main"]["checks"]["forward"][k][-2:] for k in ("real", "control")), f["main"]["checks"]["forward"]["pp"]),
        ("Aug 8–13", f["replication"]["checks"]["forward"]["real"][0], *(f["replication"]["checks"]["forward"][k][-2:] for k in ("real", "control")), f["replication"]["checks"]["forward"]["pp"]),
        ("Oct 17–Nov 8", fall["shocks"], fall["forward"]["real"], fall["forward"]["control"], fall["forward"]["pp"]),
    ):
        rows.append([name, count(shocks), count(real[1]), pc(real[0] / real[1]), pc(control[0] / control[1]), f"{signed(pp[0], 1)} ({interval(pp, 1)})"])
    p.table(["Sample", "Shocks", "Known", "Hit after shock", "Hit after control", "Excess, points"], rows, dy=19)
    p.note(
        "August’s two samples sit on either side of the August 14 settlement change. The method was fixed on August data. The autumn recording was then scored once with the same code and settings."
    )
    p.h("One August shock, message by message")
    last = m["audit"]["last_quote_group_relative_us"] / 1000
    second = m["trigger_ms"] / 1000
    stamp = lambda ms: f"10:10:{second + ms / 1000:06.3f}"
    p.table(
        ["August 20, 2026", "Venue stamp, UTC", "After the shock"],
        [
            ["Last quote before the shock, 38¢ bid and 39¢ ask", stamp(last), f"{number(last, 0)} ms"],
            [f"Bitcoin down {number(-m['shock_bps'], 1)} basis points in 100 ms", stamp(0), "0 ms"],
            ["Quote midpoint down by a full tick: a hit", stamp(m["response_ms"]), f"+{m['response_ms']} ms"],
            ["First Polymarket trade report", stamp(m["first_any_print_ms"]), f"+{m['first_any_print_ms']} ms"],
        ],
        widths=[292, 126, 108],
        dy=19,
    )


def repeats(p, E):
    st, v, shape = E["stress"], E["recorder"]["venue"], E["delay"]["shape"]
    a, b, f = st["main"]["checks"], st["replication"]["checks"], v["matched"]
    positive = sum(r["effect"] > 0 for x in (a, b, f) for r in x["by_day"])
    total = sum(len(x["by_day"]) for x in (a, b, f))
    if positive != total or total != 37:
        raise ValueError("The daily claim no longer holds")
    p.page(
        "Result",
        "Quotes follow Bitcoin on all 37 days",
        "The average matched move is positive on every day of both records. After 250 ms it is smaller in autumn than in August, largely because the autumn response is slower.",
    )
    value = lambda r: r["effect"]
    top = sorted(a["by_day"], key=value)[:-3:-1]
    seen = {r["day"]: r["shocks"] for r in E["delay"]["days"]}
    wild = sum(seen[f"2026-08-{d}"] for d in (19, 20, 21)) / E["followup"]["main"]["checks"]["forward"]["real"][0]
    p.dates(
        "Average matched move within 250 ms of a shock, by day, in cents",
        [
            ("Aug 8–13", days(b["by_day"], value, GREEN), 2),
            ("Aug 14–21", days(a["by_day"], value, BLUE), 3),
            ("Oct 17 – Nov 8", days(f["by_day"], value, ORANGE), 4),
        ],
        [0, 2, 4, 6, 8, 10],
        f"Each dot averages one UTC day. Some rest on few shocks: the two highest, August {top[1]['day'][-2:]} and {top[0]['day'][-2:]}, have {top[1]['n']} and {top[0]['n']} matched sets.",
        118,
    )
    cents = lambda z: f"{signed(z[0])}¢"
    life = E["lifetime"]["matched"]
    still = [E["review"]["days"][k] for k in ("replication", "main", "autumn")]
    good, possible = (sum(x["quiet"][k] for x in still) for k in ("positive", "days"))
    rows = [
        ["Matched move", *(cents(x["paired"]["zero"]) for x in (b, a, f))],
        ["95% interval", *(interval(x["paired"]["zero"]) + "¢" for x in (b, a, f))],
        ["Matched sets", *(count(x["paired"]["n"]) for x in (b, a, f))],
        ["Every day weighted equally", *(f"{signed(x['equal_day_effect'])}¢" for x in (b, a, f))],
        ["Controls with similar recent activity", *(cents(x["activity_match"]["zero"]) for x in (b, a, f))],
        ["Controls with Bitcoin nearly still", *(f"{signed(x['quiet']['cents'])}¢" for x in still)],
        ["Before the contract’s last minute", *(cents(x) for x in (life["replication"]["earlier"]["cents"], life["main"]["earlier"]["cents"], v["split_move"]["earlier"]["cents"]))],
        ["In the last minute", *(cents(x) for x in (life["replication"]["last"]["cents"], life["main"]["last"]["cents"], v["split_move"]["last"]["cents"]))],
        ["Extra hits, percentage points", *(signed(x[0], 1) for x in (E["followup"]["replication"]["checks"]["forward"]["pp"], E["followup"]["main"]["checks"]["forward"]["pp"], v["forward"]["pp"]))],
    ]
    p.table(["", "Aug 8–13", "Aug 14–21", "Oct 17–Nov 8"], rows, widths=[208, 106, 106, 106], dy=19)
    at = shape["grid_ms"].index(250)
    part = {k: 100 * x["cents"][at] / x["final"][0] for k, x in shape["periods"].items()}
    end = {k: x["final"][0] for k, x in shape["periods"].items()}
    p.h("Why the autumn effect is smaller")
    p.p(
        f"After 250 ms the autumn quotes have covered {number(part['150'], 0)}% of the distance they cover in three seconds. The August quotes had covered {number(part['250_all'], 0)}% under the old order hold and {number(part['50_all'], 0)}% under the new one. After three seconds autumn’s move of {number(end['150'], 1)}¢ lies between August’s {number(end['50_all'], 1)}¢ and {number(end['250_all'], 1)}¢."
    )
    p.p(
        f"August is uneven. August 19–21 were volatile and supply {number(100 * wild, 0)}% of the main sample’s shocks. Weighting every day equally keeps the sign and roughly the size in all three samples. So does using only controls during which Bitcoin moved less than half a basis point, though fewer sets remain: {good} of {possible} days are then positive."
    )


def errors(p, E):
    study = [E["stress"]["main"]["paired_stress"], E["stress"]["replication"]["paired_stress"], E["recorder"]["venue"]["timing"]]
    names = ("Aug 14–21", "Aug 8–13", "Oct 17–Nov 8")
    p.page(
        "Clock error",
        "How wrong could the clocks be?",
        "It depends on the kind of error. August’s main result bears any pattern of errors up to 130 ms. Autumn’s bears 50 ms.",
    )
    if [s["breaks"]["adverse"]["no_positive_lower"] for s in study] != [135, 85, 55]:
        raise ValueError("The clock-error summary changed")
    reach = 41
    p.chart(
        "Matched move if every set had its own worst-case clock error, in cents",
        [(n, study[0]["shifts"][60 : 60 + reach], col(s["adverse"], 0)[:reach], c, col(s["adverse"], 1)[:reach], col(s["adverse"], 2)[:reach]) for n, s, c in zip(names, study, (BLUE, GREEN, ORANGE))],
        [0, 25, 50, 75, 100, 125, 150, 175, 200],
        [-2, -1, 0, 1, 2, 3, 4, 5],
        "Largest allowed clock error in either direction, in ms. Shading is a 95% band that holds along the whole line.",
        130,
    )
    p.p(
        "Each matched set holds one shock and its controls. The worst case picks, for every set separately, the clock error that hurts the result most. No real clock would behave this way, so this is the strictest test a timing error can set. Limits rise in steps of 5 ms, and within each limit the search covers every possible error."
    )
    p.table(
        ["First error at which", *names],
        [
            [text, *(f"±{s['breaks']['adverse'][k]} ms" for s in study)]
            for text, k in (("The estimate falls by half", "half"), ("Its 95% band reaches zero", "no_positive_lower"), ("The estimate itself reaches zero", "nonpositive"))
        ]
        + [["The band reaches zero, redrawing whole days", *(f"±{s['breaks_by_day']} ms" for s in study)]],
        widths=[226, 100, 100, 100],
        dy=19,
        highlight=1,
    )
    p.h("The kind of error matters more than its size")
    at = 30
    p.table(
        ["Clock errors up to ±150 ms", *names],
        [
            ["Random, average result", *(f"{signed(s['uniform'][at][0])}¢" for s in study)],
            ["One constant error, worst case", *(f"{signed(s['global_lower'][at])}¢" for s in study)],
            ["A different worst error in every hour", *(f"{signed(s['hour_lower'][at])}¢" for s in study)],
            ["A different worst error in every set", *(f"{signed(s['adverse'][at][0])}¢" for s in study)],
        ],
        widths=[226, 100, 100, 100],
        dy=19,
    )
    p.call(
        "There is no single noise threshold. Random errors blur the result, a constant error shifts it and a worst-case error can erase it. These figures say how much error the argument can bear. They do not estimate how wrong the clocks were."
    )


def missing(p, E):
    b, fall, seen = E["bounds"], E["recorder"]["venue"]["missing"], E["review"]["quoted"]
    grid = {k: s["grid"] for k, s in E["challenge"]["samples"].items()}
    every = (b["main"]["lower"]["zero"], b["replication"]["lower"]["zero"], fall["lower"])
    live = [seen[k] for k in ("main", "replication", "autumn")]
    if [x["shocks"] for x in live] != [b["main"]["shocks"], b["replication"]["shocks"], fall["shocks"]]:
        raise ValueError("The quoted-moment check scored other shocks")
    p.page(
        "Missing data and choices",
        "Most unknown outcomes had no live quote",
        "Up to a quarter of shocks have no known outcome. Assume the worst about every one, then ask which of them had a quote that could move.",
    )
    low = lambda z: f"{signed(z[0], 1)} ({interval(z, 1)})"
    p.table(
        ["", "Aug 14–21", "Aug 8–13", "Oct 17–Nov 8"],
        [
            ["All shocks", *(count(x["shocks"]) for x in live)],
            ["   with an unknown outcome", *(count(x["unknown"]) for x in live)],
            ["   worst possible excess, points", *(low(z) for z in every)],
            ["Bid and ask both quoted just before", *(count(x["at_0_ms"]["shocks"]) for x in live)],
            ["   with an unknown outcome", *(count(x["at_0_ms"]["lost_shocks"]) for x in live)],
            ["   worst possible excess, points", *(low(x["at_0_ms"]["worst_pp"]) for x in live)],
        ],
        widths=[178, 116, 116, 116],
        highlight=5,
        dy=19,
    )
    p.p(
        "The worst case counts every unknown shock as a miss and every unknown control as a hit. Over all shocks, August stays above zero even then and autumn does not."
    )
    late = live[2]["by_time_left"]
    part = [100 * r["quoted"] / r["shocks"] for r in late]
    p.p(
        f"But most of these outcomes were never there to measure. In autumn {number(100 * live[2]['no_quote_before'] / live[2]['unknown'], 0)}% of them had no bid or no ask just before the shock. Keep only moments with both, a condition that looks only at the past. Hardly any outcome is then lost, and the worst case stays close to the main result. Asking for both quotes five seconds earlier instead gives {signed(live[0]['at_5000_ms']['worst_pp'][0], 1)}, {signed(live[1]['at_5000_ms']['worst_pp'][0], 1)} and {signed(live[2]['at_5000_ms']['worst_pp'][0], 1)}."
    )
    p.p(
        f"So the result describes moments with a two-sided quote. In autumn that covers {number(part[2], 0)}% of shocks with over two minutes left and {number(part[0], 0)}% in the last minute, when the winner is often nearly decided."
    )
    p.h("Does one lucky setting drive the result?")
    p.p(
        "Rerun August with 756 combinations of reasonable choices: shocks of 1, 1.5 or 2 basis points, quote clocks moved by up to 100 ms, windows of 100, 250 or 500 ms, two ways to accept a quote and two kinds of control. Do this for both samples and for a third detector built on Binance’s perpetual futures."
    )
    names = {"main": ("Aug 14–21", BLUE), "replication": ("Aug 8–13", GREEN), "perp": ("Futures trades, Aug 14–21", ORANGE)}
    p.chart(
        "Excess hit rate under every setting, sorted, in percentage points",
        [(names[k][0], list(range(1, 757)), sorted(r[11] for r in grid[k]["rows"]), names[k][1]) for k in names],
        [1, 150, 300, 450, 600, 756],
        [0, 20, 40, 60, 80],
        "Position in the sorted list of 756 settings. The low end is the 100 ms window, which is often too short for the response to finish.",
        70,
    )
    total = sum(len(g["rows"]) for g in grid.values())
    if min(r[11] for g in grid.values() for r in g["rows"]) <= 0:
        raise ValueError("A setting lost its positive estimate")
    kept = [grid[k]["summary"]["original"]["all"]["lower_positive"] for k in names]
    p.p(
        f"All {count(total)} estimates are positive. Their 95% bands, widened to cover every setting at once, stay above zero in {kept[0]}, {kept[1]} and {kept[2]} of 756 settings. The settings share the same events, so this shows that no single choice made the result. It does not confirm it {count(total)} times."
    )


CHECKS = (("pre", "500–250 ms before"), ("minus10", "10 s before the shock"), ("plus10", "10 s after the shock"), ("reverse", "Quote moves, then Bitcoin"))


def falsification(p, E):
    samples = {k: {t["name"]: t for t in E["challenge"]["samples"][k]["falsification"]["tests"]} for k in ("main", "replication", "perp")}
    fall = {c: {t["name"]: t for t in E["recorder"][c]["checks"]["tests"]} for c in ("venue", "arrival")}
    columns = (samples["main"], samples["replication"], fall["venue"], fall["arrival"])
    verdicts = [[c[k]["screen"] for c in columns] for k, _ in CHECKS]
    if verdicts != [[False] * 4, [False, True, True, True], [False, True, True, True], [False] * 4]:
        raise ValueError("A falsification verdict changed")
    p.page(
        "Falsification",
        "Two of the four checks fail in every sample",
        "Each check looks for the effect where it should not exist. To pass, the estimate must lie within ±5 points and its 95% interval must include zero. The rule was written down before scoring.",
    )
    p.forest(
        "Excess hit rate where none is expected, in percentage points",
        [
            (text, [tuple(c[k]["pointwise"][i] for i in (1, 0, 2)) for c in columns[:3]])
            for k, text in CHECKS
        ],
        [("Aug 14–21", BLUE), ("Aug 8–13", GREEN), ("Oct 17–Nov 8", ORANGE)],
        [-5, 0, 5, 10, 15],
        "Dots are estimates and lines are 95% intervals, on venue stamps. The shaded zone is the ±5 point tolerance. After real shocks the excess is +69.7, +54.1 and +32.5 points.",
        zone=(-5, 5),
        dy=10.5,
        left=156,
    )
    word = lambda ok: "Pass" if ok else "Fail"
    p.table(
        ["Verdict", "Aug 14–21", "Aug 8–13", "Autumn, stamps", "Autumn, arrivals"],
        [[text, *map(word, v)] for (_, text), v in zip(CHECKS, verdicts)],
        widths=[166, 80, 80, 100, 100],
        dy=19,
    )
    x, flat = E["followup"]["x10"]["variants"]["own_any_age"]["main"]["groups"]["flat"], E["recorder"]["venue"]["flat_pretest"]["flat"]
    p.h("Why the checks fail")
    p.p(
        f"Before the shock. Part of the early move exists because Bitcoin was already moving. Keeping only shocks that follow a flat stretch leaves {band(x['pre']['pp'])} points in August’s main sample and {band(flat['pre']['pp'])} in autumn. If the controls must be flat too, {signed(x['matched_pre']['pp'][0])} and {signed(flat['matched_pre']['pp'][0])} remain. Earlier Bitcoin moves are not the whole reason."
    )
    rr = [E["followup"][k]["checks"]["reverse"]["rr"][0] for k in ("main", "replication")] + [E["recorder"]["venue"]["last_minute"]["reverse"]["all"]["rr"][0]]
    p.p(
        f"In reverse. Bitcoin rarely jumps in a given quarter second, so the excess is below half a point. Yet a jump is {number(min(rr), 1)} to {number(max(rr), 1)} times as likely after a quote move. Quotes may sometimes react first, both may react to something else, or the clocks may be off."
    )
    spin = E["rotation"]["samples"]["main"]["contrast"]
    p.p(
        f"Chance timing. Slide August’s events by random amounts within their own minute. None of {count(1999)} tries gives more than {number(spin['max'], 1)} points."
    )
    p.call("These checks are why the paper claims a link and does not claim a measured lead.")


def august17(p, E):
    r, shape = E["regimes"], E["delay"]["shape"]
    h = r["historical"]
    whole = [d for d in r["placebos"]["dates"] if d["complete"]]
    best = max(whole, key=lambda d: d["overlap"]["drop_ms"])
    if best["date"] != "2026-08-17":
        raise ValueError("Another date now has the largest change")
    p.page(
        "Rule change, August 17",
        "Quotes sped up the day the order hold was cut",
        "Polymarket waits a moment before it matches an order that would trade at once. At 11:00 UTC on August 17 it cut this hold from 250 to 50 ms.",
    )
    rows = []
    q = E["delay"]["first_quote"]
    for name, x in (
        ("Aug 14–18, all shocks", h["tie_stable"]),
        ("Same, matched on time, size and price", h["overlap"]),
    ):
        rows.append([name, " / ".join(count(n) for n in x["support"]), f"{x['medians_ms'][0]:g} to {x['medians_ms'][1]:g} ms", f"{x['drop_ms']:g} ms ({interval([0, *x['ci_ms']], 0)})"])
    x = q["250_all-50_all"]
    rows.append(["All of August, matched", " / ".join(count(n) for n in x["eligible"]), f"{x['matched']['medians_ms'][0]:g} to {x['matched']['medians_ms'][1]:g} ms", f"{x['matched']['drop_ms']:g} ms ({interval([0, *x['matched']['ci_ms']], 0)})"])
    p.table(["Time to the first matching quote", "Before / after", "Median", "Faster by"], rows, widths=[224, 84, 98, 120], dy=19)
    p.dates(
        "How much faster quotes became at 11:00 UTC on each date, in ms",
        [("24 hours after, compared with 24 hours before", [(f"8/{int(d['date'][-2:])}", d["overlap"]["drop_ms"], GREEN if d is best else MUTED) for d in whole], 1)],
        [-200, -100, 0, 100, 200],
        f"Shocks matched on time left, size and price. August 17 gives {best['overlap']['drop_ms']:g} ms ({interval([0, *r['symmetric']['overlap']['ci_ms']], 0)}). August 16 compares only 6 shocks with 30.",
        61,
    )
    p.h("The response also became shorter")
    old, new = (shape["periods"][k] for k in ("250_all", "50_all"))
    at = [i for i, t in enumerate(shape["grid_ms"]) if 0 <= t <= 600]
    part = lambda x: [100 * x["cents"][i] / x["final"][0] for i in at]
    p.chart(
        "Share of the three-second move completed, in percent",
        [(name, [shape["grid_ms"][i] for i in at], part(x), color) for name, x, color in (("Aug 8–17, orders held 250 ms", old, BLUE), ("Aug 17–21, held 50 ms", new, GREEN))],
        [0, 100, 200, 300, 400, 500, 600],
        [0, 25, 50, 75, 100, 125],
        "Milliseconds after the shock. Average move less the move after controls, divided by its value at three seconds.",
        62,
    )
    early = shape["periods"]["250"], shape["periods"]["50"]
    change = lambda key, name: shape["differences"][name][key]
    ms = lambda z: f"{number(z[0], 0)} ms"
    p.table(
        ["", "Before", "After", "Shorter or earlier by"],
        [
            ["Quote move, 25% to 75%, all of August", ms(old["width_ms"]), ms(new["width_ms"]), f"{ms(change('width_ms', '250_all-50_all'))} ({interval(change('width_ms', '250_all-50_all'), 0)})"],
            ["Trades, half of response, all of August", ms(old["print_half_ms"]), ms(new["print_half_ms"]), f"{ms(change('print_half_ms', '250_all-50_all'))} ({interval(change('print_half_ms', '250_all-50_all'), 0)})"],
            ["Trades, half of response, Aug 14–18", ms(early[0]["print_half_ms"]), ms(early[1]["print_half_ms"]), f"{ms(change('print_half_ms', '250-50'))} ({interval(change('print_half_ms', '250-50'), 0)})"],
        ],
        widths=[230, 80, 80, 136],
        dy=19,
    )
    least = E["review"]["moved_clock"]["gaps"]["from_0_within_100"]["250 less 50"]
    if least["lower_ms"] <= 0:
        raise ValueError("The August change in length no longer survives 100 ms")
    p.p(
        f"Could a clock error fake the shorter move? Let the quote clock be off by up to 100 ms, by different amounts before and after the cut. The move is still at least {number(least['least_ms'], 0)} ms shorter (95% lower limit {number(least['lower_ms'], 0)} ms)."
    )
    p.call(
        "The date fits the rule, and both measures agree. It is still one change on one date, three days after another rule change, so it cannot prove the cause."
    )


def levels(p, E):
    d, q = E["delay"], E["delay"]["first_quote"]
    s = d["shape"]["periods"]
    n = {r["day"]: r for r in d["days"]}
    p.page(
        "A third delay level",
        "The hold does not set the speed on its own",
        "In autumn the hold was 150 ms, between August’s two. The prediction, written down before scoring, was a median response between 75 and 184 ms. The answer was 278 ms.",
    )
    paint = lambda r: ORANGE if r["day"] > "2026-09" else GREEN if r["day"] >= "2026-08-17" else BLUE
    middle = lambda r: r["median_ms"]
    p.dates(
        "Median time to the first matching quote, by day, in ms",
        [
            ("August 8–21", days([r for r in d["days"] if r["day"] < "2026-09"], middle, paint), 3),
            ("October 17 – November 8", days([r for r in d["days"] if r["day"] > "2026-09"], middle, paint), 4),
        ],
        [0, 100, 200, 300, 400, 500, 600],
        "On venue stamps. August 17 mixes both sides of the change. The highest day, October 24, has " + count(n["2026-10-24"]["eligible"]) + " usable shocks.",
        112,
        names=[("250 ms hold", BLUE), ("50 ms hold", GREEN), ("150 ms hold", ORANGE)],
    )
    medians = {"50_all": q["250_all-50_all"]["raw"]["medians_ms"][1], "150": q["250-150"]["raw"]["medians_ms"][1], "250_all": q["250_all-50_all"]["raw"]["medians_ms"][0]}
    rows = []
    for hold, dates, k in (("50 ms", "Aug 17–21", "50_all"), ("150 ms", "Oct 17–Nov 8", "150"), ("250 ms", "Aug 8–17", "250_all")):
        t, w = s[k]["print_half_ms"], s[k]["width_ms"]
        rows.append([hold, dates, f"{medians[k]:g} ms", f"{number(w[0], 0)} ms ({interval(w, 0)})", f"{number(t[0], 0)} ms ({interval(t, 0)})"])
    p.table(["Hold", "Dates", "Median first quote", "Quote move, 25% to 75%", "Trades, half of response"], rows, widths=[50, 86, 112, 138, 140], dy=19)
    gap = q["250_all-150"]["matched"]
    least = E["review"]["moved_clock"]["gaps"]["from_0_within_300"]["autumn less 250"]
    if least["lower_ms"] <= 0:
        raise ValueError("The longer autumn response no longer survives 300 ms")
    p.h("Quotes contradict the simple story")
    p.p(
        f"If the hold alone set the pace, autumn would sit in the middle. Matched on time left, shock size and price, it is still {number(-gap['drop_ms'], 0)} ms slower than August’s 250 ms period ({interval([0, -gap['ci_ms'][1], -gap['ci_ms'][0]], 0)})."
    )
    p.p(
        f"A clock error does not explain it either. Autumn’s quotes take {number(s['150']['width_ms'][0], 0)} ms to go from a quarter to three quarters of their move, against {number(s['250_all']['width_ms'][0], 0)} and {number(s['50_all']['width_ms'][0], 0)} ms in August. Moving the quote clock and measuring again changes these lengths, but not by enough. Allow errors up to 300 ms, different in each period. Autumn’s move still takes at least {number(least['least_ms'], 0)} ms longer than August’s under the 250 ms hold (95% lower limit {number(least['lower_ms'], 0)} ms). The response is stretched."
    )
    p.h("Trades line up with it")
    late = d["shape"]["differences"]["250_all-150"]
    p.p(
        f"The trades that follow a shock do come in the predicted order. The gap between 150 and 250 ms is unclear on the measure chosen beforehand ({number(late['print_half_ms'][0], 0)} ms, {interval(late['print_half_ms'], 0)}) and clear on one added later ({number(late['print_half_peak_ms'][0], 0)} ms, {interval(late['print_half_peak_ms'], 0)}). The next page shows why trade stamps need care."
    )
    p.call(
        "Within August, the shorter hold came with faster quotes. Across months, something else matters more. Different participants, calmer markets or a changed message system could each do it, and these data cannot tell them apart."
    )


def meaning(p, E):
    s = E["order"]["stages"]
    a, f = s["months"]["august"], s["months"]["fall"]
    moved = a["median_lead_ms"] - f["median_lead_ms"]
    soon = [number(max(m["quote_arrives_ms"][1], m["trade_arrives_ms"][1]), 0) for m in (a, f)]
    q = E["delay"]["first_quote"]["250-150"]["raw"]["medians_ms"][1]
    t = E["delay"]["shape"]["periods"]["150"]["print_half_ms"][0]
    old = E["delay"]["first_quote"]["250_all-50_all"]["raw"]["medians_ms"][0]
    p.page(
        "What a stamp marks",
        "Two stamps of one trade moved closer",
        f"When a trade uses up a quote, Polymarket sends two messages: a quote change and a trade report. In August the report was typically stamped {number(a['median_lead_ms'], 0)} ms later. By autumn the gap was {number(f['median_lead_ms'], 0)} ms.",
    )
    keep = [i for i, m in enumerate(s["mid_ms"]) if -300 < m < 100]
    edges = [-(s["mid_ms"][i] + s["bin_ms"] / 2) for i in reversed(keep)] + [-(s["mid_ms"][keep[0]] - s["bin_ms"] / 2)]
    p.steps(
        "Gap between the two stamps: matches per 100 trade reports",
        edges,
        [("August", [a["per_100_prints"][i] for i in reversed(keep)], BLUE), ("October–November", [f["per_100_prints"][i] for i in reversed(keep)], ORANGE)],
        [-100, -50, 0, 50, 100, 150, 200, 250, 300],
        [0, 2, 4, 6, 8],
        f"Trade report stamp minus quote change stamp, in {s['bin_ms']} ms steps. Daily medians run from {number(a['day_range_ms'][0], 0)} to {number(a['day_range_ms'][1], 0)} ms in August and {number(f['day_range_ms'][0], 0)} to {number(f['day_range_ms'][1], 0)} ms in autumn. Based on {number(a['prints'] / 1e6, 2)} and {number(f['prints'] / 1e6, 2)} million trade reports.",
        102,
    )
    p.p(
        f"Both stamps come from Polymarket, so an error between venues cannot cause this. Both messages also arrive soon after their stamps, with daily medians up to {soon[0]} ms in August and {soon[1]} ms in autumn. Polymarket’s change notes for the period do not mention it [4]."
    )
    p.h("A test that allows either order agrees")
    p.p(
        f"The medians above ignore size, so they count only quote changes stamped before the report. Counting later ones too, which can be just the price moving on, would give {number(a['either_order_ms'], 0)} and {number(f['either_order_ms'], 0)} ms. A second test therefore pairs each report with a quote change of the same price and exact size within a second, in either order. No shared ID links the two, so these pairs are likely and not proven."
    )
    pool, recent = E["print-pairs"]["pooled"], E["recorder-book"]["fills"]
    pick = {r["trades_moved_s"]: r for r in recent["matches"]}
    aug = lambda k, kind: pool[k][kind]["change_minus_trade_stamp_ms"]["p50"]
    fall = lambda k, kind: pick[k][kind]["gap_ms"][2]
    if recent["percentiles"][2] != 50:
        raise ValueError("The middle column is no longer the median")
    share = lambda v, first: f"{number(-v, 0)} ms ({number(first, 1)}%)"
    p.table(
        ["Median gap (quote stamped first)", "August, four days", f"Autumn, {recent['contracts']} contracts"],
        [
            ["Nearest match", share(aug("0", "nearest"), 100 * pool["0"]["nearest"]["change_stamped_first"]), share(fall(0, "nearest"), pick[0]["nearest"]["quote_first_pct"])],
            ["One-to-one matches only", share(aug("0", "mutual"), 100 * pool["0"]["mutual"]["change_stamped_first"]), share(fall(0, "one_to_one"), pick[0]["one_to_one"]["quote_first_pct"])],
            ["Control: reports moved 5 s either way", *(" and ".join(f"{signed(-x, 0)}" for x in v) + " ms" for v in ((aug("-5", "nearest"), aug("5", "nearest")), (fall(-5, "nearest"), fall(5, "nearest"))))],
        ],
        widths=[226, 150, 150],
        dy=19,
    )
    p.h("What it does to the previous page")
    p.p(
        f"As an illustration, suppose one of the two stamps moved by the full {number(moved, 0)} ms. If it was the quote’s, autumn’s median of {q:g} ms becomes about {number(q - moved, 0)} ms on August’s terms, still no faster than August’s 250 ms period at {old:g} ms. If it was the trade’s, autumn’s trade response moves from {number(t, 0)} to about {number(t + moved, 0)} ms and the neat order of trades disappears. Either way, the shorter hold does not show up as faster quotes. And anyone comparing lags across months could mistake this shift for a change in trading speed."
    )
    p.note(
        "Added after the main scoring. The chart uses every sixth contract. It pairs a report with quote changes that leave the traded price on the right side of the book, less the pairings found when reports are shifted by 10 s."
    )


def order(p, E):
    o, m = E["order"]["pairs"], E["recorder-monitor"]["fastest_ms"]
    h = o["histogram"]
    p.page(
        "Order",
        "One pair in five changes order on the server’s clock",
        f"The autumn recorder stamped every arrival with one clock. Take the {count(o['pairs'])} shocks with a matching quote within a second, hold the two messages fixed and read the gap on both clocks.",
    )
    lo, hi = h["edges_ms"].index(-300), h["edges_ms"].index(1000)
    p.steps(
        "Quote time minus trade time, for the same pairs of messages",
        h["edges_ms"][lo : hi + 1],
        [("Venue stamps", h["stamp"][lo:hi], BLUE), ("Arrival at the server", h["arrival"][lo:hi], ORANGE)],
        [-250, 0, 250, 500, 750, 1000],
        [0, 250, 500, 750, 1000],
        f"Milliseconds, in 50 ms steps. Height is the number of pairs. Medians are {o['stamp_gap_ms'][2]:g} ms on venue stamps and {o['arrival_gap_ms'][2]:g} ms on arrivals. Page 10’s {E['delay']['first_quote']['250-150']['raw']['medians_ms'][1]:g} ms also counts unmatched shocks. On venue stamps the trade is first by construction.",
        106,
    )
    z, first = o["quote_first"], E["review"]["first_trade"]
    if first["pairs"] != o["pairs"] or first["example"]["arrival_gap_ms"] >= 0:
        raise ValueError("The earlier trade changes the pairs or the example")
    p.p(
        f"On arrival times the quote comes first in {number(z[0], 1)}% of pairs ({interval(z, 1)}). These pairs use the last trade the detector saw before it fired. With the first trade that completed the move it is {number(first['quote_first'][0], 1)}% ({interval(first['quote_first'], 1)}). The cause is the time from stamp to arrival, which mixes delivery with clock error. Each day’s fastest quotes took {m['quotes'][0]:g} to {m['quotes'][1]:g} ms and its fastest Binance trades {m['bitcoin'][0]:g} to {m['bitcoin'][1]:g} ms. A quote that follows a trade by less than about 100 ms usually overtakes it."
    )
    left = o["trade_first_if_clocks_differ"][1:]
    p.table(
        ["Gap in venue stamps, ms", *(f"{r['from_ms']}–{r['to_ms']}" if r["to_ms"] < 1000 else f"{r['from_ms']}+" for r in o["by_gap"])],
        [["Pairs", *(count(r["pairs"]) for r in o["by_gap"])], ["Quote arrives first", *(f"{number(r['quote_first_pct'], 1)}%" for r in o["by_gap"])]],
        widths=[148, 63, 63, 63, 63, 63, 63],
    )
    p.h("How many pairs surely start with the trade?")
    p.p(
        "Suppose the total error in a stamp gap is no more than some amount, counting the clocks, the step at which each stamp is written and rounding. The trade is surely first if the gap is larger than that."
    )
    p.table(["Total error at most", *(f"{r['ms']} ms" for r in left)], [["Trade surely first", *(f"{number(r['pct'][0], 1)}%" for r in left)]], widths=[166, 72, 72, 72, 72, 72])
    p.p(
        "Both readings are right about their own question. Venue stamps describe what happened at the venues, up to that error. Arrivals describe what this server could have known. There, Polymarket’s quote was sometimes the first sign of a Bitcoin move."
    )
    p.note(
        f"Both patterns were predicted before scoring: most pairs under 100 ms reverse, and the quote-to-Bitcoin excess grows on arrival times (0.23 to 0.32 points). Arrival times also pick out other shocks, {count(E['recorder']['arrival']['shocks'])} and not {count(E['recorder']['venue']['shocks'])}, so that rise mixes two effects. The {o['same_ms']} pairs that arrive in the same millisecond count as trade first."
    )


def planted(p, E):
    rows = {r["shift_ms"]: [m[0] for m in r["metrics"]] for r in E["injection"]["main"]["rows"] if r["mode"] == "exact" and r["ticks"] == 1 and r["lag_ms"] == 100}
    sim = {s["name"]: s["methods"]["hy"] for s in E["recovery"]["scores"]}
    p.page(
        "Known answers",
        "Can the method time a lag we planted?",
        "The real lag is unknown, so test the method on data where the answer is known.",
    )
    p.h("Plant one tick in real August quotes")
    p.p(
        f"Take {count(E['injection']['main']['n'])} quiet August moments. Add one artificial price tick exactly 100 ms after each. Run the same detector, then repeat with every quote stamp wrong by 100 ms."
    )
    p.table(
        ["Error in the quote clock", "Finds a move", "Within 25 ms of the truth", "Too early", "Misses it"],
        [[name, *(f"{number(rows[k][i], 1)}%" for i in (1, 4, 3, 6))] for name, k in (("None", 0), ("Stamps 100 ms late", 100), ("Stamps 100 ms early", -100))],
        widths=[146, 88, 136, 78, 78],
        highlight=0,
    )
    p.p(
        "With good clocks the method times the planted tick correctly 85% of the time. A 100 ms clock error hardly changes how often it finds a move and almost never lets it find the right time. This is the pattern of the whole study: the link is easy to detect and the lag is easy to get wrong."
    )
    p.h("Simulate a lead and a clock error")
    p.p(
        "Now build two artificial price series with a known relation and estimate the lag with a standard method for irregular data [5]. Use 512 simulated paths in each case."
    )
    call = lambda name: f"{100 * sim[name]['positive'][0]:.{0 if sim[name]['positive'][0] in (0, 1) else 1}f}%"
    lag = lambda name: f"{signed(sim[name]['raw_lag_ms'][1], 1) if sim[name]['raw_lag_ms'][1] else '0.0'} ms"
    p.table(
        ["What is true", "Clock error", "Estimated lag", "Says first leads"],
        [
            ["The first series leads by 100 ms", "None", lag("clean"), call("clean")],
            ["Both move at the same time", "+100 ms", lag("same_plus_clock"), call("same_plus_clock")],
            ["The first series leads by 100 ms", "−100 ms", lag("cancel"), call("cancel")],
            ["The second series leads by 100 ms", "None", lag("reverse"), call("reverse")],
            ["Both move at the same time", "Random delays", lag("same_mixture"), call("same_mixture")],
            ["No relation", "None", "Not called", call("independent")],
        ],
        widths=[198, 104, 104, 120],
    )
    p.p(
        "The first two rows give the same answer from different truths. No statistic computed from the stamps alone can separate them. The fifth row is worse: random one-way delays turn two simultaneous series into a confident false lead."
    )
    p.call(
        "Finding a lag takes outside knowledge of the clocks. Better statistics on the same stamps cannot replace it."
    )


def distance(p, E):
    d = E["travel"]
    study = [d["samples"][k] for k in ("main", "replication", "autumn")]
    names = ("Aug 14–21", "Aug 8–13", "Oct 17–Nov 8")
    if any(s["first"]["zero_at_ms"] is not None or s["against"]["moved_pp"][k][1] > 0 for s in study for k in (0, -1)):
        raise ValueError("The distance check changed")
    share = lambda x: pc(x[0] / x[1])
    p.page(
        "Distance",
        "Some quotes look faster than light",
        "Distance needs no clock, so it offers a test that timestamps can fail. Both records fail it.",
    )
    p.h("The shortest possible trip")
    p.p(
        f"Polymarket’s documentation lists its primary servers in Amazon’s London region [9]. We found no such statement from Binance, but in a public timing test its order book answers fastest from Tokyo [10]. If orders are matched in those cities, news of a trade in Tokyo needs at least {number(d['floor_ms'], 1)} ms to reach London through optical fiber, or {number(d['vacuum_ms'], 1)} ms at the speed of light in a vacuum. No quote in London can answer sooner. Time runs from the first trade in the shock’s 100 ms window, because any later trade leaves the quote even less time."
    )
    p.table(
        ["Matching quote in time", *names],
        [
            [f"Within {number(d['floor_ms'], 1)} ms of a shock", *(share(s["first"]["shocks"]) for s in study)],
            [f"Within {number(d['floor_ms'], 1)} ms of a control", *(share(s["first"]["controls"]) for s in study)],
            ["Excess, points", *(f"{signed(s['first']['pp'][0], 1)} ({interval(s['first']['pp'], 1)})" for s in study)],
            [f"Excess within {number(d['vacuum_ms'], 1)} ms", *(f"{signed(s['vacuum']['pp'][0], 1)} ({interval(s['vacuum']['pp'], 1)})" for s in study)],
        ],
        widths=[160, 122, 122, 122],
        dy=19,
        highlight=2,
    )
    p.chart(
        "Excess if Polymarket’s clock really ran this far behind Binance’s, in points",
        [(n, d["steps_ms"], col(s["first"]["moved_pp"], 0), c, col(s["first"]["moved_pp"], 1), col(s["first"]["moved_pp"], 2)) for n, s, c in zip(names, study, (BLUE, GREEN, ORANGE))],
        [0, 50, 100, 150, 200],
        [0, 2, 4, 6, 8, 10],
        f"Assumed error, in ms. Every Polymarket stamp is moved later by that amount. If this were the only fault, the line would fall to zero at the true error. Shading is the 95% interval at each step.",
        104,
    )
    late = [number(s["first"]["moved_pp"][-1][0], 1) for s in study]
    p.h("What has to give")
    p.p(
        f"Something in the simple story is wrong: a clock, the meaning of a stamp, a location, or the idea that these quotes answer these trades. A Polymarket clock that runs steadily behind is not enough. After a 200 ms correction, {late[0]}, {late[1]} and {late[2]} points remain."
    )
    p.p(
        "Nor are quotes simply busier near a shock, because moves against it are no more common than after controls. Some quotes had already begun to move the shock’s way. The same early drift fails a check on page 8."
    )
    p.call("Distance can show that a story about delays is wrong. It cannot say which part is wrong.")


def forecast(p, E):
    f, shifts = E["recorder-forecast"], E["recorder-forecast"]["shifts_ms"]
    s, a = f["squared"], f["absolute"]
    here, late = shifts.index(0), shifts.index(150)
    share = s["gain_pct"][late][0] / s["gain_pct"][here][0]
    if not 0.45 < share < 0.56:
        raise ValueError("The half-life statement changed")
    p.page(
        "A use that needs no venue clock",
        "Bitcoin’s forecasting value halves in about 150 ms",
        "Use only what the server had received. Forecast how Polymarket’s midpoint will change over the next 250 ms, first from past quotes and then with past Binance trades added.",
    )
    p.chart(
        "Cut in squared forecast error from adding Binance trades, in percent",
        [("Gain", shifts, col(s["gain_pct"], 0), BLUE, col(s["gain_pct"], 1), col(s["gain_pct"], 2))],
        [-100, 0, 150, 250, 500, 750, 1000],
        [-1, 0, 1, 2, 3, 4, 5, 6, 7],
        "How much later each Binance trade reaches the forecaster than it reached this server, in ms. The model is retrained each time. Negative values show what a faster feed would have added. Shading is a 95% band for the whole line.",
        140,
        guides=[(0, "this server")],
        points=True,
    )
    row = lambda name, x, sign: [name, *(number(x["mean_loss"][k], 3) for k in ("no_change", "quotes")), number(x["mean_loss"]["with_bitcoin"][here], 3), f"{signed(-x['gain_pct'][here][0], 2)}%", f"{x['days_better']} of {len(f['scored_days'])}"]
    p.table(
        ["Average error", "Predict no change", "Past quotes", "Quotes + Binance", "Effect of Binance", "Better days"],
        [row("Squared, ¢²", s, 1), row("Absolute, ¢", a, 1)],
        widths=[82, 101, 72, 101, 97, 73],
    )
    z, b = s["gain_pct"][here], a["gain_pct"][here]
    p.p(
        f"Binance trades cut squared error by {number(z[0])}% ({interval(z)}) and help on all {s['days_better']} scored days. If they arrive 150 ms later the gain is {number(s['gain_pct'][late][0], 1)}%, and after half a second it is {number(s['gain_pct'][shifts.index(500)][0], 1)}%."
    )
    p.h("The answer depends on the error you care about")
    p.p(
        f"On absolute error Binance does not help (+{number(-b[0])}%, {interval([0, -b[2], -b[1]])}), and predicting no change beats both models. The reason is that {number(100 * f['unchanged_share'], 0)}% of quarter-second changes are exactly zero. Squared error rewards catching rare large moves. Absolute error punishes every small wrong guess. Choose the error measure before choosing a model."
    )
    p.note(
        f"{count(f['forecasts'])} forecasts from October 24 to November 8, or {number(100 * f['forecasts'] / f['grid'], 0)}% of all quarter-seconds. The rest lack a fresh two-sided quote for the second before or the quarter-second after. Each day is scored by a model trained on all earlier days. Ridge regression with settings fixed in advance: quote and Bitcoin changes over 50 to 1,000 ms, spread, quote age, activity, price and time left. Intervals redraw whole days."
    )
    p.call(
        "This is a statement about forecasting one server’s feed. It includes no orders, fees, queues or fills, so it says nothing about profit."
    )


def monitor(p, E):
    m = E["recorder-monitor"]
    shaky, calm = m["examples"]
    step, flat, jumps = m["planted_step"], m["planted_constant"], m["floor_steps"]["quotes"]
    n = len(shaky["floors_ms"][1])
    p.page(
        "Clock alarm",
        "An alarm for clock steps, and its blind spot",
        "Each minute, note the fastest deliveries of each feed: arrival minus stamp, first percentile. If the gap between the two feeds moves by more than 5 ms for three minutes, raise a warning.",
    )
    p.chart(
        "Fastest quote deliveries in each minute, in ms",
        [("October 19, 04:00–06:00 UTC", list(range(n)), shaky["floors_ms"][1], ORANGE), ("November 7, 04:00–06:00 UTC", list(range(n)), calm["floors_ms"][1], BLUE)],
        [0, 20, 40, 60, 80, 100, 119],
        [0, 10, 20, 30, 40],
        "Minutes since 04:00. The October line jumps every five minutes, when the next contract starts.",
        106,
    )
    p.p(
        f"The alarm rings in {m['warned']} of {m['complete']} two-hour blocks, {sum(d['warned'] for d in m['by_day'] if d['day'] < '2026-10-27')} of them in the first ten days. The quote feed had moved most in {m['by_feed']['quotes']} and the Binance feed in {m['by_feed']['bitcoin']}."
    )
    p.p(
        f"Quote jumps cluster where contracts change. Of the {jumps['over_5ms']} minutes when their floor moved by more than 5 ms, {number(100 * jumps['at_switch'] / jumps['over_5ms'], 0)}% fall on a five-minute boundary, when a new contract starts. Only {number(100 * jumps['switch_minutes'] / jumps['minutes'], 0)}% of all minutes do. A new subscription may bring its own delay, but the files do not log them. Binance’s steps show no such pattern, and their cause is unknown. An alarm asks what changed, and the answer need not be a venue’s clock."
    )
    p.h("What it catches")
    p.p(
        f"Delay all Binance arrivals from minute 60 of a block onward and see whether the alarm rings within ten minutes. This uses the {step['blocks']} blocks that gave no warning in their first 70 minutes."
    )
    at = {v: c for v, c in zip(step["ms"], step["caught"])}
    p.table(
        ["Added delay", "2 ms", "5 ms", "10 ms", "30 ms", "60 ms"],
        [["Blocks that warn", *(f"{at[v]} of {step['blocks']}" for v in (2, 5, 10, 30, 60))]],
        widths=[126, 80, 80, 80, 80, 80],
    )
    if any(at[v] != step["blocks"] for v in (10, 30, 60)):
        raise ValueError("A step of 10 ms or more was missed")
    p.p(f"Steps of 10 ms or more were caught in all {step['blocks']}, typically three minutes later.")
    p.h("What it can never catch")
    p.p(
        f"Now add 30 or 60 ms to every Binance arrival in the block. None of the {flat['blocks']} verdicts changes. The floor moves, its baseline moves with it and the difference stays the same. A clock that has been wrong all along looks exactly like a longer route."
    )
    if any(flat["changed_verdicts"]):
        raise ValueError("A constant shift now changes a verdict")
    p.call(
        "A monitor finds change. Finding a constant error takes a second time source, such as logged exchanges with a time server or one event that both venues record."
    )


def quality(p, E):
    ep, book, m = E["episodes"], E["recorder-book"], E["manifest"]
    quiet = sum(v["seconds"] for v in ep["incidents"]["second"]) / 60
    shaky = [v["minutes"] for v in ep["incidents"]["clocks"]]
    gone = book["coverage"]
    labels = sum(v["labels"] for s in E["challenge"]["samples"].values() for v in s["audit"].values())
    rebuilt = sum(v["values"] for v in m["independent_rebuild"].values())
    p.page(
        "Data quality",
        "Gaps, outages and what was verified",
        "Both records are public and imperfect. These are the known faults, what happens without them and the checks behind the numbers.",
    )
    p.h("August: remove every flagged period")
    p.p(
        f"Trade messages stop for {number(quiet, 0)} minutes over four spells while quotes continue. In two other spells, of {shaky[0]} and {shaky[1]} minutes, message delays are unstable. Removing all of them changes almost nothing."
    )
    rows = []
    for name, k in (("Aug 14–21", "main"), ("Aug 8–13", "replication"), ("Futures trades, Aug 14–21", "perp")):
        a, b = ep["samples"][k]["all"], ep["samples"][k]["second_and_clocks"]
        rows.append([name, signed(a["kept"]["excess_pp"][0]), signed(b["kept"]["excess_pp"][0]), f"{a['kept']['km_ms'][0]:g} to {b['kept']['km_ms'][0]:g} ms", str(b["shock"]["intersect"])])
    p.table(["Sample", "Excess, all", "Excess, cleaned", "Median quote", "Shocks removed"], rows, widths=[156, 80, 94, 98, 98])
    p.h("October and November: missing hours")
    p.p(
        f"The public files stop at 23:00 UTC on {gone['days_without_last_hour']} of 23 days. Another {gone['other_thin_hours']} hours are nearly empty in at least one feed, such as Binance on October 18 from 12:01 to 13:00. Shocks without a recorded contract ({E['recorder']['venue']['outside_contract']}) are dropped, and a quote more than two seconds old counts as unknown."
    )
    p.h("What was checked")
    fall = m["archive"]["fall"]
    p.items(
        [
            ("The best prices are right.", f"Rebuilding the full order book of {book['contracts']} autumn contracts from the raw messages gives the recorder’s best prices in {count(book['agree'])} of {count(book['states'])} cases."),
            ("The new code gives the old answers.", "The program that scored the autumn data was also run on August. It returns every published August figure exactly: hits, matched moves, checks and clock-error limits."),
            ("A second replay agrees.", f"An independent rebuild of August matches all {count(rebuilt)} stored values. A separate program that uses whole-number prices repeats all {count(labels)} event labels."),
            ("The inputs are pinned.", f"The manifest records hashes for {m['archive']['august']['files']} August files and {fall['files']} autumn files. The autumn files keep {number(fall['rows_kept'] / 1e6, 0)} million of {number(fall['source_rows'] / 1e9, 2)} billion source rows."),
        ]
    )
    pp = E["print-pairs"]["pooled"]["0"]["counts"]
    p.h("What August cannot verify")
    p.p(
        f"The August archive has no arrival times for Binance, so its two venue clocks cannot be compared. It also has no link between trades and fills. On four August days, {count(pp['matched'])} of {number(pp['trades'] / 1e6, 2)} million trade reports have a quote change of the same price and size within a second, and some of those are cancellations."
    )


def techniques(p, E):
    main, fall = E["stress"]["main"], E["recorder"]["venue"]
    f = E["recorder-forecast"]["squared"]["gain_pct"]
    p.page(
        "Summary of techniques",
        "Eleven ways to get signal from noise",
        "Each technique answers one question. The last column matters most: what the technique leaves open.",
    )
    z, w = main["checks"]["paired"]["zero"][0], fall["matched"]["paired"]["zero"][0]
    bears = [x["breaks"]["adverse"]["no_positive_lower"] - 5 for x in (main["paired_stress"], fall["timing"])]
    quick = [E["travel"]["samples"][k]["first"]["pp"][0] for k in ("main", "autumn")]
    p.grid(
        ["Technique", "Question it answers", "What it found here", "What it leaves open"],
        [
            ["Matched controls", "Is the move larger than usual?", f"Yes: {signed(z)}¢ in August, {signed(w)}¢ in autumn", "Why they move together"],
            ["Redrawing whole hours", "Could a few busy hours explain it?", "No: every main interval is above zero", "Errors shared by all hours"],
            ["Equal weight per day", "Does one wild day drive it?", "No: positive on 37 of 37 days", "Days not sampled"],
            ["Worst-case clock errors", "How wrong could the clocks be?", f"Up to {bears[0]} ms in August, {bears[1]} ms in autumn", "How wrong they were"],
            ["Worst-case missing data", "Could missing quotes hide a zero?", "Not where both sides were quoted just before", "Moments without a two-sided quote"],
            ["Every reasonable setting", "Did one choice make the result?", "No: 2,268 of 2,268 are positive", "Choices nobody listed"],
            ["Falsification checks", "Does it find effects where none belong?", "Yes: just before the shock and in reverse", "Which explanation is right"],
            ["Planted lags", "Would it time a known lag?", "85% within 25 ms, or 3% with a 100 ms clock error", "The real lag"],
            ["A second clock", "Does order depend on the clock?", "Yes: 19% of pairs reverse", "Which clock is closer to the truth"],
            ["Distance", "Could the news arrive in time?", f"Not always: {number(quick[0], 1)} and {number(quick[1], 1)} points more than chance are too quick", "Which part of the story is wrong"],
            ["A delayed feed", "What is earlier news worth?", f"{number(f[4][0], 1)}% less squared error, {number(f[8][0], 1)}% if 150 ms late", "Other servers and feeds"],
        ],
        [112, 138, 156, 120],
        sz=8.5,
        leading=11.8,
        pad=5,
    )
    p.h("How they fit together")
    p.p(
        "The first three establish that there is a signal. The next three ask whether errors, gaps or choices could have produced it. The falsification checks then limit what may be claimed, and the last four measure how far its timing can be trusted."
    )
    p.p(
        "The order also matters. Rules, thresholds and predictions were written down before scoring wherever possible, and later additions are labelled. Without that discipline, eleven techniques would mean eleven chances to find something by luck."
    )
    p.call(
        "Averaging removes random noise. It leaves a constant clock error, a changed timestamp and missing data untouched. Each of those needs its own test."
    )


def pipeline(p, E):
    s = E["order"]["stages"]["months"]
    moved = s["august"]["median_lead_ms"] - s["fall"]["median_lead_ms"]
    p.page(
        "For a data team",
        "Seven rules for joining two venues’ data",
        "These follow from what went wrong, or could have gone wrong, in this study. Any team that merges feeds from different venues can apply them.",
    )
    p.items(
        [
            ("Keep every clock.", "Store the venue stamp and the arrival time side by side. Never replace one with the other, and never subtract across them without saying so."),
            ("Write down what each stamp marks, then keep checking.", f"The gap between two stamps of one trade shrank by about {number(moved, 0)} ms here without notice. Follow such a gap week by week."),
            ("Watch the fastest deliveries.", "A minute-by-minute floor of arrival minus stamp catches a 10 ms step in about three minutes. Log your own reconnections next to it: most jumps in this quote feed fell where a new contract starts."),
            ("Give every lag an error budget.", "Find the clock error that would cancel the result, as on page 6. If you cannot rule out an error that large, report the link and leave out the lag."),
            ("Plant known answers.", "Add an artificial tick, a step or a delay to a copy of the data and confirm that the pipeline reports it. Repeat whenever the code or the feed changes."),
            ("Match the clock to the question.", "Use arrival times for anything a program had to decide on the spot. Use venue stamps to study the market, with the error budget attached."),
            ("Get outside evidence for constant errors.", "No amount of feed data reveals a clock that was always wrong. Record exchanges with a trusted time server or find an event that both venues stamp."),
        ],
        gap=7,
    )
    p.h("Where each step lives in the code")
    p.grid(
        ["Step", "Program in tools/signal_lab", "Page"],
        [
            ["Two clocks for every message", "recorder.py", "2, 3"],
            ["Stamp meaning and arrival order", "stamp_order.py", "11, 12"],
            ["Alarm on the fastest deliveries", "recorder_monitor.py", "16"],
            ["Error budget and missing data", "stress.py, bounds.py, review.py", "6, 7, 10"],
            ["Planted lags and simulations", "injection.py, recovery.py", "13"],
            ["Distance between the venues", "travel.py", "14"],
            ["Effect of a slower feed", "recorder_forecast.py", "15"],
        ],
        [206, 236, 84],
        pad=3.6,
    )
    p.h("Reproducing this paper")
    p.p(
        "Every figure comes from hashed files in evidence/. The steps are in tools/signal_lab/README.md. The December 10 paper is unchanged. A longer public recording replaces its two-hour one."
    )


def limits(p, E):
    p.page(
        "Limits and sources",
        "What this study cannot show",
        "The limits below come from the data. More analysis of the same files would not remove them.",
    )
    p.p(
        "The two records differ in month, collector and rules, so a difference has many possible causes. August has no common clock. The autumn recorder’s location is unknown. The main result needs both a bid and an ask, which leaves out most of a contract’s final minute. Three volatile days supply 92% of the main August sample. August’s data had been studied before these tests were designed, so its results are exploratory. The autumn rules were fixed first. Later additions are listed in challenge-plan.md. Two of four checks fail in every sample. No orders were placed and no profit is measured."
    )
    p.h("Data and rules")
    p.link("[1] PMData, mileswangs: five-minute Bitcoin order books", "Revision f846bf0a, August 8–21, 2026. CC BY 4.0. Filtered, rebuilt and aggregated here.", "https://huggingface.co/datasets/mileswangs/polymarket-btc-updown-5m-orderbook-tick-data")
    p.link("[2] Fahri-5: updown-5m-polymarket-raw", "Revision 1b133075, October 17 – November 8, 2026. CC0 1.0. Both venues’ messages, logged by one program.", "https://huggingface.co/datasets/Fahri-5/updown-5m-polymarket-raw")
    p.link("[3] Binance Public Data: spot and futures trades", "Daily files, each checked against its published checksum.", "https://github.com/binance/binance-public-data")
    p.link("[4] Polymarket: changelog", "Dates of the settlement and taker-delay changes.", "https://docs.polymarket.com/changelog/predictions")
    p.h("Related work and other sources")
    p.link("[5] Hoffmann, Rosenbaum and Yoshida: estimating a lead-lag from irregular data", "The lag estimator used in the simulation.", "https://arxiv.org/abs/1303.4871")
    p.link("[6] RFC 7679, section 3.7: errors in one-way delay", "Why synchronization, resolution and stamping place all matter.", "https://www.rfc-editor.org/rfc/rfc7679.html#section-3.7")
    p.link("[7] Young: OpenMarket", "A related study of Polymarket and Binance with different contracts and measures.", "https://arxiv.org/abs/2607.26245")
    p.link("[8] Dai, Jia and Yu: settlement manipulation in prediction markets", "Studies the same change of settlement rule. It prompted the last-minute split on page 5.", "https://arxiv.org/abs/2606.31675")
    p.link("[9] Polymarket: server infrastructure", "Names eu-west-2, Amazon’s London region, for its primary servers. Read on December 20, 2026.", "https://docs.polymarket.com/api-reference/geoblock")
    p.link("[10] CCXT: How far is your exchange?", "Response times from eight cities, July 2026. The quickest access point may not be where orders are matched.", "https://docs.ccxt.com/blog/how-far-is-your-exchange")
    p.note("The settlement comparison on page 2 was prompted by A. Soler Gonzálvez, The Magic Window (working paper, 2026).")
    p.note(
        "AI assistance. Codex and Claude Code wrote and cross-checked the code, ran the analyses and drafted text. Codex built most of the August extension and the interactive reader. Claude Code built the autumn analysis, the clock checks and this version of the paper. Each then recalculated the other’s main results with separate code."
    )


PAGES = (cover, sources, stamps, design, repeats, errors, missing, falsification, august17, levels, meaning, order, planted, distance, forecast, monitor, quality, techniques, pipeline, limits)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fonts", type=Path)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    paperkit.fonts(args.fonts)
    evidence = inputs()
    p = Paper(args.out, len(PAGES), "Signal & Delay | What survives clock ambiguity?", "How Polymarket quotes respond to Binance trades, and how far the clocks can be trusted")
    for page in PAGES:
        page(p, evidence)
    p.save()


if __name__ == "__main__":
    main()
