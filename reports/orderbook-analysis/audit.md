# Order-book dataset audit

## Executive findings

- **Markets and books:** 1 condition/market and 2 distinct outcome-token L2 books.
- **Measured rates:** token `82844950819370538222313631055286007320873491816641587081831936896894972823679`: 458.4 level changes/s, 4.24 snapshots/s, 156.3 local timestamp groups/s; token `8971649809549371196086361940765867165185414780235233729864333004028451667872`: 454.7 level changes/s, 4.22 snapshots/s, 161.3 local timestamp groups/s.
- **Reconstruction:** highly consistent when file order is preserved; sizes validate as absolute level sizes and zero deletes a level.
- **Main integrity limits:** 10 completed marked gaps plus 2 terminal open-gap markers, trades are separately sequenced (`seq=0`), original network-message boundaries are unavailable, and outcome labels are absent.
- **Use suitability:** strong for descriptive work; qualified for event-driven and seconds-to-minutes studies; unsuitable for latency-sensitive HFT, queue-position, or execution simulation.

## Inventory

The collection has 575,289 flattened rows. It covers one condition ID: `0x1ca525e63dc532963529d1b63d2c39f41380f82248095da38afb7406c6579370`.

| Token ID | Rows | Coverage (UTC) | Changes/s | Snapshots/s | Trades/s |
|---|---:|---|---:|---:|---:|
| `82844950819370538222313631055286007320873491816641587081831936896894972823679` | 288,688 | 2026-10-30T19:50:28.516000+00:00 to 2026-10-30T20:00:49.961000+00:00 | 458.44 | 4.245 | 1.842 |
| `8971649809549371196086361940765867165185414780235233729864333004028451667872` | 286,601 | 2026-10-30T19:50:28.516000+00:00 to 2026-10-30T20:00:49.953000+00:00 | 454.72 | 4.224 | 2.232 |

The input is `/workspace/hft/data/local/book_events.parquet` (9,172,922 bytes, SHA-256 `8d32d2fdc0ebbc8c31717485637eb9f903fde6f4360df9701330da4a1d0d24de`), with 1 row group, ZSTD compression, and producer `ClickHouse version 26.8.29 (build 7b8b36217c67c466bd4f903c15430b04e467b25a)`.
No token-to-outcome label mapping exists in the repository, so the report does not guess YES/NO labels.

## Semantics and integrity

`book` rows contain both full JSON sides and replace the prior state. `price_change` rows carry one price level; comparison with later snapshots strongly favors absolute sizes over deltas. A zero absolute size deletes the level. Prices are reconstructed with `Decimal` keys.

`seq` is nonzero on state events and forms a per-token stream. Trades and status markers use `seq=0`, so trades cannot be inserted into that sequence from this file alone. `ts` and `local_ts` behave as Unix milliseconds; `local_ts - ts` is reported as capture latency. File order is preserved in the primary reconstruction, while sequence, source-time, and local-time orderings are compared explicitly in `summary.json`.

Snapshot arrays are stored bids ascending and asks descending (far-to-near wire order), so reconstruction sorts by price when deriving best quotes. Some snapshot JSON prices contain binary-float rendering noise such as `0.47000000000000003`; values within `1e-12` of the declared tick are normalized to an exact tick. The stored `best_bid` and `best_ask` columns are constant zero and are not used.

### Per-token integrity details

#### `82844950819370538222313631055286007320873491816641587081831936896894972823679`

- Sequence range 1–287532; 0 missing sequence values, 0 duplicate-sequence rows, and 0 conflicts.
- {'local_ts': 792, 'seq': 6} ordering inversions in file order.
- 5 completed marked gaps totaling 4459 ms; open at file end: True (0 ms to the last row); longest interval without a snapshot: 90728 ms.
- Capture latency median 14.0 ms, p95 57.0 ms, p99 207.0 ms, max 26260.0 ms; 0 negative rows.
- Trusted file-order snapshot agreement: 2632/2632 exact; recommended order: `file`.
- Update actions: {'snapshot': 2638, 'modification': 280786, 'noop': 802, 'deletion': 1652, 'addition': 1592, 'zero_noop': 62}.

#### `8971649809549371196086361940765867165185414780235233729864333004028451667872`

- Sequence range 1–285203; 0 missing sequence values, 0 duplicate-sequence rows, and 0 conflicts.
- {'local_ts': 816, 'seq': 8} ordering inversions in file order.
- 5 completed marked gaps totaling 4061 ms; open at file end: True (0 ms to the last row); longest interval without a snapshot: 102192 ms.
- Capture latency median 14.0 ms, p95 42.0 ms, p99 189.0 ms, max 26212.0 ms; 0 negative rows.
- Trusted file-order snapshot agreement: 2619/2619 exact; recommended order: `file`.
- Update actions: {'snapshot': 2625, 'modification': 278492, 'noop': 799, 'deletion': 1639, 'addition': 1587, 'zero_noop': 61}.

## Cadence and cross-token behavior

Rates distinguish flattened rows, one-level changes, distinct source timestamps, local timestamp groups (a capture-batch proxy), snapshots, and trades. No message ID exists, so original network-message rates are not recoverable.

Exact complementary mirrors account for 99.59% of price-change rows under the strict same-timestamp/same-size/opposite-side/price-sums-to-one definition. Same-source-timestamp fractions are 82844950819370538222313631055286007320873491816641587081831936896894972823679: 99.18%, 8971649809549371196086361940765867165185414780235233729864333004028451667872: 99.99%.

## Microstructure

The machine-readable summary reports spread, midpoint, top-1/5/10 and full-depth distributions, imbalance, additions/modifications/deletions, trade size/notional and location versus the reconstructed quotes, and crossed/locked/empty/uncertain seconds. Trade `side` is retained as supplied; the audit does not infer aggressor side beyond that field. L2 data cannot reveal individual fills, queue position, or orders.

## Suitability

| Use | Assessment |
|---|---|
| Descriptive research | Suitable, with gap and timestamp caveats. |
| Event-driven backtesting | Qualified: preserve file order, honor uncertainty after gaps, and avoid fill assumptions. |
| Seconds-to-minutes strategies | Generally suitable for quote/depth signals after filtering uncertain intervals. |
| Subsecond market making | Limited: millisecond timestamps exist, but capture latency, gaps, ordering inversions, and missing message IDs matter. |
| Latency-sensitive HFT | Unsuitable; capture timestamps and flattened rows do not establish exchange-time latency or complete message ordering. |
| Queue-position/execution simulation | Unsuitable because this is aggregated L2, not order-level L3. |

## Reproduction

```bash
source .venv/bin/activate
export MPLCONFIGDIR=/tmp/hft-matplotlib-cache XDG_CACHE_HOME=/tmp/hft-cache
python tools/orderbook-analysis/analyze.py --input data/local/book_events.parquet --output reports/orderbook-analysis
python -m unittest tests.test_orderbook_analysis -v
```

## Unresolved ambiguities

- Outcome labels require a trusted market metadata export mapping each token ID to its outcome.
- Original message and batch boundaries require a message ID or raw transport frames; equal `local_ts` is only a proxy.
- Definitive exchange latency requires documented clock domains and synchronization quality for `ts` and `local_ts`.
- Trade/state causality and aggressor interpretation require source protocol documentation or raw messages with shared sequencing.
- Queue behavior requires L3 order events, which this aggregated L2 dataset does not contain.

## Charts

- [Cadence](cadence.png)
- [Capture latency](latency.png)
- [Marked gaps](gaps.png)
- [Spread, depth, and imbalance](spread_depth_imbalance.png)
