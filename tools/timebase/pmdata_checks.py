"""Follow-up checks on the PMData archive: tasks C4 and C5 in COORDINATION.md.

trade-gap  The trade floor sits about 2.7 ms above the price-change floor. Three possible causes:
           - the floor estimate itself, since a minute holds about 200 trades against 16,000 price changes;
           - trades carrying an earlier stamp;
           - trade messages arriving later.
           Three checks tell these apart:
           - floors re-estimated at matched message counts;
           - several quantiles, not only the 1% floor;
           - each trade paired with the book change it caused: the change at the trade's price level that
             shrinks the level by exactly the trade's size.
edges      Locates the low-throughput stretches to the second. For each stretch it records what still came
           through and when trades resumed. It also scans the minutes around each midnight, which pmdata.py
           leaves out.

    .venv/bin/python -I tools/timebase/pmdata_checks.py trade-gap
    .venv/bin/python -I tools/timebase/pmdata_checks.py edges

Writes trade-gap.json and edges.json beside pmdata.py's summary.json, which it leaves alone.

Clock basis: every quantity here is either PMData receipt minus a Polymarket stamp, or the difference
between two PMData receipts. Neither is a latency.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

SECOND = 1_000_000                       # archive stamps are microseconds
MINUTE = 60 * SECOND
DAY = 1440 * MINUTE
QUANTILES = (.01, .05, .10, .25, .50)
GAP_DAYS = ("2026-08-09", "2026-08-12", "2026-08-16", "2026-08-20")   # away from the archive's episodes
EDGE_DAYS = ("2026-08-13", "2026-08-19")
OFFSETS_MS = tuple(range(-5, 6))
DICTIONARY = ("market_slug", "event_type", "pc_side", "outcome", "side")
FILL_BINS_MS = (-1000, -300, -200, -150, -100, -60, -40, -20, -2, 2, 20, 100, 1000)


def day_us(day):
    return int(pd.Timestamp(day, tz="UTC").value // 1000)


def utc(us):
    return pd.Timestamp(int(us) * 1000, tz="UTC").strftime("%Y-%m-%d %H:%M:%S")


def frame(path, columns, kind=None):
    """Rows of one archive file that carry every stamp asked for; stamps as int64 microseconds."""
    table = pq.read_table(path, columns=columns, filters=[("event_type", "=", kind)] if kind else None,
                          read_dictionary=[c for c in columns if c in DICTIONARY])
    d = table.to_pandas()
    stamps = [c for c in ("timestamp", "local_timestamp") if c in d]
    d = d.dropna(subset=stamps)
    for c in stamps:
        d[c] = d[c].to_numpy().astype("datetime64[us]").astype("int64")
    return d.reset_index(drop=True)


def spread(x, qs=(5, 50, 95)):
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    return {f"p{q}": round(float(np.percentile(x, q)), 3) for q in qs} if len(x) else None


# --- trade-gap --------------------------------------------------------------------------------------------

def by_minute(d, t0):
    """Receipt minus stamp in ms, for distinct (receipt, stamp) pairs, grouped by receipt minute."""
    pairs = d[["local_timestamp", "timestamp"]].drop_duplicates().sort_values("local_timestamp", kind="stable")
    r = pairs["local_timestamp"].to_numpy()
    x = (r - pairs["timestamp"].to_numpy()) / 1000.0
    keys, start = np.unique((r - t0) // MINUTE, return_index=True)
    return {int(k): x[a:b] for k, a, b in zip(keys, start, np.r_[start[1:], len(x)])}


def minute_floors(changes, trades, rng, draws=20, min_trades=20):
    """Per minute: quantiles of receipt minus stamp for trades and for price changes.

    Adds change_q01_matched, the price-change floor re-estimated on random subsets of exactly that minute's
    trade count. Both types then use the same estimator at the same sample size."""
    rows = []
    for m, xt in trades.items():
        xc = changes.get(m)
        if xc is None or len(xt) < min_trades or len(xc) < len(xt):
            continue
        k = min(draws, len(xc) // len(xt))
        subsets = xc[rng.permutation(len(xc))[:k * len(xt)]].reshape(k, len(xt))
        rows.append((m, len(xt), len(xc), *np.quantile(xt, QUANTILES, method="lower"),
                     *np.quantile(xc, QUANTILES, method="lower"),
                     float(np.quantile(subsets, QUANTILES[0], axis=1, method="lower").mean())))
    names = [f"{kind}_q{round(q * 100):02d}" for kind in ("trade", "change") for q in QUANTILES]
    return pd.DataFrame(rows, columns=["minute", "n_trade", "n_change", *names, "change_q01_matched"]
                        ).set_index("minute")


def paired(changes, trades, offsets_ms=OFFSETS_MS):
    """Trades matched to the price change in the same market stamped k ms after the trade (k = 0: same stamp).

    Each distinct trade message (market, stamp, receipt) is matched with the earliest-received price change
    for that market and stamp. Returns the number of trade messages, then for each k: the share matched and
    the trade's receipt minus the change's receipt, in ms."""
    cats = changes["market_slug"].cat.categories
    base = int(changes["timestamp"].min()) - DAY            # keeps the stamp part of a key positive

    def key(codes, stamps):
        return codes.astype(np.int64) * (1 << 40) + (stamps - base)

    ck = key(changes["market_slug"].cat.codes.to_numpy(), changes["timestamp"].to_numpy())
    cr = changes["local_timestamp"].to_numpy()
    order = np.lexsort((cr, ck))
    ck, cr = ck[order], cr[order]
    first = np.r_[True, ck[1:] != ck[:-1]]
    ck, cr = ck[first], cr[first]
    t = trades.drop_duplicates(["market_slug", "timestamp", "local_timestamp"])
    codes = cats.get_indexer(t["market_slug"].astype(str))
    known = codes >= 0
    tk = key(codes[known], t["timestamp"].to_numpy()[known])
    tr = t["local_timestamp"].to_numpy()[known]
    out = {}
    for k in offsets_ms:
        q = tk + k * 1000
        i = np.minimum(np.searchsorted(ck, q), len(ck) - 1)
        hit = ck[i] == q
        out[k] = (int(hit.sum()), (tr[hit] - cr[i[hit]]) / 1000.0)
    return len(t), out


def fills(changes, trades, window_ms=1000):
    """Each trade paired with the book change it most likely caused.

    A candidate change is:
    - in the same market and at the trade's price level, from either side of the book. The l2 file holds the
      "yes" book, so a "no" trade at price p sits at level 1 - p;
    - a shrink of that level by exactly the trade's size;
    - stamped within +/- window_ms of the trade.
    Among the candidates, the one nearest in stamp is kept.

    Returns three values: the number of trades considered, the change's stamp minus the trade's stamp (ms),
    and the trade's receipt minus the change's receipt (ms), one value per paired trade."""
    cats = changes["market_slug"].cat.categories
    code = changes["market_slug"].cat.codes.to_numpy().astype(np.int64)
    side = changes["pc_side"].cat.codes.to_numpy().astype(np.int64)
    level = np.rint(changes["pc_price"].to_numpy() * 10_000).astype(np.int64)
    stamp, recv = changes["timestamp"].to_numpy(), changes["local_timestamp"].to_numpy()
    size = changes["pc_size"].to_numpy()
    order = np.lexsort((recv, stamp, level, side, code))
    code, side, level, stamp, recv, size = (a[order] for a in (code, side, level, stamp, recv, size))
    same_level = np.r_[False, (code[1:] == code[:-1]) & (side[1:] == side[:-1]) & (level[1:] == level[:-1])]
    drop = np.where(same_level, np.r_[np.nan, size[:-1]] - size, np.nan)
    keep = drop > 0
    tcode = cats.get_indexer(trades["market_slug"].astype(str))
    ok = tcode >= 0
    t_price = trades["price"].to_numpy()[ok]
    t_level = np.rint(np.where(trades["outcome"].astype(str).to_numpy()[ok] == "yes", t_price, 1 - t_price)
                      * 10_000).astype(np.int64)
    t_stamp, t_recv = trades["timestamp"].to_numpy()[ok], trades["local_timestamp"].to_numpy()[ok]
    t_size = trades["size"].to_numpy()[ok]
    w = window_ms * 1000
    base = min(int(stamp.min()), int(t_stamp.min())) - w - 1
    group_c = code[keep] * 10_001 + level[keep]
    group_t = tcode[ok].astype(np.int64) * 10_001 + t_level
    span = max(int(stamp.max()), int(t_stamp.max())) + w - base
    if span >= 1 << 37 or max(int(group_c.max()), int(group_t.max())) >= 1 << 25:
        raise ValueError("keys would overflow: too long a file or too many markets")
    kc = (group_c << 37) + (stamp[keep] - base)
    o = np.argsort(kc, kind="stable")
    kc, sc, rc, dc = kc[o], stamp[keep][o], recv[keep][o], drop[keep][o]
    kt = (group_t << 37) + (t_stamp - base)
    lo, hi = np.searchsorted(kc, kt - w, "left"), np.searchsorted(kc, kt + w, "right")
    n = hi - lo
    ti = np.repeat(np.arange(len(kt)), n)
    ci = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n) + np.repeat(lo, n)
    match = np.abs(dc[ci] - t_size[ti]) < 1e-6
    ti, ci = ti[match], ci[match]
    gap = sc[ci] - t_stamp[ti]
    o = np.lexsort((np.abs(gap), ti))
    ti, ci, gap = ti[o], ci[o], gap[o]
    first = np.r_[True, ti[1:] != ti[:-1]] if len(ti) else np.zeros(0, bool)
    ti, ci, gap = ti[first], ci[first], gap[first]
    return int(ok.sum()), gap / 1000.0, (t_recv[ti] - rc[ci]) / 1000.0


def fill_summary(n, stamp_gap, receipt_gap):
    near = np.abs(stamp_gap) <= 1
    hist = np.histogram(stamp_gap, bins=FILL_BINS_MS)[0]
    return {"trades": n, "paired": len(stamp_gap), "paired_share": round(len(stamp_gap) / n, 4) if n else None,
            "change_minus_trade_stamp_ms": spread(stamp_gap, (5, 25, 50, 75, 95)),
            "trade_minus_change_receipt_ms": spread(receipt_gap, (5, 25, 50, 75, 95)),
            "change_stamped_first": round(float((stamp_gap < 0).mean()), 4) if len(stamp_gap) else None,
            "stamp_histogram_ms": {f"[{a}, {b})": int(c) for a, b, c in zip(FILL_BINS_MS, FILL_BINS_MS[1:], hist)},
            "within_1ms": {"pairs": int(near.sum()),
                           "trade_minus_change_receipt_ms": spread(receipt_gap[near], (5, 25, 50, 75, 95))}}


def trade_gap(raw, days, guard_min=15, seed=421):
    rng = np.random.default_rng(seed)
    tables, pairs_total, pair_delays = [], 0, {k: [] for k in OFFSETS_MS}
    by_day, fill_parts = {}, []
    for day in days:
        t0 = day_us(day)
        lo, hi = t0 + guard_min * MINUTE, t0 + DAY - guard_min * MINUTE
        cols = ["market_slug", "timestamp", "local_timestamp"]
        changes = frame(raw / f"l2-{day}.parquet", cols + ["pc_price", "pc_size", "pc_side"], "price_change")
        trades = frame(raw / f"trades-{day}.parquet", cols + ["outcome", "price", "size"])
        changes = changes[changes["local_timestamp"].between(lo, hi - 1)]
        trades = trades[trades["local_timestamp"].between(lo, hi - 1)]
        f = minute_floors(by_minute(changes, t0), by_minute(trades, t0), rng)
        f.index = f.index + t0 // MINUTE
        tables.append(f)
        n, found = paired(changes, trades)
        pairs_total += n
        for k, (_, delays) in found.items():
            pair_delays[k].append(delays)
        same = found[0][1]
        n_fill, stamp_gap, receipt_gap = fills(changes, trades)
        fill_parts.append((n_fill, stamp_gap, receipt_gap))
        by_day[day] = {"fills": {k: v for k, v in fill_summary(n_fill, stamp_gap, receipt_gap).items()
                                 if k in ("paired_share", "change_minus_trade_stamp_ms",
                                          "trade_minus_change_receipt_ms")},"minutes": len(f), "floor_gap_ms": round(float((f.trade_q01 - f.change_q01).median()), 3),
                       "matched_gap_ms": round(float((f.trade_q01 - f.change_q01_matched).median()), 3),
                       "same_stamp_share": round(found[0][0] / n, 4),
                       "same_stamp_trade_later_ms": round(float(np.median(same)), 3) if len(same) else None}
        print(day, by_day[day], flush=True)
        del changes, trades
    f = pd.concat(tables)
    gap = f.trade_q01 - f.change_q01
    matched = f.trade_q01 - f.change_q01_matched
    activity = pd.qcut(f.n_trade, 3)
    paired_out = {}
    for k in OFFSETS_MS:
        d = np.concatenate(pair_delays[k])
        paired_out[str(k)] = {
            "share_of_trades": round(len(d) / pairs_total, 4),
            "trade_minus_change_receipt_ms": spread(d, (1, 5, 25, 50, 75, 95, 99)),
            "trade_arrives_later": round(float((d > 0).mean()), 4) if len(d) else None,
            "same_receipt": round(float((d == 0).mean()), 4) if len(d) else None,
        }
    return {
        "days": list(days), "guard_minutes": guard_min, "seed": seed, "minutes": len(f),
        "trades_per_minute": spread(f.n_trade), "changes_per_minute": spread(f.n_change),
        "floor_gap_ms": spread(gap), "matched_floor_gap_ms": spread(matched),
        "quantile_gap_ms": {f"q{round(q * 100):02d}": spread(f[f"trade_q{round(q * 100):02d}"] -
                                                              f[f"change_q{round(q * 100):02d}"])
                            for q in QUANTILES},
        "by_activity": [{"trades_per_minute": f"{iv.left:.0f}–{iv.right:.0f}", "minutes": int((activity == iv).sum()),
                         "floor_gap_ms": round(float(gap[activity == iv].median()), 3),
                         "matched_floor_gap_ms": round(float(matched[activity == iv].median()), 3)}
                        for iv in activity.cat.categories],
        "fills": {**fill_summary(sum(p[0] for p in fill_parts), np.concatenate([p[1] for p in fill_parts]),
                                 np.concatenate([p[2] for p in fill_parts])),
                  "note": "each trade paired with the change that shrank its price level by exactly the trade's "
                          "size, nearest in stamp within 1 s; stamp gap < 0: the book change is stamped before "
                          "the trade; receipt gap > 0: the trade message arrived after the change"},
        "same_stamp_control": {"trade_messages": pairs_total, "by_stamp_offset_ms": paired_out,
                               "note": "any price change in the same market stamped k ms after the trade. The "
                                       "share matched is about the same for every k, so a shared stamp alone does "
                                       "not identify the trade's own book change"},
        "by_day": by_day,
    }


# --- edges ----------------------------------------------------------------------------------------------

def per_second(t_us, lo, hi):
    inside = t_us[(t_us >= lo) & (t_us < hi)]
    return np.bincount((inside - lo) // SECOND, minlength=(hi - lo) // SECOND)


def low_spans(counts, usual, share=.1, width=10, bridge=60):
    """(first, last) seconds where the centred `width`-second count stays under `share` of the usual rate.

    Stretches separated by `bridge` seconds or less count as one."""
    rolling = np.convolve(counts, np.ones(width), mode="same")
    low = np.flatnonzero(rolling < share * usual * width)
    if not len(low):
        return []
    cut = np.flatnonzero(np.diff(low) > bridge)
    return list(zip(np.r_[low[0], low[cut + 1]].tolist(), np.r_[low[cut], low[-1]].tolist()))


def family(slug):
    head, _, tail = slug.rpartition("-")
    return head if tail.isdigit() else slug


def day_edges(raw, day, guard_min=15, share=.1):
    t0 = day_us(day)
    lo, hi = t0 + guard_min * MINUTE, t0 + DAY - guard_min * MINUTE
    l2 = frame(raw / f"l2-{day}.parquet", ["market_slug", "local_timestamp", "event_type"])
    trades = np.sort(frame(raw / f"trades-{day}.parquet", ["local_timestamp"])["local_timestamp"].to_numpy())
    change = (l2["event_type"] == "price_change").to_numpy()
    r = l2["local_timestamp"].to_numpy()
    counts = per_second(r[change], lo, hi)
    usual = float(np.median(np.convolve(counts, np.ones(10), mode="same"))) / 10
    full = np.convolve(counts, np.ones(10), mode="same") >= .5 * usual * 10
    out = []
    for a, b in low_spans(counts, usual, share):
        start, end = lo + a * SECOND, lo + (b + 1) * SECOND
        inside = (r >= start) & (r < end)
        kinds = l2.loc[inside, "event_type"].astype(str).value_counts()
        markets = l2.loc[inside, "market_slug"].astype(str)
        before = trades[trades < start]
        after = trades[trades >= end]
        back = np.flatnonzero(full[b + 1:])
        out.append({
            "start": utc(start), "end": utc(end), "seconds": int(b - a + 1),
            "messages": {k: int(v) for k, v in kinds.items()},
            "price_changes_per_minute": round(float(change[inside].sum()) / ((b - a + 1) / 60), 1),
            "usual_price_changes_per_minute": round(usual * 60, 1),
            "markets": int(markets.nunique()),
            "families": {k: int(v) for k, v in markets.map(family).value_counts().head(6).items()},
            "trades_inside": int(((trades >= start) & (trades < end)).sum()),
            "last_trade_before": utc(before[-1]) if len(before) else None,
            "first_trade_after": utc(after[0]) if len(after) else None,
            "half_rate_back_at": utc(lo + (b + 1 + back[0]) * SECOND) if len(back) else None,
        })
    gaps = np.diff(trades[(trades >= lo) & (trades < hi)])
    long = np.flatnonzero(gaps > 60 * SECOND)
    inside_trades = trades[(trades >= lo) & (trades < hi)]
    trade_free = [{"start": utc(inside_trades[i]), "end": utc(inside_trades[i + 1]),
                   "seconds": round(float(gaps[i]) / SECOND, 1)} for i in long]
    return {"usual_price_changes_per_second": round(usual, 1), "low_spans": out, "trade_free_over_60s": trade_free}


def midnights(raw, days, half_min=20, share=.1):
    """Price changes around each midnight between consecutive day files, both files summed.

    pmdata.py drops these minutes because each file holds whole markets and spills across midnight."""
    edges = {}
    for day in days:
        t0 = day_us(day)
        d = frame(raw / f"l2-{day}.parquet", ["market_slug", "local_timestamp"], "price_change")
        r = d["local_timestamp"].to_numpy()
        for name, centre in (("start", t0), ("end", t0 + DAY)):
            sel = (r >= centre - half_min * MINUTE) & (r < centre + half_min * MINUTE)
            edges[(day, name)] = (r[sel], set(d.loc[sel, "market_slug"].astype(str)))
        del d
    out = []
    for prev, day in zip(days, days[1:]):
        centre = day_us(day)
        (ra, ma), (rb, mb) = edges[(prev, "end")], edges[(day, "start")]
        lo, hi = centre - half_min * MINUTE, centre + half_min * MINUTE
        counts = per_second(np.r_[ra, rb], lo, hi)
        per_minute = counts.reshape(-1, 60).sum(axis=1)
        usual = float(np.median(counts))
        out.append({"midnight": utc(centre), "markets_in_both_files": len(ma & mb),
                    "lowest_minute_share": round(float(per_minute.min() / np.median(per_minute)), 3),
                    "low_spans": [(utc(lo + a * SECOND), utc(lo + (b + 1) * SECOND))
                                  for a, b in low_spans(counts, max(usual, 1.0), share)]})
        print(out[-1], flush=True)
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("check", choices=("trade-gap", "edges"))
    p.add_argument("--raw", type=Path, default=Path("data/local/speed-bump/raw"))
    p.add_argument("--out", type=Path, default=Path("reports/timebase/pmdata-aug2026"))
    p.add_argument("--days", help="comma-separated days; default: four days away from the archive's episodes "
                                  "for trade-gap, Aug 13 and 19 for edges")
    args = p.parse_args(argv)
    if args.check == "trade-gap":
        days = args.days.split(",") if args.days else list(GAP_DAYS)
        result = trade_gap(args.raw, days)
        path = args.out / "trade-gap.json"
    else:
        days = args.days.split(",") if args.days else list(EDGE_DAYS)
        every = sorted(f.name[3:13] for f in args.raw.glob("l2-*.parquet"))
        result = {"rule": "a stretch is low while the centred 10-second count of price changes stays under 10% of "
                          "the day's median rate; stretches up to 60 s apart are merged",
                  "days": {day: day_edges(args.raw, day) for day in days},
                  "midnights": midnights(args.raw, every)}
        path = args.out / "edges.json"
    path.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    print("wrote", path)


if __name__ == "__main__":
    main()
