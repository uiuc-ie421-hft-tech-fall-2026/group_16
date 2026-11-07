# Polymarket order book

This repository contains read-only Polymarket order-book collection and
benchmarking scripts. It does not place orders or require wallet credentials.

## Setup

Python 3.11 or newer is recommended. Create an isolated environment, install
the direct dependencies, and run the offline tests:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

The scripts use live public Polymarket endpoints, so network experiments are
subject to availability, throttling, and changing markets. No API keys are
needed. Use `--help` on each script for the complete set of options.

## Repository hygiene

Benchmark results, raw response archives, local datasets, charts, logs, Python
virtual environments, and caches are intentionally ignored by Git. They can
consume multiple gigabytes and are not required to run the code. Keep small,
hand-curated fixtures under `tests/`; put any larger local inputs under
`data/` or `datasets/` and share them separately or through Git LFS/object
storage when reproducibility requires them.

The result paths referenced below describe the current local workspace. They
are generated outputs and are intentionally not part of a fresh clone; rerun
the commands to recreate them.

The repository also contains committed research reports and compact derived
measurements:

- [Live Polymarket and Vike integration](reports/live-feed-vike-integration.md)
- [Shi–Zhai combinatorial-arbitrage replication](reports/shi-zhai-combinatorial-arbitrage-replication.md)
- [Independent transaction-cost cross-validation prompt](reports/transaction-cost-cross-validation-prompt.md)
- [Vike `other/other` graph-market research](reports/vike-other-market-research.md)
- [Dynamic relation-graph discovery](reports/dynamic-relation-graph-discovery.md)
- [Vike archive live experiment](reports/vike-live-data-experiment.md)
- [Historical order-book data sources](reports/historical-orderbook-data-research.md)

The book-count versus refresh-rate experiment is in
[batch_sweep_results/report.md](batch_sweep_results/report.md), with the
[main Hz/latency chart](batch_sweep_results/book_vs_hz.png),
[all rate curves](batch_sweep_results/rate_curves.png), and
[latency/resource charts](batch_sweep_results/latency_and_resources.png).
It tests 1–500 outcome books per batch, replaces unavailable IDs, and separates
requested rate from validated completions, HTTP latency and local processing.

```bash
conda activate ubs
python batch_sweep.py --output batch_sweep_results_new
python summarize_batch_sweep.py batch_sweep_results_new --audit
```

The sweep uses the published 500 batch requests/10-second budget, stops on
throttling, cools down, and records incomplete attempts before replacing missing
books. Existing interrupted sweeps support `--resume` with the same arguments.
Complete successful raw L2 responses, manifests and request timings are retained
under each `stage_*` directory. See the report for measured limits and caveats.

The same report compares a collector with eight local validation/recording workers.
Its network scheduler still shares one IP request budget; workers make no API calls.
This separates limits imposed by the original synchronous Python processing path
from the rates achievable after moving that work out of the request loop:

```bash
python parallel_batch_probe.py --manifest batch_sweep_results/final_manifest.csv --reserve batch_sweep_results/universe/manifest.csv --output worker_probe_new
```

The follow-up [40 Hz REST-versus-WebSocket check](batch_sweep_results/freshness_40hz/summary.json)
compares full reconstructed level contents on ten high-volume outcomes.
Reproduce with `python hft_research.py freshness --manifest MANIFEST --count 10 --seconds 30 --rate 40 --output freshness_new`.

```bash
conda activate ubs
python try.py
python try.py --slug will-the-democratic-party-control-the-house-after-the-2026-midterm-elections
python try.py --slug MARKET_SLUG --outcome Yes --levels 20 --show
python try.py --token-id TOKEN_OR_POSITION_ID --output my_book.png
```

The existing `ubs` conda environment was verified with live fetching, chart
generation, and the offline checks. If setting up another environment,
install dependencies with `python -m pip install -r requirements.txt`.

The default selects a liquid, active market and reads every outcome. Use a **market** slug,
which can differ from the event slug in a Polymarket URL. For v1, the script uses
`clobTokenIds`; for v2, it uses `positionIds`. No wallet or API keys are needed.

The terminal shows best quotes, spread, midpoint, total shares, notional, and a
best-first price ladder. `orderbook.png` shows cumulative shares across **all**
returned price levels and a separate view of the levels nearest the best quotes.
`orderbook.csv` contains every nonzero price level with exact decimal prices,
sizes, cumulative shares, and cumulative notional. `--levels` only limits the
terminal ladder and the nearby-level plot. It never limits the API read, full-depth
plot, totals, or CSV. `--show` opens a desktop chart window; saving works without a GUI.

## How much depth is available?

`GET https://clob.polymarket.com/book?token_id=...` returns the public aggregated
price-level book (L2) for one outcome. Its documented query parameter is `token_id`;
there is no documented depth limit, pagination cursor, or option to request more
levels. The script retains every returned level. Depth varies with the resting
liquidity and tick size, rather than a fixed number of rows. A level is a total
share size at a price, not an individual order. The response does not expose
trader identities, individual order IDs, or queue positions.

The original script's ID selection and `/book` request were correct. It selected
only the first outcome of the first eligible market and printed raw arrays.
Gamma's `active` flag alone does not ensure that a market is accepting orders or
that a book exists. The updated script checks trading state and HTTP errors and
skips missing books during discovery. It sorts bids descending and asks ascending;
Polymarket normally returns them in the opposite order, with best quotes last.

This remains a **point-in-time REST snapshot**. The two outcomes are fetched
separately, with each book's server timestamp displayed. Complementary YES/NO
liquidity can appear in both books, so their totals should not be added as if
independent. Notional means price multiplied by shares in pUSD; it excludes fees.
For continuous updates, subscribe to the public market WebSocket, maintain a local
book from snapshots and price changes, and resynchronize after reconnects.
The stream improves freshness; it does not expose an individual-order book.

## Refresh cadence

Running `try.py` performs one fetch per outcome, saves a static chart and CSV,
and exits. It has no ten-minute timer or automatic refresh loop. Run it again to
read a new snapshot. An unchanged best quote does not mean the rest of the book
has not changed: sizes and distant price levels can change too.

Polymarket's underlying book updates dynamically. In a live check on 2026-10-29
(America/Chicago), polling the same outcome 12 times at approximately one-second
intervals observed changed price-level contents and two distinct book timestamps.
The public WebSocket also delivered multiple `price_change` events only tens of
milliseconds apart. This rules out a fixed ten-minute refresh for the observed
book; it does not establish a guaranteed latency or message frequency for every
market. An inactive book can legitimately stay unchanged.

Official references checked on 2026-10-29:

- [Order book endpoint](https://docs.polymarket.com/api-reference/market-data/get-order-book)
- [Prices and order books: IDs, ordering, and batching](https://docs.polymarket.com/market-data/prices-order-books)
- [Real-time market data](https://docs.polymarket.com/market-data/realtime-data)

Run the focused offline checks with `python -m unittest discover -s tests -v`
after activating `ubs`, or use
`conda run --no-capture-output -n ubs python -m unittest discover -s tests -v`.

## Bounded fetch-rate benchmark

```bash
conda activate ubs
python benchmark_orderbook.py --slug xi-jinping-out-before-2027
```

`benchmark_orderbook.py` tests full public L2 responses at target rates of 10, 25,
50, 100, and 150 requests/second. The first four stages last five seconds each;
the peak stage lasts 15 seconds. It alternates between the market's outcome IDs,
so 150 individual outcome-book requests/second is approximately 75 YES/NO market
sweeps/second. Each response includes both bids and asks. Separate outcome reads
are not atomic.

The script uses asynchronous HTTP with connection reuse, parses every returned
level, and archives complete responses. It records actual request rate, validated
full-book throughput including completion time, latency percentiles, HTTP status,
payload size, level counts, state hashes, and distinct book contents. Repeated
snapshots do not represent additional exchange updates.

Results are saved under `benchmark_results/run_TIMESTAMP/`:

- `report.md`: readable results and interpretation.
- `benchmark.png`: throughput and latency plots.
- `requests.csv`: measurements for every request.
- `books.jsonl.gz`: complete successful order-book responses.
- `summary.json`: structured stage results.

The benchmark enforces a local rolling ceiling of 1,500 `/book` calls per ten
seconds, including setup snapshots. Other processes sharing the same public IP
also consume the server's limit. It stops on any HTTP/validation error, a response
over three seconds, or 64 outstanding requests, and does not retry failed requests.
The CLI caps the rate at the documented limit and bounds stage durations.

This is a short measurement from one machine, not proof of the permanent maximum
or a guarantee against server-side queuing. Polymarket documents throttling by
delaying/queuing requests, so HTTP 200 alone is insufficient: inspect actual
throughput and latency. Rates above the published ceiling are not tested.

Measured results are in [the benchmark report](benchmark_results/report.md),
including full response archives and a throughput/latency chart. The highest
clean tested rate was **125 requests/second for 30 seconds**; 140 and 150 triggered
HTTP 429. Rates between 125 and 140 remain untested. These are full public L2
responses for one outcome per request, approximately 62.5 YES/NO sweeps/second.

Starting more processes does **not** multiply the IP-based server allowance.
Processes, threads, async tasks, and machines sharing a public egress IP count
toward the same budget. The benchmark's limiter coordinates its own process
only; do not treat independent copies as independent server quotas. A collector
with several workers needs a shared limiter for their combined request rate.

Different token IDs also share the `/book` budget. Splitting 125 total requests/s
equally across ten outcome books would give about 12.5 requests/s/book.
`POST /books` can return multiple full books in one request; its documented
500 requests/10 seconds could theoretically support 50 ten-book batches/s.
The ten-book batch measurement and the live server's lower reported limit are
described below.

## Ten-book batch refresh test

[Measured batch report](batch_benchmark_results/report.md) ·
[Ten selected books](batch_benchmark_results/ten_books.csv) ·
[All latest price levels](batch_benchmark_results/latest_levels.csv) ·
[Comparison chart](batch_benchmark_results/comparison.png)

Confirmed on the same ten assets: batch mode delivered about **5 snapshots/s per
book** for 30 seconds, versus **12.4 snapshots/s per book** for concurrent
individual GETs in a 15-second test. Higher batch rates only passed short stages;
50 batches/s produced HTTP 429. The response explicitly reported 50 requests/10s,
contradicting the documentation's 500/10s. The exact sustained threshold remains
uncertain; the client respects the lower live-reported allowance.

```bash
conda activate ubs
python benchmark_orderbook.py --batch --book-count 10 --peak-seconds 30 --output batch_benchmark_results
```

Batch mode selects one outcome from each of ten liquid active markets and sends
all ten distinct IDs in each `POST /books` request. The default stages now target
1, 2, 4, and 5 batches/second. The final stage lasts 30 seconds with the command
above. Each accepted batch must contain exactly the requested ten books, each
with fully validated bid and ask arrays. Response ordering does not matter.

The initial test followed the documented 500 requests/10 seconds and hit HTTP 429
at 50 batches/second. That response explicitly reported **50 requests every ten
seconds**, a lower allowance than the documentation. The batch limiter and CLI
now use that lower allowance: 5 batch requests/second, shared across processes.
With ten books per response, 5 batches/second represents 50 individual snapshots/s
and 5 refreshes/s/book. This is response throughput, not distinct state updates.

Each run saves the full response archive, request timing CSV, per-book timing/hash
measurements, a readable report, and a throughput/latency chart. `manifest.csv`
identifies the ten markets and outcomes. `latest_books.json` and
`latest_levels.csv` contain the latest saved snapshots and all their price levels.
The program exits after the bounded test; files do not auto-refresh afterward.

To refresh exactly the same ten outcomes in another run, reuse its manifest:

```bash
python benchmark_orderbook.py --batch --manifest batch_benchmark_results/run_TIMESTAMP/manifest.csv --rates 5 --peak-seconds 30 --output batch_benchmark_results
```

## Freshness, larger batches, and HFT research

[Research report](hft_research_results/report.md) ·
[Capacity measurements](hft_research_results/capacity.csv) ·
[Freshness by book](hft_research_results/freshness_by_book.csv) ·
[Replayed L2 features](hft_research_results/freshness/WS_states.csv)

The next study compared 5Hz REST snapshots with simultaneous WebSocket updates
and tested batches of 10, 50, 100, 250, and 500 distinct outcomes. After replacing
unavailable outcome IDs, 100 repeated 500-book batches passed at a target of five
requests/second, delivering about 2,430 completed snapshots/second including final
completion time. Median HTTP response time was 651ms and p95 was 764ms: higher
coverage comes with longer response time.

REST contents changed and 2,986 of 3,000 snapshots matched complete reconstructed
WebSocket states. The busiest outcome exposed 12,523 distinct stream states while
REST observed 294. Fourteen samples remained unreconciled; the report describes
those limitations and the timing methodology. Raw frames, response archives,
market constraints, plots, and prioritized project ideas are retained.

`hft_research.py` provides bounded read-only discovery, freshness, and capacity
experiments:

```bash
conda activate ubs
python hft_research.py discover --count 500 --output NEW_UNIVERSE_DIR
python hft_research.py freshness --manifest NEW_UNIVERSE_DIR/manifest.csv --count 10 --seconds 60 --output NEW_FRESHNESS_DIR
python hft_research.py capacity --manifest VALIDATED_MANIFEST.csv --sizes 10 50 100 250 500 --seconds 12 --output NEW_CAPACITY_DIR
```

Discovery metadata can outlive the actual CLOB book. Validate IDs before large
batches and refresh the universe when outcomes disappear; HTTP 200 can contain
fewer books than requested. The saved stable-universe manifest is an observation-
time artifact, not a guarantee that those outcomes remain available indefinitely.
Run REST experiments sequentially to respect the shared request allowance.

## Higher-rate follow-up

The later explicit probe verified **6, 10, 20, 30, and 40 batch requests/second**
for 30 seconds each on the same ten-book universe. At 50 requests/second it
received HTTP 429 and stopped. Therefore the earlier 5Hz setting is a
conservative default derived from a throttle message, not a demonstrated hard
ceiling. Full results and the larger-payload follow-up are recorded in
[the higher-rate report](higher_rate_results/report.md).

The normal batch CLI retains its conservative allowance. An explicit bounded
probe can use the currently published 500 batch requests/10 seconds:

```bash
conda activate ubs
python benchmark_orderbook.py --batch --manifest batch_benchmark_results/manifest.csv --probe-published-batch-limit --rates 6 10 20 30 40 50 --stage-seconds 30 --peak-seconds 30 --output higher_rate_results/ten_books
```

The probe still enforces a rolling request budget, stops on HTTP/validation
errors or excessive latency, and does not retry rejected requests. `--max-in-flight`
can lower its client backlog limit for larger payloads. Request throughput does
not establish the number of distinct exchange states observed or a permanent
server allowance.

For the 500-book follow-up, the 6Hz target stage completed 87 full batches over
15 seconds, averaging 5.56 completed refreshes/s/book including response drain.
The 10Hz target stage stopped because two tennis outcome books became unavailable
(individual GETs returned 404), not because of HTTP 429. It did not establish a
rate ceiling for 500-book payloads. Requested and achieved rates are both retained
in [the measurements](higher_rate_results/results.csv).
