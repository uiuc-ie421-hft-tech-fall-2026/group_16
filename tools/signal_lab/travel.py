"""C19. Do quotes move sooner than fiber could carry a Binance trade from Tokyo to London?

The December 10 paper asked this about August (its Table 4). The same rules run here on both records. The
August counts must match that paper before autumn is scored. challenge-plan.md holds the design and the
prediction. Polymarket's documentation puts its primary servers in London. For Binance, Tokyo rests on a
public timing test. Neither source says where orders are matched.

first      time runs from the first Binance trade inside the shock's 100 ms window. Every other trade of
           the move came later, so this gives the quote the most time
last       time runs from the last trade the detector saw
vacuum     the strict limit, light through a vacuum, counted from the first trade. Satellite and microwave
           links can beat fiber
against    the same count for moves against the shock. If quotes were only busier near shocks, these would
           be more common too
reference  how long after the second it describes each Chainlink report reached the August archive

vacuum and against were added after scoring.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from tools.speed_bump.tape import load_oracle, load_trades
from tools.timebase.geo import FIBER_INDEX, SITES, great_circle_km, one_way_ms
from .archive import DATES, RAW
from .challenge import DRAWS, first_hit
from .lifetime import contrast
from .recorder import DAYS, MS, Recording
from .recorder_events import BEFORE
from .review import SAMPLES, load
from .stress import EVIDENCE, HOUR, SEED, draws, json_write, rounded

KM = great_circle_km(SITES["Tokyo"], SITES["London"])
FLOOR = round(one_way_ms(KM, FIBER_INDEX), 2)  # ms, one way
VACUUM = round(one_way_ms(KM), 2)
STARTS = ("first", "last")
STEPS = np.arange(0, 201, 10)  # ms by which every Polymarket stamp is moved later
# Hits and scored events in the December 10 paper: shocks, then controls.
DECEMBER = {
    "main": {"first": ([613, 4907], [527, 13699]), "last": ([974, 4905], [594, 13509])},
    "replication": {"first": ([65, 739], [59, 2158]), "last": ([89, 738], [61, 1989])},
}


def starts(sent, ts):
    """Stamps of the first trade after ts - 100 ms, or ts if none came by then, and of the last trade by ts."""
    first = sent[np.minimum(np.searchsorted(sent, ts - 100 * MS, "right"), len(sent) - 1)]
    return np.stack([np.minimum(first, ts), sent[np.searchsorted(sent, ts, "right") - 1]], 1)


def sooner(tape, market, ts, side, start, limit_ms, steps):
    """1 if a matching tick came within limit_ms of start, 0 if not, -1 if unknown. One column per step.

    As in the December 10 paper, the starting price must come from the quotes held from 1.3 s before the event.
    """
    later = steps * MS
    at = (start[:, None] - later).ravel()
    held = tape.t[np.maximum(np.searchsorted(tape.t, ts - BEFORE, "right") - 1, 0)]
    end = np.tile(market.end - later, len(ts))
    side, tick = np.repeat(side, len(later)), np.repeat(2 * tape.ticks(ts), len(later))
    lag, seen = first_hit(tape.t, tape.mid2, tape.valid(), at, end, side, tick)
    limit = int(round(limit_ms * MS))
    hit = np.where(lag <= limit, 1, np.where(seen >= limit, 0, -1))
    return np.where(at > np.repeat(held, len(later)), hit, -1).reshape(len(ts), -1)


def oneday(day):
    sample, meta, _, markets, tape = load(day)
    ts, side, kind = meta[:, 0], meta[:, 1], meta[:, 2]
    sent = load_trades(RAW, day)[0] if day in DATES else Recording.load(day).bitcoin()[0]
    begin = starts(sent, ts)
    slot = np.searchsorted([m.start for m in markets], ts, "right") - 1
    hit = np.full((len(ts), len(STARTS), len(STEPS)), -1, dtype=np.int8)
    strict, against = np.full(len(ts), -1, dtype=np.int8), np.full((len(ts), len(STEPS)), -1, dtype=np.int8)
    for i in np.unique(slot):
        use = np.flatnonzero(slot == i)
        for k in range(len(STARTS)):
            hit[use, k] = sooner(tape(i), markets[i], ts[use], side[use], begin[use, k], FLOOR, STEPS)
        strict[use] = sooner(tape(i), markets[i], ts[use], side[use], begin[use, 0], VACUUM, STEPS[:1])[:, 0]
        against[use] = sooner(tape(i), markets[i], ts[use], -side[use], begin[use, 0], FLOOR, STEPS)
    return {"sample": np.full(len(ts), SAMPLES.index(sample)), "ts": ts, "real": kind == 0, "hit": hit, "strict": strict, "against": against}


def score(e):
    """Excess share of quick quotes over controls, as stamped and with Polymarket's stamps moved later.

    zero_at_ms is the first step whose interval includes zero, or None if no step up to 200 ms does.
    """
    blocks = np.unique(e["ts"] // HOUR)
    slot, weights = np.searchsorted(blocks, e["ts"] // HOUR), draws(len(blocks), DRAWS)
    every = np.ones(len(slot), dtype=bool)
    out = {}
    for k, name in enumerate(STARTS):
        rows = [contrast(e["hit"][:, k, j], e["real"], slot, weights, every) for j in range(len(STEPS))]
        out[name] = {"shocks": rows[0]["real"], "controls": rows[0]["control"], "pp": rows[0]["pp"], "moved_pp": [r["pp"] for r in rows]}
        zero = [int(s) for s, r in zip(STEPS, rows) if r["pp"][1] <= 0]
        out[name]["zero_at_ms"] = zero[0] if zero else None
    row = contrast(e["strict"], e["real"], slot, weights, every)
    out["vacuum"] = {"shocks": row["real"], "controls": row["control"], "pp": row["pp"]}
    out["against"] = {"moved_pp": [contrast(e["against"][:, j], e["real"], slot, weights, every)["pp"] for j in range(len(STEPS))]}
    return out


def published(name, found):
    for start, (real, control) in DECEMBER[name].items():
        if (found[start]["shocks"], found[start]["controls"]) != (real, control):
            raise ValueError(f"{name}, {start}: {found[start]['shocks']} and {found[start]['controls']} differ from the December 10 paper")


def reference(day):
    """Seconds from the moment a Chainlink report describes to its receipt by the August archive."""
    wait = np.array([got - at for at, (got, _) in load_oracle(RAW, day).items()]) / 1e6
    return {"day": day, "reports": len(wait), "seconds": rounded(np.quantile(wait, [0.5, 0.95]), 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=EVIDENCE / "travel.json")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    result = {"schema": "travel-v1", "seed": SEED, "draws": DRAWS, "clock": "venue stamps", "from": "Tokyo", "to": "London", "km": round(KM, 1), "index": FIBER_INDEX, "floor_ms": FLOOR, "vacuum_ms": VACUUM, "steps_ms": STEPS.tolist(), "samples": {}}
    with ProcessPoolExecutor(args.workers) as pool:
        for dates in (DATES, DAYS):  # August first, so that its counts are checked before autumn is scored
            parts = list(pool.map(oneday, dates))
            every = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
            for i in np.unique(every["sample"]):
                name = SAMPLES[i]
                found = result["samples"][name] = score({k: v[every["sample"] == i] for k, v in every.items()})
                if name in DECEMBER:
                    published(name, found)
                print(name, {k: {a: b for a, b in v.items() if a != "moved_pp"} for k, v in found.items()}, flush=True)
        result["reference"] = list(pool.map(reference, DATES))
    json_write(args.out, result)
    print("reference", result["reference"])


if __name__ == "__main__":
    main()
