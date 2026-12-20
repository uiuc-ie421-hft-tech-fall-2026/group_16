#!/usr/bin/env python3
"""Census the CLOB configuration of Polymarket crypto up/down markets.

Each ``--range TENOR START END STEP`` walks an America/New_York wall-clock grid,
resolves ``{asset}-updown-{tenor}-{unix_start}`` through Gamma, and reads the
public CLOB market-info record. The output keeps the fields that matter for
latency studies: the taker-delay flag (``itode``), the Blockaid-check flag
(``ibce``), the liquidity-reward settings, and the taker fee rate. Public
endpoints only; no credentials are used.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import time
from typing import Any
from zoneinfo import ZoneInfo

import requests


GAMMA_EVENTS = "https://gamma-api.polymarket.com/events"
CLOB_MARKET_INFO = "https://clob.polymarket.com/clob-markets/"
EASTERN = ZoneInfo("America/New_York")
TENOR_MINUTES = {"5m": 5, "15m": 15, "4h": 240}
HEADERS = {"User-Agent": "hft-research/1.0", "Accept": "application/json"}
SETTINGS = ("taker_delay", "blockaid_check", "rewards_min_size", "rewards_max_spread", "taker_fee_rate")


def parse_step(text: str) -> timedelta:
    units = {"m": "minutes", "h": "hours", "d": "days"}
    if len(text) < 2 or text[-1] not in units or not text[:-1].isdigit() or int(text[:-1]) == 0:
        raise ValueError(f"invalid step {text!r}; use for example 15m, 4h or 1d")
    return timedelta(**{units[text[-1]]: int(text[:-1])})


def parse_local(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=EASTERN)


def grid(tenor: str, start: datetime, end: datetime, step: timedelta) -> list[datetime]:
    """Wall-clock window starts; aware datetime + timedelta keeps local time across DST."""
    if tenor not in TENOR_MINUTES:
        raise ValueError(f"unsupported tenor {tenor!r}; choose from {', '.join(TENOR_MINUTES)}")
    points, cursor = [], start
    while cursor <= end:
        if (cursor.hour * 60 + cursor.minute) % TENOR_MINUTES[tenor]:
            raise ValueError(f"{cursor:%Y-%m-%d %H:%M} ET is not a {tenor} window start")
        points.append(cursor)
        cursor += step
    return points


def get_json(url: str, params: dict[str, str] | None = None, attempts: int = 4) -> Any:
    for attempt in range(attempts):
        try:
            response = requests.get(url, params=params, headers=HEADERS, timeout=30)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError):
            if attempt == attempts - 1:
                raise
            time.sleep(1.5 * (attempt + 1))
    raise AssertionError("unreachable")


def probe(asset: str, tenor: str, local_start: datetime) -> dict[str, Any]:
    start_utc = local_start.astimezone(timezone.utc)
    slug = f"{asset}-updown-{tenor}-{int(start_utc.timestamp())}"
    row: dict[str, Any] = {
        "tenor": tenor,
        "start_et": local_start.strftime("%Y-%m-%d %H:%M"),
        "start_utc": start_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "slug": slug,
    }
    try:
        events = get_json(GAMMA_EVENTS, {"slug": slug})
        if not events:
            return {**row, "status": "no_event"}
        market = events[0]["markets"][0]
        info = get_json(CLOB_MARKET_INFO + market["conditionId"])
    except (requests.RequestException, ValueError, KeyError, IndexError) as error:
        return {**row, "status": f"error: {error}"}
    return {
        **row,
        "status": "ok",
        "condition_id": market["conditionId"],
        "volume": round(float(market.get("volume") or 0), 2),
        "accepting_orders_since": info.get("aot"),
        "taker_delay": bool(info.get("itode", False)),
        "blockaid_check": bool(info.get("ibce", False)),
        "rewards_min_size": market.get("rewardsMinSize"),
        "rewards_max_spread": market.get("rewardsMaxSpread"),
        "taker_fee_rate": (info.get("fd") or {}).get("r"),
    }


def regimes(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Collapse time-ordered probes per tenor into runs of identical settings."""
    by_tenor: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["status"] == "ok":
            by_tenor[row["tenor"]].append(row)
    result = {}
    for tenor, items in sorted(by_tenor.items()):
        runs: list[dict[str, Any]] = []
        for row in sorted(items, key=lambda item: item["start_utc"]):
            settings = {key: row[key] for key in SETTINGS}
            if not runs or {key: runs[-1][key] for key in SETTINGS} != settings:
                runs.append({"first_start_utc": row["start_utc"], **settings, "probes": 0})
            runs[-1]["last_start_utc"] = row["start_utc"]
            runs[-1]["probes"] += 1
        result[tenor] = runs
    return result


def write_report(path: Path, report: dict[str, Any], rows: list[dict[str, Any]] | None) -> None:
    """Indented header; probe rows, when included, as one compact JSON object per line."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if rows is None:
        path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        return
    head = json.dumps({**report, "rows": "__ROWS__"}, indent=2, sort_keys=True)
    body = ",\n".join("    " + json.dumps(row, sort_keys=True) for row in rows)
    path.write_text(head.replace('"__ROWS__"', "[\n" + body + "\n  ]") + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--asset", default="btc", help="slug asset prefix, for example btc or eth")
    parser.add_argument("--range", dest="ranges", nargs=4, action="append", required=True,
                        metavar=("TENOR", "START_ET", "END_ET", "STEP"),
                        help='for example: 4h "2026-08-03 00:00" "2026-09-07 20:00" 4h')
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--output", type=Path, required=True, help="full report including every probe row")
    parser.add_argument("--summary-output", type=Path, help="optional compact report without probe rows")
    args = parser.parse_args()

    jobs: list[tuple[str, datetime]] = []
    try:
        for tenor, start, end, step in args.ranges:
            jobs.extend((tenor, point) for point in grid(tenor, parse_local(start), parse_local(end), parse_step(step)))
    except ValueError as error:
        parser.error(str(error))
    jobs = sorted(set(jobs), key=lambda job: (job[0], job[1]))

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        rows = list(executor.map(lambda job: probe(args.asset, *job), jobs))

    counts = {}
    for tenor in sorted({row["tenor"] for row in rows}):
        items = [row for row in rows if row["tenor"] == tenor]
        status = Counter(row["status"] if row["status"] in ("ok", "no_event") else "error" for row in items)
        delay = Counter(row["taker_delay"] for row in items if row["status"] == "ok")
        counts[tenor] = {"probes": len(items), **status,
                         "taker_delay_true": delay[True], "taker_delay_false": delay[False]}
        print(f"{tenor}: {counts[tenor]}")
    summary = regimes(rows)
    for tenor, runs in summary.items():
        print(f"{tenor}: {len(runs)} setting regimes")
        for run in runs[:12]:
            print(f"  {run['first_start_utc']} .. {run['last_start_utc']} ({run['probes']}): "
                  + ", ".join(f"{key}={run[key]}" for key in SETTINGS))
        if len(runs) > 12:
            print(f"  ... {len(runs) - 12} more")

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "asset": args.asset,
        "ranges": [{"tenor": t, "start_et": s, "end_et": e, "step": p} for t, s, e, p in args.ranges],
        "sources": {"gamma_events": GAMMA_EVENTS, "clob_market_info": CLOB_MARKET_INFO + "{condition_id}"},
        "field_notes": {
            "taker_delay": "CLOB itode; omitted (false) when the market has no taker order delay",
            "blockaid_check": "CLOB ibce; documented as 'Whether Blockaid check is enabled'",
            "rewards_min_size": "Gamma rewardsMinSize; 0 means no liquidity-reward program",
            "rewards_max_spread": "Gamma rewardsMaxSpread in cents; 0 means no liquidity-reward program",
            "taker_fee_rate": "CLOB fd.r, fee = C x rate x p(1-p) on takers",
            "config_timing": "Values are today's stored market configuration, not a matching-engine log",
        },
        "counts": counts,
        "regimes": summary,
    }
    write_report(args.output, report, rows)
    print(f"wrote {args.output}")
    if args.summary_output:
        write_report(args.summary_output, report, None)
        print(f"wrote {args.summary_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
