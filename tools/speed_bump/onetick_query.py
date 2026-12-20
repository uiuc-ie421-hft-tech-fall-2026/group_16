"""Use the OneTick engine to as-of join the reference book and replay-fill probes."""

from argparse import ArgumentParser
import json
from pathlib import Path


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--course", type=Path, default=Path("data/local/speed-bump/course"))
    args = parser.parse_args()
    try:
        import onetick.py as otp
    except ImportError as exc:
        raise SystemExit("Run from a course Python environment with the licensed OneTick engine or server.") from exc

    metadata = json.loads((args.course / "case.json").read_text())
    from datetime import datetime, timedelta, timezone
    start = datetime.fromtimestamp((metadata["start_us"] - 600_000_000) / 1e6, timezone.utc)
    end = datetime.fromtimestamp(metadata["end_us"] / 1e6, timezone.utc) + timedelta(seconds=3)
    read_options = {"timestamp_name": "Time", "converters": {"Time": lambda c: c.apply(otp.nsectime)},
                    "start": start, "end": end, "order_ticks": True, "auto_increase_timestamps": False}
    book = otp.CSV(str((args.course / "book.csv").resolve()), **read_options)
    probes = otp.CSV(str((args.course / "fill-probes.csv").resolve()), **read_options)
    book["MID"] = (book["BID"] + book["ASK"]) / 2
    book["SPREAD"] = book["ASK"] - book["BID"]
    book["DEPTH5"] = book["BID5"] + book["ASK5"]
    result = otp.join_by_time([probes, book], how="outer", policy="each_for_leader_with_latest")
    tick_table = otp.run(result, start=start, end=end, timezone="UTC")
    tick_table.to_csv(args.course / "onetick-attribution-probes.csv", index=False)
    pre = tick_table[(tick_table["PHASE"] == "PRE") & (tick_table["VALID"] == 1)]
    post = tick_table[(tick_table["PHASE"] == "POST") & (tick_table["VALID"] == 1)]
    marks = pre.merge(post[["ID", "SEGMENT", "MID"]], on=["ID", "SEGMENT"], suffixes=("_PRE", "_POST"))
    marks["MID_CHANGE_1S"] = marks["MID_POST"] - marks["MID_PRE"]
    marks["MARKOUT_DOLLARS_1S"] = marks["SIDE"] * marks["SIZE"] * (marks["MID_POST"] - marks["PRICE"])
    marks.to_csv(args.course / "onetick-markouts.csv", index=False)
    print(f"{len(tick_table)} as-of probes and {len(marks)} valid markouts from OneTick")


if __name__ == "__main__":
    main()
