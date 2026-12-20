# BTC spot and Polymarket quote response

**IE 421 research report · December 10, 2026 · Pooled August event study**

## Abstract

Across August 14–21, the Binance spot detector found **6,570 shocks** in **988** five-minute BTC Up/Down contracts. On the unshifted source timelines, **4,157 of 4,879** shocks with a known 250 ms outcome reached a same-direction, full-tick Polymarket midpoint move by that deadline (**85.2%, 95% interval 83.5–86.9%**). Requiring agreement with the reconstructed book gave **85.23%**, compared with **85.20%** using the published top of book. Shifting the Polymarket event clock by the five tested offsets moved the 250 ms estimate between **77.8% and 85.2%**. The mean signed odds path was already moving in the shock direction before the detector fired. These findings describe the timing around a BTC shock on the recorded feeds.

## Research question

How did the quoted price of Polymarket's five-minute BTC Up token move around abrupt changes in Binance spot BTC/USDT, and how much does the measured response change across alternative alignments of the recorded timelines? This is an observational event study of one contract family on August 14–21, 2026. [Phase 1 timestamp audit](timestamp-audit.md)

## Sample and measurement

- **Shock selection.** Reuse the existing Python detector. On a 50 ms grid, look up the latest Binance aggregate trade at the two ends of a 100 ms window. Require both trade prices to be at most 100 ms old on their grid points. Flag an absolute log return of at least 1.5 basis points and wait five seconds before another trigger. Include every resulting trigger across the eight UTC days. Assign each trigger to the five-minute contract active at its nominal UTC time. The date must have an available reference price for both grid points.
- **Quote selection.** Use the last quote-bearing row per Polymarket source timestamp after ordering ties by PMData receipt. Read the touch directly from a full snapshot or from a price-change row's published best bid and ask. Accept a two-sided quote only when both prices lie strictly inside the payout bounds and the bid is below the ask. Carry it forward for at most two seconds of quote silence. This coverage rule can miss shorter capture gaps.
- **Response.** Use the last valid Up midpoint strictly before the trigger as the baseline. Count the first midpoint move in the spot-shock direction of at least one active Polymarket price tick. A response at the horizon counts. A prior response remains known even if observation ends later. A nonresponse requires observation through the horizon. An invalid touch, a two-second silence or expiry can leave an outcome unknown. The baseline tick follows the archive's tick-size changes, with 1¢ as the initial tick.
- **Book agreement.** Score the primary response from the published best prices. In a separate pass, rebuild the L2 book from snapshots and absolute size changes using the existing Python replay. Compare the reconstructed touch with the published touch after each source-time group. Flag a different touch as a mismatch and a reconstruction without valid depth as unverified. In the strict analysis, require agreement at the baseline and stop observing at the first later mismatch, unverified state or book break. Both methods use the same feed and compare two representations of the quote.
- **Clock scenarios.** Add −100, −50, 0, +50 and +100 ms to Polymarket source timestamps. Recalculate the baseline and response for every shock and scenario, holding the Binance trigger fixed. Preserve the nominal contract eligibility and cut off at expiry. Report both each shift's available observations and the set of shocks with a known 250 ms label at all five shifts. August has no paired same-recorder Binance receipt timestamps. The tested shifts are stress scenarios, with no calibrated probability or clock-error bound.
- **Uncertainty.** Resample occupied UTC hours with replacement, keeping the shocks within each hour together. The figures show pointwise 95% percentile intervals across 2,000 draws. These intervals measure sampling variability conditional on the observed dates and chosen alignment. They do not include systematic clock error or its effects on identification.

[Binance spot archive schema](https://github.com/binance/binance-public-data#spot) · [PMData dataset and field definitions](https://huggingface.co/datasets/mileswangs/polymarket-btc-updown-5m-orderbook-tick-data)

## Quote response on the recorded clocks

![Quote-response figure with a signed midpoint path and cumulative response shares](quote-response.png)

| Deadline | Responses | Scored shocks | Response share | 95% interval |
| ---: | ---: | ---: | ---: | ---: |
| 100 ms | 2,552 | 4,900 | 52.1% | 50.1–54.4% |
| 250 ms | 4,157 | 4,879 | 85.2% | 83.5–86.9% |
| 500 ms | 4,365 | 4,860 | 89.8% | 88.4–91.3% |
| 1,000 ms | 4,481 | 4,842 | 92.5% | 91.4–93.8% |

At 250 ms, **1,663** of the 6,570 shocks lacked a usable baseline, including **1,656** with an invalid or one-sided touch. Another **28** shocks had a baseline but lost coverage before the deadline without an observed response. Counting those 28 as all failures or all successes gives an **84.7–85.3%** range among the 4,907 shocks with a baseline. The table's 85.2% estimate uses known outcomes only.

The balanced price path uses **4,757** shocks with continuous quote coverage from one second before to one second after the trigger. Relative to the quote immediately before the start of that window, mean signed midpoint movement was **+0.73¢ at −100 ms**, **+1.08¢ at the trigger**, **+5.04¢ at +250 ms**, and **+6.53¢ at +1,000 ms**. Positive means movement in the eventual spot-shock direction. The detector identifies a move already developing over a trailing 100 ms window, and the two sources use separate clocks. Both matter when interpreting the pre-trigger movement.

### Book mismatches and the earlier audit

All **18,533** apparent touch disagreements in the timestamp audit's focal contract came from an empty ask. The raw feed showed a best ask of `1.00`, while the reconstructed ask was empty. All **63,317** eligible two-sided updates in the same focal comparison agreed. The pooled analysis treats payout-boundary and other invalid touches as ineligible for a midpoint and keeps them separate from genuine disagreements. [Focal audit evidence and reclassification](timestamp-audit.json)

In the pooled shock windows, **224 of 5,723,246** comparable two-sided groups disagreed, across **20** shocks. A further **126** two-sided groups could not be verified by reconstruction, and **540,561** groups had an invalid touch. At 250 ms, the strict agreement requirement removed four scored outcomes, two responses and two nonresponses. Its response estimate was **4,155 / 4,875 = 85.23%**. The effect of the reconstruction check is small for these windows and this response definition.

## Sensitivity to clock alignment

![Clock-shift figure showing 250 ms response estimates and scorable counts by offset](clock-shift.png)

| Shift added to Polymarket time | Scored shocks | Response by 250 ms | Same cohort at all shifts |
| ---: | ---: | ---: | ---: |
| −100 ms | 4,872 | 81.5% | 81.6% |
| −50 ms | 4,877 | 85.0% | 85.1% |
| 0 ms | 4,879 | 85.2% | 85.3% |
| +50 ms | 4,883 | 83.5% | 83.7% |
| +100 ms | 4,889 | 77.8% | 78.2% |

The result varied by **7.4 percentage points** across the available-case scenarios and **7.2 points** when held to the same **4,863** shocks. Changes in which shocks can be scored therefore explain little of the observed sensitivity. In the audited example, the **+72 ms** full-tick change moves to **−28 ms** under the −100 ms scenario. The earlier quote change then enters the new baseline and the episode has no full-tick response by +250 ms. The pooled estimates similarly depend on which quote serves as the baseline.

## Coverage and interpretation

The optional expiry split is descriptive. With less than 60 seconds remaining, **176 of 211** scored shocks responded by 250 ms (**83.4%**, interval **78.0–88.8%**). With at least 60 seconds remaining, **3,981 of 4,668** responded (**85.3%**, interval **83.7–87.0%**). Only **211 of 1,180** near-expiry candidates could be scored, compared with **4,668 of 5,390** with more time remaining. This coverage imbalance limits what the rate comparison says about expiry.

The last three August dates contributed **6,071 of 6,570** shocks. The estimate characterizes these eight dates, with particular weight on the most active days. The book-agreement result is stable under the strict check. The timing remains sensitive to clock alignment, and the August data lack a shared receiver clock with which to identify an absolute lead. [Daily results and coverage](event-study-summary.json)

## Reproduction and files

```bash
.venv/bin/python -m tools.speed_bump.lead_lag --workers 2
```

The [event table](events.csv.gz) is gzip-compressed CSV with one row per Binance shock and hypothetical Polymarket shift. It includes the spot trade time and derived trigger, signed shock size, expiry, quote baseline, first response time, receipt stamps when available, quote agreement counts, and the reason a horizon could not be scored. Outcome values are `1` for response, `0` for a fully observed nonresponse and blank where the outcome is unknown. Fields prefixed `agree_` contain the strict reconstruction check. The [numerical summary](event-study-summary.json) contains exact counts, interval endpoints, and censoring categories. [Study code](../../tools/speed_bump/lead_lag.py)
