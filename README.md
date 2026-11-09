# Polymarket L2 research toolkit

Read-only tools for collecting, validating, replaying, and researching
Polymarket order-book data. The repository covers public CLOB snapshots and
WebSocket updates, Vike historical L2 archives, logical contract graphs, and
fee-aware combinatorial-arbitrage experiments.

The code does **not** place orders or require wallet credentials. It is a
research toolkit rather than a production trading system.

## What is included

| Area | Capability | Main entry point |
|---|---|---|
| Current L2 | Discover a market, fetch every public price level, save CSV and charts | `orderbook_snapshot.py` |
| Feed measurement | Compare REST batches with reconstructed WebSocket state and measure bounded capacity | `hft_research.py`, `benchmark_orderbook.py` |
| Historical data | Inventory, download, profile, and replay Vike Parquet partitions | `tools/vike_archive_probe.py`, `tools/profile_vike_books.py` |
| Relation discovery | Build candidate contract graphs from a paginated Gamma catalog and validate dual-audited LLM proposals | `tools/dynamic_relation_graph.py` |
| Arbitrage research | Compile logical constraints and solve best-quote or finite-depth portfolios with fees | `tools/combinatorial_arbitrage.py` |

Research findings and compact derived measurements are indexed in
[reports/README.md](reports/README.md). The main architectural result is in
[Live Polymarket and Vike integration](reports/live-feed-vike-integration.md),
and the graph/arbitrage work is summarized in
[Dynamic relation-graph discovery](reports/dynamic-relation-graph-discovery.md)
and the [Shi–Zhai replication](reports/shi-zhai-combinatorial-arbitrage-replication.md).

## Quick start

Python 3.11 or newer is recommended.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

export MPLCONFIGDIR=/tmp/hft-matplotlib-cache
export XDG_CACHE_HOME=/tmp/hft-cache
mkdir -p "$MPLCONFIGDIR" "$XDG_CACHE_HOME"

python -m unittest discover -s tests -v
python orderbook_snapshot.py --help
```

Fetch a current market snapshot without credentials:

```bash
python orderbook_snapshot.py \
  --slug will-the-democratic-party-control-the-house-after-the-2026-midterm-elections \
  --outcome Yes \
  --levels 20 \
  --output artifacts/orderbook.png
```

The command saves a chart and a full-depth CSV beside it. `--levels` controls
terminal and near-market display only; every returned L2 price level is retained.
The historical `try.py` command remains as a compatibility wrapper.

## Common workflows

All network experiments are bounded and read-only. Review `--help` before a
larger run because public rate limits and market availability change.

```bash
# Build a current active-outcome manifest.
python hft_research.py discover --count 100 --output data/local/universe

# Compare batched REST snapshots with the public market WebSocket.
python hft_research.py freshness \
  --manifest data/local/universe/manifest.csv \
  --count 10 --seconds 30 --rate 5 \
  --output data/local/freshness

# Audit an attached or downloaded Vike Parquet capture.
python tools/orderbook-analysis/analyze.py \
  --input data/local/book_events.parquet \
  --output data/local/orderbook-analysis

# Inspect graph and optimizer interfaces.
python tools/dynamic_relation_graph.py --help
python tools/combinatorial_arbitrage.py --help
```

Detailed reproduction commands live with each report. Historical measurements
describe a specific date, market set, network path, and service policy; they are
evidence rather than permanent capacity guarantees.

## Repository layout

```text
.
├── orderbook_snapshot.py        Current full-depth snapshot CLI
├── benchmark_orderbook.py       Bounded REST and batch benchmarks
├── hft_research.py              Discovery, freshness, and capacity experiments
├── batch_sweep.py               Batch-size/rate sweep
├── parallel_batch_probe.py      Worker-process validation experiment
├── tools/                       Historical-data, graph, replay, and LP tools
├── tests/                       Offline unit and repository-quality tests
├── reports/                     Curated research and compact evidence
└── data/local/                  Ignored raw and generated local data
```

Top-level scripts are the original live-feed experiments. New analysis and
research utilities belong under `tools/`; narrative results and small supporting
artifacts belong under `reports/`. See the [tool inventory](tools/README.md) for
inputs, network requirements, and output behavior.

## Data and repository hygiene

Raw books and generated experiments can consume gigabytes. Git ignores virtual
environments, caches, Parquet files, compressed event archives, charts generated
at the repository root, and the complete `data/`, `datasets/`, and `artifacts/`
trees. Keep raw market data under `data/local/` and do not commit it.

Committed report JSON and images are compact evidence used by the accompanying
Markdown audits. Generated benchmark directories are intentionally absent from a
fresh clone; regenerate them locally when needed.

## Validation and limits

Run the offline suite after changing code or documentation:

```bash
python -m unittest discover -s tests -v
```

The public feed exposes aggregated price-level L2, not individual orders, queue
position, or atomic multi-leg execution. Historical replay must invalidate state
after gaps until a fresh snapshot arrives. Apparent arbitrage must include fees,
available depth, stale-book checks, latency, and leg risk. LLM-generated logical
relations remain proposals until independent audits verify the same type and
direction from exact rule text.

## Contributing and licensing

See [CONTRIBUTING.md](CONTRIBUTING.md) for project conventions and validation.
No software license has been selected yet; public visibility alone does not grant
reuse rights. Add an explicit license before presenting the project as open source.
