# Reading the BTC depth replay

In the 10:10 UTC example, a recorded 72 ms gap separates the BTC trigger and the first full-tick midpoint response. The first public trade appears 80 ms after the trigger, and the first trade aligned with the move appears 200 ms after it. This distinction matters when comparing quotes with trade-only feeds. The three times use venue clocks, so none directly measures one-way latency.

## Four case studies

The [data](depth.json) cover four five-minute Polymarket BTC Up/Down contracts on August 20, 2026. Cases were selected after reviewing the results to illustrate measurement differences. The [full event study](../signal-and-delay.md) uses its own sample.

| UTC trigger | BTC move over 100 ms | Prior Up midpoint | First aligned full tick | First aligned print | 250 ms result |
| --- | ---: | ---: | ---: | ---: | --- |
| 10:10:09.650 | −2.128 bp | 38.5¢ | 72 ms | 200 ms | Hit |
| 15:47:26.400 | +2.650 bp | 52.5¢ | 123 ms | 225 ms | Hit |
| 18:07:23.900 | −2.914 bp | 66.0¢ | 266 ms | 333 ms | Miss |
| 11:33:41.550 | +1.904 bp | Unavailable | Unscorable | None before close | Unknown |

The third contract moved a full tick in the opposite direction after 28 ms. The fourth had a 99¢ bid and no ask at the trigger. A 100¢ ask in the feed can encode an empty side. Treating it as a real quote would invent a midpoint.

### One baseline, two recorded times

At 10:10:09.644 the top-five state changed. The last published quote group strictly before the 09.650 trigger was at 09.649. Both showed a 38¢ bid and 39¢ ask. The [original timestamp audit](../timestamp-audit.json) retained changes in the top five levels, while the [event table](../events.csv.gz) uses every quote group. PMData received the last row of the latter group at 09.654782 on its own clock, and the 09.722 response at 09.727356. August contains no matching Binance receipt timestamp at that observer. These archives cannot establish when the BTC trigger was actionable at the collector.

## How to read the data

- **Overview.** Each row in `frames` samples the latest source observations at or before its time from market open. Samples run from 0 to 299,750 ms in 250 ms steps, plus 299,999 ms. The last frame captures the end of the half-open contract because these Polymarket source timestamps all land on millisecond boundaries. The overview cannot time a sub-250 ms response.
- **Depth.** Each side contains ten noncumulative bands. The first adds all outstanding shares within less than 1¢ of the best price. The second covers 1¢ up to, but excluding, 2¢. Bids extend downward and asks upward. Bands retain a fixed width even when the contract tick drops to 0.1¢. A zero is an empty interval. A null side is unavailable. These amounts describe displayed aggregate size. They do not establish queue priority or executable liquidity.
- **Exact window.** Each `zoom` spans −1,000 to +1,500 ms relative to the selected trigger. `book` retains every source-time group with its final PMData receipt timestamp, and `btc` retains each Binance aggregate trade with its ID. Both include the immediately preceding observation to initialize the left edge. `prints` retains public Polymarket trade records inside the window. Relative times use integer microseconds to preserve the source units. Polymarket’s source granularity here is 1 ms.
- **Trade counts.** Each frame covers prints after the previous frame through the current frame, including time zero in the first frame. Public records are normalized to the Up token. A Down purchase at 30¢ is an Up-equivalent sale at 70¢. Their sizes remain in shares. `first_print_ms` is the first aligned print, and `first_any_print_ms` is the first print of either direction. All 8,741 observed public records reconcile to the four frame series.
- **Spot and outcome.** Binance BTC/USDT is an external price reference. Spot prices expire after two seconds of silence, leaving three null observations across the four overviews. The shock detector separately requires both endpoint trades to be at most 100 ms old. The opening and closing references come from Chainlink BTC/USD 60-second TWAP observations at contract boundaries, rounded to six decimals for display. Their collector receipt times lagged the observations. They are shown retrospectively. Winners use archive metadata.
- **Scoring.** The last two-sided midpoint strictly before the trigger supplies the baseline only if the immediately preceding book is valid. The first move in the shock direction by at least one baseline tick is timed through one second, stopping at an invalid quote. The 250 ms flag distinguishes a hit, a known miss, and an unknown outcome. A later aligned response can coexist with a 250 ms miss.

## Reconstruction checks

The replay starts with pre-open history and processes each venue timestamp as a unit. At equal timestamps it follows the archive’s receipt order. Snapshots replace the book. Price changes set absolute shares at a level, and zero removes the level. A gap over two seconds, a crossed market or a genuine mismatch with the published touch suppresses depth until a fresh snapshot. A missing side stays missing. Receipt ordering within ties cannot reveal the exchange’s internal matching sequence.

| In-session check | Count | Interpretation |
| --- | ---: | --- |
| L2 rows | 645,914 | Excludes pre-open warm-up and post-close rows |
| Source-time groups | 427,070 | 137,935 contained multiple rows |
| Final published price-change touches checked | 417,804 | All agreed after accounting for 45,032 boundary groups |
| One-sided groups | 45,255 | Includes one-sided snapshots as well as price changes |
| Fresh snapshots compared with preceding state | 9,267 | 254 changed one or more levels |
| Snapshot changes inside the displayed depth | 49 | 26 also changed at least one best price |
| Unique sampled book groups independently rebuilt | 9,592 | Integer prices and microshares matched the decimal reconstruction |

Snapshot revisions may reflect changes between observations, ordering differences or unavailable deltas. Agreement on the best prices alone cannot certify every intervening depth value. The replay keeps each refresh at its observed source time and never backfills earlier samples with it. No in-session gap exceeded two seconds in these four contracts. Shorter outages can go undetected.

## Reproduction

Run from the project root with the [project data](../../../tools/signal_lab/README.md) available. The [builder](../../../tools/signal_lab/depth.py) reads the August 14–21 download manifest, the August 20 source partitions and the zero-shift rows of the existing shock table. The JSON includes the PMData revision, SHA-256 digests, field names, audit counts, source IDs and tick changes. The builder verifies input hashes, the Binance checksum, the detector inputs and the four event labels before writing.

```sh
.venv/bin/python -m tools.signal_lab.depth
.venv/bin/python -m unittest tests.test_signal_depth -v
```

The tests use synthetic edge cases and the bundled replay. They can run without the raw archives.
