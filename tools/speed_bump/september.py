"""Separate BTC and ETH top-of-book timing checks for the September delay increase."""

from argparse import ArgumentParser
from bisect import bisect_left
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from itertools import groupby
import json
from pathlib import Path

import pyarrow.parquet as pq

from tools.crypto_updown_config_census import GAMMA_EVENTS, get_json
from tools.fetch_speed_bump_data import digest, download

from .run import THRESHOLD_BPS, dump
from .study import OFFSETS, comparison
from .study import move_observation
from .tape import Market, ONE, SECOND, State, Trade, ZERO, integer_columns, load_reference

DAY = "2026-09-04"
MIDNIGHT = int(datetime(2026, 9, 4, tzinfo=timezone.utc).timestamp()) * SECOND
CUTOFF = MIDNIGHT + 14 * 3600 * SECOND
HOURS = range(12, 16)


def crypto_file(root, hour):
    hh = f"{hour:02}"
    base = f"https://dl.pendulumflow.com/v3.1/{DAY}/{hh}/"
    manifest = root / f"{hh}.manifest.json"
    if not manifest.exists():
        download(root, (manifest.name, base + f"{DAY}T{hh}.manifest.json"))
    data = json.loads(manifest.read_text())
    entries = [x for x in data["files"] if x.get("role") == "lean" and x.get("category") == "crypto"]
    if not entries:
        raise ValueError(f"no crypto file listed for {hh}")
    for entry in entries:
        file = root / entry["file"]
        if not file.exists():
            download(root, (file.name, base + file.name))
        if digest(file) != entry["sha256"]:
            raise ValueError(f"checksum mismatch for {file.name}")
        yield file


def archive_reference(root, pair):
    name = f"{pair}-aggTrades-{DAY}.zip"
    base = f"https://data.binance.vision/data/spot/daily/aggTrades/{pair}/"
    for item in (name, name + ".CHECKSUM"):
        if not (root / item).exists():
            download(root, (item, base + item))
    if digest(root / name) != (root / (name + ".CHECKSUM")).read_text().split()[0]:
        raise ValueError(f"checksum mismatch for {name}")
    return load_reference(root, DAY, pair)


def resolve(market):
    events = get_json(GAMMA_EVENTS, {"slug": market.slug}, attempts=2)
    raw = next((r for e in events for r in e["markets"] if r["slug"] == market.slug), None)
    if not raw:
        return None
    outcomes = json.loads(raw["outcomes"])
    up = next(i for i, label in enumerate(outcomes) if label.lower() in ("up", "yes"))
    ids = json.loads(raw["clobTokenIds"])
    return (market.slug, {
        "condition": raw["conditionId"].removeprefix("0x"), "up": f"{int(ids[up]):064x}",
        "down": f"{int(ids[1-up]):064x}", "reward_max_spread_stored": raw.get("rewardsMaxSpread"),
    })


def observe_tape(rows, up, down):
    states, prints = [], []
    seen = set()
    relevant = [r for r in rows if r["asset_id"] in (up, down)]
    for timestamp, grouped in groupby(sorted(relevant, key=lambda r: (r["timestamp"], r["row_ordinal"])),
                                      key=lambda r: r["timestamp"]):
        ts = timestamp * 1000
        latest = None
        for row in grouped:
            received = ts + 1000 * (row["recv_lag_ms"] or 0)
            binary_flip = row["asset_id"] == down
            if row["event_type"] in ("price_change", "best_bid_ask"):
                bid, ask = row["best_bid"], row["best_ask"]
                if binary_flip:
                    bid, ask = (None if ask is None else ONE - ask), (None if bid is None else ONE - bid)
                # This adapter uses only reported best prices. Displayed sizes are not used.
                bids = ((bid, ZERO),) if bid is not None and ZERO < bid < ONE else ()
                asks = ((ask, ZERO),) if ask is not None and ZERO < ask < ONE else ()
                valid = not (bids and asks and bids[0][0] >= asks[0][0])
                latest = State(ts, received, bids, asks, Decimal(".01"), valid)
            elif row["event_type"] == "last_trade_price" and row["side"] in ("BUY", "SELL"):
                direction = 1 if row["side"] == "BUY" else -1
                price, quantity = row["price"], row["size"]
                if price is None or quantity is None:
                    continue
                if binary_flip:
                    price, direction = ONE - price, -direction
                key = (ts, direction, price, quantity, row["transaction_hash"])
                if key in seen:
                    continue
                seen.add(key)
                prints.append(Trade(ts, received, price, quantity, direction))
        if latest:
            if states and latest.ts - states[-1].ts > 2 * SECOND:
                prev = states[-1]
                states.append(State(prev.ts + 2 * SECOND, prev.received, prev.bids, prev.asks, prev.tick, False))
            states.append(latest)
    return states, prints


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/local/speed-bump/september"))
    parser.add_argument("--fetch", action="store_true", help="Resolve market IDs via public Polymarket metadata")
    args = parser.parse_args()
    root = args.root
    root.mkdir(parents=True, exist_ok=True)
    markets = {
        asset: [Market(f"{asset}-updown-5m-{start // SECOND}", start, start + 300 * SECOND, None)
                for start in range(MIDNIGHT + min(HOURS) * 3600 * SECOND,
                                   MIDNIGHT + (max(HOURS) + 1) * 3600 * SECOND, 300 * SECOND)]
        for asset in ("btc", "eth")
    }
    settings = root / "market-map.json"
    if args.fetch:
        with ThreadPoolExecutor(max_workers=3) as pool:
            found = [result for result in pool.map(resolve, markets["btc"] + markets["eth"]) if result]
        dump(settings, dict(found))
    mapping = json.loads(settings.read_text())
    by_id = {bytes.fromhex(x["condition"]): slug for slug, x in mapping.items()}
    columns = ["market", "asset_id", "event_type", "timestamp", "row_ordinal", "recv_lag_ms",
               "best_bid", "best_ask", "side", "price", "size", "transaction_hash"]
    extracted = {}
    for hour in HOURS:
        for file in crypto_file(root, hour):
            table = pq.read_table(file, columns=columns, filters=[
                ("market", "in", list(by_id)), ("event_type", "in", ["price_change", "best_bid_ask", "last_trade_price"])])
            table = integer_columns(table, ("timestamp",))
            for row in table.to_pylist():
                extracted.setdefault(by_id[row["market"]], []).append(row)
    summary = {}
    for asset, contracts in markets.items():
        reference = archive_reference(root, f"{asset.upper()}USDT")
        jumps = list(reference.jumps(THRESHOLD_BPS))
        jump_times = [j.ts for j in jumps]
        findings = []
        cover = Counter()
        for contract in contracts:
            if contract.slug not in mapping:
                continue
            cover["market_ids_resolved"] += 1
            ids = mapping[contract.slug]
            cover["stored_rewards_off"] += ids["reward_max_spread_stored"] == 0
            rows = extracted.pop(contract.slug, ())
            states, prints = observe_tape(rows, bytes.fromhex(ids["up"]), bytes.fromhex(ids["down"]))
            cover["markets_with_quotes_and_trades"] += bool(states and prints)
            cover["quote_rows"] += len(states)
            cover["trades"] += len(prints)
            for jump in jumps[bisect_left(jump_times, contract.start):bisect_left(jump_times, contract.end)]:
                for offset in OFFSETS:
                    result = move_observation(contract, states, prints, jump, offset)
                    if result:
                        findings.append(result)
        summary[asset] = {
            "coverage": dict(cover), "threshold_bps": THRESHOLD_BPS,
            "offsets": {str(offset // 1000): comparison([r for r in findings if r["offset_us"] == offset],
                                                       CUTOFF, 2 * 3600 * SECOND) for offset in OFFSETS},
            "limitations": "Same-day exploratory check with four hours of BBO and prints. Recorder/venue clocks differ "
                           "from Binance; this sample does not identify market-level effects or portfolio returns.",
        }
    dump(root / "september-summary.json", summary)
    print({asset: data["coverage"] for asset, data in summary.items()})


if __name__ == "__main__":
    main()
