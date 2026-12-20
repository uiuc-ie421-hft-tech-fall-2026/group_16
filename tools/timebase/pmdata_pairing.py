"""Precision checks for C5's trade-to-book-change pairing: task C8 in COORDINATION.md.

C5 paired each trade with a book change in the same market and price level that shrank the level by exactly
the trade's size, nearest in stamp within 1 s (pmdata_checks.fills). Nothing in the archive says whether a
shrink was a fill or a cancellation, so this asks how often such a match could arise by chance:
- candidates per trade, and how often two trades choose the same change;
- one-to-one pairs: a trade with a single candidate that no other trade also has;
- whether the chosen change sits on the side of the book the trade should hit;
- shifted controls: every trade's stamp moved by a few seconds, where no change can be its own fill.

The method was recorded before scoring in reports/timebase/pmdata-aug2026/fill-pairing.md.

    .venv/bin/python -I tools/timebase/pmdata_pairing.py --raw data/local/speed-bump/raw \\
        --out reports/timebase/pmdata-aug2026/fill-pairing.json

It leaves trade-gap.json, summary.json and edges.json alone.

Clock basis: stamp gaps are Polymarket stamp minus Polymarket stamp. Receipt gaps are PMData receipt minus
PMData receipt. Neither is a latency.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.timebase.pmdata_checks import DAY, GAP_DAYS, MINUTE, day_us, fills, frame, spread  # noqa: E402

SHIFTS_S = (-10, -5, -3, -2, 2, 3, 5, 10)
WINDOW_MS = 1000
BIN_MS = 10
EDGES_MS = np.arange(-WINDOW_MS, WINDOW_MS + BIN_MS, BIN_MS)
C5 = {"stamp_gap_p50_ms": -95.0, "receipt_gap_p50_ms": 103.41}   # trade-gap.json, known before C8
TOLERANCE_MS = 10.0
BOUND_LIMIT = .25


class Day:
    """One day's level shrinks, sorted by (market, level, stamp), and its trades on the same keys.

    Shrinks are computed as in fills: each change is compared with the previous change at the same market,
    side and level, ordered by stamp and then receipt. Stable sorts keep fills' tie order."""

    def __init__(self, changes, trades, max_shift_us=0):
        cats = changes["market_slug"].cat.categories
        code = changes["market_slug"].cat.codes.to_numpy().astype(np.int64)
        side = changes["pc_side"].cat.codes.to_numpy().astype(np.int64)
        ask = (changes["pc_side"].astype(str) == "SELL").to_numpy()
        level = np.rint(changes["pc_price"].to_numpy() * 10_000).astype(np.int64)
        stamp, recv = changes["timestamp"].to_numpy(), changes["local_timestamp"].to_numpy()
        size = changes["pc_size"].to_numpy()
        order = np.lexsort((recv, stamp, level, side, code))
        code, side, ask, level, stamp, recv, size = (a[order] for a in (code, side, ask, level, stamp, recv, size))
        same = np.r_[False, (code[1:] == code[:-1]) & (side[1:] == side[:-1]) & (level[1:] == level[:-1])]
        drop = np.where(same, np.r_[np.nan, size[:-1]] - size, np.nan)
        keep = drop > 0
        group = code[keep] * 10_001 + level[keep]
        o = np.lexsort((stamp[keep], group))
        self.c = {"group": group[o], "stamp": stamp[keep][o], "recv": recv[keep][o], "drop": drop[keep][o],
                  "ask": ask[keep][o]}

        tcode = cats.get_indexer(trades["market_slug"].astype(str))
        ok = tcode >= 0
        price = trades["price"].to_numpy()[ok]
        yes = trades["outcome"].astype(str).to_numpy()[ok] == "yes"
        self.t = {"group": tcode[ok].astype(np.int64) * 10_001 +
                           np.rint(np.where(yes, price, 1 - price) * 10_000).astype(np.int64),
                  "stamp": trades["timestamp"].to_numpy()[ok], "recv": trades["local_timestamp"].to_numpy()[ok],
                  "size": trades["size"].to_numpy()[ok], "yes": yes,
                  "buy": trades["side"].astype(str).to_numpy()[ok] == "BUY"}

        w = WINDOW_MS * 1000
        if not len(self.c["stamp"]) or not len(self.t["stamp"]):
            self.base, self.kc = 0, np.zeros(0, np.int64)
            return
        self.base = min(int(self.c["stamp"].min()), int(self.t["stamp"].min())) - max_shift_us - w - 1
        top = max(int(self.c["stamp"].max()), int(self.t["stamp"].max())) + max_shift_us + w - self.base
        if top >= 1 << 37 or max(int(self.c["group"].max()), int(self.t["group"].max())) >= 1 << 25:
            raise ValueError("keys would overflow: too long a file or too many markets")
        self.kc = (self.c["group"] << 37) + (self.c["stamp"] - self.base)

    @property
    def trades(self):
        return len(self.t["stamp"])


def candidates(d, shift_us=0):
    """Every (trade, change) pair in the same market and level where the change shrank the level by exactly
    the trade's size and is stamped within the window of the trade's stamp moved by shift_us.

    Ordered by trade and then by change key, as in fills. Returns trade indices, change indices and the
    change's stamp minus the moved trade stamp, in microseconds."""
    if not d.trades or not len(d.kc):
        empty = np.zeros(0, np.int64)
        return empty, empty, empty
    w = WINDOW_MS * 1000
    kt = (d.t["group"] << 37) + (d.t["stamp"] + shift_us - d.base)
    lo, hi = np.searchsorted(d.kc, kt - w, "left"), np.searchsorted(d.kc, kt + w, "right")
    n = hi - lo
    ti = np.repeat(np.arange(len(kt)), n)
    ci = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n) + np.repeat(lo, n)
    match = np.abs(d.c["drop"][ci] - d.t["size"][ti]) < 1e-6
    ti, ci = ti[match], ci[match]
    return ti, ci, d.c["stamp"][ci] - (d.t["stamp"][ti] + shift_us)


def nearest(ti, ci, gap):
    """For each trade, the candidate nearest in stamp. Ties keep the earlier change key, as in fills."""
    o = np.lexsort((np.abs(gap), ti))
    ti, ci, gap = ti[o], ci[o], gap[o]
    first = np.r_[True, ti[1:] != ti[:-1]] if len(ti) else np.zeros(0, bool)
    return ti[first], ci[first], gap[first]


def score(d, shift_us=0):
    """The chosen pairs and their labels: shared change, one-to-one, expected side of the book."""
    ti_all, ci_all, gap_all = candidates(d, shift_us)
    per_trade = np.bincount(ti_all, minlength=d.trades)
    per_change = np.bincount(ci_all, minlength=len(d.kc))
    ti, ci, gap = nearest(ti_all, ci_all, gap_all)
    chosen_by = np.bincount(ci, minlength=len(d.kc))
    yes, buy = d.t["yes"][ti], d.t["buy"][ti]
    # Yes book: a yes buy or a no sell takes the ask side; a yes sell or a no buy takes the bid side.
    return {"trades": d.trades, "per_trade": per_trade, "gap_ms": gap / 1000.0,
            "receipt_ms": (d.t["recv"][ti] - d.c["recv"][ci]) / 1000.0,
            "shared": chosen_by[ci] > 1, "one": (per_trade[ti] == 1) & (per_change[ci] == 1),
            "right_side": d.c["ask"][ci] == (yes == buy), "yes": yes, "buy": buy}


def merge(parts):
    keys = ("gap_ms", "receipt_ms", "shared", "one", "right_side", "yes", "buy")
    out = {k: np.concatenate([p[k] for p in parts]) for k in keys}
    out["trades"] = sum(p["trades"] for p in parts)
    out["per_trade"] = np.concatenate([p["per_trade"] for p in parts])
    return out


def histogram(gap_ms):
    return np.histogram(gap_ms, bins=EDGES_MS)[0].astype(float)


def binned_median(counts):
    """Median of a histogram over EDGES_MS, interpolated inside its bin."""
    total = counts.sum()
    if total <= 0:
        return None
    cum = np.cumsum(counts)
    k = int(np.searchsorted(cum, total / 2))
    before = cum[k - 1] if k else 0.0
    return round(float(EDGES_MS[k] + (total / 2 - before) / counts[k] * BIN_MS), 1)


def subset(s, mask, n_trades):
    return {"pairs": int(mask.sum()), "share_of_trades": round(float(mask.sum()) / n_trades, 4),
            "stamp_gap_ms": spread(s["gap_ms"][mask], (5, 25, 50, 75, 95)),
            "receipt_gap_ms": spread(s["receipt_ms"][mask], (5, 25, 50, 75, 95))}


def side_table(s):
    out = {}
    for yes in (True, False):
        for buy in (True, False):
            m = (s["yes"] == yes) & (s["buy"] == buy)
            out[f"{'yes' if yes else 'no'} {'buy' if buy else 'sell'}"] = {
                "pairs": int(m.sum()),
                "expected_side": round(float(s["right_side"][m].mean()), 4) if m.any() else None}
    out["all"] = {"pairs": len(s["right_side"]),
                  "expected_side": round(float(s["right_side"].mean()), 4) if len(s["right_side"]) else None}
    return out


def load(raw, day, guard_min=15):
    t0 = day_us(day)
    lo, hi = t0 + guard_min * MINUTE, t0 + DAY - guard_min * MINUTE
    cols = ["market_slug", "timestamp", "local_timestamp"]
    changes = frame(raw / f"l2-{day}.parquet", cols + ["pc_price", "pc_size", "pc_side"], "price_change")
    trades = frame(raw / f"trades-{day}.parquet", cols + ["outcome", "price", "size", "side"])
    return (changes[changes["local_timestamp"].between(lo, hi - 1)].reset_index(drop=True),
            trades[trades["local_timestamp"].between(lo, hi - 1)].reset_index(drop=True))


def run(raw, days=GAP_DAYS, shifts_s=SHIFTS_S):
    max_shift = max(abs(s) for s in shifts_s) * 1_000_000
    real, shifted, by_day, reproduced = [], {s: [] for s in shifts_s}, {}, True
    for day in days:
        changes, trades = load(raw, day)
        d = Day(changes, trades, max_shift)
        s = score(d)
        n, stamp_gap, receipt_gap = fills(changes, trades)     # C5's own function, for the check
        same = (n == s["trades"] and np.array_equal(stamp_gap, s["gap_ms"])
                and np.array_equal(receipt_gap, s["receipt_ms"]))
        reproduced &= bool(same)
        real.append(s)
        chance = []
        for k in shifts_s:
            sh = score(d, k * 1_000_000)
            shifted[k].append(sh)
            chance.append(len(sh["gap_ms"]) / sh["trades"])
        one = s["one"]
        by_day[day] = {"trades": s["trades"], "reproduces_c5": bool(same),
                       "paired_share": round(len(s["gap_ms"]) / s["trades"], 4),
                       "chance_share": round(float(np.mean(chance)), 4),
                       "one_to_one_share": round(float(one.sum()) / s["trades"], 4),
                       "one_to_one_stamp_gap_p50_ms": round(float(np.median(s["gap_ms"][one])), 1) if one.any() else None}
        print(day, by_day[day], flush=True)
        del changes, trades, d
    return real, shifted, by_day, reproduced


def summarize(real, shifted, by_day, reproduced, days=GAP_DAYS, shifts_s=SHIFTS_S):
    r = merge(real)
    n = r["trades"]
    strict = r["one"] & r["right_side"]
    sh = {k: merge(v) for k, v in shifted.items()}

    def share(mask_or_len, trades):
        count = mask_or_len if isinstance(mask_or_len, int) else int(mask_or_len.sum())
        return count / trades

    real_rates = {"all": len(r["gap_ms"]) / n, "one_to_one": share(r["one"], n), "strict": share(strict, n),
                  "expected_side": share(r["right_side"], n)}
    shift_rows, chance = {}, {k: [] for k in real_rates}
    for k in shifts_s:
        s = sh[k]
        rates = {"all": len(s["gap_ms"]) / s["trades"], "one_to_one": share(s["one"], s["trades"]),
                 "strict": share(s["one"] & s["right_side"], s["trades"]),
                 "expected_side": share(s["right_side"], s["trades"])}
        for key, v in rates.items():
            chance[key].append(v)
        shift_rows[f"{k:+d}"] = {f"{key}_share": round(v, 4) for key, v in rates.items()} | {
            "stamp_gap_ms": spread(s["gap_ms"], (5, 50, 95)),
            "expected_side_of_pairs": round(float(s["right_side"].mean()), 4) if len(s["right_side"]) else None}
    chance_mean = {k: float(np.mean(v)) for k, v in chance.items()}
    benchmark = {k: round(chance_mean[k] / real_rates[k], 4) if real_rates[k] else None for k in real_rates}

    h_real = histogram(r["gap_ms"])
    h_chance = np.mean([histogram(sh[k]["gap_ms"]) for k in shifts_s], axis=0)
    excess = np.clip(h_real - h_chance, 0, None)
    core = (EDGES_MS[:-1] >= -300) & (EDGES_MS[1:] <= 0)

    one_med = float(np.median(r["gap_ms"][r["one"]])) if r["one"].any() else None
    one_rec = float(np.median(r["receipt_ms"][r["one"]])) if r["one"].any() else None
    excess_med = binned_median(excess)
    stand = (one_med is not None and abs(one_med - C5["stamp_gap_p50_ms"]) <= TOLERANCE_MS
             and abs(one_rec - C5["receipt_gap_p50_ms"]) <= TOLERANCE_MS
             and excess_med is not None and abs(excess_med - C5["stamp_gap_p50_ms"]) <= TOLERANCE_MS)
    approximate = benchmark["all"] is not None and benchmark["all"] > BOUND_LIMIT

    per_trade = r["per_trade"]
    return {
        "method": "reports/timebase/pmdata-aug2026/fill-pairing.md (recorded before scoring)",
        "days": list(days), "guard_minutes": 15, "window_ms": WINDOW_MS, "shifts_s": list(shifts_s),
        "c5_check": {"trades": n, "paired": len(r["gap_ms"]), "paired_share": round(real_rates["all"], 4),
                     "stamp_gap_p50_ms": float(np.median(r["gap_ms"])),
                     "receipt_gap_p50_ms": round(float(np.median(r["receipt_ms"])), 3),
                     "identical_to_fills_every_day": reproduced},
        "candidates_per_trade": {"none": round(float((per_trade == 0).mean()), 4),
                                 "one": round(float((per_trade == 1).mean()), 4),
                                 "two": round(float((per_trade == 2).mean()), 4),
                                 "three_or_more": round(float((per_trade >= 3).mean()), 4)},
        "reuse": {"paired_trades_whose_change_another_trade_chose": round(float(r["shared"].mean()), 4)},
        "pairs": {"all": subset(r, np.ones(len(r["gap_ms"]), bool), n),
                  "expected_side": subset(r, r["right_side"], n),
                  "one_to_one": subset(r, r["one"], n),
                  "strict": subset(r, strict, n)},
        "book_side": {"real": side_table(r),
                      "shifted_pooled": side_table(merge([p for k in shifts_s for p in shifted[k]]))},
        "shifted": shift_rows,
        "chance": {"mean_share_over_shifts": {k: round(v, 4) for k, v in chance_mean.items()},
                   "real_share": {k: round(v, 4) for k, v in real_rates.items()},
                   "contamination_benchmark": benchmark,
                   "note": "shifted share / observed share. A benchmark, not a bound (R18): book activity clusters "
                           "around trades and the price can move away after a shift, so chance hits can be more "
                           "frequent at the true time; a true candidate can also turn a chance unique pair into a "
                           "non-unique one. Shifts can also leave a five-minute market's life."},
        "excess": {"bin_ms": BIN_MS, "real_pairs": len(r["gap_ms"]), "chance_pairs": round(float(h_chance.sum()), 1),
                   "real_binned_median_ms": binned_median(h_real), "excess_median_ms": excess_med,
                   "excess_share_in_-300_to_0_ms": round(float(excess[core].sum() / excess.sum()), 4)
                   if excess.sum() else None},
        "reading": {"figures_stand": bool(stand), "call_pairing_approximate": bool(approximate),
                    "one_to_one_stamp_gap_p50_ms": one_med,
                    "one_to_one_receipt_gap_p50_ms": round(one_rec, 3) if one_rec is not None else None,
                    "rule": f"figures stand if the one-to-one medians and the excess median are within "
                            f"{TOLERANCE_MS:g} ms of C5's; call the pairing approximate if the contamination benchmark "
                            f"exceeds {BOUND_LIMIT:.0%}; never call the matched change the trade's own fill"},
        "by_day": by_day,
        "clock_basis": "stamp gaps: Polymarket stamp minus Polymarket stamp; receipt gaps: PMData receipt minus "
                       "PMData receipt. Neither is a latency.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--raw", type=Path, required=True, help="folder with l2-DAY and trades-DAY parquet files")
    parser.add_argument("--out", type=Path, required=True, help="JSON file to write")
    parser.add_argument("--days", nargs="*", default=list(GAP_DAYS))
    args = parser.parse_args(argv)
    if args.out.exists():
        raise SystemExit(f"{args.out} exists; move it away first")
    real, shifted, by_day, reproduced = run(args.raw, tuple(args.days))
    out = summarize(real, shifted, by_day, reproduced, tuple(args.days))
    args.out.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: out[k] for k in ("c5_check", "chance", "excess", "reading")}, indent=1))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
