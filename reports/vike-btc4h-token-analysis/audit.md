# Order-book dataset audit

## Executive findings

- **Markets and books:** 1 condition/market and 1 distinct outcome-token L2 books.
- **Measured rates:** token `24684411317951430037175784052752595734420308453798507230114963184933378558683`: 10.1 level changes/s, 0.03 snapshots/s, 8.2 local timestamp groups/s.
- **Reconstruction:** usable with material snapshot mismatches or uncertainty; sizes validate as absolute level sizes and zero deletes a level.
- **Main integrity limits:** 170 completed marked gaps plus 0 terminal open-gap markers, trades are separately sequenced (`seq=0`), original network-message boundaries are unavailable, and outcome labels are absent.
- **Use suitability:** strong for descriptive work; qualified for event-driven and seconds-to-minutes studies; unsuitable for latency-sensitive HFT, queue-position, or execution simulation.

## Inventory

The collection has 292,671 flattened rows. It covers one condition ID: `0xad9b2aa25dc0d80f04ebbd4acd6e0fd461b24f5af37bbbbcbcf58f9b05423df8`.

| Token ID | Rows | Coverage (UTC) | Changes/s | Snapshots/s | Trades/s |
|---|---:|---|---:|---:|---:|
| `24684411317951430037175784052752595734420308453798507230114963184933378558683` | 292,671 | 2026-10-31T16:01:32.474000+00:00 to 2026-10-31T23:59:59.987000+00:00 | 10.14 | 0.033 | 0.006 |

The input is `/tmp/vike-btc4h-representative-token.parquet` (4,060,854 bytes, SHA-256 `f23fbe5230c401fb4c1948a700a6b82da7348871fc41022107e494663c8344b7`), with 5 row group, ZSTD compression, and producer `parquet-cpp-arrow version 26.0.0`.
No token-to-outcome label mapping exists in the repository, so the report does not guess YES/NO labels.

## Semantics and integrity

`book` rows contain both full JSON sides and replace the prior state. `price_change` rows carry one price level; comparison with later snapshots strongly favors absolute sizes over deltas. A zero absolute size deletes the level. Prices are reconstructed with `Decimal` keys.

`seq` is nonzero on state events and forms a per-token stream. Trades and status markers use `seq=0`, so trades cannot be inserted into that sequence from this file alone. `ts` and `local_ts` behave as Unix milliseconds; `local_ts - ts` is reported as capture latency. File order is preserved in the primary reconstruction, while sequence, source-time, and local-time orderings are compared explicitly in `summary.json`.

Snapshot arrays are stored bids ascending and asks descending (far-to-near wire order), so reconstruction sorts by price when deriving best quotes. Some snapshot JSON prices contain binary-float rendering noise such as `0.47000000000000003`; values within `1e-12` of the declared tick are normalized to an exact tick. The stored `best_bid` and `best_ask` columns are constant zero and are not used.

### Per-token integrity details

#### `24684411317951430037175784052752595734420308453798507230114963184933378558683`

- Sequence range 1–292154; 0 missing sequence values, 0 duplicate-sequence rows, and 0 conflicts.
- {'local_ts': 247, 'seq': 10, 'ts': 1} ordering inversions in file order.
- 170 completed marked gaps totaling 131267 ms; open at file end: False (None ms to the last row); longest interval without a snapshot: 503001 ms.
- Capture latency median 12.0 ms, p95 41.0 ms, p99 160.0 ms, max 203892.0 ms; 0 negative rows.
- Trusted file-order snapshot agreement: 801/803 exact; recommended order: `ts`.
- Update actions: {'addition': 21396, 'deletion': 21412, 'zero_noop': 119, 'modification': 248093, 'snapshot': 956, 'noop': 178}.

## Cadence and cross-token behavior

Rates distinguish flattened rows, one-level changes, distinct source timestamps, local timestamp groups (a capture-batch proxy), snapshots, and trades. No message ID exists, so original network-message rates are not recoverable.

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
