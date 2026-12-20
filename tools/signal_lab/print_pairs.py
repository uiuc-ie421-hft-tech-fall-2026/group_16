"""Independent C5 matching audit. Read-only archived data, no transaction identifiers.

Run .venv/bin/python -I tools/signal_lab/print_pairs.py from the project root.
Reconstruct positive level decreases within each market, side and price.
Compare nearest matches to pairs with exactly one admissible partner at each end.
Shift both trade stamps and receipts together for the two negative controls.
"""

from collections import Counter
from pathlib import Path
from hashlib import sha256
import json

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

BASE = Path("data/local/speed-bump/raw")
CLAUDE = Path("reports/timebase/pmdata-aug2026/trade-gap.json")
OUT = Path("reports/btc-lead-lag/evidence/print-pairs.json")
SECOND = 1_000_000
DAY = 86400 * SECOND
GUARD = 900 * SECOND
DAYS = ("2026-08-09", "2026-08-12", "2026-08-16", "2026-08-20")
SHIFT = (0, -5, 5)
COLS = ["market_slug", "timestamp", "local_timestamp"]


def changes(day):
    """Read one contiguous instrument at a time, preserving the archive row order."""
    reader = pq.ParquetFile(
        BASE / f"l2-{day}.parquet", read_dictionary=["market_slug", "pc_side", "event_type"]
    )
    previous = None
    parts = []
    used = set()
    first_side = None
    for b in reader.iter_batches(
        batch_size=131072, columns=COLS + ["event_type", "pc_side", "pc_price", "pc_size"]
    ):
        if first_side is None:
            first_side = b.column("pc_side").dictionary[0].as_py()
        slugs = b.column("market_slug")
        idx = slugs.indices.to_numpy()
        cuts = np.r_[0, np.flatnonzero(idx[1:] != idx[:-1]) + 1, len(idx)]
        for lo, hi in zip(cuts, cuts[1:]):
            slug = slugs.dictionary[int(idx[lo])].as_py()
            if previous != slug:
                if parts:
                    used.add(previous)
                    yield previous, pa.Table.from_batches(parts), first_side
                if slug in used:
                    raise ValueError("Noncontiguous market")
                previous, parts = slug, []
            parts.append(b.slice(int(lo), int(hi - lo)))
    if parts:
        yield previous, pa.Table.from_batches(parts), first_side


def guarded(table, start):
    recv = pc.cast(table["local_timestamp"], pa.int64())
    good = pc.and_(
        pc.is_valid(table["timestamp"]),
        pc.and_(pc.greater_equal(recv, start + GUARD), pc.less(recv, start + DAY - GUARD)),
    )
    return table.filter(good)


def stamps(table, start):
    return tuple(pc.cast(table[name], pa.int64()).to_numpy() - start for name in COLS[1:])


def decreases(side, price, stamp, recv, quantity):
    """Adjacent absolute sizes within a level. This diagnostic deliberately ignores snapshots."""
    level = np.rint(price * 10000).astype(np.int64)
    order = np.lexsort((recv, stamp, level, side))
    prev, now = order[:-1], order[1:]
    shrink = quantity[prev] - quantity[now]
    ok = (side[now] == side[prev]) & (level[now] == level[prev]) & (shrink > 0)
    chosen = now[ok]
    return level[chosen], stamp[chosen], recv[chosen], shrink[ok]


def prepare(drop):
    level, stamp, recv, quantity = drop
    if np.any((stamp < -DAY / 4) | (stamp > DAY * 1.25)):
        raise ValueError("Timestamp unit mismatch")
    key = level * (2 * DAY) + stamp
    order = np.argsort(key, kind="stable")
    return key[order], stamp[order], recv[order], quantity[order]


def match(book, trade, shift=0):
    key, cs, cr, shrink = book
    lvl, ts, tr, size = trade
    if np.any((ts < -DAY / 4) | (ts > DAY * 1.25)):
        raise ValueError("Timestamp unit mismatch")
    ts = ts + shift * SECOND
    tr = tr + shift * SECOND
    want = lvl * (2 * DAY) + ts
    lo = np.searchsorted(key, want - SECOND, "left")
    hi = np.searchsorted(key, want + SECOND, "right")
    lengths = hi - lo
    i = np.repeat(np.arange(len(ts)), lengths)
    j = np.arange(len(i)) + np.repeat(hi - np.cumsum(lengths), lengths)
    ok = np.abs(shrink[j] - size[i]) < 1e-6
    i, j = i[ok], j[ok]
    # Count all admissible edges before any nearest-neighbour selection.
    nt = np.bincount(i, minlength=len(ts))
    nc = np.bincount(j, minlength=len(cs))
    order = np.lexsort((np.abs(ts[i] - cs[j]), i))
    take = order[np.r_[True, np.diff(i[order]) != 0]] if len(i) else order
    t, c = i[take], j[take]
    used = np.bincount(c, minlength=len(cs))
    mutual = (nt[t] == 1) & (nc[c] == 1)
    counts = Counter(
        trades=len(ts),
        decreases=len(cs),
        edges=len(i),
        matched=len(t),
        trades_multiple_candidates=int((nt > 1).sum()),
        candidate_decreases=int((nc > 0).sum()),
        decreases_multiple_trades=int((nc > 1).sum()),
        distinct_selected=int((used > 0).sum()),
        selected_decreases_reused=int((used > 1).sum()),
        trades_using_reused=int((used > 1)[c].sum()),
        excess_assignments=len(t) - int((used > 0).sum()),
        mutual=int(mutual.sum()),
    )
    return counts, np.column_stack((cs[c] - ts[t], tr[t] - cr[c], mutual))


def day_rows(day):
    start = int(np.datetime64(day, "us").astype(np.int64))
    df = guarded(
        pq.read_table(
            BASE / f"trades-{day}.parquet",
            columns=COLS + ["outcome", "size", "price"],
            read_dictionary=["market_slug", "outcome"],
        ),
        start,
    )
    ts, recv = stamps(df, start)
    p = df["price"].to_numpy()
    yes = pc.equal(df["outcome"], "yes").to_numpy(zero_copy_only=False)
    lvl = np.rint(10000 * np.where(yes, p, 1 - p)).astype(np.int64)
    qty = df["size"].to_numpy()
    names = df["market_slug"].combine_chunks()
    code = names.indices.to_numpy()
    groups = {slug: np.flatnonzero(code == i) for i, slug in enumerate(names.dictionary.to_pylist())}
    stats = {s: Counter() for s in SHIFT}
    results = {s: [] for s in SHIFT}
    for slug, source, first_side in changes(day):
        index = groups.get(slug)
        if index is None or not len(index):
            continue
        raw = guarded(source.filter(pc.equal(source["event_type"], "price_change")), start)
        if not len(raw):
            continue
        ss, rr = stamps(raw, start)
        side = pc.not_equal(raw["pc_side"], first_side).to_numpy(zero_copy_only=False)
        book = prepare(decreases(side, raw["pc_price"].to_numpy(), ss, rr, raw["pc_size"].to_numpy()))
        trade = (lvl[index], ts[index], recv[index], qty[index])
        for s in SHIFT:
            c, r = match(book, trade, s)
            stats[s].update(c)
            results[s].append(r)
    return stats, {s: np.concatenate(results[s]) for s in SHIFT}


def report(x):
    def spread(v):
        return {f"p{p}": round(float(np.percentile(v / 1000, p)), 3) for p in [5, 25, 50, 75, 95]}

    return {
        "n": len(x),
        "change_minus_trade_stamp_ms": spread(x[:, 0]),
        "trade_minus_change_receipt_ms": spread(x[:, 1]),
        "change_stamped_first": round(float((x[:, 0] < 0).mean()), 6),
        "trade_received_later": round(float((x[:, 1] > 0).mean()), 6),
        "change_first_40_to_200ms": int(((x[:, 0] >= -200000) & (x[:, 0] <= -40000)).sum()),
    }


def summary(counts, x):
    if len(x) != counts["matched"] or x[:, 2].sum() != counts["mutual"]:
        raise ArithmeticError("Mismatched pair counts")
    return {"counts": dict(counts), "nearest": report(x), "mutual": report(x[x[:, 2] == 1])}


def main():
    original = json.loads(CLAUDE.read_text())
    if tuple(original["days"]) != DAYS or original["guard_minutes"] != 15:
        raise ValueError("Original C5 design changed")
    stats = {s: Counter() for s in SHIFT}
    rows = {s: [] for s in SHIFT}
    output = {
        "days": {},
        "pooled": {},
        "guard_minutes": 15,
        "candidate_window_ms": 1000,
        "method": "Filter receipt times before computing absolute level decreases at each side and price. Same market, canonical price, size difference below 1e-6. Either side allowed. C5 nearest absolute source time, then restrict to edges of degree one at both ends.",
        "controls": "Shift both trade clocks by -5 and +5 seconds after guarding. Keep the same contract. The summaries use shifted times. Contract-edge and activity changes can affect the control rate.",
        "limits": "No transaction IDs connect prints to quote changes. Snapshot resets, cancellations and unrelated trades can create candidates. Matching conditions on a visible decrease and is not an estimate of transmission delay.",
        "sha256_c5": sha256(CLAUDE.read_bytes()).hexdigest(),
    }
    for day in DAYS:
        cs, rr = day_rows(day)
        output["days"][day] = {str(s): summary(cs[s], rr[s]) for s in SHIFT}
        print(day, output["days"][day]["0"], flush=True)
        for s in SHIFT:
            stats[s].update(cs[s])
            rows[s].append(rr[s])
    for s in SHIFT:
        output["pooled"][str(s)] = summary(stats[s], np.concatenate(rows[s]))
    print(output["pooled"], flush=True)
    reference = original["fills"]
    test = output["pooled"]["0"]
    if test["counts"]["trades"] != reference["trades"] or test["nearest"]["n"] != reference["paired"]:
        raise ValueError("Trade coverage differs from C5")
    output["matches_c5"] = {
        k: test["nearest"][k] == reference[k]
        for k in ("change_minus_trade_stamp_ms", "trade_minus_change_receipt_ms")
    }
    receipt = np.concatenate(rows[0])[:, 1]
    output["receipt_rounding"] = {
        "median_us": float(np.median(receipt)),
        "median_ms_before_rounding": float(np.median(receipt) / 1000),
        "round_after_converting_median_ms": round(float(np.median(receipt) / 1000), 3),
        "round_after_converting_each_row_ms": round(float(np.median(receipt / 1000)), 3),
        "note": "C5 converts each microsecond difference to milliseconds before interpolation. At the half-microsecond median the order of conversion changes the last decimal through binary floating-point rounding. We use C5's order for reported quantiles.",
    }
    OUT.write_text(json.dumps(output, allow_nan=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
