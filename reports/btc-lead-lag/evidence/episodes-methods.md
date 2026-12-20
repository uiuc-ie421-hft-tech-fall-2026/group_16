# Does the August result depend on degraded archive intervals?

**December 18, 2026 · Exploratory follow-up X6 and X7**  
[Analysis rules](../challenge-plan.md) · [All estimates and counts](episodes.json) · [PMData clock diagnostic](../../timebase/pmdata-aug2026/README.md) · [Rebuild code](../../../tools/signal_lab/episodes.py)

The answer is insensitive to the exclusions tested. Removing the seven low-throughput runs and both floor excursions moved the main excess from **69.68 to 69.74 percentage points**, the source-label median from **97 to 96 ms**, and the matched endpoint contrast from **3.959¢ to 3.954¢**. The first adverse timing radius where the simultaneous lower bound reaches zero or below stayed at **135 ms**. A contaminated clock can still affect an individual message even when a pooled estimate barely changes.

## What the flags measure

Claude Code’s PMData study counted distinct receipt and source timestamp pairs for price changes, one UTC receipt minute at a time. It omitted 15 minutes at either end of each file day, leaving 19,740 minutes. In 255 minutes counts fell below 10% of the centered 361-row median. Fifteen had no price-change pairs. Low counts can indicate missing records, quiet markets or both. No attempt was made to interpolate lost events.

The archived rule puts consecutive flags up to five minutes apart in the same run. Its seven runs span 263 minutes including **eight unflagged minutes**. The three broad calendar spans cover 303 minutes. The independent check reproduced the counts and raw first-percentile floors directly from Parquet for all three broad spans, both clock episodes and twelve hours straddling August 17 at 11:00 UTC. Overlapping intervals were checked separately. SHA-256 fingerprints of the original minute file and summary appear in the JSON.

### Exposure by incident

All dates are in August 2026 UTC. Each stated end minute is inclusive. Cells count **shock / control** windows intersecting the incident directly. A dash means the incident lies outside that sample. Each reference is counted separately because its trigger times differ.

| Type | Date and interval | Span min | Low min | Main spot | Earlier spot | Perpetual |
|---|---|---:|---:|---:|---:|---:|
| Run | 13 · 04:31–04:49 | 19 | 15 | — | 2 / 6 | — |
| Run | 13 · 04:58–04:59 | 2 | 2 | — | 0 / 0 | — |
| Run | 13 · 05:19–06:00 | 42 | 38 | — | 0 / 2 | — |
| Run | 13 · 06:06–06:07 | 2 | 2 | — | 0 / 0 | — |
| Run | 19 · 04:02–04:35 | 34 | 34 | 1 / 3 | — | 0 / 0 |
| Run | 19 · 04:44–05:39 | 56 | 56 | 2 / 7 | — | 1 / 5 |
| Run | 19 · 09:04–10:51 | 108 | 108 | 1 / 3 | — | 1 / 5 |
| Broad span | 13 · 04:31–06:07 | 97 | 57 | — | 14 / 43 | — |
| Broad span | 19 · 04:02–05:39 | 98 | 90 | 4 / 12 | — | 3 / 9 |
| Broad span | 19 · 09:04–10:51 | 108 | 108 | 1 / 3 | — | 1 / 5 |
| Floor excursion | 14 · 11:03–12:51 | 109 | 0 | 13 / 37 | — | 9 / 25 |
| Floor excursion | 19 · 03:04–04:57 | 114 | 48 | 2 / 6 | — | 2 / 6 |

The two earlier spot shocks in the seven runs both fall in bridged minutes. Removing only the individually flagged minutes removes no earlier spot shocks and six earlier controls. The second clock episode overlaps 48 low-count minutes. The union of both clock episodes and all seven runs spans 438 minutes.

## Rerun design and estimates

Convert each receipt-minute interval to nominal UTC microseconds from the first minute’s start to the next minute after the reported end, excluding the latter. Remove a shock or control if its closed window from the nominal Binance grid trigger through one second later intersects that interval. Remove controls assigned to excluded triggers even when those controls lie outside it. Preserve the original directions, draw, tick rules, unknown outcomes and source labels. The matched analysis separately tests each full path from −801 through +1,050 ms, recomputing the mean over surviving own controls for each retained shock. These cuts assume nominal alignment solely to identify affected windows. They cannot establish actual simultaneity across clocks or correct bad stamps.

Each row shows the remaining sample. The binary effect is the share of scored shocks with an aligned midpoint tick by 250 ms less the corresponding share among scored controls. The Kaplan–Meier median uses all eligible baselines with censoring. Both use the **recorded venue timestamps**. The matched effect is the sign-adjusted, control-subtracted change over the next 250 ms after subtracting movement over the prior [−500, −250] ms window. The adverse radius is the first limit, in 5 ms steps, where the lower simultaneous band permits zero when each matched set takes its worst shift inside that limit. *Since December 19 the search tries every possible shift and not only 5 ms steps, which lowered the perpetual's radius from 140 to 135 ms, and the earlier spot's from 85 to 80 ms when the broad or second-level spans are removed.*

| Reference | Excluded | Shocks drawn / scored | Controls drawn / scored | Excess pp | Median ms | Sets | Matched ¢ | Radius ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Main spot | None | 6,570 / 4,879 | 19,194 / 13,681 | 69.68 | 97 | 4,375 | 3.959 | 135 |
| Main spot | Seven runs | 6,566 / 4,878 | 19,181 / 13,679 | 69.69 | 97 | 4,375 | 3.959 | 135 |
| Main spot | Runs and clocks | 6,552 / 4,866 | 19,140 / 13,648 | 69.74 | 96 | 4,363 | 3.954 | 135 |
| Earlier spot | None | 890 / 735 | 2,670 / 2,154 | 54.10 | 191 | 705 | 2.413 | 85 |
| Earlier spot | Runs and clocks | 888 / 733 | 2,662 / 2,152 | 54.13 | 191 | 704 | 2.414 | 85 |
| Perpetual | None | 8,405 / 6,167 | 24,416 / 17,606 | 71.84 | 92 | 5,506 | 4.075 | 135 |
| Perpetual | Runs and clocks | 8,392 / 6,158 | 24,375 / 17,581 | 71.84 | 92 | 5,497 | 4.063 | 135 |

In the main sample, only one of four directly exposed shocks and two of thirteen exposed controls in the seven runs had known outcomes. Most were already missing from the binary denominator. The combined cut removes 18 main shocks, 52 directly exposed controls and two additional linked controls. Its main 95% intervals are 67.43 to 72.09 points for binary excess, 92 to 100 ms for the median, and 3.582¢ to 4.325¢ for the matched contrast.

Every rerun uses 2,000 joint resamples of occupied UTC hours, seed 421. Binary and median intervals are pointwise percentile limits. Matched limits cover 41 offsets over ±100 ms. Adverse radius inference uses the original separate joint family over ±300 ms. No simultaneous adjustment across incident masks is claimed. The broader-span cut moves the earlier spot excess to 54.59 points and the median to 190 ms. The seven-run exclusion answers a different question. All seven masks for each sample appear in the JSON, including the individual low minutes, broader spans and their union with the clock episodes.

## Receipt dependencies and ordering

- **Published quote groups.** The historical replay orders equal Polymarket source stamps by PMData receipt and takes the last published touch. The same order enters reconstructed depth, the agreement screen, saved paths, the asynchronous price series and the reverse detector. Replaying the two clock episodes found 2,673,812 in-session quote groups, including 739,459 with multiple rows. Every final row agreed with file order. No final receipt tie occurred within a group.
- **Alternative convention.** Taking the earliest receipt in each tied group changed 6,751 group midpoints or their validity. It changed first-hit times within one second for 2 of 15 main spot triggers and 1 of 43 controls. For the perpetual the counts were 3 of 11 triggers and 3 of 31 controls. No 250 ms label changed. These alternate labels use published top quotes only. Whole-book agreement and the asynchronous curve were not refit under the alternate rule. The check allows up to two seconds of prehistory for a carried baseline.
- **Within-Polymarket timestamp pairs.** Of 4,481 main spot baseline/response pairs, 12 had a PMData receipt inside an excursion. The median within-pair receipt interval minus source interval was 11.255 ms there and 2.941 ms elsewhere. Both receipt-order reversals occurred outside the flagged episodes. This diagnostic requires a recorded response. Binance has no corresponding PMData receipt.
- **Trades and replays.** The print-coincidence diagnostic uses source milliseconds. Receipt order resolves tied trades in the order-book tools. The four illustrated Polymarket replay cases are all on August 20, outside the flagged windows. The October–November recording is a separate capture.
- **Retrospective valuation.** The original dose calculation in `lead_lag_rigor.attach_day_inputs` takes the Chainlink opening strike selected by observation time and discards its ready time. All historical dose bins were independently reproduced. Among 6,552 main shocks with a usable dose, 65 had a strike ready time at or after the nominal −100 ms input cutoff, including 61 at or after the trigger. Fourteen ready times fell in clock episodes, with no overlap with those 65. Requiring readiness strictly before −100 ms retains the ordered main-sample response rates of 35.3%, 66.8%, 80.1%, 92.9% and 94.2% across ascending dose bins. The clocks differ, so even the restricted comparison remains retrospective. The headline hit, median, matched and forecast calculations use no strike.

## What the clock evidence permits

Across August 17 at 11:00 UTC, the median price-change floor after minus before differed by **+0.0805 ms** over one hour per side and **−0.0065 ms** over six hours per side, before and after despiking. The median of the minute-level trade floor minus price-change floor was **+2.729 ms** across 19,429 minutes. A different stamping stage, path length, traffic or batching can all contribute. A stable floor constrains the sum of a clock difference and a fast-path delay. It cannot identify either one alone or validate the Binance side.

The price-change floor departed from its surrounding median by as much as −53.37 ms on August 14 and +59.21 ms on August 19. Chainlink’s median floor deviations had matching signs, consistent with a common collector or delivery change. A source clock change cannot be ruled out. The low-minute counts and episode limits are diagnostic choices preserved from the clock study.

## X9 · Second-level spans and a two-sided window

*Added December 18, 2026, by Claude while Codex was out of usage. Recorded in `challenge-plan.md` before scoring.*

C4 measured the low stretches to the second, in `reports/timebase/pmdata-aug2026/edges.json`. Join each stretch with the interval from the last Polymarket trade before it to the first trade after it, round outward to whole seconds and merge spans less than five minutes apart. This gives four spans, end exclusive, 301 minutes in all:

| Span · UTC | Seconds | Main shocks | Earlier-sample shocks | Perpetual shocks |
| --- | --- | --- | --- | --- |
| Aug 13 04:31:01–06:10:23 | 5,962 | 0 | 15 | 0 |
| Aug 19 04:01:55–04:36:13 | 2,058 | 1 | 0 | 0 |
| Aug 19 04:43:58–05:40:17 | 3,379 | 2 | 0 | 1 |
| Aug 19 09:03:23–10:54:39 | 6,676 | 1 | 0 | 1 |

**What the spans show.** Polymarket trades stopped in every low stretch, apart from ten trades inside the last one. The Aug 13 span also bridges about three minutes of trading, 04:44:32–04:47:34, between two stretches. Market resolutions, new-market book snapshots and Chainlink messages kept arriving at their usual rates. So the collector stayed connected. The likelier reading is that Polymarket's order flow nearly stopped, rather than that the collector lost messages. Without sequence numbers this cannot be proven.

**Two-sided window.** The pre-trigger history and the baseline quote lie before each trigger. X9 therefore also intersects [trigger − 1 s, trigger + 1 s] with each span, for the hit and median reruns, and repeats X6's minute spans with that window. The matched contrasts keep their −801 to +1,050 ms support.

| Remove flow spans and clock episodes, ±1 s | Shocks out | Excess, pp | Median, ms | Matched, ¢ | Loss of sign |
| --- | --- | --- | --- | --- | --- |
| Aug 14–21 | 18 | +69.74 | 96 | +3.954 | ±135 ms |
| Aug 8–13 | 15 | +54.67 | 189 | +2.427 | ±80 ms |
| Perpetual | 13 | +71.84 | 92 | +4.063 | ±135 ms |

**Effect.** In the main sample the second-level spans and X6's minute spans remove the same 18 shocks. The two-sided window changes no count in any sample. Against the full sample, the main excess moves by 0.06 points and the median by one millisecond. The earlier sample loses 15 shocks from the Aug 13 span, against 14 for X6's broad spans and 2 for its runs; its excess moves from 54.10 to 54.67 points. Every X6 result in [episodes.json](episodes.json) is unchanged; X9 adds the groups ending in `_two_sided`, `second` and `second_and_clocks`, the per-span counts under `incidents.second` and the span list under `x9`.

## Reproduce

Use the pinned August archive, the three historical event and placebo tables, the local window arrays and the saved PMData minute file from the [clock diagnostic](../../timebase/pmdata-aug2026/README.md). From the repository root run the following.

```bash
.venv/bin/python -I tools/signal_lab/episodes.py
.venv/bin/python -I -c 'import sys, unittest, pathlib; sys.path.insert(0, str(pathlib.Path.cwd())); unittest.main(module=None, argv=["unittest","discover","-s","tests","-p","test_signal_episodes.py"])'
```

The script stops on mismatched incident limits, raw minute counts or floors, quote labels, baseline hit or median estimates, spot matched results or historical dose buckets. It writes only aggregate diagnostics to [episodes.json](episodes.json).
