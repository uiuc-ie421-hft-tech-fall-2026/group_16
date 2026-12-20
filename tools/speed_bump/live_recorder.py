"""Record public Binance spot trades and Polymarket BTC 5-minute quotes on one machine (analysis plan S11).

Public market-data WebSockets only: no credentials and no execution connection. Every message carries this
machine's UTC wall-clock and monotonic receipt times next to the venue's own timestamps. Each five-minute
contract gets its own Polymarket connection, opened before the contract starts and closed after it ends, so
rollovers leave no gap. Output rotates every five minutes, so an interrupted run keeps every closed file.
"""

from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timezone
import gzip
import json
import platform
from pathlib import Path
from queue import Empty, Full, Queue
import subprocess
import sys
from threading import Event, Thread
from time import monotonic, time

import requests

from tools.crypto_updown_config_census import EASTERN, probe
from .shadow import BINANCE, POLYMARKET, observe, poly_quote

TENOR = 300
LEAD_IN = 30
TAIL = 5
LOOKUP_AHEAD = 120
MAX_MINUTES = 240


def contract(start):
    slug = f"btc-updown-5m-{start}"
    response = requests.get("https://gamma-api.polymarket.com/events", params={"slug": slug}, timeout=12)
    response.raise_for_status()
    market = response.json()[0]["markets"][0]
    tokens, outcomes = json.loads(market["clobTokenIds"]), json.loads(market["outcomes"])
    up = tokens[next(i for i, label in enumerate(outcomes) if label.lower() in ("up", "yes"))]
    settings = probe("btc", "5m", datetime.fromtimestamp(start, timezone.utc).astimezone(EASTERN))
    return {"slug": slug, "start": start, "up_token": up, "condition_id": market.get("conditionId"),
            "taker_delay": settings.get("taker_delay"), "settings_status": settings.get("status")}


def clock_check(server="time.apple.com"):
    """Query, never set, the system clock offset against a public NTP server."""
    try:
        done = subprocess.run(["sntp", server], capture_output=True, text=True, timeout=20)
        text = (done.stdout or done.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        text = f"unavailable: {type(exc).__name__}"
    return {"server": server, "utc": datetime.now(timezone.utc).isoformat(), "output": text}


class Writer:
    """Gzipped JSON lines, one file per five-minute chunk of receipt time."""

    def __init__(self, folder):
        self.folder, self.chunk, self.stream, self.files = folder, None, None, []

    def write(self, record):
        chunk = record["receive_utc_us"] // (TENOR * 1_000_000)
        if chunk != self.chunk:
            self.close()
            name = f"capture-{chunk * TENOR}.jsonl.gz"
            self.stream, self.chunk = gzip.open(self.folder / name, "wt", encoding="utf-8"), chunk
            self.files.append(name)
        self.stream.write(json.dumps(record, separators=(",", ":")) + "\n")

    def close(self):
        if self.stream:
            self.stream.close()
            self.stream = None


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=int, default=180)
    parser.add_argument("--out", type=Path, default=Path("data/local/btc-lead-lag/live"))
    args = parser.parse_args()
    if not 1 <= args.minutes <= MAX_MINUTES:
        parser.error(f"--minutes must be between 1 and {MAX_MINUTES}")
    started = datetime.now(timezone.utc)
    folder = args.out / started.strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(parents=True, exist_ok=False)
    meta = {"policy": "public market data only; no credentials, no orders, no execution connection",
            "endpoints": {"binance": BINANCE, "polymarket": POLYMARKET},
            "observer": {"system": platform.system(), "machine": platform.machine(),
                         "python": platform.python_version(), "location": "Champaign, Illinois (user laptop)"},
            "started_utc": started.isoformat(), "requested_minutes": args.minutes,
            "clock_before": clock_check(), "contracts": []}
    print(json.dumps(meta["clock_before"]), flush=True)
    stats, queue, stop_all = Counter(), Queue(maxsize=200_000), Event()
    tokens, open_contracts, known = {}, {}, {}
    threads = [Thread(target=observe, args=("binance", BINANCE, queue, stop_all, stats), daemon=True)]
    threads[0].start()
    deadline = monotonic() + args.minutes * 60
    writer = Writer(folder)

    def schedule(now):
        first = int(now) - int(now) % TENOR
        for start in (first, first + TENOR):
            if start in known or (start > now and start - now > LOOKUP_AHEAD):
                continue
            try:
                known[start] = contract(start)
                meta["contracts"].append(known[start])
                tokens[known[start]["up_token"]] = known[start]["slug"]
            except (OSError, ValueError, KeyError, IndexError, StopIteration, requests.RequestException):
                stats["contract_lookup_errors"] += 1
        for start, info in known.items():
            if start not in open_contracts and now >= start - LEAD_IN and now < start + TENOR + TAIL:
                done = Event()
                subscribe = {"assets_ids": [info["up_token"]], "type": "market", "custom_feature_enabled": True}
                job = Thread(target=observe, args=("polymarket", POLYMARKET, queue, done, stats, subscribe),
                             daemon=True)
                job.start()
                open_contracts[start] = (done, job)
                stats["polymarket_contract_connections"] += 1
        for start, (done, _) in list(open_contracts.items()):
            if now >= start + TENOR + TAIL:
                done.set()
                del open_contracts[start]

    next_check = 0.0
    try:
        while monotonic() < deadline:
            if monotonic() >= next_check:
                schedule(time())
                next_check = monotonic() + 1
            try:
                name, received, monotonic_ns, frame = queue.get(timeout=.25)
            except Empty:
                continue
            stats[f"{name}_frames"] += 1
            record = {"source": name, "receive_utc_us": received, "receive_monotonic_ns": monotonic_ns,
                      "message": frame}
            if name == "polymarket":
                assets = {e.get("asset_id") for e in (frame if isinstance(frame, list) else [frame])
                          if isinstance(e, dict)}
                assets |= {row.get("asset_id") for e in (frame if isinstance(frame, list) else [frame])
                           if isinstance(e, dict) for row in e.get("price_changes", [])}
                record["contracts"] = sorted(tokens[a] for a in assets if a in tokens)
                for event in frame if isinstance(frame, list) else [frame]:
                    for token in tokens:
                        if isinstance(event, dict) and poly_quote(event, token):
                            stats["up_quotes"] += 1
            writer.write(record)
    except KeyboardInterrupt:
        stats["interrupted"] += 1
    finally:
        stop_all.set()
        for done, _ in open_contracts.values():
            done.set()
        writer.close()
    meta |= {"finished_utc": datetime.now(timezone.utc).isoformat(), "clock_after": clock_check(),
             "files": writer.files, "counts": dict(stats)}
    (folder / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(json.dumps({k: meta[k] for k in ("finished_utc", "clock_after", "counts")}, indent=2), flush=True)
    if not stats["binance_frames"] or not stats["up_quotes"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
