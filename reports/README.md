# Research index

The reports preserve dated measurements and the assumptions needed to interpret
them. Start with the narrative reports below; JSON and image files are supporting
evidence rather than standalone conclusions.

## Architecture, graphs, and arbitrage

| Report | Scope |
|---|---|
| [Live Polymarket and Vike integration](live-feed-vike-integration.md) | Recommended control plane, live data plane, recovery rules, and latency-aware replay model |
| [Dynamic relation-graph discovery](dynamic-relation-graph-discovery.md) | Full active Gamma census, candidate retrieval, LLM audit boundary, and versioned graph design |
| [Shi–Zhai combinatorial-arbitrage replication](shi-zhai-combinatorial-arbitrage-replication.md) | Logical payoff representation, finite-depth optimizer, fees, Vike baskets, and live experiment |
| [Transaction-cost cross-validation prompt](transaction-cost-cross-validation-prompt.md) | Independent verification brief for fees, settlement, coverage, and execution costs |

## Historical data and capture quality

| Report | Scope |
|---|---|
| [Historical order-book data sources](historical-orderbook-data-research.md) | Polymarket and Kalshi source comparison, licensing, acquisition, and first-week plan |
| [Vike historical-data live experiment](vike-live-data-experiment.md) | Archive coverage, start date, book families, downloads, and API behavior |
| [Vike `other/other` market research](vike-other-market-research.md) | Instrument categories, relation candidates, capture quality, and preliminary graph evidence |
| [Attached Parquet order-book audit](orderbook-analysis/audit.md) | Exact reconstruction semantics, cadence, gaps, latency, microstructure, and suitability |
| [Representative Vike BTC token audit](vike-btc4h-token-analysis/audit.md) | The same reconstruction audit applied to a full-day Vike partition |

## Supporting evidence

- [Live-feed integration probe](live-feed-vike-integration-probe.json)
- [Vike API experiment](vike-api-experiment.json)
- [Vike archive manifest probe](vike-archive-probe.json)
- [BTC four-hour day profile](vike-btc4h-2026-10-31-profile.json)
- [Fed tape-quality audit](vike-other-fed-tape-quality.json)
- [Vike trade-day inventory](vike-other-trade-day-inventory.json)
- [Vike trade-day comparison](vike-trade-day-comparison.json)
- [Attached Parquet reconstruction summary](orderbook-analysis/summary.json)
- [Representative BTC reconstruction summary](vike-btc4h-token-analysis/summary.json)

The `vike-other-trades-*.json` and `vike-probe-*.json` files are bounded daily or
endpoint observations referenced by the narrative Vike reports. Raw Parquet,
full Gamma catalogs, event tapes, model batches, and generated benchmark runs
remain under ignored `data/local/` or result directories.

## Reading the measurements

- Dates identify when an endpoint, fee schedule, rate limit, or archive was
  observed; they do not establish a permanent service contract.
- A selected probe is not a universe census. Each report distinguishes sampled
  discovery from direct token-level archive checks.
- Gross price inconsistencies are not executable profit until fees, depth,
  freshness, latency, and multi-leg risk are included.
- Aggregated L2 cannot reveal individual orders or queue position.
