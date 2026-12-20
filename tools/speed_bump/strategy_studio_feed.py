"""Convert the recorded reference case to Strategy Studio TextTickReader input."""

from argparse import ArgumentParser
from collections import Counter
from contextlib import ExitStack
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_EVEN
import gzip
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory


EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
# The SDK stores depth and trade size as signed 32-bit integers.
UNITS_PER_SHARE = 10_000
MAX_SIZE = 2**31 - 1


def native_size(quantity):
    exact = Decimal(quantity) * UNITS_PER_SHARE
    if exact <= 0:
        raise ValueError(f"expected a positive recorded size, got {quantity}")
    size = max(1, int(exact.to_integral_value(rounding=ROUND_HALF_EVEN)))
    if size > MAX_SIZE:
        raise ValueError(f"recorded size exceeds the Strategy Studio integer range: {quantity}")
    return size, abs(size - exact) / UNITS_PER_SHARE


def export_feed(run, output, symbol, market_center):
    tape = run / "reference-tape.csv.gz"
    expected = json.loads((run / "reference-expected.json").read_text())
    if sha256(tape.read_bytes()).hexdigest() != expected["tape_sha256"]:
        raise ValueError("reference tape does not match its expected digest")
    output.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    largest_error = Decimal(0)
    previous_levels = ({}, {})
    previous_time = -1
    sequence = 0
    trusted = False
    with TemporaryDirectory(dir=output) as temp:
        staging = Path(temp)
        reader_dir = output / "text_tick_data"
        datafiles = {}
        with ExitStack() as files:
            raw = files.enter_context(gzip.open(tape, "rt", newline=""))
            decisions = csv.writer(files.enter_context((staging / "decision-frames.csv").open("w", newline="")))
            decisions.writerow(["ts_us", "shock", "fair", "reason"])
            for row in csv.DictReader(raw):
                ts = int(row["ts_us"])
                if ts < previous_time:
                    raise ValueError("reference tape is not ordered by replay time")
                previous_time = ts
                kind = row["kind"]
                if kind == "decision":
                    decisions.writerow([ts, row["side"], row["price"], row["details"]])
                    counts["decision_frames"] += 1
                    continue

                events = []
                if kind == "book":
                    state = json.loads(row["details"])
                    if not state["trusted"]:
                        if trusted:
                            events.append(("R",))
                        previous_levels = ({}, {})
                    else:
                        updates = []
                        levels = []
                        for side, name in enumerate(("bids", "asks"), 1):
                            current = {}
                            for price, qty in state[name]:
                                size, error = native_size(qty)
                                current[Decimal(price)] = size
                                largest_error = max(largest_error, error)
                            prior = previous_levels[side - 1]
                            for price in sorted(prior.keys() - current.keys()):
                                updates.append((side, price, 0))
                            for price, size in sorted(current.items()):
                                if prior.get(price) != size:
                                    updates.append((side, price, size))
                            levels.append(current)
                        if sum(sum(level.values()) for level in levels) > MAX_SIZE:
                            raise ValueError("displayed depth exceeds the Strategy Studio integer range")
                        previous_levels = tuple(levels)
                        for index, (side, price, size) in enumerate(updates, 1):
                            events.append(("P", side, format(price, "f"), size, 0, 0, 1, int(index < len(updates))))
                    trusted = state["trusted"]
                    counts["book_states"] += 1
                elif kind == "trade":
                    size, error = native_size(row["size"])
                    largest_error = max(largest_error, error)
                    events.append(("T", row["price"], size, 1, row["side"]))
                else:
                    raise ValueError(f"unrecognized reference event: {kind}")

                if not events:
                    continue
                when = EPOCH + timedelta(microseconds=ts)
                date = when.strftime("%Y%m%d")
                if date not in datafiles:
                    path = staging / f"tick_{symbol}_{date}.txt"
                    datafiles[date] = csv.writer(files.enter_context(path.open("w", newline="")), lineterminator="\n")
                time = when.strftime("%Y-%m-%d %H:%M:%S.%f")
                for event, *fields in events:
                    sequence += 1
                    # Dispatch on the same source clock used by the Python reference.
                    datafiles[date].writerow([time, time, sequence, event, market_center, *fields])
                    counts[event] += 1

        reader_dir.mkdir(exist_ok=True)
        paths = sorted(staging.glob("tick_*.txt"))
        for path in paths:
            path.replace(reader_dir / path.name)
        (staging / "decision-frames.csv").replace(output / "decision-frames.csv")
        manifest = {
            "recorded_market": expected["market"], "symbol": symbol, "adapter_market_center": market_center,
            "tape_sha256": expected["tape_sha256"], "dispatch_clock": "source",
            "units_per_share": UNITS_PER_SHARE, "maximum_size_error_shares": str(largest_error),
            "files": [f"text_tick_data/{path.name}" for path in paths], "counts": dict(counts),
        }
        (staging / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        (staging / "manifest.json").replace(output / "manifest.json")
    return manifest


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("data/local/speed-bump/run"))
    parser.add_argument("--out", type=Path, default=Path("data/local/speed-bump/course/strategy-studio"))
    args = parser.parse_args()
    print(json.dumps(export_feed(args.run, args.out, "POLYUP", "NASDAQ"), indent=2))


if __name__ == "__main__":
    main()
