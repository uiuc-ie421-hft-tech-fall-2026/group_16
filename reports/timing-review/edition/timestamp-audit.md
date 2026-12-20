# BTC spot and Polymarket lead–lag timestamp audit

**IE 421 research report · December 10, 2026 · Phase 1**

## Abstract

This audit establishes which clock readings the historical Python replay compares and verifies one BTC five-minute Up/Down episode directly against the August archive. On August 20, a **−2.128 bp** Binance spot shock was flagged at **10:10:09.650 UTC** by the replay's 50 ms grid. Polymarket's reconstructed Up midpoint fell from **38.5¢ to 37.5¢** at venue time **10:10:09.722 UTC**, a **+72 ms source-time difference**. The first subsequent direction-aligned print was **+200 ms** from the same trigger. Because the spot archive and the contract feed use separate clocks and stamp different processing stages, these differences describe the published records. The audit establishes the timing basis for a pooled event study, which remains pending.

## Data and method

The audit used the existing Python loaders, 100 ms spot shock detector and full-resolution book reconstruction. The detector uses the latest BTC/USDT aggregate trade at each 50 ms grid point, tests an absolute log return threshold of 1.5 bp and applies a five-second cooldown. For this episode, the baseline is the last valid two-sided Up midpoint strictly before the trigger. The response is the first valid midpoint movement in the shock direction of at least one pre-trigger price tick, within one second and before a break in reliable book observation. The one-tick rule measures a midpoint change, so an initial one-cent move of just one side of the quote counts as half a tick at the midpoint.

I checked the Parquet schemas and footer row counts for all eight August 14–21 daily partitions. The archives contain **281,570,041 L2 rows**, **3,990,790 public print rows** and **655,800 Chainlink TWAP rows**. These are file totals. The earlier replay reconstructed 49,496,054 of the L2 rows across 383 selected contracts. Detailed clock diagnostics and raw-row validation here cover the single August 20 focal contract, plus that day's Chainlink partition. Five focal input files matched their SHA-256 hashes in the pinned manifest. [PMData dataset card and license](https://huggingface.co/datasets/mileswangs/polymarket-btc-updown-5m-orderbook-tick-data) · [Binance spot archive specification](https://github.com/binance/binance-public-data#spot)

### Timestamp provenance

| Layer | Field and origin | Use in the audit |
| --- | --- | --- |
| Binance spot trade | The sixth field of the historical `aggTrades` CSV is the trade timestamp, called `T` in the aggregate-trade WebSocket stream. The 2026 spot CSV uses epoch microseconds. | Timestamp of a reported aggregate trade at the venue. The CSV has one time per row. It cannot supply `E` or a recorder receipt for that trade. |
| Binance spot trigger | Derived in Python from `T` on a 50 ms UTC grid. | Marks the grid point at which the return crosses the detector threshold. Its value depends on the detector and the sampling grid. |
| Polymarket quote or print | PMData `timestamp` is the Polymarket event timestamp. For this contract its observed values align to milliseconds despite the microsecond Parquet type. | Dates the venue's public quote or print update. The archive does not expose the precise internal matching or publication stage or ordering within a millisecond. |
| Polymarket archive receipt | PMData `local_timestamp` is recorder receipt. The reconstruction applies each same-source-time group in recorder timestamp order and carries the last row's receipt. | Records when that archive collector stamped its copy. For a reconstructed state it labels the end of the group, which can occur after the receipt of the row that first changed the quote. |
| Chainlink BTC/USD 60 s TWAP | `observationsTimestamp` is the report observation time. `validFromTimestamp` is the start of the validity interval. `receiveMicrosecondTimestamp` is PMData receipt. | Separates the economic reference from when it became observable to that recorder. Use it to document the price to beat and settlement basis. |
| Separate dual-feed capture | The saved December 2 capture contains Binance `T` and `E` plus local UTC and monotonic timestamps. Both feeds are stamped after the complete WebSocket message returns and before JSON decoding. | Gives one observer's application-level ordering on that date. It supplies neither packet-level arrival nor August Binance receipt times. |

[Binance aggregate-trade stream](https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/ws-streams/) · [PMData field definitions](https://huggingface.co/datasets/mileswangs/polymarket-btc-updown-5m-orderbook-tick-data) · [Polymarket market-data documentation](https://docs.polymarket.com/market-data/realtime-data)

## Audited episode

**Contract** `btc-updown-5m-1787220600` · August 20, 2026, 10:10–10:15 UTC. The existing demo selected this event before the audit. It is a worked example.

| Record | UTC time | Relative to the Binance trigger | Observed value |
| --- | --- | ---: | --- |
| Binance lookback input, aggregate ID `4036759477` | 10:10:09.518738 | −131.262 ms | 71,824.00 USDT, last available trade at the 09.550 grid point |
| Binance trigger input, aggregate ID `4036759582` | 10:10:09.643098 | −6.902 ms | 71,808.72 USDT, last available trade at the 09.650 grid point |
| Python shock trigger | 10:10:09.650000 | 0 ms | −2.127649 bp over the two grid prices |
| Polymarket baseline quote | 10:10:09.644000 | −6 ms | Bid 38¢, ask 39¢, midpoint 38.5¢ |
| Polymarket first downward midpoint change | 10:10:09.719000 | +69 ms | Bid 37¢, ask 39¢, midpoint 38.0¢ |
| Polymarket first full-tick midpoint change | 10:10:09.722000 | **+72 ms** | Bid 37¢, ask 38¢, midpoint 37.5¢ |
| Polymarket first subsequent aligned print | 10:10:09.850000 | **+200 ms** | Up-equivalent sale of 3.142856 tokens at 37¢ |

The baseline matches a source snapshot. At 09.719 the archive records removal of the remaining 38¢ bid. The first row at 09.722 still shows a 39¢ ask. The next row adds a 38¢ ask and confirms the full-tick move. Both 09.722 rows share the venue timestamp, with PMData receipts at **09.726874** and **09.727356**. This group was recorded **5.356 ms** after its venue stamp. The aligned print's recorder receipt was **09.872465**, **22.465 ms** after its venue stamp. These differences mix collection effects and any offset between venue and recorder clocks.

Measuring from the last Binance trade feeding the detector instead of the grid point gives **78.902 ms** for the full-tick quote move. The existing display clip stores only one state per 20 ms bin. Its first frame at the new midpoint is at **+80 ms**, eight milliseconds after the unthinned reconstruction first reaches that midpoint. Use unthinned states for the study and keep display timing labeled as such.

## Quality and interpretation

| Check | Result | Implication |
| --- | --- | --- |
| Focal Polymarket book and print precision | All 123,561 L2 rows and 1,279 print rows have millisecond-aligned venue times. 23,678 L2 timestamp groups contain more than one row. Most receipt timestamps contain submillisecond digits. | Group tied venue rows before testing a quote move. Preserve receipt precision without interpreting it as venue accuracy. |
| Focal PMData receipt minus venue time | L2 median **5.549 ms**, p95 **21.556 ms**. Prints median **10.393 ms**, p95 **47.210 ms**. No negative differences in either focal stream. | Receipt differences vary by feed type. They cannot calibrate the Binance–Polymarket clock offset. |
| Focal book quality | 1,274 of 1,337 audited snapshots matched the preceding reconstruction at every displayed level. The initial comparison flagged 18,533 of 81,850 update groups. A follow-up check traced every flag to a raw best ask of `1.00` paired with an empty reconstructed ask. The other 63,317 compared updates agreed on the two-sided touch. | Distinguish empty-side encoding from genuine disagreement. The baseline and both scored transitions agree with their final raw group row. Pooled study (project file `august-event-study.md`) |
| Chainlink August 20 | All 81,683 observation timestamps align to whole seconds. Median PMData receipt minus observation was **1.400 s**, p95 **2.018 s**. The opening value of **$71,794.4941** was observed at 10:10:00 and recorded at 10:10:01.858912 by PMData. | Use Chainlink to identify the price to beat. Availability checks for pre-shock predictors should use receipt if the recorder is the information set being modeled. |
| Separate December capture | 1,190 Binance aggregate messages contain `T`, `E` and both app receipt clocks. Within Binance, `E − T` had a median of **0 ms**, p95 **1 ms** and maximum **4 ms**. | Binance trade time and event time are distinct fields. This short recording shows their difference on December 2 and does not establish August publication delays. |

A relative shift of **−100 ms** applied to the Polymarket timestamps would change the fixed pair's **+72 ms** difference to **−28 ms**. This illustrates sensitivity for the two observed records. The pooled robustness test must rebuild the baseline and search for qualifying responses at each shift, since the chosen quote itself can change. The range of test offsets is a set of scenarios and does not bound the actual clock error.

## Progress and remaining research

**Complete.** Audited the archive fields, reproduced the spot trigger from its two native aggregate records, verified the baseline and quote moves against raw Polymarket rows, and exported the timestamps and quality checks. The report distinguishes venue event time, the derived trigger and archive receipt.

**Next analysis.** Build the August shock table at full replay resolution. Retain each retained or excluded event's book validity, coverage, timestamp basis and censoring reason. Estimate response shares at 100, 250, 500 and 1,000 ms and the signed odds path around the trigger. Rebuild joins over the clock-shift scenarios and report an expiry split only if coverage supports it.

## Reproduction

Run from the repository root with the existing Python environment and local August data. The optional capture argument reads the saved December file and opens no network connection.

```bash
.venv/bin/python -m tools.speed_bump.timestamp_audit \
  --capture data/local/speed-bump/shadow/capture.jsonl \
  --out reports/btc-lead-lag/timestamp-audit.json
```

[Machine-readable audit and raw-row evidence](timestamp-audit.json) · Audit script (project file `../../tools/speed_bump/timestamp_audit.py`)
