"""Build the standalone desk replay and numerical report from a completed run."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path


def fraction(value):
    return "n/a" if value is None else f"{100 * value:.1f}%"


def points(value):
    return "n/a" if value is None else f"{100 * value:+.1f} pp"


def get_json(path, default=None):
    return json.loads(path.read_text()) if path.is_file() else default


def report(study, configuration):
    audit, primary = study["audit"], study["study"]["main"]
    before, after = primary["before"], primary["after"]
    settings = [r for r in configuration.get("samples", []) if r["status"] == "ok"]
    setting_pairs = Counter((r["rewards_min_size_stored"], r["rewards_max_spread_stored"]) for r in settings)
    cfg = ", ".join(f"{n} contracts at min size {size} / max spread {spread}"
                    for (size, spread), n in sorted(setting_pairs.items(), key=lambda x: str(x[0]))) or "unavailable"
    scenarios = study["held_out"]
    key = {(x["fill_mode"], x["cancel_ms"], x["policy"]): x for x in scenarios}
    lines = [
        "# Who reaches the quote first?",
        "",
        "## August 17 taker-delay change and maker execution",
        "",
        f"The replay spans {study['dates'][0]} through {study['dates'][-1]} UTC. "
        "Polymarket reduced the delayed taker path from 250 ms to 50 ms at 11:00 UTC on August 17, 2026. "
        "The analysis compares the BTC five-minute product on both sides of that change.",
        "",
        "### Audit",
        "",
        f"- {audit.get('markets_reconstructed', 0):,} selected contracts reconstructed from "
        f"{audit.get('book_rows', 0):,} L2 rows.",
        f"- {audit.get('snapshot_agreements', 0):,} of {audit.get('snapshot_comparisons', 0):,} "
        "comparisons with an incoming full snapshot agreed on every displayed level. "
        f"The reconstructed best prices disagreed with the last update's embedded best prices in "
        f"{audit.get('touch_mismatches', 0):,} of {audit.get('touch_checks', 0):,} checked groups.",
        f"- The 60-second oracle reproduced {audit.get('oracle_matches', 0):,} of "
        f"{audit.get('oracle_comparisons', 0):,} comparable resolved outcomes. Replay requires a verified outcome.",
        f"- Stored endpoint settings were checked for {len(settings)} resolved contracts. Reward settings: {cfg}. "
        "The stored fee fields are snapshots retrieved after the study period. The replay assumes no direct maker "
        "fee and excludes rewards, rebate credits and taker orders.",
        "",
        "### What the tape shows",
        "",
        f"The primary window is ±{primary['window_hours_each_side']:.0f} hours. A shock is a signed "
        f"{study['threshold_bps']:g}-basis-point move in a rolling 100 ms Binance spot return, sampled on a "
        "50 ms grid with a 5 s cooldown. The threshold was set using pilot event counts. "
        "The study samples eligible shock contracts across the day and measures the first aligned trade print "
        "and the first displayed best price moving away from its initial level. A retreat combines possible "
        "cancellations, repricing and executions. Events with neither response in three seconds remain in the denominator.",
        "",
        "| Response | 250 ms period | 50 ms period |",
        "| --- | ---: | ---: |",
        f"| Eligible shocks | {before['observations']} | {after['observations']} |",
        f"| Aligned trade by 250 ms | {fraction(before['cdf']['250']['trade'])} | {fraction(after['cdf']['250']['trade'])} |",
        f"| Trade first | {before['first']['trade']} | {after['first']['trade']} |",
        f"| Quote retreats first | {before['first']['quote']} | {after['first']['quote']} |",
        f"| Tie or neither | {before['first']['tie'] + before['first']['neither']} | "
        f"{after['first']['tie'] + after['first']['neither']} |",
        "",
        f"After matching contract age, pre-shock midpoint and large-jump indicator, the difference in "
        f"trade-first share is **{points(primary['matched_change_trade_first'])}** "
        f"across {primary['matched_cells']} overlapping cells "
        f"(matched weights of {primary['matched_weight_per_side']} per side).",
        "",
        "| Assumed shift in Binance time | Matched change in trade-first share |",
        "| ---: | ---: |",
        *[f"| {offset} ms | {points(data['matched_change_trade_first'])} |"
          for offset, data in study["study"]["clock_sensitivity"].items()],
        "",
        "Polymarket and Binance timestamps come from separate clocks. Placebo cutoffs, larger-jump checks, "
        "and the wider window are in the machine-readable summary. The main result is a descriptive event study "
        "for the observed product and interval. A single cutoff and the observed activity differences leave room "
        "for confounding. This comparison cannot recover private order arrival or prove a cancellation won a race.",
        "",
        "### What to change in the maker",
        "",
        f"The development run froze a signed fair-value gate of **{study['rule']['stale_ticks']} tick(s)** "
        "before replaying August 20–21. The refined policy only withdraws the exposed quote after an observed "
        "shock if that side is stale relative to updated fair value. The fixed-jump policy withdraws it after "
        "every eligible jump. Both policies use the same fair value, placement parameters, cancel delay, cooldown, "
        "and inventory limits. Price basis uses the opening Chainlink average and trailing Binance spot. "
        "Near expiry the model includes the realized portion of the final averaging window.",
        "",
        "| Fill scenario | Cancel delay | Paired markets | Fixed-jump P&L | Fair-value gate P&L | Difference | "
        "Baseline adverse / favorable shares forgone | Quoted side-seconds (fixed / gated) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for mode in ("touch", "queue"):
        for latency in (25, 100, 250):
            a, b = key.get((mode, latency, "jump")), key.get((mode, latency, "stale"))
            if a is None or b is None:
                continue
            number = f"{b['markets']} / {b['markets'] + b['excluded_markets']}"
            lines.append(
                f"| {mode} | {latency} ms | {number} | {a['net_settlement_pnl']:.2f} | "
                f"{b['net_settlement_pnl']:.2f} | {b['net_settlement_pnl']-a['net_settlement_pnl']:+.2f} | "
                f"{b['harmful_shares_avoided']:.1f} / {b['favorable_shares_missed']:.1f} | "
                f"{a['quote_side_seconds']:.1f} / {b['quote_side_seconds']:.1f} |"
            )
    deltas = [
        key[(mode, latency, "stale")]["net_settlement_pnl"] - key[(mode, latency, "jump")]["net_settlement_pnl"]
        for mode in ("touch", "queue") for latency in (25, 100, 250)
        if key.get((mode, latency, "stale"), {}).get("markets")
    ]
    if deltas:
        lines.extend([
            "",
            f"The gate improved P&L in {sum(delta > 0 for delta in deltas)} of {len(deltas)} comparable settings. "
            f"The difference ranged from USD {min(deltas):+.2f} to {max(deltas):+.2f}. "
            + ("The improvement depends on the execution assumptions, so this sample does not support replacing "
               "the fixed-jump baseline." if min(deltas) <= 0 else
               "The result warrants checking a fresh sample before changing the baseline."),
        ])
    lines.extend([
        "",
        "All dollar values are simulated, before rebates and rewards. A positive fill markout means "
        "the one-second future midpoint moved in favor of the maker relative to its fill price. Durations "
        "sum the exposure of both sides, and differ from elapsed time. Excluded markets exposed at least one "
        "compared policy to an untrusted interval. The queue scenario gives credit only to observed opposing "
        "trade volume. The touch scenario gives earlier fills at compatible prices. These are scenario "
        "assumptions. The public tape cannot identify individual queue priority or how it would change "
        "in response to hypothetical orders. Absolute P&L and repeatability across fill scenarios matter "
        "more than favorable markouts among the reduced set of fills.",
    ])
    recovery = study.get("reentry")
    if recovery:
        lines.extend([
            "",
            "### Re-entry after a market shock",
            "",
            "This separate experiment compares waiting one second with additionally requiring the spread and "
            "displayed depth to recover to their pre-shock levels. It reuses the already inspected replay days "
            "and the frozen cancellation gate. Treat it as exploratory.",
            "",
            "| Fill scenario at 100 ms | Paired markets | Fixed wait P&L | Recovery rule P&L | "
            "Quote-side seconds (fixed / recovery) |",
            "| --- | ---: | ---: | ---: | ---: |",
        ])
        for r in recovery["scenarios"]:
            lines.append(f"| {r['fill_mode']} | {r['markets']} | {r['fixed_pnl']:.2f} | "
                         f"{r['recovery_pnl']:.2f} | {r['fixed_side_seconds']:.1f} / "
                         f"{r['recovery_side_seconds']:.1f} |")
    september = study.get("september")
    if september:
        lines.extend([
            "",
            "### September reversal and ETH timing check",
            "",
            "The separate Pendulum Flow sample covers two hours on each side of the 50 to 150 ms increase. "
            "It measures published best prices and aggressive prints. Any differences in book depth, coverage, "
            "and strategy P&L across archive providers fall outside this comparison.",
            "",
            "| Asset | Shocks before / after | Matched change in aligned trade by 250 ms | "
            "Matched change in trade-first share |",
            "| --- | ---: | ---: | ---: |",
        ])
        for asset, dataset in september.items():
            item = dataset["offsets"]["0"]
            lines.append(f"| {asset.upper()} | {item['before']['observations']} / {item['after']['observations']} | "
                         f"{points(item['matched_change_aligned_trade_by_250ms'])} | "
                         f"{points(item['matched_change_trade_first'])} |")
        lines.extend([
            "",
            "Both assets share the venue intervention. This tests transfer across products on the same event, "
            "and the brief sample and clock sensitivity limit interpretation. [Archive audit](https://archive.pendulumflow.com/audit).",
        ])
    shadow = study.get("shadow")
    if shadow:
        stats = shadow.get("counts", {})
        signals = stats.get("virtual_cancel_signals", 0)
        lines.extend([
            "",
            "### Short public-feed shadow run",
            "",
            f"The {shadow.get('requested_seconds', 0)}-second check recorded {stats.get('canonical_up_quotes', 0):,} "
            f"Polymarket Up quotes, {stats.get('binance_frames', 0):,} Binance frames, and "
            f"{signals:,} virtual cancel {'signal' if signals == 1 else 'signals'} "
            f"on {shadow.get('started_utc', '')[:10]} UTC. "
            "This exercised the fixed-jump rule on public displayed quotes.",
        ])
    lines.extend([
        "",
        "### Reproduce and inspect",
        "",
        "- [Standalone showcase](showcase.html)",
        "- [Numerical summary](speed-bump-summary.json)",
        "- [Research workflow and tool handoff](speed-bump-workflow.md)",
        "",
        "Sources: [PMData release and CC BY 4.0 attribution]"
        "(https://huggingface.co/datasets/mileswangs/polymarket-btc-updown-5m-orderbook-tick-data), "
        "[Binance public data](https://github.com/binance/binance-public-data), "
        "[Polymarket historical rule changelog](https://docs.polymarket.com/changelog/predictions).",
        "",
    ])
    return "\n".join(lines)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("data/local/speed-bump/run"))
    parser.add_argument("--configuration", type=Path, default=Path("data/local/speed-bump/configuration.json"))
    parser.add_argument("--archive-manifest", type=Path,
                        default=Path("data/local/speed-bump/raw/manifest-2026-08-14-2026-08-21.json"))
    parser.add_argument("--september", type=Path,
                        default=Path("data/local/speed-bump/september/september-summary.json"))
    parser.add_argument("--shadow", type=Path, default=Path("data/local/speed-bump/shadow/summary.json"))
    parser.add_argument("--out", type=Path, default=Path("reports/market-making-research"))
    opts = parser.parse_args()
    opts.out.mkdir(parents=True, exist_ok=True)
    summary = get_json(opts.run / "summary.json")
    if summary is None:
        parser.error("The specified run has no completed summary. Run the study first.")
    clip = get_json(opts.run / "reference-clip.json")
    configuration = get_json(opts.configuration, {})
    for row in configuration.get("samples", []):
        row.pop("historical_description", None)
        row.pop("tokens", None)
    manifest = get_json(opts.archive_manifest)
    summary["archive_manifest"] = manifest
    summary["configuration_audit"] = configuration
    summary["reentry"] = get_json(opts.run / "recovery-summary.json")
    summary["september"] = get_json(opts.september)
    summary["shadow"] = get_json(opts.shadow)
    page_data = {k: summary[k] for k in ("threshold_bps", "rule", "study", "held_out")}
    json_text = json.dumps({"study": page_data, "clip": clip}, separators=(",", ":"), allow_nan=False)
    template = Path(__file__).with_name("showcase.html").read_text()
    (opts.out / "showcase.html").write_text(template.replace("__STUDY_DATA__", json_text.replace("<", "\\u003c")))
    (opts.out / "speed-bump-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (opts.out / "speed-bump-findings.md").write_text(report(summary, configuration))


if __name__ == "__main__":
    main()
