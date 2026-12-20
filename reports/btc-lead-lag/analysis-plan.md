# Analysis plan for the BTC spot and Polymarket lead–lag study

**IE 421 research note · Written December 10, 2026, before the analyses below were run**

This note fixes the design of the analyses that follow the [pooled August event study](https://github.com/uiuc-ie421-hft-tech-fall-2026/group_16/blob/4bd1ac36e873dd1eb19f01e6d566c056a09a738b/reports/btc-lead-lag/august-event-study.md).
- Everything in that study stays frozen: the shock detector, the quote and response rules, the main sample and the inference method.
- New analyses are listed here as pre-specified, or marked as exploratory where they are added later.
- Deviations go under "Changes after the freeze" at the end.

One exploratory check preceded this note and is not part of the results:
- It scored Aug 20 with simplified rules, using published best prices from price-change rows only.
- At random non-shock times, a same-direction one-tick Up midpoint move occurred by 250 ms in **14.8%** of cases.
- After real shocks, the rate was **88.8%**.

## Frozen elements

| Element | Rule |
| --- | --- |
| Shock detector | Binance BTC/USDT aggregate-trade price on a 50 ms UTC grid. The absolute log return over 100 ms must be at least 1.5 bp, with both grid prices at most 100 ms old. Five-second cooldown. |
| Quote observation | The last quote-bearing row per Polymarket source timestamp. A valid two-sided touch lies strictly inside (0, 1). Two seconds of quote silence ends observation. |
| Response | The baseline is the last valid Up midpoint strictly before the trigger. A response is the first midpoint move of at least one baseline tick in the shock direction. Censoring follows `tools/speed_bump/lead_lag.py`. |
| Inference | Resample occupied UTC hours with replacement: 2,000 draws, seed 421, percentile intervals. |
| Main sample | August 14–21, 2026. |

## Primary outcomes

1. **Excess response by 250 ms.** This is the share of real shocks with a response, minus the share of placebo times with a response under the same rules. The interval comes from resampling hours jointly for both groups.
2. **Median time to first response on the recorded venue clocks.** It is estimated by Kaplan–Meier, with an hour-block interval.

## Pre-specified secondary analyses

**S1. Placebo times.**
- For each real shock, draw three times on the 50 ms grid of the same contract.
  - Each time is at least 1 s after the contract opens and before it expires.
  - Each time is at least 5 s from every detected shock that day.
  - Each draw carries the real shock's sign.
  - Draws use a seeded generator per day.
- Score placebo times with the same functions as real shocks, at zero clock shift.
- Placebo rates do not depend on the alignment of the clocks, so each clock scenario is compared with the same placebo rate.
- Sensitivity check: keep only quiet placebo times, where the Binance 100 ms absolute return is under 0.5 bp.

**S2. Direction of the first move.**
- Record both the first same-direction and the first opposite-direction move of at least one tick.
- Direction accuracy is the share of first moves by a deadline that go in the shock direction. It is 50% under no information.

**S3. Response-time curves.**
- Compute Kaplan–Meier cumulative response from 0 to 1,000 ms at 1 ms resolution, for real shocks and placebo times.
- Censoring is the last fully observed time.
- Report the median and the excess at 50, 100 and 250 ms.

**S4. Two-clock paths.**
- For shocks with a complete one-second quote path on both sides, compute every 10 ms:
  - the mean signed Binance log return, from the last trade at or before each time;
  - the mean signed Polymarket midpoint change.
- Normalize each mean path by its value at +1,000 ms.
- Report the first time each path reaches half of that value, and the difference between the two, with intervals.
- Measure time from three anchors:
  - the grid trigger;
  - the last trade feeding the trigger;
  - the first trade after the lookback grid point, which is the earliest Binance information inside the detection window.

**S5. Dose–response.**
- Compute the change in theoretical fair value across the 100 ms detection window with `study.fair_value`. Strike and basis come from the Chainlink opening reference via `study.anchor_prices`.
- Express it in baseline ticks, and bin it at 0.5, 1, 2 and 4 ticks.
- Report the response share by 250 ms and the Kaplan–Meier median for each bin.
- Robustness: repeat on the shock-size subsets of at least 2.5 bp and at least 4 bp.

**S6. Regimes and response type.**
- Build cells from the taker-delay period and the volatility period.
  - Taker delay: before or after Aug 17 11:00 UTC.
  - Volatility: Aug 14–18 or Aug 19–21.
- Label a first response "with print" when a public trade in the same contract shares its source millisecond, and "quote-only" otherwise.
- These cells are descriptive. The two periods overlap with differences in activity.

**S7. Speed-of-light check.**
- Compute great-circle distances between reported hosting regions, and the minimum one-way time in fiber, with a refractive index of 1.47.
  - Binance spot: AWS Tokyo, reported.
  - Polymarket CLOB: AWS London, reported.
  - Northern Virginia and Tokyo are alternative scenarios.
- Report the share of first responses that arrive earlier than each bound, from each S4 anchor, minus the placebo share in the same window.
- A positive excess limits the combination of clock offset and information source. It does not identify either one.

**S8. Hayashi–Yoshida lead–lag.**
- Use all valid quote intervals inside contracts, not just shock windows.
  - Binance: log price at each trade.
  - Polymarket: the published Up midpoint, with intervals between consecutive valid observations at most 2 s apart.
- Compute the correlation over lags from −500 to +500 ms in 5 ms steps.
  - For each quote interval (a, b] and lag θ, the overlapping Binance increment is X(first trade ≥ b − θ) − X(last trade ≤ a − θ).
  - A positive θ means Binance leads.
- Report the peak lag, the Huth–Abergel lead–lag ratio, and hour-block intervals.
- The peak shifts one-for-one with any clock offset, so it is an apparent lag.

**S9. Binance perpetual as a second clock.**
- Run the frozen detector on Binance USD-M BTCUSDT perpetual aggregate trades.
- Report:
  - the timing of matched spot and perpetual shocks of the same sign within ±500 ms;
  - the Polymarket response measured from perpetual shocks;
  - the S8 curve for the perpetual against Polymarket, and for the perpetual against spot.

**S10. Replication on August 8–13.**
- Run the frozen pipeline unchanged on these six days, from the same pinned dataset release.
- Report them separately from the main sample, then pooled.
- All six days fall in the 250 ms taker-delay period.

**S11. Live recorder.**
- Record public Binance aggregate trades and Polymarket market data on one laptop in Champaign, Illinois, for two to three hours. No execution connection.
- Roll over to each new five-minute contract.
- Log the system clock offset before and after the run.
- Report, all on the laptop's receipt clock:
  - the distributions of receipt time minus venue time for each feed;
  - the receipt-clock lag from each detected shock to the first Polymarket quote response.
- This describes one observer in December. It does not calibrate the August venue clocks.

## Interpretation rules

- Any lag computed from venue timestamps is an apparent lag. Clock-shift scenarios and Hayashi–Yoshida peaks move one-for-one with the unknown offset between the two venue clocks.
- Do not subtract a venue time from a receipt time and call the result latency.
- The regime and response-type splits are descriptive and do not support causal claims.
- Speed-of-light comparisons depend on third-party hosting reports. Grade that evidence alongside the result.

## Changes after the freeze

Each entry records when it was made and whether it changes a pre-specified analysis.

1. **Implementation, Dec 10.**
   - The event study now stores each event's quote window: source times and midpoints from 1.3 s before to 1.1 s after the event time.
   - The analyses that move the trigger (S4, S7 and the finer clock-offset grid) re-apply the frozen response rule to these windows.
   - The re-application reproduced every stored shock and placebo result exactly: 52,044 comparisons on August 14–21 and 7,120 on August 8–13.
2. **Note on S1, Dec 10.**
   - The target was three placebo times per shock. The design achieved 2.92 on August 14–21.
   - The 5 s exclusion leaves no eligible time in some contracts where shocks cluster.
   - Placebo times therefore come from the calmer stretches of busy contracts.
   - An exploratory contract-matched comparison keeps only shocks from contracts with at least one placebo time.
3. **Interpretation note on S1, Dec 10.**
   - The quiet placebo variant requires both detector grid prices to be at most 100 ms old, so it selects active periods.
   - Its response rate by 250 ms (19.7%) is above the rate for all placebo times (15.5%). It is reported as the more conservative comparison, not as a cleaner null.
4. **Exploratory, added Dec 10 after the S7 results were seen.**
   - A clean-onset subset keeps events where Binance moved less than 0.5 bp in the 500 ms before the 100 ms detection window. The same rule applies to placebo times.
   - This tests whether responses faster than the fiber bound are reactions to earlier Binance drift.
5. **Deviation in S9, Dec 10.**
   - The USD-M perpetual's aggregate trades bounce across spreads that widen for a few milliseconds during fast moves. On August 20, for example, alternating prints at 72,000.0 and 72,042 occurred within one millisecond. Its trade-to-trade realized variance was 3.5 times the 1 s value. For spot it was below the 1 s value: the spot spread is one cent, about 0.0014 bp.
   - On raw perpetual prints, the frozen detector would fire on bounce rather than on price moves. For the perpetual event study only, the detector therefore uses a side-based midpoint: the average of the last seller-initiated and the last buyer-initiated print, both at most 1 s old. Spot stays on trade prices as frozen.
   - The midpoint has a cost. When one side stops trading, its last print goes stale: on August 20 the older of the two prints had a median age of 82 ms (p90 477 ms). Rows with a side older than 1 s are dropped, which leaves gaps.
   - For the S8 curves, the like-for-like comparison is therefore trade prices for both venues, which is what S8 pre-specified for spot. Bounce noise lowers the correlation level but does not bias the cross-covariance. The midpoint version is reported as a sensitivity check. Hayashi–Yoshida telescoping spans its gaps, which broadens its curve and moves its peak earlier.
   - A spot midpoint was tried and rejected before any spot result used it: the older spot print had a median age of 277 ms on August 20 and over 1 s on August 15.
   - The perpetual-versus-spot curve uses the perpetual midpoint and spot trade prices. Neither construction separates the two venues at this resolution. Matched shocks (same sign, within ±500 ms) give the direct timing comparison.
   - The fair-value dose (S5) is always computed from spot. For perpetual shocks it therefore measures how far spot's fair value had moved in the same 100 ms.
6. **Deviation in S11, Dec 10.**
   - The live run was recorded from about 21:25 to 00:25 UTC on December 10–11 (US evening), not during US and European overlap hours.
   - Fewer shocks than in August are expected. The run is reported as one observer's example and not as an estimate for active hours.
   - The recording actually started at 21:26:56 UTC.
7. **Additions to S11, Dec 10.**
   - Besides the receipt clock, the same live run is scored on the venue clocks (Binance trade time T, Polymarket message timestamp). This makes it directly comparable with August.
   - The S8 estimator is also run on both clock bases.
   - Shocks detected on the two bases are matched (same sign, within ±500 ms).
   - The receipt clock is the monotonic clock, anchored to UTC at the first message, so a system-clock adjustment during the run cannot move it.
   - Intervals resample 5-minute contracts instead of UTC hours, because the run spans only three hours.
8. **Descriptive additions, Dec 10.** These add detail and change no pre-specified estimate:
   - Kaplan–Meier median intervals inside the S5 dose bins and the S6 regime cells;
   - a finer clock-offset grid (−100 to +100 ms in 10 ms steps), drawn beside the five frozen offsets;
   - the contract-matched comparison from item 2.
9. **Implementation notes, Dec 10.**
   - Re-anchored analyses (S4, S7) keep the baseline tick that was in force at the unshifted trigger. For the five frozen offsets this reproduced the stored results exactly.
   - In S8, Binance spot is sampled at its trades, so bid–ask bounce lowers the level of every correlation. It does not move the location of the peak.
   - The time resolution of the S8 peak is limited by how often the Polymarket midpoint changes. For this reason the peak is reported with its bootstrap interval and never as a single number.
10. **Notes found while drafting the paper, Dec 10.**
   - Polymarket's changelog dates the settlement rule. Five-minute contracts resolved on a 30-second Chainlink TWAP from August 7, and on a 60-second TWAP from August 14 at 00:00 UTC. The frozen fair-value model assumes 60 seconds and reads the strike from the 60-second stream, so the S5 doses for August 8–13 are approximate. The primary outcomes do not use fair value.
   - The primary outcome is the share-based excess at 250 ms. Figure 1B shows the S3 Kaplan–Meier excess at the same horizon, which is now labeled in percentage points.
11. **Deviation in S11, Dec 11.**
   - The laptop slept at 23:32 UTC on December 10. The recorder's 180-minute timer counts monotonic time, which stops during sleep, so the process kept recording in fragments after each brief wake. It was interrupted at 03:04 UTC on December 11 and wrote its metadata normally.
   - The receipt clock is the monotonic clock, so it is valid only until the first sleep. The analysis keeps records up to the first jump of more than 1 s in wall-minus-monotonic time. It then uses only complete 5-minute contracts inside that span: 24 contracts from 21:30 to 23:30 UTC. The 115,455 records after the first sleep are excluded.
   - Within the window, the monotonic clock drifted 14 ms against the NTP-disciplined wall clock, about 2 ppm. This moves absolute receipt-minus-stamp levels by at most that amount. It does not change the order in which the two feeds reached the laptop.
   - The closing sntp check's first exchange timed out, and its retry read −0.8 ms ± 27 ms. A separate check at 03:05 UTC read −1.6 ms ± 27 ms. The opening check read +2.4 ms ± 26 ms.
   - The run's figure shows Kaplan–Meier response curves on both clock bases in place of the Hayashi–Yoshida curves. Two hours of data make those curves noisy, so their peaks and intervals are reported in the text instead.
   - A descriptive addition reports, for each 5-minute contract, the share of Polymarket rows received more than 1 s after their timestamps, next to the Binance receipt delays.
