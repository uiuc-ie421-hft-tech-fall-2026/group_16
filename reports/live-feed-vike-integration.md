# Integrating Polymarket live feeds with Vike historical L2

Research and live probe date: **November 1, 2026 America/Chicago**
(November 2 UTC). This work was read-only and placed no orders.

## Decision

Use **Polymarket's public market WebSocket as the live data plane** and **Vike
as the historical replay and validation plane**. Normalize both into one event
schema and run the same order-book state machine, graph updater, constraint
checker, and opportunity evaluator in live and replay modes.

This supports the proposed direction: discover related instruments, maintain a
versioned relationship graph, update only constraints incident to a changed
book, and evaluate fee- and depth-aware portfolios. It is realistic as a
low-latency, event-driven prediction-market system. It should not be described
as colocated or microsecond HFT: the public Internet path measured tens of
milliseconds, the public CLOB stream has no documented sequence number, the
data is aggregated L2 rather than individual-order L3, and some markets impose
an intentional taker delay.

Vike is valuable because it supplies 100 days of event-driven full-depth history
before the team has accumulated its own capture. It cannot tell us our future
order round-trip time or whether a multi-leg order would fill atomically.

## What was tested now

### Polymarket WebSocket against batched REST

The existing `hft_research.py` harness was reused. It discovered five active,
high-volume binary markets (ten outcome books), subscribed to all ten on the
public CLOB market WebSocket, maintained each full-depth book from snapshots and
absolute price-level changes, and simultaneously requested all ten books in one
`POST /books` call at 20 batches/second for 20 seconds.

| Measurement | Result |
|---|---:|
| REST batches issued / completed | 400 / 400 |
| Completed batches/s including drain | 19.89 |
| Full REST book samples | 4,000 |
| REST response time | 160.1 ms p50; 182.9 ms p95; 328.4 ms p99 |
| WebSocket frames | 142 |
| WebSocket events | 10 initial books; 141 price-change events |
| Reconstructed token states | 292 |
| Price-change source timestamp to local receipt | 68.5 ms p50; 86.5 ms p95; 110.4 ms p99 |
| REST samples matching a reconstructed WS state | 4,000 / 4,000 |
| Same-hash content mismatches | 0 |
| HTTP or validation errors | 0 |

The source-to-receipt calculation compares Polymarket's event timestamp with
the collector's UTC receive clock. It is useful only when the host clock is
synchronized; it is not a one-way network measurement from a shared hardware
clock. Initial `book` snapshots were excluded because their timestamps can
describe the last state change rather than transmission time.

Of the 4,000 REST books, 3,628 matched the latest WebSocket state already known
when the request began, 364 matched a state delivered while the HTTP request was
in flight, and eight appeared on the WebSocket later. REST was internally
consistent, but its approximately 160 ms request cycle could not preserve all
intermediate states. The busiest sampled outcome had 42 distinct WebSocket
states while REST observed 32 distinct states despite polling at 20 Hz.

The sample is short, from one cloud route, and includes four active political
markets plus one quiet expired-date market. It establishes protocol behavior
and a route-specific baseline, not an SLA or a universal latency distribution.

### Comparison with earlier repository experiments

The existing experiments and tests remain valid and align with today's result:

- Ten-book batch snapshots previously sustained 40 requests/second for 30
  seconds; 50/s received HTTP 429 in that run.
- A 500-book batch experiment at 5 requests/second delivered about 2,430 book
  snapshots/second, but median HTTP time was 651 ms and p95 was 764 ms.
- In the earlier ten-book freshness test, the busiest outcome produced 12,523
  WebSocket states while REST sampled 294. Across all books, 2,986/3,000 REST
  samples reconciled to reconstructed WebSocket states.

The current official limit for `/books` is 500 requests per ten seconds and the
request accepts up to 500 outcome IDs. Limits are IP-based and Cloudflare may
queue excess traffic rather than reject it. Rate allowance therefore does not
imply freshness, atomicity, or a latency guarantee.

### Vike continuity and latency evidence

A fresh manifest generated at `2026-11-02T00:46:25Z` contains **100 consecutive
UTC daily partitions from July 25 through November 1**, with no missing calendar
dates. Family partitions, including `other/other`, run from July 26 through
November 1 and now contain 99 days. Vike is still adding the preceding UTC day.

Prior Vike replay measurements provide a second, independent capture path:

| Historical sample | Capture latency and integrity |
|---|---|
| BTC/4h full family day | 12 ms p50, 44 ms p95, 193 ms p99 for `local_ts - ts`; 2,388 gap starts and 2,376 resumes across the family |
| Representative BTC token | 801/803 trusted snapshots exactly matched incremental reconstruction |
| Fed September ten-minute tape | 15 ms p50, 35 ms p95, 156 ms p99; 14/14 trusted snapshots exact; no sequence values missing |

Vike's lower median reflects Vike's collector location and path, not a latency
available to this project. Its long tail and explicit gaps are useful replay
inputs.

## Feed responsibilities

| Need | Primary source | Role and limitation |
|---|---|---|
| Market/event discovery | Gamma API plus market-stream lifecycle events | Gamma provides descriptions, rules, grouping, outcomes, dates, and fees. `new_market`/`market_resolved` can prompt immediate refresh, but similar titles do not certify a logical edge. |
| Live L2 state | CLOB market WebSocket | Initial full `book`, then `price_change`, trades and tick changes. Public, event-driven, and dynamically subscribable. No documented stream sequence or replay cursor. |
| Resynchronization | `GET /book` or `POST /books` | Bootstrap, reconnect recovery, periodic hash/content audit. Batch results are per-book snapshots, not one atomic cross-market instant. |
| Own orders and fills | Authenticated user WebSocket | Order placement/update/cancellation and trade status. It does not replay everything missed during a disconnect; refresh open orders and recent trades after reconnect. |
| Reference prices | PolyBolt where relevant | Crypto/equity reference channels have `seq` and `dropped`, but require CLOB credentials. They are separate from the CLOB order book. |
| Historical L2 | Vike | Full-depth snapshots, changes, capture timestamps, gaps, and daily files. Daily archive, not a live trading endpoint. |
| Resolutions and graph audit | Gamma plus final settlement records | Needed to version rules and validate graph payoffs. |

## One normalized event model

The two order-book formats are compatible after adaptation:

| Normalized field | Polymarket live | Vike history |
|---|---|---|
| `condition_id` | `market` / `conditionId` | `condition_id` |
| `asset_id` | `asset_id` / `assetId` | `token_id` |
| source time | `timestamp` | `ts` |
| collector receive time | record immediately on frame receipt | `local_ts` |
| full reset | `book` with bids and asks | `book`, `is_snapshot=1` |
| level replacement | entries in `price_changes` | flattened `price_change` row |
| deletion | level `size=0` | level `size=0` |
| state fingerprint | event/book `hash` | reconstruct and compare at snapshots |
| gap evidence | reconnect, hash/snapshot disagreement | `gap_start`, `live_resume` and reconciliation |
| trade/tick event | `last_trade_price`, `tick_size_change` | flattened `trade`; tick size stored on rows |

Keep the raw live frame before flattening it. One live price-change event can
contain several assets or levels; Vike's flattened file does not preserve every
original message boundary. Assign a local connection generation and receive
sequence, but do not misrepresent it as an exchange sequence.

The canonical record should retain these times rather than replacing one with
another:

```text
source_ts          timestamp supplied by Polymarket
collector_recv_ts  first byte/frame available to our collector
state_applied_ts   local book update completed
graph_eval_ts      affected constraints evaluated
decision_ts        executable candidate accepted by risk checks
order_send_ts      signed request handed to the network stack
order_ack_ts       CLOB response or user-stream placement update
match_ts           user-stream match event
settlement_ts      mined/confirmed status, outside detection latency
```

## Dynamic graph architecture

### Control plane: discover and certify relationships

1. Poll Gamma at a low rate for active events and metadata changes. Persist each
   observed metadata/rule version; never overwrite the resolution text.
2. Enable market-stream lifecycle events. A `new_market` event triggers a Gamma
   fetch and graph-candidate classification; `market_resolved` retires the live
   node and records its outcome.
3. Build candidate components from venue event IDs, negative-risk groups,
   sports game IDs and structured market types. Certify edges only after scope,
   dates, source, thresholds, time zone, void rules and fees agree.
4. Version the graph. A membership or rule change creates a new graph version
   with an effective receive time, so replay never uses future knowledge.

Discovery and semantic analysis are control-plane work. They need quick response
to new markets, but they do not belong in the per-price-update critical path.

### Data plane: maintain books and incrementally evaluate

1. Subscribe to both outcome books for every certified condition. Seed state
   from the WebSocket `book` snapshot and optionally cross-check it with REST.
2. Give each asset one state owner. Apply absolute size changes, delete on zero,
   update best prices/depth, then publish a compact `BookChanged(asset_id,
   receive_seq)` event.
3. Map each asset to only the constraints and portfolio templates that contain
   it. Recompute those edges/hyperedges, rather than solving every graph.
4. Reject a candidate when any leg is missing, one-sided, uncertain, too old,
   too skewed, below required depth, or based on a retired graph version.
5. Include taker fees, tick/size rounding, and the expected state at order
   arrival. Preserve the gross signal separately for diagnosis.

For the 75-condition Vike starter corpus, 150 asset actors and small event
components are modest. Solver latency is unlikely to be the first bottleneck;
semantic correctness, stale-state rejection, and multi-leg execution risk are
more important.

### Recovery and integrity

The official market stream documents hashes and timestamps but no dense sequence
number. A collector cannot prove from the WebSocket alone that it saw every
event. It must:

- send `PING` every ten seconds and monitor `PONG` and receive silence;
- reconnect with a new connection generation;
- obtain fresh snapshots for every subscribed asset after reconnect;
- compare hashes or complete reconstructed content to periodic REST snapshots;
- mark all affected graph nodes uncertain until a trustworthy reset;
- log queue depth, event-loop lag, frame bytes, parse/apply duration and dropped
  local messages.

The authenticated user stream has the same recovery rule: after reconnecting,
read authoritative open orders and recent trades before trusting new updates.

## How to replay latency without look-ahead

### Historical visibility clock

For each Vike row, make the event visible to the strategy at `local_ts`, not
`ts`. The difference `local_ts - ts` is the historical provider's observed
capture delay. At replay speed `s`, schedule event `i` at:

```text
wall_time(i) = replay_start + (local_ts(i) - first_local_ts) / s
```

Preserve file order for ties, connection/status events and observed ordering
inversions. Enter uncertainty at `gap_start`; do not repair the gap using a
future snapshot until that snapshot's own `local_ts` becomes visible.

### Decision and exchange-arrival clock

Record or sample each separate latency stage:

```text
book_visible   = local_ts
decision_ready = book_visible + measured_parse_apply_graph_solve
exchange_seen  = decision_ready + sampled_sign_serialize_queue_network
match_result   = exchange_seen + configured_market_delay + matching_response
```

The portfolio must be re-priced against the replayed book at `exchange_seen`,
not at `decision_ready`. This directly measures opportunity decay and legging
risk. For a multi-leg candidate, model parallel sends and their individual
arrival/fill outcomes. Polymarket provides batch order submission, but multiple
orders are not documented as an atomic cross-market transaction.

Use three latency profiles:

1. **Vike-observed:** replay at historical `local_ts`. This reproduces Vike's
   collector view and its gap distribution.
2. **Current deployment:** replace or augment capture delay with the distribution
   measured by the team's live collector on its production host. Today's
   illustrative route measured 68.5/86.5/110.4 ms at p50/p95/p99 for live price
   changes.
3. **Stress:** replay at p95/p99 delays, add queue stalls and disconnect gaps,
   and vary outbound order latency and leg skew.

Do not add Vike capture latency and live WebSocket ingress latency blindly: they
are alternative collector paths. Add strategy and outbound stages to whichever
ingress model is selected.

### What cannot yet be calibrated

No order was placed, so there is no empirical distribution for signing-to-CLOB
acknowledgment, user-stream acknowledgment, match, partial fill or cancellation.
Vike contains public market state, not the team's private order lifecycle. These
must initially be sensitivity parameters.

The official order lifecycle also requires per-market delay modeling:

- selected crypto/finance up-down markets expose `itode: true` and hold a taker
  order for 250 ms before revalidation;
- configured sports markets can impose a separate delay around live play;
- matching is offchain, while mining and confirmation occur later and should
  not be included in signal-to-match latency.

Once a funded execution experiment is separately authorized, instrument the
client and authenticated user stream with the timestamps above and replace the
sensitivity ranges with empirical distributions. Until then, paper execution
should report outcomes over a latency grid rather than one assumed number.

## Is Polymarket's own feed sufficient?

**For discovery and low-latency public L2 detection: yes, with a resilient
collector.** It supplies event-driven full-book initialization and level updates,
supports dynamic subscribe/unsubscribe, exposes best bid/ask and lifecycle
events as an optional feature, and sustained the bounded experiment without an
error. Gamma provides enough structured metadata to form candidate graphs.

**For deterministic exchange-grade HFT simulation: no.** There is no documented
market-stream sequence or replay cursor, no L3 queue, no co-location/SLA, and no
atomic multi-market execution guarantee. REST polling alone misses intermediate
states and should be used for reset/audit. Feed capacity must be load-tested with
the actual active asset set because the market-stream documentation does not
state a maximum outcome count per connection.

Start with sharded WebSocket connections and move assets based on measured
message rate and event-loop lag. A connection count such as 100–250 assets is an
engineering starting point, not a documented Polymarket limit. Run two collectors
on independent hosts for at least 48 hours and compare hashes/state histories to
measure silent loss.

## The continuing value of Vike

Vike contributes capabilities the live API does not provide retrospectively:

- immediate access to a consecutive July 25–November 1 event history;
- deterministic repeatability for graph and incremental-solver benchmarks;
- real capture-delay tails, gaps, resumes, snapshots and ordering anomalies;
- rare-event and fee-aware strategy evaluation before enough proprietary live
  data accumulates;
- an independent reference against which to audit the team's own capture;
- daily Parquet that is more efficient for large historical scans than API
  polling.

Its limitations are equally important:

- one-day archive cadence means it is not the production signal feed;
- its `local_ts` measures Vike's infrastructure, not ours;
- flattening loses original frame boundaries and the live hash field;
- it is L2 and cannot model queue position or hidden liquidity;
- the stored top-of-book columns have been zero in tested files and must be
  reconstructed;
- metadata/rules and private execution events require separate sources.

The right integration is therefore one code path with two adapters, not an
attempt to splice Vike into the live transport.

## Recommended implementation order

1. Define the normalized raw and applied event schemas and persist raw live
   frames with UTC and monotonic receive times.
2. Turn the existing reconstruction functions into a long-running asset actor
   with snapshot reset, hash audit and connection-generation state.
3. Build a versioned metadata/graph service using Gamma and market lifecycle
   events. Begin with Fed exact-one groups, WTI thresholds and sports totals.
4. Add incident-edge incremental evaluation and record parse, apply, solve and
   decision timing for every update.
5. Implement shadow execution that advances the historical/live book to a
   modeled exchange-arrival time and walks displayed depth with fees.
6. Operate dual live collectors for 48 hours, compare state hashes, and establish
   per-host ingress latency, gaps and resync time.
7. Add authenticated user-stream recovery and order signing in an isolated
   execution service. Keep actual order placement disabled until a separate
   execution test is reviewed and authorized.

## Reproduction

Raw outputs remain under ignored `data/local/`:

```bash
source .venv/bin/activate

python hft_research.py discover \
  --count 20 \
  --output data/local/live-integration-2026-11-02-universe

python hft_research.py freshness \
  --manifest data/local/live-integration-2026-11-02-universe/manifest.csv \
  --count 10 --seconds 20 --rate 20 \
  --output data/local/live-integration-2026-11-02-freshness

python tools/vike_archive_probe.py \
  --save-manifest data/local/vike/manifest-2026-11-02.json \
  --json-output data/local/live-integration-2026-11-02-vike-manifest-summary.json

python -m unittest discover -s tests -v
```

The compact measured result is
`reports/live-feed-vike-integration-probe.json`. The freshness analyzer now
reports sample-level REST HTTP latency and price-change source-to-receive latency
directly in `summary.json`.

Official references checked for this report:

- [Real-time market data](https://docs.polymarket.com/market-data/realtime-data)
- [Prices and order books](https://docs.polymarket.com/market-data/prices-order-books)
- [API and WebSocket surfaces](https://docs.polymarket.com/getting-started/api)
- [Rate limits](https://docs.polymarket.com/api-reference/rate-limits)
- [Real-time order updates](https://docs.polymarket.com/trading/realtime-order-updates)
- [Order lifecycle and taker delays](https://docs.polymarket.com/concepts/order-lifecycle)
- [Vike historical data](https://vike.io/data/polymarket-historical-data)

Vike attribution: “Polymarket L2 archive (c) Vike (vike.io/data), CC BY
4.0.”
