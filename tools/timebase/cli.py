"""Clean cross-venue timestamps: fit the clock-and-delay model to recorded feeds and write its outputs.

    .venv/bin/python -I tools/clean_timestamps.py recorder --day 2026-11-07 --hour 4 --out DIR
    .venv/bin/python -I tools/clean_timestamps.py live --run data/local/btc-lead-lag/live/RUN --receipt monotonic --out DIR
    .venv/bin/python -I tools/clean_timestamps.py table FILE --out DIR [--feed-col feed --recv-col recv --venue-col venue]
    .venv/bin/python -I tools/clean_timestamps.py simulate --out DIR

Every subcommand writes summary.json, windows.csv, tape.parquet (every message with its cleaned times and
flags) and diagnostics.png. Bounds that need geography stay one-sided until both the receiver's site and the
venue's site are given (--receiver-site, --site FEED=SITE); a site is a name from tools/timebase/geo.py or
"lat,lon". --clock-error NAME=MS adds a claimed clock error, with NAME a feed or "receiver".
"""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import adapters, report
from .geo import parse_site
from .model import Assumptions, fit
from .simulate import Scenario, simulate

LIVE_SITES = {"binance": "Tokyo", "polymarket": "London"}   # as reported by third parties; not official


def pairs(values, kind=str):
    out = {}
    for value in values or []:
        name, _, setting = value.partition("=")
        if not setting:
            raise SystemExit(f"expected NAME=VALUE, got {value!r}")
        out[name.strip()] = kind(setting.strip())
    return out


def configure(feeds, args, default_sites=None):
    sites = (default_sites or {}) | pairs(args.site)
    claims = pairs(args.clock_error, float)
    unknown = (set(sites) | set(claims)) - {f.name for f in feeds} - {"receiver"}
    if unknown:
        raise SystemExit(f"no feed named {sorted(unknown)}; feeds: {[f.name for f in feeds]}")
    for f in feeds:
        if f.name in sites:
            f.site = parse_site(sites[f.name])
        if f.name in claims:
            f.clock_error_ms = claims[f.name]
    return claims.get("receiver")


def assumptions(args, receiver_claim, default_receiver=None):
    return Assumptions(receiver_site=args.receiver_site or default_receiver,
                       receiver_clock_error_ms=receiver_claim, propagation_index=args.propagation_index,
                       route_factor=args.route_factor, processing_ms=args.processing_ms, window_s=args.window_s,
                       quantile=args.quantile, late_ms=args.late_ms, dedrift=not args.no_dedrift)


def drift_reference(result, check, basis):
    """The live run's own drift check: receipt clock minus wall clock per window, centred on its median."""
    recv = check["mono_ns"] if basis == "monotonic" else check["wall_ns"]
    window = (recv.to_numpy() - result.t0_ns) // result.window_ns
    series = pd.Series(((check["mono_ns"] - check["wall_ns"]) / 1e6).to_numpy()).groupby(window).median()
    series = series.reindex(result.windows.index)
    return series - series.median()


def main(argv=None):
    shared = ArgumentParser(add_help=False)
    shared.add_argument("--out", type=Path, required=True, help="output folder")
    shared.add_argument("--title", help="figure title")
    shared.add_argument("--receiver-site", help="where the receiver is: a name from geo.SITES or 'lat,lon'")
    shared.add_argument("--site", action="append", metavar="FEED=SITE", help="where a venue publishes from")
    shared.add_argument("--clock-error", action="append", metavar="NAME=MS",
                        help="claimed bound on |clock - true time|; NAME is a feed or 'receiver'")
    shared.add_argument("--propagation-index", type=float, default=1.0,
                        help="lower bound on delay: 1.0 = light in vacuum (default), 1.47 = fiber all the way")
    shared.add_argument("--route-factor", type=float, default=2.0)
    shared.add_argument("--processing-ms", type=float, default=10.0)
    shared.add_argument("--window-s", type=float, default=60.0)
    shared.add_argument("--quantile", type=float, default=.01)
    shared.add_argument("--late-ms", type=float, default=100.0)
    shared.add_argument("--no-dedrift", action="store_true", help="keep times on the receiver clock as recorded")
    shared.add_argument("--no-tape", action="store_true", help="skip tape.parquet")
    parser = ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="source", required=True)
    r = sub.add_parser("recorder", parents=[shared], help="part of a day of the autumn 2026 recording")
    r.add_argument("--folder", type=Path, default=Path("data/local/recorder-oct2026"))
    r.add_argument("--day", required=True, help="UTC day, 2026-10-17 to 2026-11-08")
    r.add_argument("--hour", type=float, default=0.0, help="first UTC hour")
    r.add_argument("--hours", type=float, default=2.0)
    live = sub.add_parser("live", parents=[shared], help="a run of tools/speed_bump/live_recorder")
    live.add_argument("--run", type=Path, required=True)
    live.add_argument("--receipt", choices=("wall", "monotonic"), default="wall")
    live.add_argument("--binance-stamp", choices=("T", "E"), default="T", help="trade time T or event time E")
    t = sub.add_parser("table", parents=[shared], help="any CSV or Parquet file with feed, receipt and venue columns")
    t.add_argument("path", type=Path)
    t.add_argument("--feed-col", default="feed")
    t.add_argument("--recv-col", default="recv")
    t.add_argument("--venue-col", default="venue")
    s = sub.add_parser("simulate", parents=[shared], help="synthetic feeds with known clocks")
    s.add_argument("--hours", type=float, default=2.0)
    s.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)

    reference, inputs = None, {"source": args.source}
    if args.source == "recorder":
        feeds, notes = adapters.recorder_block(args.folder, args.day, args.hour, args.hours)
        inputs |= {"day": args.day, "first_hour_utc": args.hour, "hours": args.hours, "feeds": notes}
        receiver_claim = configure(feeds, args)
        result = fit(feeds, assumptions(args, receiver_claim))
        title = args.title or f"Autumn recording, {args.day}: clock and delay model"
    elif args.source == "live":
        by_basis, notes, check = adapters.live_run(args.run, args.binance_stamp)
        feeds = by_basis[args.receipt]
        inputs |= notes | {"receipt_clock": args.receipt, "sites_default": LIVE_SITES | {"receiver": "Champaign"}}
        receiver_claim = configure(feeds, args, LIVE_SITES)
        result = fit(feeds, assumptions(args, receiver_claim, "Champaign"))
        if args.receipt == "monotonic":
            series = drift_reference(result, check, args.receipt)
            reference = (series, "independent check: monotonic − wall clock (NTP-disciplined)")
            model = result.windows["common_ms"]
            error = (model - series).dropna()
            error -= error.median()
            # The same model on the wall clock: the two drift estimates should differ by monotonic - wall.
            for f in by_basis["wall"]:
                f.site, f.clock_error_ms = next((g.site, g.clock_error_ms) for g in feeds if g.name == f.name)
            wall = fit(by_basis["wall"], assumptions(args, receiver_claim, "Champaign"))
            n = min(len(wall.windows), len(result.windows))
            gap = (model.iloc[:n] - wall.windows["common_ms"].iloc[:n] - series.iloc[:n]).dropna()
            gap -= gap.median()
            inputs["drift_check_ms"] = {
                "reference_range": float(series.max() - series.min()),
                "model_minus_reference": {"p50_abs": float(error.abs().median()),
                                          "p95_abs": float(error.abs().quantile(.95)),
                                          "max_abs": float(error.abs().max()),
                                          "note": "includes the wall clock's own wander and shared route changes"},
                "monotonic_drift_minus_wall_drift_minus_reference": {
                    "p50_abs": float(gap.abs().median()), "p95_abs": float(gap.abs().quantile(.95)),
                    "max_abs": float(gap.abs().max()),
                    "note": "fitting both receipt clocks: the difference of the two drift estimates against "
                            "the known difference of the clocks"}}
        title = args.title or f"Live run {args.run.name}: clock and delay model ({args.receipt} receipt clock)"
    elif args.source == "table":
        feeds = adapters.table(args.path, args.feed_col, args.recv_col, args.venue_col)
        inputs |= {"file": args.path.name}
        receiver_claim = configure(feeds, args)
        result = fit(feeds, assumptions(args, receiver_claim))
        title = args.title or f"{args.path.name}: clock and delay model"
    else:
        feeds, truth = simulate(Scenario(hours=args.hours, seed=args.seed))
        receiver_claim = configure(feeds, args)
        result = fit(feeds, assumptions(args, receiver_claim, truth["scenario"].receiver_site))
        inputs |= {"scenario": repr(truth["scenario"])}
        title = args.title or "Simulated feeds with known clocks: clock and delay model"
    summary = report.write(result, args.out, title, inputs, reference, tape=not args.no_tape)
    print(json.dumps({k: summary[k] for k in ("receiver", "pairs")}, indent=2))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
