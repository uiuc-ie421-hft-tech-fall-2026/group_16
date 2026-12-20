"""Check every number in paper.tex against the evidence files and the original report.

    .venv/bin/python -I -B reports/paper/check.py

1. Rows      Each table row that holds a number is rebuilt from the hash-checked evidence and must match.
2. Sentences Statements with estimates are rebuilt from the evidence and must appear word for word.
3. Coverage  Every other number in the text (dates, thresholds, definitions) must stand in the original report
             or in the list ADDED below, which names its source.
4. Nothing lost  Every number in the original report must appear in the paper, its references or a figure.
5. Structure Labels are used, citations resolve, and the original files have the hashes they had on
             December 20, 2026, before this paper was written.
"""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import figures  # noqa: E402, F401  puts the project root on the path and replaces a missing ReportLab
from tools.signal_lab import report  # noqa: E402
from tools.signal_lab.report import count, interval, number, pc, signed  # noqa: E402

REPORT = "reports/btc-lead-lag/signal-and-delay.md"
# The original report left the tree on December 20, 2026. This commit still holds it.
HISTORY = "4bd1ac36e873dd1eb19f01e6d566c056a09a738b"
ORIGINALS = {
    "reports/btc-lead-lag/signal-and-delay.md": "37b74e8a59eb291c6419be7fc68f90ce793b6fcfaa2c4872374b66493009cd39",
    "reports/btc-lead-lag/signal-and-delay.pdf": "792eb55901ecb3397273beb853fa4cf255a7f765310d849f67abef8e89d36961",
    "Submission/ie421_fall2026_grp16_report.pdf": "792eb55901ecb3397273beb853fa4cf255a7f765310d849f67abef8e89d36961",
}
AVOID = "delve tapestry crucial importantly notably worth noting breathtaking groundbreaking seamless leverage landscape testament key takeaway pivotal underscore".split()
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
failures = []


def original(path):
    """The original file from the tree, else from the commit HISTORY; None if neither has it."""
    if (ROOT / path).exists():
        return (ROOT / path).read_bytes()
    shown = subprocess.run(["git", "-C", str(ROOT), "show", f"{HISTORY}:{path}"], capture_output=True)
    return shown.stdout if shown.returncode == 0 else None


def fail(kind, what):
    failures.append(f"{kind}: {what}")


# ---------------------------------------------------------------- reading the files


def plain(tex):
    """LaTeX as the reader sees it, with one kind of minus sign and one kind of dash for ranges."""
    tex = re.sub(r"\\phantom\{[^}]*\}", "", tex)
    tex = re.sub(r"\\(?:emph|code|texttt|textbf)\{([^{}]*)\}", r"\1", tex)
    tex = tex.replace(r"\$", "USD ").replace("$", "").replace("~", " ").replace(r"\%", "%").replace("{,}", ",")
    tex = tex.replace(r"\pm", "±").replace("--", "–").replace(r"\&", "and").replace("−", "-").replace(r"\,", " ").replace(r"\_", "_")
    tex = re.sub(r"\\(?:eq)?ref\{([^}]*)\}", "§", tex)
    return re.sub(r"\s+", " ", tex).strip()


def cells(tex):
    """The rows of every table, as tuples of plain cells."""
    out = []
    for body in re.findall(r"\\begin\{tabular\*?\}(.*?)\\end\{tabular\*?\}", tex, flags=re.S):
        body = re.sub(r"\\(?:toprule|midrule|bottomrule|groupspace|quad)|\\cmidrule\([lr]*\)\{[^}]*\}", "", body)
        nested = r"(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*"
        body = re.sub(r"\\multicolumn\{\d+\}\{" + nested + r"\}\{(" + nested + r")\}", r"\1", body)
        if body.startswith(("{", "[")):  # column specification
            body = re.sub(r"^(?:\{[^{}]*\})?\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}", "", body, count=1)
        for row in body.split(r"\\"):
            row = tuple(plain(c) for c in row.split("&"))
            if any(row):
                out.append(row)
    return out


def prose(tex):
    """Running text, captions and footnotes, without tables, commands, labels and equations' layout."""
    tex = re.sub(r"\\begin\{tabular\*?\}.*?\\end\{tabular\*?\}", " ", tex, flags=re.S)
    tex = re.sub(r"\\(?:label|includegraphics|renewcommand|bibliographystyle|bibliography|vspace|setcounter)\{[^}]*\}(?:\{[^}]*\})?", " ", tex)
    tex = re.sub(r"\\cite[pt]?(?:\[([^]]*)\])?\{[^}]*\}", r"\1", tex)
    return plain(tex)


def numbers(text):
    return {n.rstrip(",") for n in NUMBER.findall(text)}


# ---------------------------------------------------------------- what the evidence says


def expected(E):
    """Table rows, sentences and added numbers, all built from the evidence files."""
    st, fall, f = E["stress"], E["recorder"]["venue"], E["followup"]
    q, shape = E["delay"]["first_quote"], E["delay"]["shape"]
    s, change = shape["periods"], shape["differences"]
    early, main = "replication", "main"
    names = ("August 8–13", "August 14–21", "October 17 – November 8")
    n1 = lambda z: f"{signed(z[0], 1)} ({interval(z, 1)})"
    n0 = lambda z: f"{number(z[0], 0)} ({interval(z, 0)})"
    rows, says, added = [], [], {}

    # Table 1 and the size of the records
    forward = [f[k]["checks"]["forward"] for k in (early, main)]
    shocks = [x["real"][0] for x in forward] + [fall["shocks"]]
    seen = [r["day"] for r in E["delay"]["days"]]
    per = [sum(a <= d <= b for d in seen) for a, b in (("2026-08-08", "2026-08-13"), ("2026-08-14", "2026-08-21"), ("2026-10-17", "2026-11-08"))]
    rows.append(("Shocks", *(f"{count(n)} in {d} days" for n, d in zip(shocks, per))))
    says += [
        f"We study {count(sum(shocks))} jumps on {sum(per)} days of August, October and November 2026",
        f"The August record contains {count(shocks[0] + shocks[1])} shocks over {per[0] + per[1]} days, and the autumn record {count(shocks[2])} over {per[2]} days.",
    ]
    added[count(sum(shocks))] = "sum of the three samples' shocks"

    # Table 2, one price move
    m = E["depth"]["markets"][0]
    last, second = m["audit"]["last_quote_group_relative_us"] / 1000, m["trigger_ms"] / 1000
    stamp = lambda ms: f"10:10:{second + ms / 1000:06.3f}"
    drop = number(-m["shock_bps"], 1)
    rows += [
        ("Last quote before the shock, 38 cents bid and 39 cents ask", stamp(last), number(last, 0)),
        (f"Bitcoin down {drop} basis points in 100 ms", stamp(0), "0"),
        ("Quote midpoint down by a full tick", stamp(m["response_ms"]), str(m["response_ms"])),
        ("First Polymarket trade report", stamp(m["first_any_print_ms"]), str(m["first_any_print_ms"])),
    ]
    says += [
        f"fell by {drop} basis points in 100 ms. The midpoint of the Polymarket quote was down by a full tick {m['response_ms']} ms later, and the first Polymarket trade report was stamped at {m['first_any_print_ms']} ms.",
        f"the quote answered in {m['response_ms']} ms.",
    ]

    # Table 3, hits
    hits = [(x["real"][-2:], x["control"][-2:], x["pp"]) for x in forward] + [tuple(fall["forward"][k] for k in ("real", "control", "pp"))]
    share = lambda x: pc(x[0] / x[1]).rstrip("%")
    for name, n, (real, control, pp) in zip(names, shocks, hits):
        rows.append((name, count(n), count(real[1]), share(real), count(control[1]), share(control), n1(pp)))
        added[count(control[1])] = "controls with a known outcome"
    excess = [signed(h[2][0], 1) for h in hits]
    says += [
        f"the hit rate is {share(hits[1][0])}% after a shock and {share(hits[1][1])}% after a control, an excess of {excess[1][1:]} percentage points. The excess is {excess[0][1:]} points in the earlier August sample and {excess[2][1:]} points in autumn.",
        f"After real shocks the excess is {excess[0]}, {excess[1]} and {excess[2]} points on venue stamps.",
    ]

    # Table 4, matched move
    checks = [st[early]["checks"], st[main]["checks"], fall["matched"]]
    life = [E["lifetime"]["matched"][early], E["lifetime"]["matched"][main], fall["split_move"]]
    still = [E["review"]["days"][k]["quiet"] for k in (early, main, "autumn")]
    sets = [x["paired"]["n"] for x in checks]
    zero = [x["paired"]["zero"] for x in checks]
    pairs = lambda values, n: tuple(c for v, k in zip(values, n) for c in (signed(v), count(k)))
    table = {
        "Matched move": ([z[0] for z in zero], sets),
        "Every day weighted equally": ([x["equal_day_effect"] for x in checks], sets),
        "Controls with similar recent activity": ([x["activity_match"]["zero"][0] for x in checks], [x["activity_match"]["n"] for x in checks]),
        "Controls with Bitcoin nearly still": ([x["cents"] for x in still], [x["sets"] for x in still]),
        "Before the contract's last minute": ([x["earlier"]["cents"][0] for x in life], [x["earlier"]["sets"] for x in life]),
        "In the last minute": ([x["last"]["cents"][0] for x in life], [x["last"]["sets"] for x in life]),
    }
    for name, (values, n) in table.items():
        rows.append((name, *pairs(values, n)))
        added.update({count(k): f"matched sets, {name.lower()}" for k in n})
    rows.append(("95% interval", *(interval(z) for z in zero)))
    cents = [number(z[0]) for z in zero]
    by_day = [r for x in checks for r in x["by_day"]]
    positive = sum(r["effect"] > 0 for r in by_day)
    if positive != len(by_day) or positive != sum(per):
        fail("claim", "the average is no longer positive on every day")
    top = sorted(st[main]["checks"]["by_day"], key=lambda r: r["effect"])[:-3:-1]
    wild = sum(r["shocks"] for r in E["delay"]["days"] if "2026-08-19" <= r["day"] <= "2026-08-21") / shocks[1]
    says += [
        f"by {cents[1]} cents more than at control times in the main August sample and by {cents[2]} cents more in autumn, and the average is positive on every day.",
        f"by {cents[1]} cents more than at control times in the main August sample and by {cents[2]} cents more in autumn, and the daily average is positive on all {positive} days.",
        f"Quotes move by {cents[1]} cents more after a shock than at control times in the main August sample, by {cents[0]} cents more in the earlier one, and by {cents[2]} cents more in autumn",
        f"The average is positive on every one of the {positive} days",
        f"by {cents[1]} cents in the main August sample and {cents[2]} cents in autumn, and the average is positive on all {positive} days.",
        f"The two highest, August {top[1]['day'][-2:]} and {top[0]['day'][-2:]}, have {top[1]['n']} and {top[0]['n']} matched sets.",
        f"August 19–21 were volatile and supply {number(100 * wild, 0)}% of the main sample's shocks.",
        f"Three volatile days supply {number(100 * wild, 0)}% of the main August sample.",
        f"{sum(x['positive'] for x in still)} of {sum(x['days'] for x in still)} days are then positive.",
        f"The three panels hold {count(sets[0])}, {count(sets[1])} and {count(sets[2])} matched sets.",
        f"The panels hold {count(sets[0])}, {count(sets[1])} and {count(sets[2])} matched sets.",
        f"for {count(sets[0])}, {count(sets[1])} and {count(sets[2])} matched sets.",
    ]

    # Response curve and medians
    at = shape["grid_ms"].index(250)
    part = {k: number(100 * x["cents"][at] / x["final"][0], 0) for k, x in s.items()}
    end = {k: number(x["final"][0], 1) for k, x in s.items()}
    curve = {k: count(x["shocks"][0]) for k, x in s.items()}
    trades = {k: count(x["print_events"][0]) for k, x in s.items()}
    august, autumn = q["250_all-50_all"], q["250_all-150"]
    median = [f"{x:g}" for x in (*august["raw"]["medians_ms"], autumn["raw"]["medians_ms"][1])]
    usable = [*august["eligible"], autumn["eligible"][1]]
    top_day = max(E["delay"]["days"], key=lambda r: r["median_ms"])
    if top_day["day"] != "2026-10-24":
        fail("claim", "another day has the highest median")
    says += [
        f"The curves use {curve['250_all']}, {curve['50_all']} and {curve['150']} shocks for holds of 250, 50 and 150 ms",
        f"After 250 ms the autumn quotes have covered {part['150']}% of the distance they cover in three seconds. The August quotes had covered {part['250_all']}% under the old order hold and {part['50_all']}% under the new one. After three seconds the autumn move of {end['150']} cents lies between August's {end['50_all']} and {end['250_all']} cents.",
        f"the median is {median[0]} ms in August before the hold was cut, {median[1]} ms after it, and {median[2]} ms in autumn.",
        f"is {median[0]} ms between August 8 and August 17, 2026, {median[1]} ms between August 17 and August 21, and {median[2]} ms between October 17 and November 8.",
        f"lie between {median[1]} and {median[2]} ms",
        f"the median is {median[1]} to {median[2]} ms, depending on the period.",
        f"The medians use {count(usable[0] + usable[1])} shocks in August and {count(usable[2])} in autumn",
        f"The highest day, October 24, has {top_day['eligible']} usable shocks.",
    ]
    added[count(usable[0] + usable[1])] = "August shocks with a quote just before"
    for source, text in ((curve, "shocks in the response curve"), (trades, "shocks in the trade response")):
        added.update(dict.fromkeys(source.values(), text))

    # Section 3: the example pair, the two clocks and the planted tick
    x, o = E["order"]["example"], E["order"]["pairs"]
    a, b = x["histories"]
    late = -b["binance_ahead_ms"]
    beyond = [sum(not -300 <= p[i] < 1000 for p in o["points_ms"]) for i in (0, 1)]
    fastest = E["recorder-monitor"]["fastest_ms"]
    z, first = o["quote_first"], E["review"]["first_trade"]["quote_first"]
    reverse = [next(t["pointwise"][0] for t in E["recorder"][c]["checks"]["tests"] if t["name"] == "reverse") for c in ("venue", "arrival")]
    says += [
        f"the quote was stamped {x['quote_stamp_gap_ms']:g} ms after the trade and arrived {-x['arrival_gap_ms']:g} ms before it. If the two venue clocks agree, the trade came first by {a['true_gap_ms']:g} ms. If Binance's clock runs {late} ms slow, the quote came first by {-b['true_gap_ms']:g} ms.",
        f"Of the autumn shocks, {count(o['pairs'])} have a matching quote within a second.",
        f"for {count(o['pairs'])} autumn pairs.",
        f"The {count(o['pairs'])} autumn pairs are those of Figure",
        f"Among the {count(o['pairs'])} pairs of Section",
        f"The medians are {o['stamp_gap_ms'][2]:g} and {o['arrival_gap_ms'][2]:g} ms. The axis omits {beyond[0]} pairs on venue stamps and {beyond[1]} on arrivals",
        f"The median gap is {o['stamp_gap_ms'][2]:g} ms on venue stamps and {o['arrival_gap_ms'][2]:g} ms on arrivals. The autumn median of {median[2]} ms",
        f"{number(z[0], 1)}% of pairs change order.",
        f"in {number(z[0], 1)}% of the pairs in which the venue timestamps put the trade before the quote, the quote reached the server first.",
        f"On arrivals the quote comes first in {number(z[0], 1)}% of pairs (95% interval {interval(z, 1)}).",
        f"the share is {number(first[0], 1)}% ({interval(first, 1)}).",
        f"each day's fastest quotes took {fastest['quotes'][0]:g} to {fastest['quotes'][1]:g} ms, and its fastest Binance trades {fastest['bitcoin'][0]:g} to {fastest['bitcoin'][1]:g} ms.",
        f"rises from {number(reverse[0])} to {number(reverse[1])} points. Arrival times also pick out other shocks, {count(E['recorder']['arrival']['shocks'])} and not {count(shocks[2])},",
        f"The {o['same_ms']} pairs that arrive in the same millisecond count as trade first.",
    ]
    added[str(beyond[0])] = added[str(beyond[1])] = "pairs beyond the plotted axis"
    rows += [
        ("Gap in venue stamps (ms)", *(f"{r['from_ms']}–{r['to_ms']}" if r["to_ms"] < 1000 else f"{r['from_ms']}+" for r in o["by_gap"])),
        ("Pairs", *(count(r["pairs"]) for r in o["by_gap"])),
        ("Quote arrives first (%)", *(number(r["quote_first_pct"], 1) for r in o["by_gap"])),
    ]
    sure = {r["ms"]: number(r["pct"][0], 1) for r in o["trade_first_if_clocks_differ"]}
    says.append(f"in {sure[10]}% if the total error is at most 10 ms, {sure[25]}% if it is at most 25 ms, {sure[50]}% at 50 ms, {sure[100]}% at 100 ms, and {sure[200]}% at 200 ms.")
    tick = {r["shift_ms"]: [number(v[0], 1) for v in r["metrics"]] for r in E["injection"]["main"]["rows"] if r["mode"] == "exact" and r["ticks"] == 1 and r["lag_ms"] == 100}
    rows += [(name, *(tick[k][i] for i in (1, 4, 3, 6))) for name, k in (("None", 0), ("Stamps 100 ms late", 100), ("Stamps 100 ms early", -100))]
    n = count(E["injection"]["main"]["n"])
    says += [
        f"we take {n} quiet moments from the main August sample",
        f"after each of {n} quiet moments, August 14–21",
        f"finds a move in {tick[0][1]}% of cases and places it within 25 ms of the truth in {tick[0][4]}%",
        f"still finds a move in {tick[100][1]}% and {tick[-100][1]}% of cases, but the share placed within 25 ms falls to {tick[100][4]}% and {tick[-100][4]}%.",
    ]
    sim = {r["name"]: r["methods"]["hy"] for r in E["recovery"]["scores"]}
    lag = {k: signed(v["raw_lag_ms"][1], 1) if v["raw_lag_ms"][1] else "0.0" for k, v in sim.items() if k != "independent"}
    call = {k: f"{100 * v['positive'][0]:.{0 if v['positive'][0] in (0, 1) else 1}f}" for k, v in sim.items()}
    rows += [
        (truth, clock, lag[k], call[k])
        for truth, clock, k in (
            ("The first series leads by 100 ms", "None", "clean"),
            ("Both move at the same time", "+100 ms", "same_plus_clock"),
            ("The first series leads by 100 ms", "-100 ms", "cancel"),
            ("The second series leads by 100 ms", "None", "reverse"),
            ("Both move at the same time", "Random delays", "same_mixture"),
        )
    ] + [("No relation", "None", "Not called", call["independent"])]
    says.append(f"a lead of {lag['same_mixture'][1:]} ms that the method reports on every path.")
    if call["same_mixture"] != "100":
        fail("claim", "random delays no longer give a lead on every path")

    # Section 4: clock error
    sweep = [st[early]["paired_stress"], st[main]["paired_stress"], fall["timing"]]
    limit = [{**x["breaks"]["adverse"], "day": x["breaks_by_day"]} for x in sweep]
    k = 30  # 150 ms in steps of 5 ms
    rows += [(text, *(str(x[key]) for x in limit)) for text, key in (("The estimate falls by half", "half"), ("The hourly 95% band reaches zero", "no_positive_lower"), ("The estimate itself reaches zero", "nonpositive"), ("The daily 95% band reaches zero", "day"))]
    kinds = {
        "Random errors, average result": [x["uniform"][k][0] for x in sweep],
        "One constant error, worst case": [x["global_lower"][k] for x in sweep],
        "A different worst error in every hour": [x["hour_lower"][k] for x in sweep],
        "A different worst error in every set": [x["adverse"][k][0] for x in sweep],
    }
    rows += [(name, *(signed(v) for v in values)) for name, values in kinds.items()]
    bears = [x["no_positive_lower"] - 5 for x in limit]
    constant, hourly = (sorted(kinds[name]) for name in ("One constant error, worst case", "A different worst error in every hour"))
    says += [
        f"of up to {bears[1]} ms in the main August sample and {bears[2]} ms in autumn, even if each jump, together with its control times, is given the error that weakens the result most.",
        f"up to {bears[1]} ms in the main August sample and {bears[2]} ms in autumn.\x00",
        f"stays above zero through {bears[1]} ms in the main August sample and through {bears[2]} ms in autumn. In the earlier August sample it first reaches zero at {limit[0]['no_positive_lower']} ms.",
        f"so that the daily band reaches zero at {limit[2]['day']} ms.",
        f"leaves between {number(constant[0])} and {number(constant[2])} cents. A different worst error in every hour leaves between {number(hourly[0])} and {number(hourly[2])} cents.",
        f"of up to {bears[1]} ms in August and {bears[2]} ms in autumn.",
    ]
    if [x["day"] for x in limit[:2]] != [x["no_positive_lower"] for x in limit[:2]] or limit[2]["day"] != limit[2]["no_positive_lower"] - 5 or max(kinds["A different worst error in every set"]) >= 0:
        fail("claim", "the sentence on daily limits or on a worst error in every set no longer holds")

    # Section 5: missing outcomes, settings, checks
    bound, live = E["bounds"], [E["review"]["quoted"][k] for k in (early, main, "autumn")]
    every = (bound[early]["lower"]["zero"], bound[main]["lower"]["zero"], fall["missing"]["lower"])
    now, before = ([x[key]["worst_pp"] for x in live] for key in ("at_0_ms", "at_5000_ms"))
    rows += [
        ("All shocks", *(count(x["shocks"]) for x in live)),
        ("with an unknown outcome", *(count(x["unknown"]) for x in live)),
        ("worst possible excess", *(n1(v) for v in every)),
        ("Bid and ask both quoted just before", *(count(x["at_0_ms"]["shocks"]) for x in live)),
        ("with an unknown outcome", *(count(x["at_0_ms"]["lost_shocks"]) for x in live)),
        ("worst possible excess", *(n1(v) for v in now)),
    ]
    left = [number(100 * r["quoted"] / r["shocks"], 0) for r in live[2]["by_time_left"]]
    says += [
        f"where it is {signed(every[2][0], 1)} points",
        f"In autumn {number(100 * live[2]['no_quote_before'] / live[2]['unknown'], 0)}% of the unknown shocks had no live bid and ask",
        f"at {signed(now[0][0], 1)} and {signed(now[1][0], 1)} points in the two August samples and {signed(now[2][0], 1)} points in autumn.",
        f"gives {signed(before[0][0], 1)}, {signed(before[1][0], 1)} and {signed(before[2][0], 1)} points.",
        f"include {left[2]}% of the shocks with more than two minutes left in the contract but only {left[0]}% of those in the last minute",
    ]
    if not 0.24 < min(x["unknown"] / x["shocks"] for x in live[1:]) < max(x["unknown"] / x["shocks"] for x in live[1:]) < 0.26:
        fail("claim", "the unknown share is no longer about a quarter in the two larger samples")
    grid = {name: v["grid"] for name, v in E["challenge"]["samples"].items()}
    cell = sum(len(g["rows"]) for g in grid.values())
    size = len(grid[main]["rows"])
    kept = {name: g["summary"]["original"]["all"]["lower_positive"] for name, g in grid.items()}
    futures = E["followup"]["perp"]["checks"]["forward"]["real"][0]
    if min(r[11] for g in grid.values() for r in g["rows"]) <= 0:
        fail("claim", "a setting lost its positive estimate")
    says += [
        f"we repeat the August analysis under {size} combinations of reasonable settings.",
        f"Excess hit rate in percentage points under {size} combinations of settings",
        f"All {count(cell)} estimates are positive",
        f"stay above zero in {kept[main]} of {size} settings for August 14–21, in {kept[early]} for August 8–13, and in {kept['perp']} for the futures detector.",
        f"it does not amount to {count(cell)} separate confirmations.",
        f"the analyses hold {count(shocks[0])} shocks for August 8–13, {count(shocks[1])} for August 14–21 and {count(futures)} for the futures detector.",
        f"the grid of {size} settings",
    ]
    added[count(futures)] = "shocks of the futures detector"
    tests = [{t["name"]: t for t in v} for v in (E["challenge"]["samples"][early]["falsification"]["tests"], E["challenge"]["samples"][main]["falsification"]["tests"], *(E["recorder"][c]["checks"]["tests"] for c in ("venue", "arrival")))]
    verdicts = {name: [t[name]["screen"] for t in tests] for name in ("pre", "minus10", "plus10", "reverse")}
    if verdicts != {"pre": [False] * 4, "reverse": [False] * 4, "minus10": [True, False, True, True], "plus10": [True, False, True, True]}:
        fail("claim", "a verdict of the falsification checks changed")
    ahead = sorted(t["pre"]["pointwise"][0] for t in tests)
    x10, flat = f["x10"]["variants"]["own_any_age"][main]["groups"]["flat"], fall["flat_pretest"]["flat"]
    rr = sorted([f[name]["checks"]["reverse"]["rr"][0] for name in (early, main)] + [fall["last_minute"]["reverse"]["all"]["rr"][0]])
    says += [
        f"by {number(ahead[0], 0)} to {number(ahead[-1], 0)} points more often than at control times.",
        f"is {signed(x10['pre']['pp'][0])} points ({interval(x10['pre']['pp'])}) in the main August sample and {signed(flat['pre']['pp'][0])} points ({interval(flat['pre']['pp'])}) in autumn. If the controls must be flat as well, {signed(x10['matched_pre']['pp'][0])} and {signed(flat['matched_pre']['pp'][0])} points remain.",
        f"a jump is {number(rr[0], 1)} to {number(rr[-1], 1)} times as likely after a quote move as after a control.",
        f"none of 1,999 tries gives an excess above {number(E['rotation']['samples'][main]['contrast']['max'], 1)} points.",
    ]

    # Section 6: the hold on taker orders
    h = E["regimes"]["historical"]
    sixteenth, seventeenth = (next(d for d in E["regimes"]["placebos"]["dates"] if d["date"] == day) for day in ("2026-08-16", "2026-08-17"))
    cut, steep = h["tie_stable"], E["regimes"]["symmetric"]["overlap"]
    ms = lambda v: f"{v:g}"
    fell = lambda v: f"{ms(v['drop_ms'])} ({interval([0, *v['ci_ms']], 0)})"
    both = lambda v: " / ".join(count(i) for i in v)
    width, half = change["250_all-50_all"]["width_ms"], change["250_all-50_all"]["print_half_ms"]
    rows += [
        ("August 14–18, all shocks", both(cut["support"]), *map(ms, cut["medians_ms"]), fell(cut)),
        ("August 14–18, matched", both(h["overlap"]["support"]), *map(ms, h["overlap"]["medians_ms"]), fell(h["overlap"])),
        ("August 8–21, matched", both(august["eligible"]), *map(ms, august["matched"]["medians_ms"]), fell(august["matched"])),
        ("August 8–21", f"{curve['250_all']} / {curve['50_all']}", number(s["250_all"]["width_ms"][0], 0), number(s["50_all"]["width_ms"][0], 0), n0(width)),
        ("August 8–21", f"{trades['250_all']} / {trades['50_all']}", number(s["250_all"]["print_half_ms"][0], 0), number(s["50_all"]["print_half_ms"][0], 0), n0(half)),
        ("August 14–18", f"{trades['250']} / {trades['50']}", number(s["250"]["print_half_ms"][0], 0), number(s["50"]["print_half_ms"][0], 0), n0(change["250-50"]["print_half_ms"])),
    ]
    for hold, dates, name, value in (("50 ms", "August 17–21", "50_all", median[1]), ("150 ms", names[2], "150", median[2]), ("250 ms", "August 8–17", "250_all", median[0])):
        rows.append((hold, dates, value, n0(s[name]["width_ms"]), n0(s[name]["print_half_ms"])))
    moved = E["review"]["moved_clock"]["gaps"]
    cutback, stretch = moved["from_0_within_100"]["250 less 50"], moved["from_0_within_300"]["autumn less 250"]
    gap, trade_gap, peak = autumn["matched"], change["250_all-150"]["print_half_ms"], change["250_all-150"]["print_half_peak_ms"]
    w = {name: number(v["width_ms"][0], 0) for name, v in s.items()}
    t = {name: number(v["print_half_ms"][0], 0) for name, v in s.items()}
    says += [
        f"fell from {ms(cut['medians_ms'][0])} to {ms(cut['medians_ms'][1])} ms, by {ms(cut['drop_ms'])} ms (95% interval {interval([0, *cut['ci_ms']], 0)}).",
        f"The fall is {ms(h['overlap']['drop_ms'])} ms when shocks are matched on time left, size and price, and {ms(august['matched']['drop_ms'])} ms when all of August is used.",
        f"August 17 gives a fall of {ms(steep['drop_ms'])} ms ({interval([0, *steep['ci_ms']], 0)}).",
        f"compares only {sixteenth['overlap']['support'][0]} shocks with {sixteenth['overlap']['support'][1]}.",
        f"({seventeenth['overlap']['support'][0]} and {seventeenth['overlap']['support'][1]} shocks on August 17).",
        f"took {w['250_all']} ms to go from a quarter to three quarters of its three-second value. After it the same stretch took {w['50_all']} ms, which is {number(width[0], 0)} ms less ({interval(width, 0)}).",
        f"fell from {t['250_all']} to {t['50_all']} ms over all of August and from {t['250']} to {t['50']} ms over August 14–18.",
        f"before the cut (solid, {curve['250_all']} shocks) and after it (dashed, {curve['50_all']} shocks).",
        f"still at least {number(cutback['least_ms'], 0)} ms shorter (95% lower limit {number(cutback['lower_ms'], 0)} ms).",
        f"between the August 14–18 medians of {ms(cut['medians_ms'][1])} and {ms(cut['medians_ms'][0])} ms. We recorded that range before scoring. The median was {median[2]} ms.",
        f"the medians use {count(usable[1])}, {count(usable[2])} and {count(usable[0])} shocks, the quote moves {curve['50_all']}, {curve['150']} and {curve['250_all']}, and the trades {trades['50_all']}, {trades['150']} and {trades['250_all']}.",
        f"autumn is still {number(-gap['drop_ms'], 0)} ms slower than August's 250 ms period ({interval([0, -gap['ci_ms'][1], -gap['ci_ms'][0]], 0)}).",
        f"Autumn's quotes take {w['150']} ms to go from a quarter to three quarters of their move, against {w['250_all']} and {w['50_all']} ms in August.",
        f"still takes at least {number(stretch['least_ms'], 0)} ms longer than August's under the 250 ms hold (95% lower limit {number(stretch['lower_ms'], 0)} ms).",
        f"at {t['50_all']}, {t['150']} and {t['250_all']} ms for holds of 50, 150 and 250 ms.",
        f"half of the one-second response ({n0(trade_gap).replace(' (', ' ms, ')}.",
        f"half of the peak response ({n0(peak).replace(' (', ' ms, ')}.",
    ]
    if not (steep["drop_ms"] > 0 > sixteenth["overlap"]["drop_ms"]):
        fail("claim", "August 16 no longer has the opposite sign")
    old, new = (E["order"]["stages"]["months"][name] for name in ("august", "fall"))
    shrink = old["median_lead_ms"] - new["median_lead_ms"]
    soon = [number(max(v["quote_arrives_ms"][1], v["trade_arrives_ms"][1]), 0) for v in (old, new)]
    says += [
        f"typically stamped {number(old['median_lead_ms'], 0)} ms after the quote change. By autumn the gap was {number(new['median_lead_ms'], 0)} ms",
        f"Daily medians run from {number(old['day_range_ms'][0], 0)} to {number(old['day_range_ms'][1], 0)} ms in August and from {number(new['day_range_ms'][0], 0)} to {number(new['day_range_ms'][1], 0)} ms in autumn.",
        f"with daily medians up to {soon[0]} ms in August and {soon[1]} ms in autumn.",
        f"The gray area is August ({number(old['prints'] / 1e6)} million trade reports) and the outline is autumn ({number(new['prints'] / 1e6)} million).",
        f"would give {number(old['either_order_ms'], 0)} and {number(new['either_order_ms'], 0)} ms.",
        f"moved by the full {number(shrink, 0)} ms. If it was the quote's, autumn's median of {median[2]} ms becomes about {number(autumn['raw']['medians_ms'][1] - shrink, 0)} ms on August's terms, still no faster than the {median[0]} ms of August's 250 ms period. If it was the trade's, autumn's trade response moves from {t['150']} to about {number(s['150']['print_half_ms'][0] + shrink, 0)} ms",
        f"shrank here by about {number(shrink, 0)} ms without notice",
    ]
    pool, recent = E["print-pairs"]["pooled"], E["recorder-book"]["fills"]
    pick = {r["trades_moved_s"]: r for r in recent["matches"]}
    first_pct = lambda v: number(100 * v["change_stamped_first"], 1)
    middle = lambda v: number(-v["change_minus_trade_stamp_ms"]["p50"], 0)
    for name, a_key, b_key in (("Nearest match", "nearest", "nearest"), ("One-to-one matches only", "mutual", "one_to_one")):
        u, v = pool["0"][a_key], pick[0][b_key]
        rows.append((name, f"{middle(u)} ({first_pct(u)}%) [{count(u['n'])}]", f"{number(-v['gap_ms'][2], 0)} ({number(v['quote_first_pct'], 1)}%) [{count(v['n'])}]"))
        added.update({count(u["n"]): "matched trade reports, August", count(v["n"]): "matched trade reports, autumn"})
    shifted = lambda v: " and ".join(signed(-i, 0) for i in v)
    rows.append(("Control: reports moved 5 s either way", shifted([pool[i]["nearest"]["change_minus_trade_stamp_ms"]["p50"] for i in ("-5", "5")]), shifted([pick[i]["nearest"]["gap_ms"][2] for i in (-5, 5)])))
    rows.append(("", "August, four days", f"Autumn, {recent['contracts']} contracts"))

    # Section 7: distance and the alarm
    d = E["travel"]
    far = [d["samples"][name] for name in (early, main, "autumn")]
    of = lambda v: f"{share(v)} [{count(v[1])}]"
    fiber, vacuum = number(d["floor_ms"], 1), number(d["vacuum_ms"], 1)
    rows += [
        (f"Within {fiber} ms of a shock (%)", *(of(v["first"]["shocks"]) for v in far)),
        (f"Within {fiber} ms of a control (%)", *(of(v["first"]["controls"]) for v in far)),
        (f"Excess within {fiber} ms", *(n1(v["first"]["pp"]) for v in far)),
        (f"Excess within {vacuum} ms", *(n1(v["vacuum"]["pp"]) for v in far)),
    ]
    for v in far:
        added.update({count(v["first"][name][1]): "known outcomes in the distance check" for name in ("shocks", "controls")})
    quick = [number(v["first"]["pp"][0], 1) for v in far]
    late = [number(v["first"]["moved_pp"][-1][0], 1) for v in far]
    if any(v["first"]["zero_at_ms"] is not None or v["against"]["moved_pp"][i][1] > 0 for v in far for i in (0, -1)):
        fail("claim", "the distance check changed")
    says += [
        f"needs at least {fiber} ms to reach London through optical fiber, or {vacuum} ms at the speed of light in a vacuum.",
        f"The great-circle distance is {number(d['km'], 1)} km, and the refractive index of fiber is taken as {d['index']}.",
        f"{share(far[1]['first']['shocks'])}% of shocks have a matching quote within {fiber} ms, against {share(far[1]['first']['controls'])}% of controls, an excess of {quick[1]} points. The excess is {quick[0]} points in the earlier sample and {quick[2]} points in autumn",
        f"above zero and below August's {quick[1]} points, and it held.",
        f"that come within {fiber} ms of a shock",
        f"After a correction of 200 ms, {late[0]} and {late[1]} points remain in the two August samples and {late[2]} points in autumn",
    ]
    added.update({number(d["km"], 1): "great-circle distance, travel.json", str(d["index"]): "refractive index, travel.json"})
    if not 0 < far[2]["first"]["pp"][1] or not far[2]["first"]["pp"][0] < far[1]["first"]["pp"][0]:
        fail("claim", "the distance prediction no longer holds")
    r = E["recorder-monitor"]
    step, steady, jumps = r["planted_step"], r["planted_constant"], r["floor_steps"]["quotes"]
    caught = dict(zip(step["ms"], step["caught"]))
    blocks = step["blocks"]
    if any(caught[v] != blocks for v in (10, 30, 60)) or any(steady["changed_verdicts"]):
        fail("claim", "the alarm's blind spot or its reach changed")
    says += [
        f"The alarm rings in {r['warned']} of {r['complete']} two-hour blocks, {sum(v['warned'] for v in r['by_day'] if v['day'] < '2026-10-27')} of them in the first ten days. The quote feed had moved most in {r['by_feed']['quotes']} and the Binance feed in {r['by_feed']['bitcoin']}.",
        f"Of the {jumps['over_5ms']} minutes when its floor moved by more than 5 ms, {number(100 * jumps['at_switch'] / jumps['over_5ms'], 0)}% fall on a five-minute boundary, when a new contract starts, although only {number(100 * jumps['switch_minutes'] / jumps['minutes'], 0)}% of all minutes do.",
        f"We use the {blocks} blocks that gave no warning in their first 70 minutes. A delay of 2 ms is caught in {caught[2]} of the {blocks} blocks and a delay of 5 ms in {caught[5]}. Delays of 10, 30 and 60 ms are caught in all {blocks}, typically three minutes later.",
        f"none of the {steady['blocks']} verdicts changes.",
    ]

    # Section 8 and the appendices
    rows += [
        ("Matched controls", "Is the move larger than usual?", f"Yes: +{cents[1]} cents in August, +{cents[2]} cents in autumn", "Why they move together"),
        ("Equal weight per day", "Does one volatile day drive it?", f"No: positive on {positive} of {len(by_day)} days", "Days not sampled"),
        ("Worst-case clock errors", "What shift does the hourly band tolerate?", f"Up to {bears[1]} ms in August, {bears[2]} ms in autumn", "How wrong the clocks were"),
        ("All reasonable settings", "Did one choice make the result?", f"No: {count(cell)} of {count(cell)} estimates are positive", "Choices nobody listed"),
        ("Planted lags", "Would it time a known lag?", f"{float(tick[0][4]):.0f}% within 25 ms, or {float(tick[100][4]):.0f}% with a clock error of 100 ms", "The real lag"),
        ("A second clock", "Does order depend on the clock?", f"Yes: {number(z[0], 0)}% of pairs reverse", "Which clock is closer to the truth"),
        ("Distance", "Could the news arrive in time?", f"Not always: {quick[1]} and {quick[2]} points more than chance are too quick", "Which part of the account is wrong"),
    ]
    settled = E["settlement"]["periods"]
    rows += [(name, *(f"{p['disagree'][key]} of {count(p['contracts'])}" for p in settled)) for name, key in (("Last trade", "0"), ("30-second average", "30"), ("60-second average", "60"))]
    if [min(p["disagree"], key=p["disagree"].get) for p in settled] != ["30", "60"]:
        fail("claim", "the best settlement window changed")
    ep, book, manifest = E["episodes"], E["recorder-book"], E["manifest"]
    for name, key in (("August 8–13", early), ("August 14–21", main), ("August 14–21, futures trades", "perp")):
        u, v = ep["samples"][key]["all"], ep["samples"][key]["second_and_clocks"]
        rows.append((name, signed(u["kept"]["excess_pp"][0]), signed(v["kept"]["excess_pp"][0]), ms(u["kept"]["km_ms"][0]), ms(v["kept"]["km_ms"][0]), str(v["shock"]["intersect"])))
    unstable = [v["minutes"] for v in ep["incidents"]["clocks"]]
    archive, pp = manifest["archive"], pool["0"]["counts"]
    says += [
        f"trade messages stop for {number(sum(v['seconds'] for v in ep['incidents']['second']) / 60, 0)} minutes over four spells while quotes continue. In two other spells, of {unstable[0]} and {unstable[1]} minutes, message delays are unstable.",
        f"The autumn files stop at 23:00 UTC on {book['coverage']['days_without_last_hour']} of {per[2]} days. Another {book['coverage']['other_thin_hours']} hours are nearly empty",
        f"The {fall['outside_contract']} shocks without a recorded contract are dropped",
        "Before the removal the samples hold {}, {} and {} shocks.".format(*(count(ep["samples"][key]["all"]["kept"]["shock"]["drawn"]) for key in (early, main, "perp"))),
        f"rebuilding the full order book of {book['contracts']} autumn contracts from the raw messages gives the recorder's best prices in {count(book['agree'])} of {count(book['states'])} cases.",
        f"matches all {count(sum(v['values'] for v in manifest['independent_rebuild'].values()))} stored values, and a separate program that uses whole-number prices repeats all {count(sum(v['labels'] for g in E['challenge']['samples'].values() for v in g['audit'].values()))} event labels.",
        f"hashes for the {archive['august']['files']} August files and {archive['fall']['files']} autumn files. The autumn files keep {number(archive['fall']['rows_kept'] / 1e6, 0)} million of {number(archive['fall']['source_rows'] / 1e9)} billion source rows.",
        f"On four August days, {count(pp['matched'])} of {number(pp['trades'] / 1e6)} million trade reports have a quote change of the same price and size within a second",
    ]
    added.update({
        "0.1": "cents, the tick after a contract's change: challenge-plan.md, C16",
        "09": "minutes of 20:09 UTC, the time of the autumn plan: challenge-plan.md, C16",
    })
    clean = lambda v: re.sub(r"\s+", " ", v.replace("−", "-")).strip()
    return [tuple(map(clean, row)) for row in rows], [clean(v) for v in says], added


# Rows whose numbers are dates, definitions or section topics. Their numbers must stand in the original report.
TEXT_ROWS = (
    "Hold on taker orders", "Used for", "", "Simulated lead and lag", "Response curve and its 25% to 75% time", "Worst-case clock error in 5 ms steps",
    "Search over every shift within a limit", "Grid of 756 settings", "Sample", "Error in the quote clock", "Hold",
    "Binance price compared with the winner", "Panel B. Matched move with errors up to ±150 ms, in cents",
    "Panel B. Time for the quote to go from 25% to 75% of its three-second move",
)


def main():
    evidence = report.inputs()  # stops if a file differs from the manifest
    tex = (HERE / "paper.tex").read_text()
    bib = (HERE / "references.bib").read_text()
    tex = re.sub(r"(?<!\\)%.*", "", tex)
    front, body = tex[tex.index(r"\title{") : tex.index(r"\begin{document}")], tex[tex.index(r"\begin{document}") :]
    want_rows, want, added = expected(evidence)

    # 1. rows
    found = cells(body)
    for row in want_rows:
        if row not in found:
            fail("row", row)
    rest = [r for r in found if NUMBER.search(" ".join(r)) and r not in want_rows]
    for row in rest:
        if row[0] not in TEXT_ROWS:
            fail("row without a source", row)

    # 2. sentences
    text = prose(body)
    covered = [False] * len(text)
    for v in want:
        v = v.rstrip("\x00")
        places = [m.start() for m in re.finditer(re.escape(v), text)]
        if not places:
            fail("sentence", v)
        for at in places:
            covered[at : at + len(v)] = [True] * len(v)

    # 3. coverage
    first = original(REPORT)
    if first is None:
        sys.exit(f"{REPORT} is in neither the tree nor commit {HISTORY}: run this in a full clone")
    first = first.decode()
    source = re.sub(r"\((?:page|pages) [\d, and]+\)|https?://\S+", " ", first)
    known = numbers(plain(source))
    inside = outside = 0
    for m in list(NUMBER.finditer(text)):
        n = m.group().rstrip(",")
        if covered[m.start()]:
            inside += 1
        else:
            outside += 1
            if n not in known and n not in added:
                fail("number without a source", f"{n} in ...{text[max(0, m.start() - 60) : m.end() + 30]}...")
    for row in rest:
        for n in numbers(" ".join(row)) - known - set(added):
            fail("number without a source", f"{n} in {row}")

    # 4. nothing lost
    drawn = numbers(re.sub(r"\{,\}", ",", (HERE / "figures.py").read_text()))
    here = numbers(text) | numbers(front) | {n for row in found for n in numbers(" ".join(row))}
    lost = sorted(known - here - numbers(bib) - drawn, key=lambda n: float(n.replace(",", "")))
    for n in lost:
        line = next(v for v in plain(re.sub("\n", " ¶ ", source)).split("¶") if n in numbers(v))
        fail("number lost", f"{n} in the report: {line.strip()[:140]}")

    # 5. structure
    labels, refs = re.findall(r"\\label\{([^}]*)\}", body), re.findall(r"\\(?:eq)?ref\{([^}]*)\}", body)
    for v in labels:
        if v.startswith(("fig:", "tab:", "eq:", "prop:")) and v not in refs:
            fail("label never used", v)
    for v in set(refs) - set(labels):
        fail("reference without a label", v)
    cited = {k.strip() for v in re.findall(r"\\cite[pt]?(?:\[[^]]*\])?\{([^}]*)\}", body) for k in v.split(",")}
    entries = set(re.findall(r"@\w+\{(\w+),", bib))
    for v in cited ^ entries:
        fail("citation and entry differ", v)
    for link in re.findall(r"\]\((https?://[^)]*)\)", first):
        address = link.split("#")[0]
        if address not in bib:
            fail("source missing from the references", address)
    for v in AVOID:
        if re.search(rf"\b{v}\b", text, flags=re.I) and v not in ("worth", "noting", "key", "takeaway"):
            fail("word to avoid", v)
    if "---" in tex or "—" in tex:
        fail("punctuation", "an em-dash")
    for path, digest in ORIGINALS.items():
        data = original(path)
        if data is None:
            fail("original missing", path)
        elif sha256(data).hexdigest() != digest:
            fail("original changed", path)

    figures_used = set(re.findall(r"\\includegraphics\{([^}]*)\}", body))
    for v in figures_used ^ {p.stem for p in (HERE / "figures").glob("*.pdf")}:
        fail("figure and file differ", v)
    print(f"{len(want_rows)} table rows and {len(want)} statements rebuilt from the evidence")
    print(f"{inside} numbers in the text stand inside rebuilt statements; {outside} others (dates, thresholds, definitions) stand in the original report or in ADDED")
    print(f"{len(known)} different numbers in the original report, {len(lost)} missing here")
    print(f"{len(figures_used)} figures, {len(found)} table rows, {len(cited)} references, {len(labels)} labels")
    for v in failures:
        print("FAIL", v)
    sys.exit(bool(failures))


if __name__ == "__main__":
    main()
