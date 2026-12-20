"""Which Binance price best matches how each August contract settled?

A contract pays on an average of recent prices, not on the last trade. Polymarket's change notes give a 30 s
average from August 7, 2026, and a 60 s average from August 14. For every August contract with a recorded
winner, compare that winner with the sign of the Binance move from open to close, measured three ways.
Binance stands in for the Chainlink feed that decides the contract, so some disagreement always remains.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from tools.speed_bump.tape import SECOND, day_start, load_markets, read_agg_trades
from .archive import DATES, RAW
from .stress import EVIDENCE, json_write

WINDOWS = (0, 30, 60)  # seconds averaged before each boundary; 0 is the last trade
RULES = (("2026-08-08", "2026-08-14", 30), ("2026-08-14", "2026-08-22", 60))


def average(t, p, at, seconds):
    """Time-weighted price over [at - seconds, at). The price in force at the left edge carries in."""
    if seconds == 0:
        return float(p[np.searchsorted(t, at, "left") - 1])
    lo, hi = np.searchsorted(t, [at - seconds * SECOND, at], "left")
    times = np.r_[at - seconds * SECOND, t[lo:hi], at]
    return float((np.diff(times) * np.r_[p[lo - 1], p[lo:hi]]).sum() / (seconds * SECOND))


def tally(markets, t, p):
    """Contracts where the Binance direction disagrees with the recorded winner, by averaging window."""
    wrong = dict.fromkeys(WINDOWS, 0)
    for m in markets:
        for w in WINDOWS:
            up = average(t, p, m.end, w) >= average(t, p, m.start, w)
            wrong[w] += up != (m.winner == 1)
    return wrong


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=EVIDENCE / "settlement.json")
    args = parser.parse_args()
    tapes = [read_agg_trades(RAW / f"BTCUSDT-aggTrades-{d}.zip", d) for d in DATES]
    t, p = (np.concatenate(x) for x in zip(*tapes))
    if np.any(np.diff(t) < 0):
        order = np.argsort(t, kind="stable")
        t, p = t[order], p[order]
    known = [m for m in load_markets(RAW) if m.winner is not None]
    rows = []
    for first, last, seconds in RULES:
        # The archive starts at midnight on August 8, so its first contract has no earlier prices to average.
        lo = max(day_start(first), int(t[0]) + max(WINDOWS) * SECOND)
        group = [m for m in known if lo <= m.start and m.end <= day_start(last)]
        wrong = tally(group, t, p)
        rows.append({"from": first, "to": last, "rule_s": seconds, "contracts": len(group), "disagree": {str(k): int(v) for k, v in wrong.items()}})
        print(rows[-1])
    json_write(args.out, {"schema": "settlement-v1", "windows_s": list(WINDOWS), "periods": rows})


if __name__ == "__main__":
    main()
