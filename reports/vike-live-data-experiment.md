# Vike historical-data live experiment

Experiment date: **2026-11-01**. This report uses Vike's live manifest, archive
downloads, MCP API, and the previously supplied `book_events.parquet`. Raw files
remain under the ignored `data/local/` tree.

## Result

The archive is real, accessible with the free key, and materially larger than
the original single-market sample. The live manifest generated at
`2026-11-01T01:01:46Z` lists **99 consecutive UTC daily partitions** from
**2026-07-25 through 2026-10-31**, with no missing calendar dates.

The full flat archive currently advertises:

| Stream | Partitions | Compressed bytes | Rows reported | Median per day |
|---|---:|---:|---:|---:|
| Full L2 `book_events` | 99 | 657.19 GiB | 43.37 billion | 6,412.9 MiB / 434.6M rows |
| `l1_quotes` | 99 | 58.69 GiB | 5.878 billion | 565.0 MiB / 56.4M rows |
| `trades` | 99 | 1.19 GiB | 98.48 million | 11.8 MiB / 978K rows |

The row totals are lower bounds: Vike supplies byte sizes but `rows: null` for
July 25–27. All 99 partitions have byte counts and files. The newest day alone
contains 458,815,809 book rows (7,336,424,139 bytes), 70,306,528 L1 rows
(757,998,704 bytes), and 845,825 trades (11,576,991 bytes).

Downloading every flat stream would currently require about **717.1 GiB** of
compressed storage before working space, indexes, derived data, or backups.
This workspace currently has about **60 GiB free**, so the complete flat archive
does not fit here; the 7.71 GiB four-hour corpus does.

## Which books are covered

The flat files contain every recorded Polymarket condition according to Vike's
manifest. The family layout gives smaller files for recognized crypto up/down
contracts and a catch-all for everything else:

| Family | Book days | Compressed total | Median book file/day | Rows reported |
|---|---:|---:|---:|---:|
| BNB 5m / 15m / 4h | 98 each | 6.66 / 8.16 / 0.56 GiB | 61.4 / 64.7 / 3.2 MiB | 603M / 650M / 50M |
| BTC 5m / 15m / 4h | 98 each | 112.04 / 62.77 / 2.34 GiB | 1,108.4 / 624.2 / 15.8 MiB | 7.40B / 4.15B / 196M |
| DOGE 5m / 15m / 4h | 98 each | 9.13 / 9.73 / 0.57 GiB | 84.3 / 90.0 / 4.0 MiB | 831M / 764M / 57M |
| ETH 5m / 15m / 4h | 98 each | 36.17 / 27.59 / 2.06 GiB | 358.7 / 257.8 / 14.6 MiB | 2.67B / 2.01B / 173M |
| HYPE 5m / 15m / 4h | 98 each | 3.11 / 5.00 / 0.22 GiB | 27.8 / 50.7 / 2.1 MiB | 329M / 442M / 21M |
| SOL 5m / 15m / 4h | 98 each | 20.83 / 18.19 / 1.03 GiB | 199.4 / 186.4 / 5.9 MiB | 1.66B / 1.38B / 94M |
| XRP 5m / 15m / 4h | 98 each | 15.21 / 17.67 / 0.93 GiB | 148.4 / 187.3 / 6.6 MiB | 1.32B / 1.39B / 85M |
| Other / other | 98 | 284.50 GiB | 2,943.9 MiB | 17.98B |

Family files run from July 26 through October 31. `other/other` is documented as
the catch-all for sports, politics, and one-off markets. It is not a small
category. All recognized crypto book families together occupy about 360.0 GiB;
all seven 4-hour families together occupy only **7.71 GiB**, making them an
appropriate first research corpus. BTC alone is 177.15 GiB across all three
tenors, mostly from 5-minute and 15-minute contracts.

The files identify books by `condition_id` and outcome `token_id`; they do not
carry a market title or outcome label. Vike's `polymarket_market_detail` API
successfully supplied those mappings in this experiment.

## Files actually downloaded

| File | Bytes | Rows | Coverage |
|---|---:|---:|---|
| Sample trades | 25,799 | 1,312 | One market, two tokens, about 8.4 minutes |
| Sample L1 | 671,380 | 46,122 | One market, two tokens, about 8.5 minutes |
| 2026-07-25 full-venue trades | 12,139,041 | 914,668 | 03:53:33–23:59:59 UTC |
| 2026-10-31 full-venue trades | 11,576,991 | 845,825 | Complete UTC day |
| 2026-10-31 BTC/4h books | 49,410,267 | 3,705,738 | Complete UTC day; 8 conditions, 16 tokens |

The oldest date is a partial inaugural day. It contains 3,999 conditions and
7,337 tokens. The newest trade day contains 4,656 conditions and 8,664 tokens.
On the newest day, 4,008 conditions had trades in both outcome tokens and 648 in
only one; this measures trade activity, not whether the second book exists.

Downloaded SHA-256 fingerprints:

- Sample trades: `38054f580f1ba4d667b0db3d06db8c99cdd89c76f057c18050c25d7a88670ee0`
- Sample L1: `87bab050ad3e83b7e7c6db7cf87afb24328d107b3b11ad1f6d9c8f35fd6881b6`
- July 25 trades: `9190d508dd8d22e314a5265f0c15e69081c4fed91aa1cc1e86303604d0bb741c`
- October 31 trades: `6e25366615f83460a7cda17c96a1350e8ed44401554bf956db56838fa77677a1`
- October 31 BTC/4h books: `b0f5f402133a488a7bb8035ceafe0a31df8b86357759f120ee1efe9a42b9d46f`

## BTC four-hour full-day experiment

The family partition covers six October 31 contracts plus two contracts that
cross the UTC boundary:

- October 30, 4:00–8:00 PM ET and 8:00 PM–12:00 AM ET
- October 31, 12:00–4:00 AM, 4:00–8:00 AM, 8:00 AM–12:00 PM,
  12:00–4:00 PM, 4:00–8:00 PM, and 8:00 PM–12:00 AM ET

Rows are event-driven and flattened by price level. The partition averages
42.9 rows/second across all sixteen tokens:

| Event | Rows | Share |
|---|---:|---:|
| `price_change` | 3,688,566 | 99.537% |
| Full `book` snapshot | 10,979 | 0.296% |
| `status` | 4,764 | 0.129% |
| Embedded `trade` | 1,429 | 0.039% |

Across tokens, the median full-snapshot interval is 10.65 seconds, p95 is 131.0
seconds, and p99 is 311.8 seconds. Snapshots are therefore not a fixed-frequency
time series. Update activity varies materially by market; the active conditions
in this file range from about 15.7 to 49.5 flattened rows/second. The
representative Up token in the 4:00–8:00 PM ET market has:

- 292,671 rows and 291,198 price changes over 7.97 hours of pre-open/live data
- 10.14 price changes/second and 9.25 distinct source timestamps/second
- 8.23 distinct local capture batches/second, with a peak of 341 rows/second
- 956 full snapshots; median interval 8.742 seconds and p95 131.946 seconds
- 177 embedded trade rows

The API's all-time token statistic returned 292,691 events, twenty more than the
October 31 file because its `last_ms` extends 13.967 seconds into the next daily
partition. Snapshot and trade counts matched the local file at the boundary.

## Integrity findings

Normal-path capture latency is good. Across the BTC/4h family, median
`local_ts - ts` is 12 ms, p95 is 44 ms, and p99 is 193 ms. There are 2,455 rows
over one second (0.066%), 819 over ten seconds, and 243 over one minute. The
maximum is a stale/out-of-order boundary record more than three hours late, so
the tail must not be treated as live latency.

The family file contains 2,388 `gap_start` and 2,376 `live_resume` rows. Closed
per-token gaps last 736 ms at the median, 879 ms at p95, and 1.179 seconds at
p99. They account for about 0.47% of a typical token's active window. Nine token
streams end with an open gap marker, generally at a market or partition
boundary. Preserve the status rows and mark state uncertain until the next full
snapshot.

The representative token's detailed replay found:

- Absolute level sizes and zero-size deletions, consistent with the original sample
- A complete unique state sequence from 1 through 292,154
- 170 closed marked gaps totaling 131.267 seconds
- 801/803 exact trusted snapshot checks (**99.75%**); two trusted mismatches
- 88/152 exact snapshots while state was already marked uncertain
- No crossed or locked trusted snapshots
- Median reconstructed spread 0.02

This is adequate for event-driven descriptive research and seconds-to-minutes
signals after gap filtering. The two trusted mismatches mean replay should keep
snapshot reconciliation and reset to each snapshot rather than assuming perfect
incremental continuity.

There are ordering inversions: the representative token has one source-time,
247 local-time, and ten sequence inversions in file order. Across the full
family there are eight source-time inversions, including a large boundary
reversal. Preserve source rows, use sequence and source timestamps together,
and treat snapshots as authoritative resets.

`best_bid` and `best_ask` are zero in all 3,705,738 BTC/4h rows, confirming the
same defect found in the supplied sample. Derive top of book from reconstructed
levels or use `l1_quotes`. State events use tick size 0.01; trades and status
markers carry tick size zero. Embedded trades have `seq=0` and are outside the
state sequence.

## API behavior tested

The authenticated MCP endpoint returned 57 tools. These relevant calls worked:

- `polymarket_market_detail`: resolved all eight condition IDs to titles,
  outcomes, token IDs, end dates, resolution state, and volume.
- `polymarket_market_stats`: returned first/last timestamps, event count,
  snapshots, trades, and share volume for one token.
- `polymarket_orderbook`: returned the nearest as-of full snapshot, flattened to
  up to 25 levels per side.
- `polymarket_tape`: returned a historical book snapshot for a bounded one-minute
  window. MCP pages are capped at 1,000 rows; its schema says the REST events
  route permits up to 50,000.
- `polymarket_archive`: returned the exact family file with 3,705,738 rows and
  49,410,267 bytes, agreeing with the downloaded Parquet and manifest.

The API is useful for metadata, targeted samples, as-of snapshots, and short
windows. Bulk Parquet is the appropriate interface for full-market replay.

## Recommended acquisition scope

1. Download all seven **4-hour crypto families** first. The current complete
   corpus is only 7.71 GiB compressed and covers 98 days, while still spanning
   distinct activity levels and assets.
2. Build the metadata table concurrently with `polymarket_market_detail` and
   settlement calls. Store the condition-to-token/outcome mapping by effective
   timestamp.
3. Replay every token with absolute sizes, zero deletion, status-aware
   uncertainty, and snapshot resets. Record mismatch and gap metrics per file.
4. Add selected 15-minute days after validating the 4-hour pipeline. A median
   BTC 15-minute day is about 624 MiB; a median BTC 5-minute day is about 1.08
   GiB, so broad pulls should wait for storage and compute measurements.
5. Use the targeted tape API for arbitrary `other/other` contracts before
   downloading its 284.5 GiB corpus.

The current 250 MiB safety limit in `vike_archive_probe.py` intentionally blocks
whole flat book days and the largest family files unless raised explicitly.

## Reproduction and artifacts

- Live manifest inventory: `reports/vike-archive-probe.json`
- Newest sample/trade probe: `reports/vike-probe-newest.json`
- Oldest trade probe: `reports/vike-probe-oldest-trades.json`
- BTC/4h partition probe: `reports/vike-probe-btc4h-newest.json`
- Full BTC/4h profile: `reports/vike-btc4h-2026-10-31-profile.json`
- API cross-check: `reports/vike-api-experiment.json`
- Trade-day comparison: `reports/vike-trade-day-comparison.json`
- Representative-token replay: `reports/vike-btc4h-token-analysis/audit.md`

The reusable commands are:

```bash
source .venv/bin/activate

python tools/vike_archive_probe.py \
  --save-manifest data/local/vike/manifest.json \
  --json-output reports/vike-archive-probe.json

python tools/vike_archive_probe.py \
  --manifest-file data/local/vike/manifest.json \
  --download-date newest --family btc/4h --stream book_events \
  --max-bytes 104857600 \
  --json-output reports/vike-probe-btc4h-newest.json

python tools/profile_vike_books.py \
  data/local/vike/asset=btc/tenor=4h/2026-10-31/book_events.parquet \
  --output reports/vike-btc4h-2026-10-31-profile.json
```

Vike attribution required by the archive license: “Polymarket L2 archive (c)
Vike (vike.io/data), CC BY 4.0.”
