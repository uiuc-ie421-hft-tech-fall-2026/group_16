"""Fetch the pinned PMData sample and public Binance reference archives."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
from time import sleep
from urllib.request import Request, urlopen

RELEASE = "f846bf0a142e3697b463b28f327542d315ea0d7f"
PMDATA = (
    "https://huggingface.co/datasets/mileswangs/"
    f"polymarket-btc-updown-5m-orderbook-tick-data/resolve/{RELEASE}"
)
BINANCE = "https://data.binance.vision/data/spot/daily/aggTrades/BTCUSDT"
# USD-M perpetual archives share the spot file names, so they are stored under a subdirectory.
BINANCE_PERP = "https://data.binance.vision/data/futures/um/daily/aggTrades/BTCUSDT"
PERP_DIR = "um"
FIRST_DAY, LAST_DAY = date(2026, 8, 8), date(2026, 8, 21)


def days(first, last):
    current = date.fromisoformat(first)
    end = date.fromisoformat(last)
    if current > end or current < FIRST_DAY or end > LAST_DAY:
        raise ValueError(f"Choose UTC dates from {FIRST_DAY} through {LAST_DAY}.")
    while current <= end:
        yield current.isoformat()
        current += timedelta(days=1)


def binance_archives(dates, perp=False):
    base, folder = (BINANCE_PERP, f"{PERP_DIR}/") if perp else (BINANCE, "")
    for day in dates:
        archive = f"BTCUSDT-aggTrades-{day}.zip"
        yield folder + archive, f"{base}/{archive}"
        yield folder + archive + ".CHECKSUM", f"{base}/{archive}.CHECKSUM"


def sources(dates, perp=False):
    if perp:
        yield from binance_archives(dates, perp=True)
        return
    yield "markets.parquet", f"{PMDATA}/markets.parquet?download=true"
    for day in dates:
        for stream in ("l2", "trades", "chainlink_streams_twap60s"):
            file = "BTCUSD.parquet" if stream.startswith("chainlink") else "part-0.parquet"
            yield f"{stream}-{day}.parquet", f"{PMDATA}/{stream}/date={day}/{file}?download=true"
        yield from binance_archives([day])


def digest(path):
    h = sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(root, source):
    name, url = source
    target = root / name
    tmp = root / (name + ".downloading")
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        for attempt in range(3):
            try:
                request = Request(url, headers={"User-Agent": "IE421-Research/1.0"})
                with urlopen(request, timeout=120) as response, tmp.open("wb") as output:
                    for chunk in iter(lambda: response.read(1024 * 1024), b""):
                        output.write(chunk)
                if not tmp.stat().st_size:
                    raise ValueError(f"empty download: {name}")
                tmp.replace(target)
                break
            except (OSError, ValueError):
                tmp.unlink(missing_ok=True)
                if attempt == 2:
                    raise
                sleep(2 ** attempt)
    print(f"{name}: {target.stat().st_size:,} bytes", flush=True)
    return {"name": name, "url": url, "bytes": target.stat().st_size, "sha256": digest(target)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--out", type=Path, default=Path("data/local/speed-bump/raw"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--perp", action="store_true",
                        help="Fetch only the Binance USD-M BTCUSDT perpetual aggregate trades")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    dates = list(days(args.start, args.end))
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        files = list(executor.map(lambda item: download(args.out, item), sources(dates, args.perp)))
    by_name = {file["name"]: file for file in files}
    prefix = f"{PERP_DIR}/" if args.perp else ""
    for day in dates:
        name = f"{prefix}BTCUSDT-aggTrades-{day}.zip"
        expected = (args.out / (name + ".CHECKSUM")).read_text().split()[0]
        if expected.lower() != by_name[name]["sha256"]:
            raise ValueError(f"Binance checksum mismatch for {name}")
    label = "perp-" if args.perp else ""
    manifest = args.out / f"manifest-{label}{args.start}-{args.end}.json"
    release = BINANCE_PERP if args.perp else RELEASE
    manifest.write_text(json.dumps({"release": release, "dates": dates, "files": files}, indent=2) + "\n")


if __name__ == "__main__":
    main()
