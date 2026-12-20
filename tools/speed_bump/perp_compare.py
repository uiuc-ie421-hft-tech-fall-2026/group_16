"""Compare Binance spot and USD-M perpetual shocks as two clocks for Polymarket (analysis plan S9).

Shocks of the same sign within ±500 ms are matched. Timing differences are on Binance's own clocks,
which both venues share. Polymarket's response is compared across spot-only, perpetual-only and joint
shocks, each scored by the frozen rule from its own trigger.
"""

from argparse import ArgumentParser
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np

from .lead_lag_rigor import HOUR, Resampler, excess, finite, label, onset_time, read_rows, row_result
from .tape import load_trades

MATCH = 500_000
MS = 1000


@dataclass
class Shock:
    venue: str
    ts: int
    direction: int
    last_trade: int
    row: dict
    onset: int | None = None
    partner: "Shock | None" = None

    @property
    def hour(self):
        return self.ts // HOUR


def load(path, venue):
    return [Shock(venue, r["shock_us"], r["shock_direction"], r["btc_trade_time_us"], r)
            for r in read_rows(path) if r["polymarket_shift_ms"] == 0]


def match(spot, perp):
    """Pair each spot shock with the nearest unpaired perpetual shock of the same sign within ±500 ms."""
    perp_times = np.asarray([p.ts for p in perp])
    candidates = []
    for s in spot:
        lo, hi = np.searchsorted(perp_times, [s.ts - MATCH, s.ts + MATCH], side="left")
        for j in range(lo, min(hi + 1, len(perp))):
            p = perp[j]
            if abs(p.ts - s.ts) <= MATCH and p.direction == s.direction:
                candidates.append((abs(p.ts - s.ts), s.ts, j, s))
    for _, _, j, s in sorted(candidates, key=lambda c: (c[0], c[1], c[2])):
        if s.partner is None and perp[j].partner is None:
            s.partner, perp[j].partner = perp[j], s


def timing(pairs, key):
    diffs = np.asarray([getattr(s, key) - getattr(p, key) for s, p in pairs
                        if getattr(s, key) is not None and getattr(p, key) is not None], dtype=float) / MS
    if not len(diffs):
        return None
    return {"pairs": int(len(diffs)), "median_ms": float(np.median(diffs)),
            "p25_ms": float(np.percentile(diffs, 25)), "p75_ms": float(np.percentile(diffs, 75)),
            "perp_first": float(np.mean(diffs > 0)), "spot_first": float(np.mean(diffs < 0)),
            "tied": float(np.mean(diffs == 0))}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("data/local/speed-bump/raw"))
    parser.add_argument("--spot", type=Path, default=Path("reports/btc-lead-lag"))
    parser.add_argument("--perp", type=Path, default=Path("reports/btc-lead-lag/perp"))
    parser.add_argument("--out", type=Path, default=Path("reports/btc-lead-lag/perp/perp-vs-spot.json"))
    args = parser.parse_args()
    spot, perp = load(args.spot / "events.csv.gz", "spot"), load(args.perp / "events.csv.gz", "um")
    spot.sort(key=lambda s: s.ts)
    perp.sort(key=lambda s: s.ts)
    for venue, shocks in (("spot", spot), ("um", perp)):
        for day in sorted({s.row["day_utc"] for s in shocks}):
            times, _ = load_trades(args.raw, day, venue=venue)
            for s in shocks:
                if s.row["day_utc"] == day:
                    s.onset = onset_time(times, s.ts)
    match(spot, perp)
    pairs = [(s, s.partner) for s in spot if s.partner is not None]
    groups = {"joint, from spot trigger": [s for s, _ in pairs],
              "joint, from perpetual trigger": [p for _, p in pairs],
              "spot only": [s for s in spot if s.partner is None],
              "perpetual only": [p for p in perp if p.partner is None]}
    placebo = [Shock("placebo", r["placebo_us"], r["shock_direction"], r["btc_trade_time_us"], r)
               for r in read_rows(args.spot / "placebo.csv.gz")]
    resampler = Resampler([s.hour for s in spot + perp + placebo])
    placebo_share = resampler.share(placebo, [label(row_result(p.row), 250 * MS) for p in placebo])
    responses = {}
    for name, members in groups.items():
        share = resampler.share(members, [label(row_result(m.row), 250 * MS) for m in members])
        responses[name] = {"shocks": len(members)} | excess(share, placebo_share)
    joint_lags = [(row_result(s.row), row_result(p.row)) for s, p in pairs]
    both = [(a[0], b[0]) for a, b in joint_lags if a and b and a[0] is not None and b[0] is not None]
    lag_gap = np.asarray([b - a for a, b in both], dtype=float) / MS
    summary = {
        "basis": "Binance spot trade time and Binance USD-M side-based midpoint time; both are Binance clocks",
        "match_rule": "same sign, nearest trigger within ±500 ms, one-to-one",
        "shocks": {"spot": len(spot), "perpetual": len(perp), "joint": len(pairs),
                   "spot_only": len(groups["spot only"]), "perpetual_only": len(groups["perpetual only"])},
        "spot_minus_perp_timing": {key: timing(pairs, key) for key in ("ts", "last_trade", "onset")},
        "polymarket_response_by_250ms": responses,
        "joint_lag_perp_trigger_minus_spot_trigger_ms": {
            "pairs_with_both_responses": int(len(lag_gap)),
            "median": finite(np.median(lag_gap)) if len(lag_gap) else None,
            "p25": finite(np.percentile(lag_gap, 25)) if len(lag_gap) else None,
            "p75": finite(np.percentile(lag_gap, 75)) if len(lag_gap) else None},
        "bootstrap": "UTC hours, 2,000 draws, seed 421; placebo is the spot run's",
    }
    args.out.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    print(json.dumps({k: summary[k] for k in ("shocks", "spot_minus_perp_timing")}, indent=2))
    for name, row in responses.items():
        ci = row["real"]["ci_95"] or (np.nan, np.nan)
        print(f"{name}: n={row['shocks']} response {row['real']['share']:.3f} [{ci[0]:.3f}, {ci[1]:.3f}]"
              f" excess {row['excess']:.3f}")
    print("joint lag gap", summary["joint_lag_perp_trigger_minus_spot_trigger_ms"])


if __name__ == "__main__":
    main()
