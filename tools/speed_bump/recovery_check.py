"""Explore quote re-entry using the already frozen stale-quote gate."""

from argparse import ArgumentParser
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from .replay import FILL_MODES, decisions, paired_fill_cost, run_replay
from .run import HOLDOUT, THRESHOLD_BPS, dump
from .study import anchor_prices
from .tape import book_states, load_markets, load_oracle, load_reference, parquet_by_market, trades


def compare_day(args):
    root, day, slugs, ticks = args
    markets = [m for m in load_markets(root) if m.slug in slugs]
    book_rows = parquet_by_market(root, "l2", day, slugs)
    trade_rows = parquet_by_market(root, "trades", day, slugs)
    oracle, ref = load_oracle(root, day), load_reference(root, day)
    shocks = list(ref.jumps(THRESHOLD_BPS))
    times = [j.ts for j in shocks]
    data = []
    for market in markets:
        states, _ = book_states(market, book_rows.pop(market.slug))
        prints = trades(market, trade_rows.pop(market.slug, []))
        strike, ready, basis, _ = anchor_prices(market, oracle, ref)
        frames = decisions(market, ref, shocks[bisect_left(times, market.start):bisect_left(times, market.end)],
                           strike, ready, basis)
        for mode in FILL_MODES:
            fixed = run_replay(market, states, prints, frames, "stale", 100, mode, ticks)
            restored = run_replay(market, states, prints, frames, "recover", 100, mode, ticks)
            if fixed.uncertain or restored.uncertain:
                continue
            harmful, favorable = paired_fill_cost(fixed, restored)
            data.append({"asset": market.slug, "fill_mode": mode, "fixed_pnl": float(fixed.pnl),
                         "recovery_pnl": float(restored.pnl), "fixed_side_seconds": fixed.side_seconds,
                         "recovery_side_seconds": restored.side_seconds, "harmful_shares_avoided": harmful,
                         "favorable_shares_missed": favorable})
    return data


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("data/local/speed-bump/run"))
    parser.add_argument("--raw", type=Path, default=Path("data/local/speed-bump/raw"))
    args = parser.parse_args()
    config = json.loads((args.run / "frozen-rule.json").read_text())
    dates = defaultdict(set)
    for path in sorted(args.run.glob("day-*.json")):
        source = json.loads(path.read_text())
        if source["day"] >= HOLDOUT:
            dates[source["day"]].update(row["market"] for row in source["execution"])
    jobs = [(args.raw, day, slugs, config["stale_ticks"]) for day, slugs in dates.items() if slugs]
    with ProcessPoolExecutor(max_workers=2) as pool:
        rows = [row for batch in pool.map(compare_day, jobs) for row in batch]
    summary = []
    for mode in FILL_MODES:
        included = [row for row in rows if row["fill_mode"] == mode]
        aggregate = {key: sum(r[key] for r in included) for key in (
            "fixed_pnl", "recovery_pnl", "fixed_side_seconds", "recovery_side_seconds",
            "harmful_shares_avoided", "favorable_shares_missed")}
        summary.append({"fill_mode": mode, "markets": len(included), **aggregate})
    dump(args.run / "recovery-summary.json", {"status": "exploratory follow-up on previously inspected days",
         "delay_ms": 100, "stale_ticks": config["stale_ticks"], "dates": list(dates), "scenarios": summary})
    print(summary)


if __name__ == "__main__":
    main()
