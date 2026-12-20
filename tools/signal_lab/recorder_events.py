"""C16, parts 1 and 4. Repeat the frozen August event study on the October-November recording.

challenge-plan.md holds the design, written before scoring. Detection, controls, checks and the matched
move all come from the August modules. This file only feeds them the new tapes, on venue stamps or on the
recorder's arrival times, and keeps track of shocks that fall outside a recorded contract.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
import time

import numpy as np
import pandas as pd

from tools.speed_bump import lead_lag as ll
from tools.speed_bump.tape import SECOND, build_reference, day_start
from .challenge import H, OFF, SHIFT, first_hit, flags, jobs_for, labels, reverse_candidates, reverse_measure
from .recorder import CACHE, DAYS, Recording

WORK = Path("data/local/signal-lab/recorder-events")
BP = 1.5
BEFORE, AFTER = 1_300_000, 1_100_000  # the August quote window around each event, in microseconds


def inside(markets, jumps):
    """Keep jumps that fall in a recorded contract and count the rest."""
    starts = np.array([m.start for m in markets])
    kept = []
    for j in jumps:
        i = int(np.searchsorted(starts, j.ts, "right")) - 1
        if i >= 0 and j.ts < markets[i].end:
            kept.append(j)
    return kept, len(jumps) - len(kept)


def window(tape, ts):
    """Quote times relative to ts and midpoints in cents, from the last quote before the window."""
    lo = max(int(np.searchsorted(tape.t, ts - BEFORE, "right")) - 1, 0)
    hi = int(np.searchsorted(tape.t, ts + AFTER, "right"))
    mid = np.where(tape.valid()[lo:hi], tape.mid2[lo:hi] / 200, np.nan)
    return tape.t[lo:hi] - ts, mid


def score(day, markets, tape_of, t, p, reference=None):
    """Score one day of one clock with the August rules. tape_of(i) returns contract i's quotes."""
    ref = build_reference(t, p, day_start(day), day_start(day) + ll.DAY) if reference is None else reference
    jumps, outside = inside(markets, list(ref.jumps(BP)))
    cases = jobs_for(day, markets, jumps, ref)
    reverse, previous = [], -5 * SECOND
    for i, m in enumerate(markets):
        found, previous = reverse_candidates(tape_of(i), m, previous)
        reverse.extend(found)
    backward = jobs_for(day, markets, reverse)
    bank = defaultdict(list)
    sizes = {j.ts: j.bps for j in jumps}
    for i, m in enumerate(markets):
        if m.slug in cases:
            tape = tape_of(i)
            meta = np.asarray(cases[m.slug], dtype=np.int64)
            ts, side, kind, _ = meta.T
            y, lag, stop = labels(tape, m, ts, side, strict=False)
            anchors = (ts[:, None] + OFF * 1000).ravel()
            first, last = first_hit(tape.t, tape.mid2, tape.valid(), anchors, m.end, np.repeat(side, len(OFF)), 2 * tape.ticks(anchors))
            base = np.searchsorted(tape.t, ts, "left") - 1
            good = (base >= 0) & tape.valid()[base]
            tick = tape.ticks(ts) / 100
            bps = np.array([sizes.get(int(u), np.nan) if k == 0 else np.nan for u, k in zip(ts, kind)])
            price = np.where(good, tape.mid2[base] / 200, np.nan)
            spread = np.where(good, (tape.ask[base] - tape.bid[base]) / 100, np.nan)
            bank["meta"].append(np.c_[meta, np.ones(len(meta), dtype=np.int64)])
            bank["contract"].append(np.full(len(meta), m.start))
            bank["y"].append(y)
            bank["lag"].append(lag)
            bank["stop"].append(stop)
            bank["alts"].append(flags(first, last, [250]).reshape(-1, len(OFF)))
            bank["cell"].append(np.c_[bps, price, spread, (m.end - ts) / SECOND, tick])
            for u in ts:
                rel, mid = window(tape, u)
                bank["path_n"].append([len(rel)])
                bank["path_t"].append(rel)
                bank["path_mid"].append(mid)
        if m.slug in backward:
            meta = np.asarray(backward[m.slug], dtype=np.int64)
            ts, side, _, _ = meta.T
            bank["rev"].append(np.c_[meta, reverse_measure(t, p, m, ts, side)])
    out = {k: np.concatenate(v, axis=0) for k, v in bank.items()}
    return out | {"outside": np.array([outside]), "shocks": np.array([len(jumps)])}


def oneday(task):
    day, clock, cache, work = task
    began = time.time()
    rec = Recording.load(day, cache)
    tapes = {}

    def tape_of(i):
        if i not in tapes:
            tapes.clear()
            tapes[i] = rec.tape(i, clock)
        return tapes[i]

    bank = score(day, rec.markets, tape_of, *rec.bitcoin(clock), reference=rec.reference(clock))
    path = work / clock / f"{day}.npz"
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part.npz")
    np.savez_compressed(part, **bank)
    part.replace(path)
    n = int((bank["meta"][:, 2] == 0).sum())
    return f"{day} {clock}: {n} shocks, {len(bank['meta']) - n} controls, {len(bank['rev'])} reverse rows, {int(bank['outside'][0])} shocks outside a recorded contract, {time.time() - began:.0f}s"


def merge(clock, work=WORK, days=DAYS):
    bank = defaultdict(list)
    for day in days:
        with np.load(work / clock / f"{day}.npz", allow_pickle=False) as z:
            for k in z.files:
                bank[k].append(z[k])
    return {k: np.concatenate(v, axis=0) for k, v in bank.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--clocks", nargs="+", default=["venue", "arrival"])
    parser.add_argument("--days", nargs="*", default=DAYS)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    tasks = [(d, c, args.cache, args.work) for c in args.clocks for d in args.days]
    with ProcessPoolExecutor(args.workers) as pool:
        for line in pool.map(oneday, tasks):
            print(line, flush=True)


if __name__ == "__main__":
    main()
