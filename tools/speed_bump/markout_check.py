"""Exploratory check of the markout feasibility review in reports/market-making-research/.

Reads local PMData trade prints, the signal-lab quote cache and Binance spot aggTrades, and prints
Markdown tables. Writes nothing. Descriptive only: one policy change, equal weight per print unless
stated, and no adjustment for volatility, activity, time of day or composition. Not part of the
Signal & Delay paper. Run from the repository root (about 40 s and 3 GB of memory):

    .venv/bin/python -I -B tools/speed_bump/markout_check.py data/local/speed-bump/raw data/local/signal-lab/archive

Conventions
- Clock: PMData venue stamps. Quote states are the cache's AGREED states, where the reconstructed
  best prices equal the quoted ones; "valid" also requires a two-sided, uncrossed book.
- Trades map to the Up book: a Down print at p becomes Up at 1 - p with its side reversed, as in
  tools/speed_bump/tape.py. s = +1 for an Up buy.
- M = s(m_h - p): gross taker markout in cents, m_h the last valid Up midpoint at or before t + h.
  Every horizon must end before the contract expires (fixed Dec 19 16:30 after Codex's review).
  C = s(p - m0), m0 the last valid midpoint strictly before the baseline time. A = M + C.
- Intervals: 95% percentile bootstrap over whole UTC hours of contract start, 2,000 draws, arms
  resampled independently.
"""

import sys
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.speed_bump.tape import read_agg_trades  # noqa: E402

S = 1_000_000                      # microseconds
H = 3600 * S
DAY = 24 * H
UNIT = 10_000                      # cache prices are in 0.0001 dollar
AGREED = 0
CUT = 1_786_964_400 * S            # 2026-08-17 11:00 UTC: taker delay 250 -> 50 ms
ORIGIN = CUT - 9 * DAY             # 2026-08-08 11:00 UTC
WINDOWS = 13                       # 24 h windows from 11:00 UTC, Aug 8 to Aug 21
SHIFT = 110_000                    # median print-after-candidate-reduction gap, fill-pairing.md
DAYS = range(8, 22)
EXPIRY = 300 * S                   # five-minute contracts; endpoints must fall before it


def load_trades(raw):
    parts = []
    for day in DAYS:
        tr = pd.read_parquet(raw / f"trades-2026-08-{day:02d}.parquet",
                             columns=["market_slug", "timestamp", "event_type", "outcome", "price", "size", "side"])
        if not (tr.event_type.eq("last_trade_price").all() and tr.outcome.isin(["yes", "no"]).all()
                and tr.side.isin(["BUY", "SELL"]).all()):
            raise ValueError(f"Unexpected trade rows on Aug {day}")
        start = tr.market_slug.str.rsplit("-", n=1).str[-1].astype("int64")
        if not tr.market_slug.eq("btc-updown-5m-" + start.astype(str)).all():
            raise ValueError("Unexpected market slug")
        start = start * S
        ts = tr.timestamp.astype("datetime64[us]").astype("int64")
        parts.append(pd.DataFrame({"start": start, "t": ts - start, "yes": tr.outcome.eq("yes").to_numpy(),
                                   "buy": tr.side.eq("BUY").to_numpy(), "price": tr.price.to_numpy(),
                                   "size": tr["size"].to_numpy()}))
    df = pd.concat(parts, ignore_index=True)
    keep = (df.start >= ORIGIN) & (df.start < ORIGIN + WINDOWS * DAY) & (df.t >= 0) & (df.t < 300 * S)
    return df[keep].sort_values(["start", "t"], kind="stable").reset_index(drop=True)


def per_print(trades, cache):
    out = []
    for start, block in trades.groupby("start", sort=True):
        with np.load(cache / f"btc-updown-5m-{start // S}.npz", allow_pickle=False) as z:
            q = z["q"].astype(np.int64)
        ts, bid, ask, code = q.T
        if np.any(np.diff(ts) <= 0):
            raise ValueError("Cache states must have increasing stamps")
        nbad = np.r_[0, np.cumsum(code != AGREED)]   # non-AGREED states among indices below k

        def before(x):
            return np.searchsorted(ts, x, "left") - 1

        def at(x):
            return np.searchsorted(ts, x, "right") - 1

        def valid(i):
            j = i.clip(min=0)
            return (i >= 0) & (code[j] == AGREED) & (bid[j] >= 0) & (ask[j] > bid[j])

        def mid(i):
            j = i.clip(min=0)
            return (bid[j] + ask[j]) / 2

        t = block.t.to_numpy()
        yes = block.yes.to_numpy()
        price = block.price.to_numpy()
        pu = np.rint(np.where(yes, price, 1.0 - price) * UNIT)
        s = np.where(block.buy.to_numpy(), 1, -1) * np.where(yes, 1, -1)
        i0, i110, i250 = before(t), before(t - SHIFT), before(t - 250_000)
        e1, e5 = at(t + S), at(t + 5 * S)
        s1, s5 = at(t - SHIFT + S), at(t - SHIFT + 5 * S)
        # The review's eligibility: an earlier state exists and every state from it to the later one is AGREED.
        clean = (i110 >= 0) & (nbad[i0 + 1] == nbad[i110.clip(min=0)])
        raw_diff = np.abs((bid[i0.clip(min=0)] + ask[i0.clip(min=0)]) - (bid[i110.clip(min=0)] + ask[i110.clip(min=0)]))

        def side_class(i):
            j = i.clip(min=0)
            fits = np.where(s == 1, pu >= ask[j], pu <= bid[j])
            opposite = np.where(s == 1, pu <= bid[j], pu >= ask[j])
            return np.where(valid(i), np.where(fits, 1, np.where(opposite, -1, 0)), -9)

        out.append(pd.DataFrame({
            "start": start, "hour": (start - ORIGIN) // H, "t": t, "s": s, "pu": pu, "yes": yes,
            "size": block["size"].to_numpy(),
            "clean": clean, "changed": clean & (raw_diff > 0), "changed1c": clean & (raw_diff >= 200),
            "same": np.isin(t, ts[code == AGREED]),
            "side250": side_class(i250), "side0": side_class(i0),
            # Every horizon ends before expiry, so no endpoint reuses the last quote of a closed contract.
            "common": clean & valid(i0) & valid(i110) & valid(i250) & valid(e1) & valid(e5) & valid(s1) & valid(s5)
                      & (t + 5 * S < EXPIRY),
            "window_ok": valid(i250) & valid(e1) & (t + S < EXPIRY),
            "M1": s * (mid(e1) - pu) / 100, "Ms1": s * (mid(s1) - pu) / 100,
            "M5": s * (mid(e5) - pu) / 100, "Ms5": s * (mid(s5) - pu) / 100,
            "C0": s * (pu - mid(i0)) / 100, "C110": s * (pu - mid(i110)) / 100,
            "A0": s * (mid(e1) - mid(i0)) / 100, "A110": s * (mid(e1) - mid(i110)) / 100,
        }))
    df = pd.concat(out, ignore_index=True)
    df["window"] = (df.hour // 24).astype(np.int8)
    df["arm"] = (df.start >= CUT).astype(np.int8)
    for col, kind in (("hour", np.int16), ("s", np.int8), ("pu", np.int32), ("side250", np.int8), ("side0", np.int8)):
        df[col] = df[col].astype(kind)
    return df


def boot(frame, value, label, weight=None, n=2000):
    """Ratio of sums over contract-start hours, with whole hours resampled."""
    w = frame[weight] if weight else pd.Series(1.0, index=frame.index)
    g = pd.DataFrame({"hour": frame.hour, "num": frame[value] * w, "den": w}).groupby("hour")[["num", "den"]].sum()
    rng = np.random.default_rng(zlib.crc32(label.encode()))
    idx = rng.integers(0, len(g), size=(n, len(g)))
    num, den = g.num.to_numpy(), g.den.to_numpy()
    return num.sum() / den.sum(), num[idx].sum(1) / den[idx].sum(1)


def fmt(est, draws, digits=3):
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return f"{est:+.{digits}f} [{lo:+.{digits}f}, {hi:+.{digits}f}]"


def pct(x, n):
    return f"{x:,} ({100 * x / n:.2f}%)"


def reproduce(df):
    near = df[(df.start >= CUT - DAY) & (df.start < CUT + DAY)]
    print("\n## 1. Feasibility table (review's definitions)\n")
    print("| Arm | Markets | In-window prints | Eligible | Different | At least 1¢ apart | Same stamp as an AGREED state |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for name, sub in (("Before · 250 ms", near[near.arm == 0]), ("After · 50 ms", near[near.arm == 1]), ("Both", near)):
        n = int(sub.clean.sum())
        print(f"| {name} | {sub.start.nunique()} | {len(sub):,} | {n:,} | {pct(int(sub.changed.sum()), n)} | "
              f"{pct(int(sub.changed1c.sum()), n)} | {pct(int(sub.same.sum()), len(sub))} |")
    per = near.groupby(["arm", "start"])[["changed", "clean"]].sum()
    per = per[per.clean > 0]
    share = (per.changed / per.clean).groupby(level=0).mean()
    print(f"\nEqual weight per contract: {100 * share[0]:.2f}% before, {100 * share[1]:.2f}% after.")
    key = near.assign(both=near.yes).groupby(["start", "t", "pu", "size"]).both.agg(["min", "max"])
    mirrored = int((key['min'] != key['max']).sum())
    print(f"Prints on both tokens with the same stamp, Up price and size: {mirrored} of {len(key):,} groups.")
    return near


def side_table(near):
    print("\n## 2. Does `side` mark the taker? (±24 h)\n")
    print("| Reference book | Arm | Prints | Side fits the touch | Opposite touch | Inside |")
    print("|---|---|---:|---:|---:|---:|")
    for col, label in (("side250", "Strictly before t − 250 ms"), ("side0", "Strictly before t")):
        for arm, name in ((0, "Before"), (1, "After"), (None, "Both")):
            sub = near[col][(near[col] != -9) & ((near.arm == arm) if arm is not None else True)]
            n = len(sub)
            print(f"| {label} | {name} | {n:,} | {100 * (sub == 1).mean():.2f}% | {100 * (sub == -1).mean():.2f}% | {100 * (sub == 0).mean():.2f}% |")


def window_table(near):
    common = near[near.common]
    print("\n## 3. ±24 h around Aug 17, 11:00 UTC (cents per print)\n")
    print(f"Common sample: {int((common.arm == 0).sum()):,} prints before and {int((common.arm == 1).sum()):,} after.\n")
    print("| Sample | Statistic | Before (250 ms) | After (50 ms) | After − before |")
    print("|---|---|---:|---:|---:|")
    rows = (("M1", "M, 1 s", None), ("Ms1", f"M, 1 s, anchor {SHIFT // 1000} ms earlier", None),
            ("M5", "M, 5 s", None), ("Ms5", f"M, 5 s, anchor {SHIFT // 1000} ms earlier", None),
            ("M1", "M, 1 s, size-weighted", "size"),
            ("C0", "C, m0 strictly before t", None), ("C110", f"C, m0 strictly before t − {SHIFT // 1000} ms", None))
    for sample, frame in (("All", common), ("Side fits book at t − 250 ms", common[common.side250 == 1])):
        for col, label, weight in rows:
            if sample != "All" and col.startswith("C"):
                continue
            b = boot(frame[frame.arm == 0], col, f"{sample}|{label}|0", weight)
            a = boot(frame[frame.arm == 1], col, f"{sample}|{label}|1", weight)
            print(f"| {sample} | {label} | {fmt(*b)} | {fmt(*a)} | {fmt(a[0] - b[0], a[1] - b[1])} |")
    # M = A - C at 1 s for both baselines, with A and C computed separately from the midpoints.
    if not (np.allclose(common.A0 - common.C0, common.M1) and np.allclose(common.A110 - common.C110, common.M1)):
        raise AssertionError("M = A - C failed")
    print("\nM = A − C holds on every common-sample print for both baselines (h = 1 s).")


def btc_windows(raw):
    times, prices = [], []
    for day in DAYS:
        t, p = read_agg_trades(raw / f"BTCUSDT-aggTrades-2026-08-{day:02d}.zip", f"2026-08-{day:02d}")
        times.append(t)
        prices.append(p)
    t, p = np.concatenate(times), np.concatenate(prices)
    order = np.argsort(t, kind="stable")
    t, p = t[order], p[order]
    grid = ORIGIN + np.arange(WINDOWS * 86_400 + 1) * S
    idx = np.searchsorted(t, grid, "right") - 1
    if idx.min() < 0:
        raise ValueError("No Binance trade before the first window")
    r = np.diff(np.log(p[idx]))
    rv = [100 * np.sqrt((r[k * 86_400:(k + 1) * 86_400] ** 2).sum()) for k in range(WINDOWS)]
    counts = [int(np.searchsorted(t, ORIGIN + (k + 1) * DAY) - np.searchsorted(t, ORIGIN + k * DAY)) for k in range(WINDOWS)]
    return rv, counts


def placebo(df, rv, counts):
    ok = df[df.window_ok]
    fit = ok[ok.side250 == 1]
    print("\n## 4. Every 24 h window from 11:00 UTC (M at 1 s, cents per print)\n")
    print("| Window from 11:00 UTC | Prints | M, all | M, side fits | BTC realized vol. (1 s returns) | Binance trades |")
    print("|---|---:|---:|---:|---:|---:|")
    res = {}
    for k in range(WINDOWS):
        a = boot(ok[ok.window == k], "M1", f"window|all|{k}")
        f = boot(fit[fit.window == k], "M1", f"window|fit|{k}")
        res[k] = (a, f)
        tag = " · after the cut" if k == 9 else ""
        print(f"| Aug {8 + k} → {9 + k}{tag} | {int((ok.window == k).sum()):,} | {fmt(*a)} | {fmt(*f)} | {rv[k]:.2f}% | {counts[k]:,} |")
    print("\n| Cutoff, 11:00 UTC | Change, all | Change, side fits |")
    print("|---|---:|---:|")
    changes = {}
    for k in range(1, WINDOWS):
        (a1, f1), (a0, f0) = res[k], res[k - 1]
        da = (a1[0] - a0[0], a1[1] - a0[1])
        dfit = (f1[0] - f0[0], f1[1] - f0[1])
        changes[8 + k] = (da[0], dfit[0])
        tag = " · taker delay 250 → 50 ms" if 8 + k == 17 else ""
        print(f"| Aug {8 + k}{tag} | {fmt(*da)} | {fmt(*dfit)} |")
    others = [v for day, v in changes.items() if day != 17]
    print(f"\nLargest other change: {max(abs(a) for a, _ in others):.3f} (all), {max(abs(f) for _, f in others):.3f} (side fits).")


def main():
    raw, cache = Path(sys.argv[1]), Path(sys.argv[2])
    df = per_print(load_trades(raw), cache)
    near = reproduce(df)
    side_table(near)
    window_table(near)
    placebo(df, *btc_windows(raw))
    coverage(df, cache)


UNVERIFIED, MISMATCH, INVALID, SILENT = 1, 2, 3, 4     # tools/signal_lab/archive.py codes
CLASSES = ("Verified two-sided", "One-sided: no ask", "One-sided: no bid", "Silent (> 2 s without book messages)",
           "Unverified after a feed gap", "Reconstruction mismatch", "Other invalid")


def coverage(df, cache):
    """What fills the scheduled time without a verified two-sided book, and does it select prints?"""
    late = np.zeros((WINDOWS, 5))                    # verified two-sided seconds by window and minute
    by_class, minute_two = {}, np.zeros((2, 5))
    onesided, decided = np.zeros((2, 2)), np.zeros((2, 2))
    cells = {}
    for k in range(WINDOWS * 288):
        start = ORIGIN + 300 * S * k
        window = k // 288
        with np.load(cache / f"btc-updown-5m-{start // S}.npz", allow_pickle=False) as z:
            ts, b, a, code = z["q"].astype(np.int64).T
        edges = np.minimum(np.r_[ts, EXPIRY], EXPIRY).clip(min=0)
        part = np.stack([np.clip(np.minimum(edges[1:], (m + 1) * 60 * S) - np.maximum(edges[:-1], m * 60 * S), 0, None)
                         for m in range(5)]) / S     # seconds of each state in each contract minute
        ok = code == AGREED
        late[window] += part[:, ok].sum(1)
        if window not in (8, 9):                     # the 24 h on each side of the cut
            continue
        arm = window - 8
        no_bid, no_ask = b <= 0, (a < 0) | (a >= UNIT)
        bid_only, ask_only = (code == INVALID) & no_ask & ~no_bid, (code == INVALID) & no_bid & ~no_ask
        cls = np.select([ok, bid_only, ask_only, code == SILENT, code == UNVERIFIED, code == MISMATCH],
                        CLASSES[:6], CLASSES[6])
        total = part.sum(0)
        for c in np.unique(cls):
            by_class[(arm, c)] = by_class.get((arm, c), 0.0) + total[cls == c].sum()
        minute_two[arm] += part[:, ok].sum(1)
        for j, (mask, at_bound) in enumerate(((bid_only, b >= 0.95 * UNIT), (ask_only, a < 0.05 * UNIT))):
            onesided[arm, j] += total[mask].sum()
            decided[arm, j] += total[mask & at_bound].sum()
        bucket = np.digitize((b + a) / 2 / UNIT, [0.1, 0.3, 0.7, 0.9])
        for m in range(5):
            for q in range(5):
                sel = ok & (bucket == q)
                w = part[m, sel]
                if w.sum() > 0:
                    cell = cells.setdefault((arm, m, q), [0.0, 0.0])
                    cell[0] += w.sum()
                    cell[1] += (w * (a - b)[sel]).sum() / 100

    scheduled = 288 * 300
    print("\n## 5. What fills the time without a verified two-sided book? (±24 h)\n")
    print("| Cache state | Before | After |")
    print("|---|---:|---:|")
    for c in CLASSES:
        print(f"| {c} | {100 * by_class.get((0, c), 0) / scheduled:.2f}% | {100 * by_class.get((1, c), 0) / scheduled:.2f}% |")
    share = decided.sum(1) / onesided.sum(1)
    print(f"\nOne-sided time with the remaining quote at a decided price (bid ≥ 0.95 or ask < 0.05): "
          f"{100 * share[0]:.1f}% before, {100 * share[1]:.1f}% after.")
    print("\n| Contract minute | Two-sided before | Two-sided after |")
    print("|---|---:|---:|")
    for m in range(5):
        print(f"| {m} | {100 * minute_two[0, m] / (288 * 60):.1f}% | {100 * minute_two[1, m] / (288 * 60):.1f}% |")
    print("\n| Window from 11:00 UTC | Minute 3 two-sided | Minute 4 two-sided | Minutes 3–4 |")
    print("|---|---:|---:|---:|")
    pct_late = 100 * late / (288 * 60)
    for k in range(WINDOWS):
        tag = " · after the cut" if k == 9 else ""
        print(f"| Aug {8 + k} → {9 + k}{tag} | {pct_late[k, 3]:.1f}% | {pct_late[k, 4]:.1f}% | {pct_late[k, 3:].mean():.1f}% |")

    sp = pd.DataFrame([(arm, m, q, s, x) for (arm, m, q), (s, x) in cells.items()],
                      columns=["arm", "minute", "bucket", "sec", "cents"]).set_index(["arm", "minute", "bucket"])
    rawm = [sp.loc[arm].cents.sum() / sp.loc[arm].sec.sum() for arm in (0, 1)]
    both = sp.unstack("arm").dropna()
    line = [f"raw {rawm[0]:.3f} → {rawm[1]:.3f} ({rawm[1] - rawm[0]:+.3f})"]
    for base, name in ((0, "before's"), (1, "after's")):
        w = both[("sec", base)]
        std = [(both[("cents", arm)] / both[("sec", arm)] * w).sum() / w.sum() for arm in (0, 1)]
        line.append(f"{name} minute × midpoint mix {std[0]:.3f} → {std[1]:.3f} ({std[1] - std[0]:+.3f})")
    print("\nTime-weighted quoted spread on verified two-sided time, cents: " + "; ".join(line) + ".")

    near = df[(df.start >= CUT - DAY) & (df.start < CUT + DAY)].assign(minute=lambda x: x.t // (60 * S))
    ok = near[near.window_ok]
    print("\n| Contract minute | Prints before / after | Eligible before / after | M, 1 s, before | M, 1 s, after |")
    print("|---|---:|---:|---:|---:|")
    for m in range(5):
        sub, use = near[near.minute == m], ok[ok.minute == m]
        n = [int((sub.arm == arm).sum()) for arm in (0, 1)]
        e = [100 * sub.window_ok[sub.arm == arm].mean() for arm in (0, 1)]
        mm = [use.M1[use.arm == arm].mean() for arm in (0, 1)]
        print(f"| {m} | {n[0]:,} / {n[1]:,} | {e[0]:.1f}% / {e[1]:.1f}% | {mm[0]:+.3f} | {mm[1]:+.3f} |")
    early = ok[ok.minute <= 2].groupby("arm").M1.mean()
    cell, mix = ok.groupby(["arm", "minute"]).M1.mean(), ok.groupby(["arm", "minute"]).size()
    std = []
    for base in (0, 1):
        w = mix.loc[base] / mix.loc[base].sum()
        std.append((cell.loc[1] * w).sum() - (cell.loc[0] * w).sum())
    print(f"\nChange in M at 1 s: minutes 0–2 only {early[1] - early[0]:+.3f}; "
          f"with the before mix of minutes {std[0]:+.3f}; with the after mix {std[1]:+.3f}.")


if __name__ == "__main__":
    main()
