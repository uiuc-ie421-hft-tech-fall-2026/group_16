# Historical order-book data for Polymarket and Kalshi

Research date: **2026-11-01**. This report distinguishes exchange APIs, vendor
archives, public research datasets, and claims that still need direct vendor
confirmation. It also incorporates the independent audit of Vike Data's free
`book_events.parquet` sample in this repository.

## Executive summary

Suitable historical Polymarket L2 data is realistically obtainable. The best
first source is [Vike Data's free daily archive](https://vike.io/data/polymarket-historical-data):
its current public CLI repository says it contains daily full-depth snapshots,
level changes, trades, tick-size events, and gap/status markers for every
recorded market since **2026-07-25**, in Parquet under CC BY 4.0. Full days need
a free key; the manifest and one complete market sample need no key. The local
sample audit independently confirmed usable full-depth state, absolute level
sizes, zero-size deletion, continuous per-token state sequence numbers, and
100% agreement at every later trusted snapshot after normalizing harmless JSON
float rendering noise. It also found real limitations: marked capture gaps,
trades outside the state sequence, unusable constant-zero `best_bid`/`best_ask`
columns, and almost perfectly mirrored updates across the two outcome tokens.

Kalshi is harder. Its current official SDK exposes market metadata and outcomes,
historical trades, candles, and a **current** aggregated order book, but no
public historical-L2 endpoint was found. The strongest historical candidates
are therefore third-party capture products or your own live recorder. A free
research dataset provides 15 days of five-second snapshots for four 15-minute
crypto series; it is useful for pipeline development and synchronized studies,
but it is sampled and retains only top-level aggregates/top-ten cumulative
features rather than every event. TickFoundry advertises Kalshi order books on
every change since **2026-09-27**, but its coverage, price, complete ladder
schema, and licence must be verified with an actual sample and written quote.

For this eight-week project, use Vike first for Polymarket, start a synchronized
Polymarket/Kalshi live recorder immediately, and evaluate a TickFoundry Kalshi
sample in week one. Use the large Jon Becker public archive for trades, market
metadata, outcomes, and long-run event selection; it is not L2 data.

## What the exchanges themselves provide

| Venue and source | L1 | L2 | L3 | Trades | Metadata and outcomes | Historical replay conclusion |
|---|---|---|---|---|---|---|
| Polymarket official REST/Data APIs and CLOB WebSocket | Current top of book is derivable; price-history data exists, but it is not quote-size history | Current full aggregated book and live snapshots/level changes | No public individual-order/queue feed | Public trade/account history plus on-chain fills | Gamma/public SDK exposes questions, rules, times, outcome/position IDs and state | No official historical-L2 archive was found. Record the live CLOB stream or use a vendor archive. |
| Kalshi official Trading API | Current market quotes and candles | Current aggregated order book; current Python SDK limits `depth` to 1–100 | No public individual-order/queue feed | Paginated public trades with ticker and time filters | Markets include series/event IDs, open/close/expiration, status and result | No official historical-L2 endpoint was found in the current SDK. Trades/candles cannot recreate past depth. |

Primary evidence:

- Polymarket's maintained [unified Python SDK](https://github.com/Polymarket/py-sdk)
  (latest inspected commit 2026-10-29) exposes current order-book reads, a live
  CLOB market stream, trades, price history, and Gamma metadata. The older
  [`py-clob-client`](https://github.com/Polymarket/py-clob-client) is now archived
  and explicitly points users to the unified SDK.
- Kalshi's maintained [`kalshi-python`](https://pypi.org/project/kalshi-python/)
  package was version 2.1.4 on 2026-10-27. Its generated OpenAPI client exposes
  `GET /markets/{ticker}/orderbook`, historical candlesticks, paginated
  `GET /markets/trades` with `min_ts`/`max_ts`, and market/result metadata. The
  inspected package contains no historical-order-book endpoint.
- Official documentation entry points are
  [Polymarket market data](https://docs.polymarket.com/market-data/overview) and
  [Kalshi API documentation](https://docs.kalshi.com/). Exact production rate
  tiers should be rechecked there immediately before collection; they are not
  hard-coded in this report.

### Why chain data cannot reconstruct Polymarket books

Polymarket's CLOB orders are signed and matched off chain, then successful fills
settle on Polygon. `OrderFilled` logs can recover executed parties, assets,
amounts, order hashes, transactions, and block times. They do not reveal every
unfilled order submission, edit, cancellation, expiration, queue position, or
the book immediately before a fill. Many different book paths produce the same
fill tape. On-chain data therefore supports a historical trade tape and wallet
analysis, not deterministic L2 or L3 reconstruction.

Kalshi is centralized. Public responses aggregate sizes by price; individual
orders and queue changes are not public. Neither exchange's public data supports
historical L3 or faithful queue-position simulation.

Trades plus intermittent snapshots also cannot fill the gap. A book can change
through cancellations and new resting orders without any trade. A later snapshot
reveals the ending state but not the path or opportunity durations between the
two snapshots.

## Candidate data sources

| Source | Venue; coverage claimed or verified | Granularity and format | Access and cost | Licence/status | Fit for this project |
|---|---|---|---|---|---|
| [Vike Data full-L2 archive](https://github.com/vike-io/vike-data-cli) | Polymarket; daily partitions since 2026-07-25; every recorded market according to its current README | Full L2 `book_events`, separate trades and derived L1; Parquet; snapshots, level changes, tick/status markers | Sample and manifest need no key; full days need a free key; archive downloads excluded from the stated 20,000 requests/hour REST/MCP budget | CC BY 4.0 with Vike attribution; repository updated 2026-10-25 | **Best first choice.** Full depth, multiple simultaneous markets and replayable changes. Historical metadata must be joined and archived separately. |
| [TickFoundry sample/archive](https://github.com/tickfoundry/polymarket-historical-data) | Polymarket L2 claimed back to Feb. 2026, trades from Apr. 2026, raw capture since 2026-05-11; Kalshi per-change book claimed since 2026-09-27 and trades since Jun. 2021 | Polymarket L1 every change, 25-level post-update L2 snapshots, trades, raw WebSocket samples, reference tables; Parquet/CSV/JSONL | One full-day Polymarket sample in GitHub; five market-days advertised with a free account; full archive paid. Current prices were not verified | Evaluation/research/personal use; research outputs allowed, raw redistribution prohibited | Strong evaluation candidate. The 25-level Polymarket cap is not full venue depth. Require a Kalshi sample, quote, data dictionary and gap report. |
| [PolyOrderbooks toolkit](https://github.com/polyorderbooks/polymarket-orderbook-toolkit) | Polymarket; 15 complete crypto up/down markets in sample; API advertises seven days free at 60-second resolution | Full-ladder JSONL snapshots sampled at 1 second in sample; 9,000 snapshots | Sample/free tier; finer and longer access paid, price not verified | Code MIT; sample data CC BY 4.0 | Excellent reconstruction fixture; insufficient for event-duration or incremental-update research because it is sampled. |
| [Prieslei Kalshi crypto dataset](https://github.com/prieslei/kalshi-crypto-orderbook-dataset) | Kalshi BTC/ETH/SOL/XRP 15-minute series, 2026-10-09 through 2026-10-23 | Five-second aligned snapshots, about 2.0M rows/740 MB; top-ten cumulative depth features and full-book aggregates in Parquet; reference index attached | Three days in repo; all 15 days in free GitHub release | Documentation MIT; data says Kalshi API terms govern; no warranty | Best free Kalshi starter, especially for aligned cross-venue prototypes. Not event-by-event full L2 and lacks authoritative settlement outcomes. |
| [Kalshi Crypto Microstructure sample](https://github.com/colelevy08/kalshi-crypto-microstructure) | Claims 2026-06-30 through 2026-08-15, 3M snapshots and 38M trades; free sample includes one day of full-ladder snapshots | CSV.gz snapshots/trades plus live and shadow execution records | Sample free. README claims a $49 launch price, but its product link is still `example.com/PRODUCT_LINK`, so full access is **not currently verified** | Sample CC BY-NC-ND 4.0; full data says commercial/no redistribution | Potentially useful sample; do not budget around the claimed full product until the link and licence are real. |
| [Jon Becker prediction-market archive](https://github.com/Jon-Becker/prediction-market-analysis) | Kalshi markets/trades from Jun. 2021; Polymarket on-chain trades/blocks including legacy FPMM and CTF data; archive is 36 GiB compressed | Parquet market metadata and trade/fill records | Public download via repository setup script | Repository code MIT; dataset-specific redistribution terms are not separately stated and should be clarified | Very useful for event selection, outcomes, trade history and long-run cross-venue overlap. **No L2 history.** |
| [CrowdIntel closed-event tape](https://github.com/crowdintel-xyz/polymarket-historical-data) | Two 2024 US presidential Polymarket contracts, creation through resolution; 7.65M fills | On-chain fills and two market rows in ZSTD Parquet | Free via GitHub release/Hugging Face; broader archive marketed separately, price not verified | Apache-2.0; attribution requested | Good closed-event trade fixture and wallet/fill provenance; explicitly no book history. |
| Official exchange APIs | Current/all markets according to endpoint | JSON REST and live WebSocket | Public reads vary by endpoint; trading/authenticated reads require credentials. Rate tiers must be checked before deployment | Exchange API terms | Necessary for live capture, resync, metadata, rules, fees and outcomes; not a substitute for historical L2. |

Advertised third-party coverage is not the same as independently verified
continuity. For each paid source, require a raw sample covering a reconnect, a
market open/close, a tick-size change, and several related contracts before
paying.

## Independent findings from the Vike sample

The previous `book_events.parquet` is Vike's free complete-market sample. Its
local SHA-256 is
`8d32d2fdc0ebbc8c31717485637eb9f903fde6f4360df9701330da4a1d0d24de`.
It has 575,289 flattened rows over 621 seconds, one condition and two outcome
tokens.

- Update rates were 458.44 and 454.72 level changes/second per outcome token.
- Snapshot rates were 4.245 and 4.224/second.
- Median `local_ts - ts` was 14 ms; p99 was 207/189 ms; maxima exceeded 26 s.
- Each token's nonzero state sequence was complete and conflict-free.
- After normalizing JSON artifacts such as `0.47000000000000003` to the declared
  tick, every later snapshot reached from a trusted state matched exactly.
- Absolute-size semantics matched; interpreting `size` as a delta matched only
  one of roughly 2,600 subsequent snapshots per token. Zero deletes a level.
- Five completed gaps per token were marked, plus a final open gap marker.
- 99.59% of price-change rows were exact complementary mirrors across the two
  outcome books. Count market-level state changes once when measuring activity.
- `best_bid` and `best_ask` were constant zero and must not be trusted.
- Trades use `seq=0`, so they are not deterministically interleaved in the state
  sequence.

This is strong evidence that the format is research-useful. It is not proof that
every full-day partition is gap-free. One documentation issue needs clarification:
Vike's README calls `price_change` rows “deltas,” while the actual sample proves
the `size` field is an absolute replacement size.

## Reconstruction and common-timeline implications

For Vike, partition state by `token_id`, replace both sides on `book`, apply
absolute level sizes on `price_change`, delete on zero, and mark state uncertain
at `gap_start` until the next full snapshot. Preserve file order; source-time
ordering tied file order in the sample and was marginally more consistent than
sorting by collector sequence. Keep exact decimal/integer tick keys.

For a live Polymarket recorder, retain the raw WebSocket frame, local monotonic
and UTC receive timestamps, source timestamp, message/hash fields, subscription
generation, and reconnect ID. Write a full REST snapshot at session start and
after any disconnect. Rebuild continuously and compare every new full snapshot.

For Kalshi, take an initial `GET /markets/{ticker}/orderbook` snapshot, then apply
the documented live order-book deltas. Preserve the exchange sequence supplied
by the WebSocket and resnapshot on any gap. Kalshi expresses complementary YES
and NO sides; normalize to one consistent YES bid/ask representation while also
retaining the raw sides. The current official SDK caps a single current-book
read at depth 100, so verify whether a live channel or batch endpoint exposes
deeper levels before calling a capture “full depth.”

A common cross-exchange timeline should retain, rather than overwrite:

1. exchange/source time;
2. collector receive time from a synchronized clock;
3. original venue sequence or hash;
4. collector sequence and connection generation;
5. market open/close and settlement timestamps.

Millisecond timestamps do not establish millisecond accuracy. NTP/PTP status,
clock offsets, reconnects, and serialization latency must be monitored.

## Suitability for the proposed research

| Research need | Vike Polymarket | TickFoundry per-change data | Five-second Kalshi sample | Live dual-venue capture | Trade/metadata archives |
|---|---|---|---|---|---|
| Logical graph construction | Needs Gamma/rules join | Reference tables included for Polymarket | Limited to four repeating series | Yes if metadata is snapshotted | Strong for candidate discovery/outcomes |
| Depth-aware multi-leg optimization | Strong, full depth | Strong but Polymarket capped at 25 levels | Weak/medium; sampled top-ten aggregates | Strong if all raw levels retained | No |
| Incremental optimizer benchmarking | Strong | Strong for per-change products | Weak; five-second snapshots | Strong | No |
| Opportunity duration | Strong outside marked gaps | Strong if timestamps/continuity validate | Lower bound only; events inside five seconds disappear | Best prospective source | Trades cannot measure quote opportunity duration |
| Latency/partial-fill simulation | Conservative taker ladder only; no queue | Same | Coarse | Better clock evidence, still L2 | No |
| Strategy backtesting | Qualified, with fees/gaps and market metadata | Qualified after sample audit | Qualified for slow signals | Qualified after continuity validation | Price/trade strategies only |
| Historical cross-exchange arbitrage | Polymarket leg only | Potential if vendor coverage overlaps | Limited crypto overlap | **Best approach** for synchronized books | Useful for matching and long-run context, not executable depth |

No L2 source supports exact fills, queue position, hidden liquidity, or individual
order behavior. Taker backtests can walk displayed depth conservatively. Maker
backtests require an explicit queue/adverse-selection model and should report a
wide sensitivity range rather than a single simulated fill result.

Contract equivalence is another critical risk. Similar titles are not enough.
The graph must compare resolution source, observation window, timezone, strike
definition, early-close rules, void/refund rules, denomination, fees, collateral,
and final settlement mechanics. This is especially important for Polymarket
Chainlink-based crypto contracts versus Kalshi CF Benchmarks contracts.

## Cost and infrastructure

Measured and advertised numbers:

- Vike says a complete daily `book_events` partition for the venue is several
  GB; its separate trade file is around 12 MB.
- The Vike sample is 9.17 MB compressed for 10.36 minutes of one binary market.
- The free Kalshi five-second dataset is about 740 MB for 15 days, four active
  series and their next initialized windows.

Illustrative estimates, not provider guarantees:

- Linear extrapolation of the unusually active Vike sample is about **1.28 GB
  per binary market-day**, or roughly **1.6–5.4 TB for 30–100 markets over six
  weeks** and **2.1–7.1 TB over eight weeks**. This is a stress estimate; most
  markets are quieter and Vike's all-venue daily file is advertised as only
  several GB.
- The same sample's compressed write rate is about 14.8 KB/s per binary market,
  implying 3.5–11.8 Mbps for 30–100 equally active markets. Raw JSON and redundant
  normalized views can multiply that several-fold.
- Linear extrapolation of the five-second Kalshi sample is only about 8–35 GB
  for 30–100 book streams over six to eight weeks, but that economy comes from
  sampling and feature aggregation rather than event-complete L2.

Start with 2–4 CPU cores, 8–16 GB RAM, reliable NTP, and local NVMe. Stream raw
frames into hourly compressed partitions; compact to daily Parquet after
validation. Keep raw and normalized data separately and reserve at least twice
the estimated retained size for compaction and recovery. A university server is
adequate if it has stable connectivity and restart supervision. Run two
collectors on independent hosts for the first 48 hours to measure silent loss.

Recommended layout:

```text
raw/venue=.../date=.../hour=.../connection=.../*.jsonl.zst
normalized/venue=.../date=.../{book_events,trades,markets}.parquet
quality/venue=.../date=.../{gaps,reconciliation,clock}.parquet
metadata/venue=.../observed_at=.../*.json
```

## Ranked recommendation

1. **Vike plus historical metadata for the Polymarket core.** It is free,
   full-depth, event-oriented, permissively licensed, and already passed a
   substantive local reconstruction audit. Download two complete days that
   contain a manageable family of logically related markets, then join Gamma
   metadata/rules and final outcomes.
2. **Begin synchronized live collection from both venues immediately.** Eight
   weeks is long enough to create the only dataset guaranteed to use the same
   clock, contract mapping and quality controls on both sides. Use live streams,
   not high-frequency REST polling; use REST snapshots for bootstrap/resync.
3. **Obtain a TickFoundry Kalshi evaluation sample and written academic quote.**
   Require event-level timestamps, exchange sequence, full ladder depth, gap
   markers, reconnect behavior, related-market metadata, licence terms and a
   coverage manifest. If it fails any item or costs too much, use the free
   five-second Kalshi archive to develop the pipeline while the live collector
   accumulates event-complete data.

Use the Jon Becker archive in parallel for contract discovery, historic trades,
outcomes and longer-run descriptive context. Contact the authors of
[Shi & Zhai (2026)](https://arxiv.org/abs/2610.23517) and related papers for any
unpublished relationship graph, market matching, or capture data; no public
paper-specific L2 repository was found in the searches performed here.

## First-week implementation roadmap

### Day 1: acquire and fingerprint

- Register a free Vike key in the provider UI; store it as `VIKE_API_KEY` in a
  secret manager, never in source control.
- Download the no-key manifest and sample, then one or two complete partitions.
  Download files whole and verify manifest byte counts/checksums before reading.
- Clone the TickFoundry and free Kalshi sample repositories; preserve commit
  SHAs and release checksums.
- Create a source ledger with URL, retrieval time, licence, schema version,
  provider claim, observed bytes, SHA-256 and contact.

### Days 2–3: acceptance audit

For every candidate sample, verify:

- full versus capped depth and whether rows are snapshots or increments;
- absolute versus delta sizes and zero-delete behavior;
- source, receive and sequence semantics;
- duplicate/conflicting/missing sequences and reconnect boundaries;
- reconstruction agreement at later full snapshots (target: 100% outside
  declared gaps; investigate every mismatch);
- crossed/locked/empty books, tick alignment and side inversion;
- contract/rule/outcome joins and metadata valid at event time;
- actual licence and redistribution rights.

Reject a source for event replay if it has unexplained gaps, cannot restore a
trusted state, omits timestamps/order, or calls top-of-book/OHLCV “L2.”

### Days 3–4: start prospective capture

- Select 30 related contracts first; add to 100 only after measuring message
  volume and subscription behavior.
- Start one raw-frame writer per venue plus a separate normalizer/reconstructor.
- Snapshot at subscription start and after reconnect; rotate hourly; use atomic
  finalization; record heartbeats and clock health.
- Compare redundant collectors and alert on silence, sequence gaps, lag, checksum
  mismatch, disk pressure and failed compaction.

### Days 5–7: graph and replay proof

- Build a versioned contract mapping table based on resolution rules, not titles.
- Replay one day for at least one partition/mutual-exclusion group and one
  cross-venue candidate.
- Walk displayed depth for multi-leg taker portfolios, including venue-specific
  fees and collateral/conversion constraints captured on that date.
- Produce a data-quality appendix before any profitability result.

## Exact Vike acquisition path

No key is needed for the manifest and sample:

```bash
curl -O https://data.vike.io/archive/manifest.json
curl -O https://data.vike.io/archive/samples/book_events.parquet
curl -O https://data.vike.io/archive/samples/trades.parquet
curl -O https://data.vike.io/archive/samples/l1_quotes.parquet
```

With a free key supplied securely, a full partition follows the documented form:

```bash
curl -H "X-API-KEY: $VIKE_API_KEY" -C - \
  -o book_events-YYYY-MM-DD.parquet \
  https://data.vike.io/archive/venue=polymarket/date=YYYY-MM-DD/book_events.parquet
```

Inspect at minimum: `condition_id`, `token_id`, `event_type`, `is_snapshot`,
`side`, `price`, `size`, `bids`, `asks`, `tick_size`, `ts`, `local_ts`, `seq`,
and `status`. Evidence of sufficiency is deterministic state reconstruction at
later trusted snapshots, explicit gap accounting, contemporaneous metadata for
all graph legs, and continuous overlap across the contracts being optimized.

## Unresolved questions

1. Does Vike publish a historical metadata partition, or must archived token IDs
   always be joined against current Gamma/API records? How are delisted records
   preserved?
2. Will Vike correct or clarify the README's “delta” wording for an absolute-size
   field? Is `seq` a collector sequence, source sequence, or hybrid?
3. What fraction of full-day Vike rows fall inside uncertain intervals, and are
   gaps correlated across all tokens?
4. What are TickFoundry's current academic prices, Kalshi ladder depth, raw-frame
   availability, sequence semantics, redistribution terms, and market-by-market
   coverage?
5. Does Kalshi offer institutional or academic historical depth outside its
   public API? Ask support directly with a precise date/market/depth request.
6. What are the current live WebSocket subscription and connection caps for both
   venues and the applicable read-rate tier for your accounts?
7. Can the Shi & Zhai authors share their market relationship graph, exact
   metadata snapshot, code, or any synchronized book sample?
8. Which fee schedules and collateral/conversion rules applied historically to
   each selected product? Snapshot these documents by effective date.

## Verification notes

The live web research used GitHub repository search, cloned and inspected the
current public repositories above, queried current npm/PyPI package registries,
and inspected the current Kalshi Python SDK's generated API surface. General web
domains are restricted in this cloud instance. A draft network-policy update for
official documentation, Vike, TickFoundry, PolyOrderbooks, arXiv and related
sources was saved but requires environment publication before those pages can be
fetched directly. Consequently, vendor prices not present in versioned public
repositories are labeled unverified rather than inferred.
