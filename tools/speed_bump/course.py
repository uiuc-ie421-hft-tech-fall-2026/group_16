"""Export a recorded reference case for OneTick and the Strategy Studio SDK."""

from argparse import ArgumentParser
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path

from .run import collect_case, dump, export_reference


def writer(path, header, rows):
    with path.open("w", newline="") as file:
        out = csv.writer(file)
        out.writerow(header)
        out.writerows(rows)


def export_inputs(run, out):
    expected = json.loads((run / "reference-expected.json").read_text())
    tape = run / "reference-tape.csv.gz"
    if sha256(tape.read_bytes()).hexdigest() != expected["tape_sha256"]:
        raise ValueError("course reference tape does not match its expected digest")
    states, prints = [], []
    segment = 0
    in_trusted = False
    with gzip.open(tape, "rt", newline="") as file:
        for row in csv.DictReader(file):
            ts = int(row["ts_us"]) * 1000
            if row["kind"] == "book":
                data = json.loads(row["details"])
                bid, ask = data["bids"], data["asks"]
                if data["trusted"] and not in_trusted:
                    segment += 1
                in_trusted = data["trusted"]
                valid = int(in_trusted and bool(bid and ask))
                states.append([ts, ts, valid, segment, bid[0][0] if bid else "0", ask[0][0] if ask else "0",
                               sum(float(q) for _, q in bid), sum(float(q) for _, q in ask)])
            elif row["kind"] == "trade":
                prints.append([ts, int(row["local_ts_us"]) * 1000, row["side"], row["price"], row["size"]])
    writer(out / "book.csv", ["Time", "BOOK_TS_NS", "VALID", "SEGMENT", "BID", "ASK", "BID5", "ASK5"], states)
    writer(out / "prints.csv", ["TS_NS", "RECEIVE_NS", "SIDE", "PRICE", "SIZE"], prints)
    probes, gates = [], []
    count = 0
    threshold = json.loads((run / "frozen-rule.json").read_text())["stale_ticks"]
    for name, values in expected["policies"].items():
        for event in values["events"]:
            ts = event["ts_us"] * 1000
            if event["kind"] == "fill":
                count += 1
                probes.extend([[ts - 1, count, "PRE", name, event["side"], event["price"], event["qty"]],
                               [ts + 1_000_000_000, count, "POST", name, event["side"], event["price"], event["qty"]]])
            if event["kind"] == "shock_check":
                gates.append([ts, name, event["side"], event.get("price", ""), event.get("fair", ""),
                              event["tick"], threshold, int(event["should_cancel"])])
    writer(out / "fill-probes.csv", ["Time", "ID", "PHASE", "POLICY", "SIDE", "PRICE", "SIZE"], sorted(probes))
    writer(out / "gate-input.csv", ["TS_NS", "POLICY", "SIDE", "QUOTE", "FAIR", "TICK", "THRESHOLD", "EXPECT"], sorted(gates))
    dump(out / "case.json", {k: v for k, v in expected.items() if k != "policies"} |
         {"book_events": len(states), "trade_events": len(prints), "fill_probes": len(probes), "gate_checks": len(gates)})
    return {"book_events": len(states), "trade_events": len(prints), "fill_probes": len(probes), "gate_checks": len(gates)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("data/local/speed-bump/run"))
    parser.add_argument("--raw", type=Path, default=Path("data/local/speed-bump/raw"))
    parser.add_argument("--out", type=Path, default=Path("data/local/speed-bump/course"))
    parser.add_argument("--refresh-reference", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.refresh_reference:
        run = json.loads((args.run / "summary.json").read_text())
        c = run["reference"]
        clip, full = collect_case(args.raw, c["day"], c["market"], c["jump_us"], run["rule"]["stale_ticks"])
        dump(args.run / "reference-clip.json", clip)
        export_reference(args.run, full)
    print(export_inputs(args.run, args.out))


if __name__ == "__main__":
    main()
