"""Fetch the October 17 to November 8, 2026 recording: only the columns and rows the study uses.

Source: Hugging Face dataset Fahri-5/updown-5m-polymarket-raw (CC0 1.0), pinned to one revision. One
program on one server logged Polymarket's five-minute BTC contract and Binance BTCUSDT, and stamped both
feeds' arrivals with the same clock in whole milliseconds.

Each source file is read by byte range, one row group at a time. The Polymarket output keeps the Up
token's quotes and every trade print. The Binance output keeps trades. Public data only: no account, no
key. Output goes to data/local, which git ignores.
"""

from __future__ import annotations

import argparse
from collections import deque
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from datetime import date, timedelta
import io
import json
from pathlib import Path
import struct
import threading
import time

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import requests

REPO = "Fahri-5/updown-5m-polymarket-raw"
REVISION = "1b133075d2e2e73c360ead41ec73a0c7a208450a"
HUB = f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}"
API = f"https://huggingface.co/api/datasets/{REPO}/revision/{REVISION}?blobs=true"
FIRST, LAST = date(2026, 10, 17), date(2026, 11, 8)
DAYS = [str(FIRST + timedelta(i)) for i in range((LAST - FIRST).days + 1)]
OUT = Path("data/local/recorder-oct2026")
QUOTE = ["conditionId", "outcome", "bestBid", "bestAsk", "exchangeTimestampMs", "receivedTimestampMs"]
QUOTE += ["eventType", "tradePrice", "tradeSize", "tradeSide"]
TRADE = ["type", "source", "price", "quantity", "exchangeTimestampMs", "receivedTimestampMs", "tradeId"]
COLUMNS = {"polymarket": QUOTE, "btc": TRADE}
HOLE = 128 << 10  # Read through gaps this small rather than send another request.
FETCHERS = 4


class Source:
    """Range reads of one remote file through its resolved address, renewed when it expires."""

    def __init__(self, path):
        self.path, self.address, self.lock = path, None, threading.Lock()
        self.local = threading.local()

    def session(self):
        if not hasattr(self.local, "session"):
            self.local.session = requests.Session()
            self.local.session.headers["User-Agent"] = "python-requests"
        return self.local.session

    def resolve(self, stale=None):
        with self.lock:
            if self.address is None or self.address == stale:
                url = f"{HUB}/{self.path}"
                r = self.session().get(url, headers={"Range": "bytes=0-0"}, timeout=40)
                r.raise_for_status()
                self.address = r.url
            return self.address

    def read(self, span):
        """Bytes for an inclusive 'a-b' or suffix '-n' range, with the file size."""
        for attempt in range(6):
            address = None
            try:
                address = self.resolve()
                r = self.session().get(address, headers={"Range": f"bytes={span}"}, timeout=60)
                if r.status_code == 206:
                    return r.content, int(r.headers["Content-Range"].split("/")[1])
                if r.status_code in (401, 403):
                    self.resolve(stale=address)
            except requests.RequestException:
                pass
            time.sleep(0.5 * 2**attempt)
        raise RuntimeError(f"Cannot read {self.path} bytes={span}")


class Sparse(io.RawIOBase):
    """A read-only view of a remote file that holds only the ranges already fetched."""

    def __init__(self, size, parts):
        self.size, self.parts, self.pos = size, parts, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = offset + (0, self.pos, self.size)[whence]
        return self.pos

    def read(self, n=-1):
        n = self.size - self.pos if n is None or n < 0 else min(n, self.size - self.pos)
        for start, block in self.parts:
            if start <= self.pos and self.pos + n <= start + len(block):
                at = self.pos - start
                self.pos += n
                return block[at : at + n]
        raise ValueError("Parquet asked for bytes that were not fetched")


def footer(source):
    tail, size = source.read("-1048576")
    need = struct.unpack("<I", tail[-8:-4])[0] + 8
    if need > len(tail):
        tail, size = source.read(f"-{need}")
    return size, pq.ParquetFile(pa.BufferReader(b"PAR1" + tail[-need:])).metadata


def spans(group, columns):
    """Byte ranges covering the wanted column chunks, joined across small holes."""
    want = []
    for i in range(group.num_columns):
        col = group.column(i)
        if col.path_in_schema.split(".")[0] in columns:
            start = min(x for x in (col.dictionary_page_offset, col.data_page_offset) if x)
            want.append([start, start + col.total_compressed_size])
    want.sort()
    out = [want[0]]
    for a, b in want[1:]:
        if a - out[-1][1] <= HOLE:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def keep(kind, table):
    """The rows the study uses, without columns that are constant afterwards."""
    if kind == "btc":
        mine = pc.and_(pc.equal(table["type"], "trade"), pc.equal(table["source"], "binance"))
        return table.filter(mine).drop_columns(["type", "source"])
    quote = pc.and_(pc.equal(table["outcome"], "UP"), pc.not_equal(table["eventType"], "last_trade_price"))
    return table.filter(pc.or_(quote, pc.equal(table["eventType"], "last_trade_price")))


def fetch(kind, day, out):
    """Project one day of one feed. The finished file appears only when every row group is in it."""
    path, target = f"{kind}/{day}.parquet", Path(out) / kind / f"{day}.parquet"
    record = target.with_suffix(".json")
    if target.exists() and record.exists():
        return json.loads(record.read_text())
    target.parent.mkdir(parents=True, exist_ok=True)
    started, source = time.time(), Source(path)
    size, meta = footer(source)
    wanted = [spans(meta.row_group(g), COLUMNS[kind]) for g in range(meta.num_row_groups)]
    part, writer, read, rows, kept = target.with_suffix(".part"), None, 0, 0, 0

    def load(g):
        return [(a, source.read(f"{a}-{b - 1}")[0]) for a, b in wanted[g]]

    with ThreadPoolExecutor(FETCHERS) as pool:
        ahead, upcoming = deque(), iter(range(len(wanted)))
        for g in upcoming:
            ahead.append((g, pool.submit(load, g)))
            if len(ahead) >= 2 * FETCHERS:
                break
        while ahead:
            g, job = ahead.popleft()
            blocks = job.result()
            follow = next(upcoming, None)
            if follow is not None:
                ahead.append((follow, pool.submit(load, follow)))
            file = pq.ParquetFile(pa.PythonFile(Sparse(size, blocks)), metadata=meta, pre_buffer=False)
            table = file.read_row_group(g, columns=COLUMNS[kind], use_threads=False)
            if table.num_rows != meta.row_group(g).num_rows:
                raise ValueError(f"{path}: row group {g} is short")
            read += sum(len(b) for _, b in blocks)
            rows += table.num_rows
            table = keep(kind, table).combine_chunks()
            kept += table.num_rows
            if writer is None:
                writer = pq.ParquetWriter(part, table.schema, compression="zstd")
            writer.write_table(table)
    writer.close()
    if rows != meta.num_rows:
        raise ValueError(f"{path}: expected {meta.num_rows} rows, read {rows}")
    info = {
        "path": path,
        "source_bytes": size,
        "source_rows": rows,
        "bytes_read": read,
        "rows_kept": kept,
        "seconds": round(time.time() - started, 1),
    }
    part.replace(target)
    record.write_text(json.dumps(info, indent=1) + "\n")
    return info


def published_hashes():
    """Whole-file hashes as the host publishes them. A range read cannot verify these."""
    r = requests.get(API, timeout=60)
    r.raise_for_status()
    return {
        x["rfilename"]: {"bytes": x["size"], "sha256": (x.get("lfs") or {}).get("sha256")}
        for x in r.json()["siblings"]
        if x["rfilename"].endswith(".parquet")
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--days", nargs="*", default=DAYS)
    args = parser.parse_args()
    jobs = [(k, d) for d in args.days for k in ("btc", "polymarket")]
    started, done, total = time.time(), [], 0
    with ProcessPoolExecutor(args.workers) as pool:
        for job in as_completed([pool.submit(fetch, k, d, args.out) for k, d in jobs]):
            done.append(job.result())
            total += done[-1]["bytes_read"]
            rate = total / 1e6 / (time.time() - started)
            print(f"{len(done)}/{len(jobs)} {done[-1]['path']} {total / 1e9:.2f} GB, {rate:.0f} MB/s", flush=True)
    hashes = published_hashes()
    for row in done:
        row["published"] = hashes[row["path"]]
        if row["published"]["bytes"] != row["source_bytes"]:
            raise ValueError(f"{row['path']}: size differs from the pinned revision")
    index = {"repository": REPO, "revision": REVISION, "license": "CC0 1.0", "files": sorted(done, key=lambda r: r["path"])}
    (args.out / "index.json").write_text(json.dumps(index, indent=1) + "\n")
    print("complete", len(done), "files in", round(time.time() - started), "s")


if __name__ == "__main__":
    main()
