"""Audit stored venue settings for a fixed sample of listed crypto contracts."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path

from tools.crypto_updown_config_census import CLOB_MARKET_INFO, GAMMA_EVENTS, get_json
from tools.fetch_speed_bump_data import days

from .tape import CUTOFF, SECOND, iso, load_markets


def fetch(market):
    requested = {"market": market.slug, "start_utc": iso(market.start)}
    try:
        lookup = get_json(GAMMA_EVENTS, {"slug": market.slug}, attempts=2)
        if not lookup:
            return requested | {"status": "missing"}
        row = next(r for e in lookup for r in e["markets"] if r["slug"] == market.slug)
        info = get_json(CLOB_MARKET_INFO + row["conditionId"], attempts=2)
        return requested | {
            "status": "ok", "condition_id": row["conditionId"], "outcomes": row.get("outcomes"),
            "tokens": row.get("clobTokenIds"), "historical_description": row.get("description", ""),
            "fee_rate_stored": (info.get("fd") or {}).get("r"), "maker_fee_stored": info.get("mbf"),
            "taker_only_stored": (info.get("fd") or {}).get("to"), "delay_flag_stored": info.get("itode", False),
            "rewards_max_spread_stored": row.get("rewardsMaxSpread"),
            "rewards_min_size_stored": row.get("rewardsMinSize"),
            "minimum_order_size_stored": row.get("orderMinSize"),
            "initial_tick_stored": row.get("orderPriceMinTickSize"),
        }
    except (ValueError, LookupError, StopIteration, OSError) as error:
        return requested | {"status": "error", "error": str(error)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--raw", type=Path, default=Path("data/local/speed-bump/raw"))
    parser.add_argument("--out", type=Path, default=Path("data/local/speed-bump/configuration.json"))
    args = parser.parse_args()
    calendar = set(days(args.start, args.end))
    markets = [m for m in load_markets(args.raw) if iso(m.start)[:10] in calendar and
               (m.start % (6 * 3600 * SECOND) == 0 or abs(m.start - CUTOFF) <= 300 * SECOND)]
    with ThreadPoolExecutor(max_workers=3) as work:
        results = list(work.map(fetch, markets))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({
        "retrieved_utc": datetime.now(timezone.utc).isoformat(),
        "sampling": "every six UTC hours plus the three windows centered on the August 17 cutoff",
        "source": "current public API values stored for resolved contracts",
        "samples": results,
    }, indent=2) + "\n")
    print(f"{sum(r['status'] == 'ok' for r in results)}/{len(results)} configuration lookups succeeded")


if __name__ == "__main__":
    main()
