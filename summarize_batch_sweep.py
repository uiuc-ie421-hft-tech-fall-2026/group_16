"""Generate standalone charts and a reproducible report from batch_sweep.py."""
import argparse
from collections import Counter
import csv
import gzip
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import ScalarFormatter
import numpy as np

import benchmark_orderbook as bench
import hft_research as research


HZ = "complete_refreshes_per_second_including_drain"


def worker_confirmations(output):
    path = output / "parallel_workers" / "summary.json"
    if not path.exists():
        return []
    stages = json.loads(path.read_text())
    values = best_by_size(stages, True)
    return [dict(s, ready_p95_ms=s["ready_ms_p95"], p95_ms=s["http_ms_p95"],
                 p50_ms=s["http_ms_p50"], p99_ms=s["http_ms_p99"]) for s in values]


def best_by_size(stages, confirmed=False):
    result = {}
    for s in stages:
        if not confirmed and s["kind"] != "explore":
            continue
        if not s["clean"] or (confirmed and (not s["kind"].startswith("confirm") or not s["achieved_target"])):
            continue
        size = s["batch_size"]
        if size not in result or s[HZ] > result[size][HZ]:
            result[size] = s
    return [result[n] for n in sorted(result)]


def audit_archives(output, stages):
    audits = []
    for stage in stages:
        folder = Path(stage["folder"])
        expected = {r["asset_id"] for r in research.read_manifest(folder / "manifest.csv")}
        batches, books, levels = 0, 0, 0
        with gzip.open(folder / "books.jsonl.gz", "rt") as handle:
            for line in handle:
                raw = json.loads(line)["books"]
                ids = [r["asset_id"] for r in raw]
                if len(ids) != len(expected) or set(ids) != expected:
                    raise ValueError(f"Archive has missing/duplicate/unexpected assets: {folder}")
                batches += 1
                books += len(raw)
                levels += sum(len(r["bids"]) + len(r["asks"]) for r in raw)
        if batches != stage["valid_responses"] or books != stage["valid_full_books"]:
            raise ValueError(f"Archive/summary disagreement: {folder}")
        audits.append({"stage": folder.name, "batches": batches, "books": books, "levels": levels,
                       "gzip_bytes": (folder / "books.jsonl.gz").stat().st_size})
    (output / "archive_audit.json").write_text(json.dumps(audits, indent=2))
    return audits


def audit_workers(output):
    path = output / "parallel_workers" / "summary.json"
    if not path.exists():
        return []
    audits = []
    for stage in json.loads(path.read_text()):
        folder = Path(stage["folder"])
        expected = {r["asset_id"] for r in research.read_manifest(folder / "manifest.csv")}
        batches, books, levels = 0, 0, 0
        for path in (folder / "raw").glob("*.json.gz"):
            with gzip.open(path, "rt") as handle:
                raw = json.load(handle)
            ids = [r["asset_id"] for r in raw]
            if len(ids) != len(expected) or set(ids) != expected:
                raise ValueError(f"Bad worker archive: {path}")
            batches += 1
            books += len(raw)
            levels += sum(len(r["bids"]) + len(r["asks"]) for r in raw)
        if batches != stage["valid_responses"] or books != stage["valid_full_books"]:
            raise ValueError(f"Worker archive count mismatch: {folder}")
        audits.append({"stage":folder.name,"batches":batches,"books":books,"levels":levels})
    (output / "parallel_workers" / "archive_audit.json").write_text(json.dumps(audits, indent=2))
    return audits


def charts(output, stages, best, confirmed):
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "figure.facecolor": "#f6f8fb", "axes.facecolor": "white"})
    sizes = sorted({s["batch_size"] for s in stages})
    workers = worker_confirmations(output)
    fig, axs = plt.subplots(1, 3, figsize=(16, 5), layout="constrained")
    for ax, key, title, unit in zip(axs, [HZ, "ready_p95_ms", "full_books_per_second_including_drain"],
        ["Refresh rate for EACH book", "p95 time until snapshot is recorded", "Total complete book snapshots"],
        ["Completed refreshes / book / second (Hz)", "Client request → validation → archive (ms)", "Individual book snapshots / second"]):
        ax.plot([s["batch_size"] for s in best], [s[key] for s in best], "o--", color="#96a3b5", label="Highest clean short stage")
        ax.plot([s["batch_size"] for s in confirmed], [s[key] for s in confirmed], "o-", lw=2.5, color="#096b70", label="Longer clean confirmation")
        if workers:
            ax.plot([s["batch_size"] for s in workers], [s[key] for s in workers], "s-", lw=2, color="#7543a5", label="8 validation/recording workers")
            for s in workers:
                label = f"{s[key]/1000:.2f}k" if key == "full_books_per_second_including_drain" and s[key] >= 1000 else f"{s[key]:,.1f}"
                dy = 9 if key == "full_books_per_second_including_drain" and s["batch_size"] == 100 else -18
                ax.annotate(label, (s["batch_size"], s[key]), xytext=(0, dy), textcoords="offset points", ha="center", fontsize=9, color="#7543a5")
        for s in confirmed:
            label = f"{s[key]/1000:.2f}k" if key == "full_books_per_second_including_drain" and s[key] >= 1000 else f"{s[key]:,.1f}"
            dy = -18 if key == "full_books_per_second_including_drain" and s["batch_size"] == 250 else 9
            ax.annotate(label, (s["batch_size"], s[key]), xytext=(0, dy), textcoords="offset points", ha="center", fontsize=9)
        ax.set(xscale="log", xlabel="Outcome books / batch (log scale)", ylabel=unit, title=title)
        ax.set_xticks(sizes, [str(n) for n in sizes])
        ax.grid(alpha=.2)
        ax.margins(y=.2)
    axs[0].legend(loc="best", fontsize=8)
    fig.suptitle("Polymarket full-L2 batches: book count versus delivered Hz and latency\nMeasured from this client; bounded tests, not a permanent server maximum", fontsize=14)
    fig.savefig(output / "book_vs_hz.png", dpi=180)
    fig.savefig(output / "book_vs_hz.svg")
    plt.close(fig)

    fig, axs = plt.subplots(1, 2, figsize=(14, 5), layout="constrained")
    colors = plt.cm.viridis(np.linspace(.05, .9, len(sizes)))
    for size, color in zip(sizes, colors):
        sample = [s for s in stages if s["batch_size"] == size and s["kind"] == "explore"]
        good = [s for s in sample if s["clean"]]
        axs[0].plot([s["target_rps"] for s in good], [s[HZ] for s in good], "o-", color=color, label=f"{size} books")
        axs[1].plot([s["target_rps"] for s in good], [s["ready_p95_ms"] for s in good], "o-", color=color)
        bad = [s for s in sample if not s["clean"]]
        axs[0].scatter([s["target_rps"] for s in bad], [s[HZ] for s in bad], marker="x", color="#c0392b", s=85, zorder=5)
        axs[1].scatter([s["target_rps"] for s in bad], [s["ready_p95_ms"] or 0 for s in bad], marker="x", color="#c0392b", s=85, zorder=5)
    axs[0].plot([0, 50], [0, 50], ":", color="gray", label="Ideal requested Hz")
    axs[0].set(ylabel="Completed refreshes / book / second (Hz)", title="Requested rate versus delivered rate")
    axs[1].set(ylabel="p95 request-to-recorded latency (ms)", title="Latency cost of increasing the request rate")
    for ax in axs:
        ax.set_xlabel("Target batch requests / second")
        ax.grid(alpha=.2)
    axs[0].legend(fontsize=8, ncol=2)
    fig.suptitle("All exploratory rate steps · red × = stopped/incomplete attempt")
    fig.savefig(output / "rate_curves.png", dpi=180)
    plt.close(fig)

    fig, axs = plt.subplots(2, 2, figsize=(13, 9), layout="constrained")
    for s, color in zip(confirmed, colors):
        with (Path(s["folder"]) / "requests.csv").open() as handle:
            rows = list(csv.DictReader(handle))
        values = sorted(float(r["ready_latency_ms"]) for r in rows if r["valid_full_payload"] == "True")
        axs[0, 0].plot(values, np.arange(1, len(values) + 1) / len(values), color=color, label=f"{s['batch_size']} books")
    axs[0, 0].set(xlabel="Request-to-recorded latency (ms)", ylabel="Fraction completed", title="Confirmation latency distribution")
    axs[0, 0].legend(fontsize=8)
    x = [s["batch_size"] for s in confirmed]
    cpu_line = axs[0, 1].plot(x, [s["process_cpu_one_core_fraction"] * 100 for s in confirmed], "o-", color="#287db5", label="CPU as % of one core")
    lag_axis = axs[0, 1].twinx()
    lag_line = lag_axis.plot(x, [s["event_loop_lag_p95_ms"] for s in confirmed], "o-", color="#ef7f1a", label="p95 event loop lag (ms)")
    lag_axis.set_ylabel("p95 event loop lag (ms)", color="#ef7f1a")
    lag_axis.tick_params(axis="y", colors="#ef7f1a")
    axs[0, 1].set(title="Client processing pressure", xlabel="Books / batch", ylabel="CPU as % of one core")
    axs[0, 1].legend(cpu_line + lag_line, [line.get_label() for line in cpu_line + lag_line], fontsize=8)
    for key, label in [("decoded_MB_per_second", "Decoded JSON MB/s"), ("wire_body_MB_per_second", "Compressed HTTP body MB/s")]:
        axs[1, 0].plot(x, [s[key] for s in confirmed], "o-", label=label)
    axs[1, 0].set(title="Bandwidth and decoded data load", xlabel="Books / batch", ylabel="Decimal MB / second")
    axs[1, 0].legend(fontsize=8)
    axs[1, 1].plot(x, [s["arrival_gap_p95_ms"] for s in confirmed], "o-", label="p95")
    axs[1, 1].plot(x, [s["arrival_gap_max_ms"] for s in confirmed], "o-", label="Maximum")
    axs[1, 1].set(title="Gap between fully recorded batches", xlabel="Books / batch", ylabel="Milliseconds")
    axs[1, 1].legend(fontsize=8)
    for ax in [axs[0, 1], axs[1, 0], axs[1, 1]]:
        ax.set_xscale("log")
        ax.set_xticks(sizes, [str(n) for n in sizes])
    for ax in axs.flat:
        ax.grid(alpha=.2)
    fig.suptitle("Latency, CPU, bandwidth and delivery jitter · longer clean confirmations")
    fig.savefig(output / "latency_and_resources.png", dpi=180)
    plt.close(fig)


def report(output, stages, best, confirmed, audits):
    config = json.loads((output / "config.json").read_text())
    replacements = json.loads((output / "replacement_audit.json").read_text()) if (output / "replacement_audit.json").exists() else []
    failures = [s for s in stages if not s["clean"]]
    workers = worker_confirmations(output)
    headline = "The sweep has not yet produced a clean longer confirmation."
    if confirmed:
        fastest = max(confirmed + workers, key=lambda s: s[HZ])
        broadest = max(confirmed + workers, key=lambda s: s["full_books_per_second_including_drain"])
        headline = (f"**Highest confirmed per-book refresh: {fastest[HZ]:.2f} Hz with {fastest['batch_size']} book(s). "
                    f"Highest confirmed aggregate throughput: {broadest['full_books_per_second_including_drain']:,.1f} "
                    f"book snapshots/s with {broadest['batch_size']} books at {broadest[HZ]:.2f} Hz/book**, "
                    f"with p95 request-to-recorded latency {broadest['ready_p95_ms']:.1f}ms.")
    lines = ["# Polymarket: book count, refresh Hz, latency and client capacity", "",
        f"Experiment started **{config['started_utc']}**. Public read-only POST `https://clob.polymarket.com/books`; dependencies installed from `requirements.txt`.", "",
        "## Main result", "", headline, "",
        "The chart measures complete refreshes **per outcome book**, not requests summed across books. Each accepted batch contains both sides and every exposed L2 price level for every requested outcome ID.", "",
        "![Book count versus delivered Hz, latency and aggregate throughput](book_vs_hz.png)", "",
        "| Books / batch | Confirm target Hz | Completed Hz / book | Total book snapshots/s | HTTP p50 / p95 / p99 ms | Recorded p95 ms | Complete batches | Seconds sending |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for s in confirmed:
        lines.append(f"| {s['batch_size']} | {s['target_rps']:g} | {s[HZ]:.2f} | {s['full_books_per_second_including_drain']:.1f} | {s['p50_ms']:.1f} / {s['p95_ms']:.1f} / {s['p99_ms']:.1f} | {s['ready_p95_ms']:.1f} | {s['valid_responses']}/{s['issued']} | {s['dispatch_seconds']:.1f} |")
    lines += ["", "The table above is the original single-process path. Gray points show its highest clean exploratory result; green points show its longer clean confirmation. Purple points, when present, show the additional local worker-process experiment described below. A clean run can still miss its requested frequency when the client cannot keep up. These are measured operating points, not a proof of the maximum or an uptime guarantee.", "",
        "## What Hz and latency mean", "",
        "- **Target Hz:** how often the scheduler intends to start a batch request.",
        "- **Issued Hz:** requests actually started divided by the sending window. Late wakeups do not generate catch-up bursts.",
        "- **Completed Hz per book:** complete validated batches divided by elapsed time including the final response drain. Since every book appears once per batch, each book gets this many full snapshots per second.",
        "- **Aggregate book throughput:** completed Hz multiplied by books per batch. Ten books at 40 Hz means 400 book snapshots/s, with each book refreshed at 40 Hz.",
        "- **HTTP latency:** client request start to fully downloaded and decompressed response; includes connection-pool/proxy/network/server work and event-loop scheduling. It is not pure network RTT or matching-engine latency.",
        "- **Recorded latency:** request start through JSON decoding, exact Decimal level validation, hashing and compressed archive write. Buffered writes are included; an fsync durability guarantee is not.",
        "- **Exchange update rate:** how often the actual book changes. It is independent of request rate. Identical snapshots can be correct for a quiet book.", "",
        "Concurrent requests permit a refresh interval shorter than one response's latency. A 25ms launch interval does not make the received information 25ms old. For an unpredictable update and periodic polling, about half a polling interval is the *additional* average sampling wait under an ideal independent-arrival assumption, before transport/processing. This is a model, not an observed exchange-to-client delay.", "",
        "## Full rate curves and stopping conditions", "",
        "![Requested versus delivered rates and latency curves](rate_curves.png)", "",
        "One process shares a sliding 500 POST requests/10-second local budget across setup, replacement and all measured stages, with at most 32 outstanding requests. The ordinary benchmark's conservative default is unchanged. This experiment deliberately probes the published allowance. No retries on throttle, proxy/identity rotation, or cache-busting parameters are used.", "",
        "Exploration stops increasing a batch size after an error or less than 95% target dispatch. HTTP 429 triggers a 60-second cooldown; subsequent sizes do not exceed the highest clean exploratory rate already observed before that throttle. This avoids repeatedly probing the same shared-IP failure boundary. A longer confirmation may fall back to a lower rate. Responses over three seconds or an excessive request backlog also stop a stage.", "",
        "Earlier live 429 bodies reported 50 requests per 10 seconds, while the published table lists 500 per 10 seconds. Passing sustained 40Hz tests means the smaller error-message number cannot be interpreted as a universal 5Hz hard ceiling. This sweep preserves the server's error text and extracted allowance in each failed stage; the policy discrepancy remains unresolved.", "",
        "| Books | Target Hz | Kind | Issued Hz | Completed Hz/book | Valid / issued | Recorded p95 ms | Outcome |",
        "|---:|---:|---|---:|---:|---:|---:|---|"]
    for s in stages:
        status = "Clean" if s["clean"] else (s["stop_reason"] or "Incomplete")
        if s["clean"] and not s["achieved_target"]:
            status = "Clean payloads; requested rate not held"
        status = status.replace("|", "/").replace("\n", " ")
        lines.append(f"| {s['batch_size']} | {s['target_rps']:g} | {s['kind']} | {s['actual_issue_rps']:.2f} | {s[HZ]:.2f} | {s['valid_responses']}/{s['issued']} | {s['ready_p95_ms'] or 0:.1f} | {status} |")
    lines += ["", "## Latency, jitter, bandwidth and CPU", "",
        "![Latency distributions and client resource measurements](latency_and_resources.png)", "",
        "| Books | Validate p95 ms | Archive p95 ms | CPU % of one core | Loop lag p95 ms | Arrival gap p95 / max ms | Decoded / compressed body MB/s | Mean / max levels per book | Changed observations % |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for s in confirmed:
        lines.append(f"| {s['batch_size']} | {s['decode_validate_p95_ms']:.2f} | {s['archive_p95_ms']:.2f} | {s['process_cpu_one_core_fraction']*100:.1f} | {s['event_loop_lag_p95_ms']:.2f} | {s['arrival_gap_p95_ms']:.1f} / {s['arrival_gap_max_ms']:.1f} | {s['decoded_MB_per_second']:.2f} / {s['wire_body_MB_per_second']:.2f} | {s['mean_levels_per_book']:.1f} / {s['max_levels_per_book']} | {s['changed_content_fraction']*100:.1f} |")
    lines += ["", "Large batches amortize request overhead and IP request quota, but transfer and process more levels. Book count alone does not fix payload size: 500 shallow books may cost less than a smaller group of deep, active books. The level counts and bandwidth above describe the actual workload. CPU is process CPU time divided by wall time, so 100% means one fully used core. JSON/Decimal parsing, hashes, gzip recording and Python scheduling run in the same process and can constrain dispatch. Event-loop lag is a sampled 10ms timer's overshoot; it is diagnostic, not an exact decomposition of server versus client delay.", "",
        "Compressed HTTP body bytes exclude request bodies, response headers, TLS, TCP and proxy overhead. Decoded JSON rate approximates the bytes the parser must consume. The charts show raw logging enabled; a different parser, separate recorder/process or lower logging cost could change the ceiling. Multiple processes can improve local CPU utilization, but share the same server allowance on one egress IP. Neither more processes nor more tokens multiply an IP quota.", "",
        "Because the scheduler does not create catch-up bursts, it can miss launch slots during long parsing bursts even below 100% average CPU. This is not itself evidence of server throttling.", "",
        "Tail latency and delivery gaps matter alongside average Hz: asynchronous replies can bunch together, and a long silence can hurt a strategy even when mean throughput looks good. Sample p99 values come from short windows and are not a production SLA. Network distance, connection reuse, cold starts, proxy routing, server load and competing users on the same IP were not independently controlled.", "",
        "## Book availability and validation", "",
        f"Discovered 1,200 high-24-hour-volume active outcomes from Gamma and shuffled with seed {config['discovery_seed']} to build a nested sample. A book is one outcome token, not a whole binary market. YES and NO may both appear, so the books are not necessarily statistically independent. There were **{sum(a['event']=='replacement' for a in replacements)} replacements** and **{sum(a['event']=='preflight_unavailable' for a in replacements)} unavailable replacement candidates** in the saved audit.", "",
        "Missing requested IDs are treated as incomplete data even under HTTP 200. After the in-flight requests drain, only the missing IDs are replaced with prevalidated unused outcomes, and the affected rate stage is rerun. Every attempt remains in the all-stage table; failed attempts are excluded from clean confirmations. Replacements preserve book count but change market composition, so rate comparisons are not perfectly controlled. The full old/new identity history is in [replacement_audit.json](replacement_audit.json); each stage has its exact manifest.", "",
        f"Every accepted response passed exact ID/duplicate checks and full numeric level parsing with finite nonnegative sizes and prices in [0,1], plus nonempty state hash and same-hash content consistency checks within the stage. A separate archive reread verified **{sum(a['batches'] for a in audits):,} complete batches, {sum(a['books'] for a in audits):,} outcome-book payloads and {sum(a['levels'] for a in audits):,} price-level observations**. See [archive_audit.json](archive_audit.json). This establishes completeness of the public API payloads; it cannot audit hidden exchange liquidity, individual orders, order IDs or queue positions.", "",
        "## Freshness, ordering and HFT relevance", "",
        "High Hz does not prove low information age. The current sweep records distinct level-content observations and server timestamps, but does not independently measure exchange-to-client latency. The returned timestamp can describe an older unchanged state; wall-clock subtraction also depends on clock alignment and timestamp semantics. Do not interpret a large timestamp age as evidence of a cached response. Only monotonic client clocks are used for durations.", "",
        f"There were **{sum(s['timestamp_regressions'] for s in stages):,} older-than-previously-received book timestamp observations** across all stages. Concurrent responses can arrive out of order. A live collector should preserve per-asset version/time evidence, avoid blindly overwriting a newer book, and resnapshot when reconciliation is uncertain. Regressions alone do not identify a server fault. Batch results are not documented as one atomic simultaneous cross-book snapshot.", "",
        "The earlier separate [REST-versus-WebSocket experiment](../hft_research_results/report.md) matched 2,986/3,000 REST samples to reconstructed stream contents. Its busiest outcome had 12,523 distinct WebSocket states but only 294 distinct REST snapshots at 5Hz. Those are earlier measurements from different books/time, not freshness measurements from this sweep. They show why snapshot Hz is not equivalent to capturing every update.", "",
        "For an HFT collector, initialize full L2 snapshots and maintain local books from the market WebSocket; apply absolute price-level sizes and remove zero-size levels, record raw events, detect disconnects, and reconcile by a fresh snapshot. Use REST batches for bootstrap, audit and recovery. Measure event-to-local-application delay with a known timestamp model, reconnect recovery, dropped/ambiguous states, per-asset burst rates and strategy-to-order/cancel latency separately.", "",
        "Market spread, available size near the touch, tick size, minimum order size, fees, per-market execution delay, fill probability, queue position, adverse selection, inventory and cancel effectiveness determine whether a fast signal is tradable. Public aggregated L2 does not reveal exact queue position. Order and cancel quotas are separate from public-data request quotas. This experiment places no orders and establishes no trading profitability or execution latency.", "",
        "## Practical choices", "",
        "Use the confirmation table as a starting operating point for this client, then leave headroom and monitor valid completions, p95/p99 latency, arrival gaps, backlog, CPU and reconnects together. For a latency-sensitive small watchlist, avoid attaching hundreds of irrelevant books to each fast poll. For broad scanning, larger batches increase aggregate snapshots/s; prioritize active assets and use a stream for changes. Splitting 500 books into five batches of 100 shares the total request budget: if the aggregate request rate is R, each fixed group gets roughly R/5 Hz, not R Hz. The rate curves can inform that tradeoff, but this sweep did not directly benchmark every possible multi-group architecture.", "",
        "The frontier is a function of the client, book mix and current service conditions. Sequential stage order, replacements, short windows, shared IP and no geographically distributed replication limit generalization. A rate that passed today can throttle later. The benchmark stops at the published 50 batches/s request budget rather than attempting to evade it.", "",
        "Among the tested clean confirmations, these are the highest aggregate-throughput points satisfying example p95 request-to-recorded latency budgets. This compares measured configurations only; it does not optimize all batch sizes or estimate exchange event age.", "",
        "| p95 latency budget | Mode | Selected books/batch | Measured Hz/book | Total snapshots/s | Measured p95 ms |",
        "|---:|---|---:|---:|---:|---:|"]
    for limit in [200, 500, 1000]:
        eligible = [s for s in confirmed + workers if s["ready_p95_ms"] <= limit]
        if eligible:
            s = max(eligible, key=lambda r: r["full_books_per_second_including_drain"])
            mode = f"{s['workers']} workers" if "workers" in s else "One process"
            lines.append(f"| {limit}ms | {mode} | {s['batch_size']} | {s[HZ]:.2f} | {s['full_books_per_second_including_drain']:.1f} | {s['ready_p95_ms']:.1f} |")
        else:
            lines.append(f"| {limit}ms | No tested point qualifies | — | — | — | — |")
    if workers:
        worker_audit_path = output / "parallel_workers" / "archive_audit.json"
        worker_audit = json.loads(worker_audit_path.read_text()) if worker_audit_path.exists() else []
        worker_500 = next((s for s in workers if s["batch_size"] == 500), None)
        baseline_500 = next((s for s in confirmed if s["batch_size"] == 500), None)
        comparison = "The measured worker configuration changes the client capacity frontier."
        if worker_500 and baseline_500:
            comparison = (f"For 500 books, the worker path raised completed refreshes from {baseline_500[HZ]:.2f} to "
                          f"{worker_500[HZ]:.2f} Hz/book ({worker_500[HZ]/baseline_500[HZ]:.2f}×), "
                          f"while p95 request-to-recorded latency changed from {baseline_500['ready_p95_ms']:.1f} "
                          f"to {worker_500['ready_p95_ms']:.1f}ms. The shared server request allowance did not increase.")
        lines += ["", "## Can local worker processes improve the result?", "",
            comparison, "",
            "One parent owns all network requests and the same 500/10s request budget; **eight local workers decode JSON, validate every returned L2 level and save the complete original decoded response body as gzip**. Workers make no HTTP requests. The scheduler uses at most 64 combined network/worker tasks. Worker processes were initialized before timing. Setup, process launch and the single-process stages are outside these measured windows.", "",
            "| Books | Mode | Target Hz | Issued Hz | Completed Hz/book | Total snapshots/s | HTTP p95 ms | Recorded p95 / p99 ms | Worker queue p95 ms | Valid batches |",
            "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        baseline = {s["batch_size"]:s for s in confirmed}
        for s in workers:
            b = baseline.get(s["batch_size"])
            if b:
                lines.append(f"| {b['batch_size']} | One process | {b['target_rps']:g} | {b['actual_issue_rps']:.2f} | {b[HZ]:.2f} | {b['full_books_per_second_including_drain']:.1f} | {b['p95_ms']:.1f} | {b['ready_p95_ms']:.1f} / {b['ready_p99_ms']:.1f} | — | {b['valid_responses']}/{b['issued']} |")
            lines.append(f"| {s['batch_size']} | {s['workers']} workers | {s['target_rps']:g} | {s['actual_issue_rps']:.2f} | {s[HZ]:.2f} | {s['full_books_per_second_including_drain']:.1f} | {s['p95_ms']:.1f} | {s['ready_p95_ms']:.1f} / {s['ready_ms_p99']:.1f} | {s['worker_queue_ms_p95']:.1f} | {s['valid_responses']}/{s['issued']} |")
        lines += ["", "This is a useful implementation comparison, but not a pure causal experiment: both worker parallelism and recording method change. The worker path saves original decoded bytes rather than reserializing parsed JSON, uses separate gzip files, and has a larger task cap. It still transfers, parses, validates and records all returned depth. IPC copies, worker scheduling, compression and disk writes contribute to request-to-recorded latency. A large worker-queue tail is another form of backlog, not free throughput. Workload and service conditions also evolve between runs; manifests record replacements. The CPU chart describes only the original one-process path, not total worker CPU.", "",
            "[Worker results](parallel_workers/results.csv), [all worker stage summaries](parallel_workers/summary.json), [independent archive count/ID audit](parallel_workers/archive_audit.json). Worker archives are in each stage's `raw/*.json.gz`. The worker validates IDs, all numeric levels and nonempty hashes; its cross-request same-hash consistency is not separately enforced by the worker path. Do not assume equivalence of every diagnostic between implementations.", "",
            f"The separate worker archive audit verified {sum(a['books'] for a in worker_audit):,} complete outcome-book payloads across {sum(a['batches'] for a in worker_audit):,} batches. Combined with the baseline archives, that is {sum(a['books'] for a in worker_audit)+sum(a['books'] for a in audits):,} audited full-book payloads, excluding the additional freshness study.", "",
            "```bash", "python parallel_batch_probe.py --manifest batch_sweep_results/final_manifest.csv --reserve batch_sweep_results/universe/manifest.csv --output worker_probe_new", "```"]
    current_freshness = output / "freshness_40hz" / "summary.json"
    if current_freshness.exists():
        fresh = json.loads(current_freshness.read_text())
        lines += ["", "## Additional current 40Hz REST-versus-WebSocket check", "",
            f"A separate follow-up subscribed to ten high-volume outcome books and requested full REST batches at {fresh['target_batch_hz']:g}Hz for {fresh['polling_seconds']:g}s. This uses a different, activity-selected universe from the shuffled size sweep. It completed {fresh['REST_batches']:,} batches, issuing {fresh['actual_issued_hz']:.2f} requests/s and delivering {fresh['complete_batch_hz_including_drain']:.2f} complete batches/s including drain. Stream error/status: `{fresh['error']}`.", "",
            f"{fresh['matching_content_samples']:,}/{fresh['REST_book_samples']:,} REST book samples matched a fully reconstructed WebSocket state; {fresh['same_hash_content_mismatches']:,} samples did not match the reconstructed contents associated with that same hash. These comparisons use full Decimal-normalized level contents rather than top-of-book alone. The stream is an independent delivery path, not a privileged ground truth.", "",
            "| Comparison class | Book samples |", "|---|---:|"]
        for key, value in fresh["classifications"].items():
            lines.append(f"| {key.replace('_', ' ')} | {value:,} |")
        lines += ["", "| Outcome | Distinct REST contents | Distinct reconstructed stream contents | Stream price-change state observations |",
                  "|---|---:|---:|---:|"]
        metadata = {r["asset_id"]: r for r in research.read_manifest(current_freshness.parent / "manifest.csv")}
        for r in fresh["per_asset"]:
            m = metadata[r["asset_id"]]
            label = (m["question"] + " / " + m["outcome"]).replace("|", "/")
            lines.append(f"| {label} | {r['REST_distinct_contents']:,} | {r['WS_distinct_contents']:,} | {r['WS_updates_after_snapshot']:,} |")
        lines += ["", "Stream counts include initialization and the short tail after polling, so distinct-state counts are descriptive rather than an exact equal-window event-loss percentage. A matching earlier state does not alone prove stale caching; updates can occur during transit and the channels can arrive in either order. Samples with matching full contents but an inconsistent same-hash association remain a reconstruction/hash-semantics ambiguity; the evidence does not identify a source fault. Any first-observation timing in the saved analysis is conditioned on states observed by both channels, and is not an unbiased exchange-to-client latency estimate. Full raw stream and REST records, replayed states and per-sample comparisons are retained in [freshness_40hz](freshness_40hz/summary.json).", ""]
    lines += ["",
        "## Reproduce and artifacts", "", "```bash", "source .venv/bin/activate",
        "python batch_sweep.py --output batch_sweep_results_new",
        "python summarize_batch_sweep.py batch_sweep_results_new --audit", "```", "",
        "Use `--resume` with the same sweep arguments and existing output directory after interruption. `--sizes`, `--rates`, `--seconds`, `--confirm-seconds`, and `--manifest` customize a new run. Live availability changes; exact results are not guaranteed reproducible.", "",
        "- [Best tested configuration for each book count](best_configurations.csv); [all single-process stage metrics](results.csv); [single-process confirmation metrics](confirmed.csv); [configuration](config.json).",
        "- Each `stage_*` directory contains `summary.json`, `requests.csv`, `manifest.csv` and complete accepted raw `books.jsonl.gz`.",
        "- Charts are standalone PNGs, with [SVG version of the main chart](book_vs_hz.svg) for export.", "",
        "## Official references checked for this experiment", "",
        "The published rate-limit table lists /books 500 requests/10s and /book 1,500/10s. Limits are IP based and can manifest as delay/queuing; HTTP 200 alone therefore does not demonstrate unthrottled useful throughput. [Polymarket rate limits](https://docs.polymarket.com/api-reference/rate-limits).", "",
        "Batch books expose aggregated bids and asks for requested outcomes; public L2 is price-level depth rather than individual-order L3. The documented batch cap is 500 items. [Prices and order books](https://docs.polymarket.com/market-data/prices-order-books), [batch API](https://docs.polymarket.com/api-reference/market-data/get-order-books-request-body).", "",
        "The market stream emits full books and price-level changes. Trading uses separate signer quotas. [Market WebSocket](https://docs.polymarket.com/api-reference/wss/market), [trading rate limits](https://docs.polymarket.com/api-reference/trading-rate-limits), [market details](https://docs.polymarket.com/market-data/market-details), [fees](https://docs.polymarket.com/trading/fees).", ""]
    (output / "report.md").write_text("\n".join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--audit", action="store_true")
    args = parser.parse_args()
    stages = json.loads((args.output / "summary.json").read_text())
    best, confirmed = best_by_size(stages), best_by_size(stages, True)
    if args.audit:
        audits = audit_archives(args.output, stages)
        audit_workers(args.output)
    else:
        path = args.output / "archive_audit.json"
        audits = json.loads(path.read_text()) if path.exists() else []
    research.write_csv(args.output / "confirmed.csv", [{k:v for k,v in s.items() if k != "per_asset"} for s in confirmed])
    choices = {}
    for s in confirmed + worker_confirmations(args.output):
        if s["batch_size"] not in choices or s[HZ] > choices[s["batch_size"]][HZ]:
            choices[s["batch_size"]] = s
    research.write_csv(args.output / "best_configurations.csv", [
        {"books_per_batch": size, "mode": f"{s['workers']} workers" if "workers" in s else "One process",
         "completed_hz_per_book": s[HZ], "total_book_snapshots_per_second":s["full_books_per_second_including_drain"],
         "recorded_p95_ms": s["ready_p95_ms"], "http_p95_ms":s["p95_ms"], "target_hz":s["target_rps"],
         "issued_hz":s["actual_issue_rps"], "valid_batches":s["valid_responses"], "issued":s["issued"],
         "stage":s["folder"]} for size,s in sorted(choices.items())])
    charts(args.output, stages, best, confirmed)
    report(args.output, stages, best, confirmed, audits)
    print(args.output / "report.md")


if __name__ == "__main__":
    main()
