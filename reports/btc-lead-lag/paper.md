# Polymarket's five-minute Bitcoin quotes after Binance shocks: a placebo-controlled lead–lag study across clocks

IE 421 High-Frequency Trading Technology · Final project · Draft of December 10, 2026 · Observation only: no orders were sent

## Abstract

Polymarket lists a Bitcoin Up/Down contract every five minutes. This study asks how its Up quote moves after abrupt moves in Binance BTC/USDT, and how much of the measured timing depends on whose clock is read. On August 14–21, 2026, a pre-specified detector found 6,570 Binance spot shocks of at least 1.5 basis points in 100 ms, inside 988 contracts.

On the timestamps each venue recorded:
- **Response.** 85.2% of shocks with a known outcome saw a same-direction, one-tick move of the Up midpoint within 250 ms, against 15.5% at matched placebo times. The excess is **69.7 percentage points** (95% CI 67.5–72.1, resampling UTC hours).
- **Speed and direction.** The Kaplan–Meier median time to that move is **97 ms** (92–101), and 96% of first moves go the shock's way.
- **Dose.** The response grows with the shock's effect on the contract's theoretical value, from 35% below half a tick to 94% above four ticks.
- **Detector-free check.** A Hayashi–Yoshida estimator, which uses every price change and no detector, peaks at **+155 ms** (145–160).
- **Replication.** The result holds out of sample on August 8–13 (excess 54.1 points), and for shocks detected on the Binance perpetual (71.8 points).

**All of these lags are apparent.** They move one-for-one with the unknown offset between the two venues' clocks. Measured from the first Binance trade of each move, 8.6 points more shocks than placebo times saw a response within 46.9 ms, the minimum one-way fiber time from Tokyo to London. So the clocks, the information source or the reported hosting must differ from the simplest story.

**One observer in December.** A two-hour recording of both public feeds on one laptop showed the same direction of response, but slower: a median of 413 ms on venue clocks. It also showed that each feed reaches an observer with its own delay, and that Polymarket's arrives in bursts.

## 1. Introduction

Polymarket's BTC Up/Down contracts settle every five minutes. The Up token pays $1 if Chainlink's 60-second BTC/USD TWAP at the end of the window is "greater than or equal to" the TWAP at its start, so its price is the market's probability that Bitcoin finishes the five minutes no lower. When Bitcoin jumps on a major spot venue, that probability should reprice within moments. This is a classic high-frequency question: how quickly does information in a fast reference market reach the quotes of a slower, derivative-like venue, and who moves first?

The question has a measurement problem at its core. Binance and Polymarket stamp their messages with separate clocks, at different processing stages. The difference between a Binance trade time and a Polymarket quote time is therefore an *apparent* lag: it contains the true delay plus any offset between the two clocks.

The project began with execution and market-making ideas. Professor Lariviere redirected it to pure observation and lead–lag statistics, with visual evidence, and asked for an account of every timestamp involved (Section 9).

The study makes five contributions:
1. **A pre-specified, placebo-controlled event study of 6,570 shocks that accounts for censoring.** The primary outcomes and the analysis plan were fixed in writing before these analyses ran ([analysis plan](analysis-plan.md)). Every later change is logged.
2. **A mechanism test.** The response scales with each shock's effect on a theoretical fair value.
3. **A detector-free estimate.** A Hayashi–Yoshida lead–lag estimate agrees with the event study.
4. **Clock accounting.** This covers a timestamp inventory, clock-offset scenarios, a speed-of-light constraint, and a live recording that scores the same events on an observer's receipt clock.
5. **Two robustness extensions.** A six-day out-of-sample replication, and the Binance perpetual as a second Binance clock.

## 2. Related work

**Lead–lag with asynchronous data.**
- Hayashi and Yoshida (2005) proposed a covariance estimator for two processes observed at non-synchronous times. It sums products of increments over overlapping intervals, which avoids the bias of first synchronizing both series to a common grid.
- Hoffmann, Rosenbaum and Yoshida (2013) estimate a lead–lag parameter by maximizing the Hayashi–Yoshida cross-covariance over time shifts.
- Huth and Abergel (2014) apply the shifted estimator to high-frequency futures and equity data, and summarize its asymmetry with a lead–lag ratio. They find that more liquid assets tend to lead.
- Epps (1979) documented that measured correlations shrink at short sampling intervals. This is why tick-level correlations here are small even where the lag structure is clear.

**Speed and market design.** Budish, Cramton and Shim (2015) show that correlations between closely related instruments break down at millisecond horizons. The breakdown creates mechanical arbitrage and an arms race in speed, and they propose frequent batch auctions as a remedy. Polymarket's taker delay, a short hold on orders that would take liquidity, is a related design response, and it changed during the August sample.

**Prediction markets and crypto timing.** The closest study is OpenMarket (Young, 2026), a synchronized Polymarket–Binance dataset for 15-minute BTC contracts from February to May 2026. On its single collector it reports a 16 ms apparent median lag on the venues' source clocks, with a constant-offset ambiguity of about ±99 ms. An event study on the collector clock gives a median response of 347 ms, and the dataset shows no out-of-sample forecasting edge.

This study differs in the contract (five minutes), the period (August 2026, across a taker-delay change) and the design: placebo control, censoring, dose–response, a detector-free estimator, a second Binance clock and an out-of-sample replication. It shares OpenMarket's caution about clock offsets.

**Statistics.** Response times are right-censored, so the study uses the Kaplan–Meier (1958) product-limit estimator. Shocks cluster in time, so intervals resample whole UTC hours, a block bootstrap in the sense of Künsch (1989).

## 3. Data and clocks

### 3.1 Sources

| Source | Dates (2026) | Content | Timestamps |
| --- | --- | --- | --- |
| Binance spot BTC/USDT aggregate trades, `data.binance.vision` | Aug 8–21 | price, quantity, aggressor side | trade time `T` (µs) |
| Binance USD-M BTCUSDT perpetual aggregate trades | Aug 8–21 | same | trade time `T` (ms) |
| PMData Polymarket BTC 5-minute archive (Hugging Face, pinned release `f846bf0`) | Aug 8–21 | L2 book changes, public prints, Chainlink 60 s TWAP stream | Polymarket event `timestamp` (ms), PMData receipt (µs) |
| Live recording on one laptop in Champaign, Illinois | Dec 10, 21:30–23:30 UTC | Binance `aggTrade` stream and Polymarket market channel | Binance `T` and `E`, Polymarket `timestamp`, laptop wall-clock and monotonic receipt |

For August 14–21 alone, the archive holds 281,570,041 L2 rows, 3,990,790 public prints and 655,800 Chainlink rows ([timestamp audit](timestamp-audit.md)). Raw files stay outside version control, with SHA-256 manifests.

### 3.2 What each timestamp measures

| Stamp | Set by | What it marks | Used here for |
| --- | --- | --- | --- |
| Binance `T` | Binance | trade time of the aggregate trade | shock detection, venue-clock lags |
| Binance `E` | Binance | event time of the stream message (live only) | `E − T` check: median 0 ms, p99 6 ms |
| Polymarket `timestamp` | Polymarket | venue time of a book or trade event, in ms | venue-clock lags |
| PMData `local_timestamp` | archive collector | receipt by the archive's recorder | quality checks only |
| Chainlink observation, validity and receipt times | Chainlink and PMData | report observation, start of validity, collector receipt | strike and fair value |
| Laptop wall-clock and monotonic receipt | this study | arrival of a complete WebSocket message at one laptop | receipt-clock lags |

Missing stages stay missing. Neither venue publishes order-receipt, matching or send times, and no NIC hardware timestamps exist for either feed. The study uses two clock bases throughout:
- **Venue clocks.** Binance `T` and Polymarket's `timestamp`. Lags on this basis are apparent: they include the unknown offset between the venues' clocks.
- **Receipt clock.** One observer's arrival times for both feeds. Receipt minus a venue stamp mixes network delay, software queueing and clock offset, so it is reported as that difference and never as a latency.

### 3.3 Regimes

Polymarket's [changelog](https://docs.polymarket.com/changelog) dates four changes that bear on the samples:

| Date (UTC) | Change | Sample affected |
| --- | --- | --- |
| Aug 7 | Five-minute contracts resolve on a 30-second Chainlink TWAP | replication, Aug 8–13 |
| Aug 14, 00:00 | Resolution moves to a 60-second TWAP | main sample, Aug 14–21 |
| Aug 17, 11:00 | Crypto taker delay cut from 250 ms to 50 ms | splits the main sample |
| Sep 4, 14:00 | Taker delay raised to 150 ms | live run, Dec 10 |

Activity also changed within the main sample. August 19–21 were far more volatile than August 14–18, and those three days produce 6,071 of the 6,570 shocks.

## 4. Methods

All rules below were frozen before the analyses in this paper ran. Items added later are marked exploratory, and the eleven deviations and additions are logged under "Changes after the freeze" in the [analysis plan](analysis-plan.md).

**Shocks.**
- On a 50 ms UTC grid, take the latest Binance aggregate-trade price at each grid point.
- A shock is an absolute log return of at least 1.5 bp over 100 ms, with both grid prices at most 100 ms old. A five-second cooldown follows each shock.
- The *trigger* is the grid time at which the threshold is crossed. Two alternative anchors are also used:
  - the *last trade* feeding the trigger, a median of 10.4 ms earlier;
  - the *onset*, the first trade after the lookback grid point, a median of 79.7 ms before the trigger. The onset is the earliest Binance information inside the detection window.

**Quotes and response.**
- For each contract, take the last quote-bearing row per Polymarket timestamp. A valid quote has both prices strictly inside (0, 1), with the bid below the ask.
- The baseline is the last valid Up midpoint strictly before the trigger.
- A *response* is the first midpoint move of at least one baseline tick in the shock's direction. The tick is the contract's tick size in force, almost always 1¢.
- Observation ends at expiry, at an invalid quote, or after two seconds of quote silence. An outcome cut off before a horizon is censored.
- Direction accuracy uses the first full-tick move in either direction.

**Placebo times.**
- For each shock, draw three times on the same contract's 50 ms grid. Each falls at least 1 s after the open and at least 5 s from any detected shock, carries the shock's sign, and is drawn with a seed per day. The design achieved 2.92 per shock.
- Placebo times are scored with the same code as shocks.
- They do not depend on clock alignment, so every clock scenario is compared with the same placebo rate.

**Primary outcomes.**
1. The excess response by 250 ms: the share of shocks with a response, minus the share of placebo times with one, among events whose 250 ms outcome is known.
2. The Kaplan–Meier median time to response.

**Paths.** For shocks with a complete one-second quote path on both sides, average the signed Binance log-return path and the signed Polymarket midpoint path every 10 ms over ±1 s. Each path is normalized to its value at +1 s, and its time to half of that move is reported.

**Fair value and dose.**
- The Up probability is modeled as the chance that the final 60-second average of BTC exceeds the strike, under Brownian dynamics. Volatility is the realized volatility of one-second Binance returns over the preceding 20 minutes.
- The strike is the Chainlink opening reference, and a basis term maps Binance's USDT price to the oracle's USD level.
- The *dose* is the change in this value across the 100 ms detection window, measured in baseline ticks.

**Speed-of-light bounds.**
- Binance spot is reported to run in AWS Tokyo, and Polymarket's matching in AWS London (Section 9 grades this evidence).
- Great-circle distances in fiber with a refractive index of 1.47 give 9,562 km and 46.89 ms one way from Tokyo to London, and 10,869 km and 53.29 ms from Tokyo to Northern Virginia.
- For each anchor, count the responses arriving within the bound, minus the placebo rate in the same window.

**Hayashi–Yoshida.**
- Binance log trade prices are paired with the Polymarket Up midpoint over all valid quote intervals inside contracts, with intervals up to 2 s long.
- Lags run from −500 to +500 ms in 5 ms steps. A positive lag θ means Binance leads.
- Reported: the peak lag, and the lead–lag ratio (the sum of squared correlations at positive lags over the sum at negative lags).

**Inference.** Resample occupied UTC hours with replacement, keeping shocks and placebo times from the same hour together: 2,000 draws, seed 421, percentile intervals. The live run resamples five-minute contracts instead.

## 5. Results

### 5.1 Quotes follow shocks far above chance

![Figure 1: average signed paths and Kaplan–Meier response curves](analysis/figure1-response.png)

**Figure 1.** Panel A: mean signed move of Binance (blue) and the Polymarket Up midpoint (orange) around 4,760 shocks with complete one-second paths, each normalized to its level at +1 s; grey is Polymarket at placebo times. Panel B: Kaplan–Meier share of shocks with a one-tick response, against placebo times. Bands are pointwise 95% intervals from resampling UTC hours.

| Horizon | Shocks responding | Placebo times responding | Excess, points (95% CI) |
| ---: | ---: | ---: | ---: |
| 50 ms | 24.3% | 4.5% | 19.7 (18.0–21.7) |
| 100 ms | 52.1% | 7.7% | 44.4 (42.1–47.1) |
| **250 ms** | **85.2%** | **15.5%** | **69.7 (67.5–72.1)** |
| 500 ms | 89.8% | 24.7% | 65.1 (62.7–67.9) |
| 1,000 ms | 92.5% | 36.9% | 55.6 (53.5–58.1) |

*Table 1. Response by horizon, August 14–21. At 250 ms, 4,879 shocks and 13,681 placebo times have known outcomes.*

**Coverage.** 4,907 of the 6,570 shocks had a valid baseline quote. Most of the rest (1,656) hit a contract whose touch failed the validity rule at the trigger: a missing side, a price at 0 or 1, or a crossed book. Of the 1,691 shocks without a 250 ms outcome, 1,600 fall in the lowest dose bin of Section 5.3, where fair value is pinned near 0 or 1. Only 28 shocks with a valid baseline were censored before 250 ms.

**Timing.**
- The Kaplan–Meier median is **97 ms** (92–101).
- Placebo times never reach 50% within a second: 36.8% have responded at 1 s.
- The Kaplan–Meier version of the 250 ms excess, which also uses censored events, is 69.4 points (67.2–71.9). This is the number shown in Figure 1B.

**Direction.**
- By 250 ms, the first full-tick move goes the shock's way 96.2% of the time, against 49.6% at placebo times.
- Within 50 ms the split is already 91.0% against 49.8%.

**Contract match.** Keeping only the 987 contracts that also contain placebo times gives an excess of 69.9 points (67.8–72.2) and a median of 96 ms.

**What moves first.** Only 1.5% of first responses share a source millisecond with a public print (placebo: 1.0%). The first visible response is almost always a change in resting quotes, not a trade.

### 5.2 Two clocks, two paths

Figure 1A compares the average paths.
- On the trigger anchor, Binance reaches half of its one-second move 36.9 ms *before* the trigger; it is mostly complete by the time the detector fires. Polymarket reaches half of its move 149.2 ms *after* the trigger. The gap between the two half-move times is **186.1 ms** (178.4–196.4).
- At −100 ms, the start of the detection window, Binance had already covered 12.3% of its eventual move and Polymarket 11.2%. At the trigger the shares were 86.5% and 16.5%. Both series were drifting in the shock's direction before the window opened, which is part of why some Polymarket responses look very early.
- On the onset anchor, the gap is 197.9 ms (189.3–209.0).

### 5.3 The response scales with information

![Appendix figure: dose–response](analysis/appendix-dose-response.png)

**Figure 2.** Response share by 250 ms and median time to response, by the shock's effect on the contract's theoretical value. Intervals resample UTC hours.

| Change in fair value | Shocks (scored at 250 ms) | Response by 250 ms (95% CI) | Median time to response |
| --- | ---: | ---: | ---: |
| < 0.5 tick | 2,017 (417) | 35.3% (28.5–41.9) | 859 ms |
| 0.5–1 tick | 322 (291) | 67.0% (59.6–73.9) | 140 ms |
| 1–2 ticks | 685 (655) | 80.2% (75.5–84.2) | 119 ms |
| 2–4 ticks | 1,458 (1,447) | 92.7% (91.1–94.1) | 87 ms |
| ≥ 4 ticks | 2,070 (2,055) | 94.2% (93.0–95.2) | 82 ms |

*Table 2. Dose–response, August 14–21 (6,552 shocks with a fair value). Shares use shocks whose 250 ms outcome is known; medians are Kaplan–Meier.*

The response share rises, and the lag falls, at every step of the dose. The lowest bin mostly holds contracts whose fair value is pinned near 0 or 1 (its median dose is under 0.0001 tick), and only 417 of its 2,017 shocks have a known 250 ms outcome. Shock size gives the same picture: shocks of at least 2.5 bp (1,147) show an excess of 70.4 points, and shocks of at least 4 bp (261) show 76.0 points.

### 5.4 Regimes (descriptive)

| Cell | Shocks (scored) | Response by 250 ms | Placebo | Excess, points (95% CI) | Median |
| --- | ---: | ---: | ---: | ---: | ---: |
| 250 ms taker delay, Aug 14 to Aug 17 11:00 | 277 (210) | 64.3% | 10.6% | 53.7 (45.9–60.7) | 184 ms |
| 50 ms taker delay, Aug 17 11:00 to Aug 18 | 222 (158) | 91.1% | 14.2% | 76.9 (71.6–83.5) | 76 ms |
| 50 ms taker delay, Aug 19–21 | 6,071 (4,511) | 86.0% | 15.8% | 70.1 (67.8–72.8) | 95 ms |

*Table 3. Taker-delay and volatility cells.*

**Taker delay.** Within the calmer days, quotes responded more often and faster after the taker delay fell from 250 to 50 ms: the median dropped from 184 to 76 ms. The comparison is descriptive, because the periods also differ in activity and other changes may coincide.

**Expiry.** With under 60 seconds left (1,180 shocks, only 211 with a known 250 ms outcome), placebo responses are about twice as common (28.2% against 14.9%), and the excess falls to 55.3 points.

### 5.5 A detector-free estimate

![Appendix figure: Hayashi–Yoshida lead–lag](analysis/appendix-hy-lead-lag.png)

**Figure 3.** Hayashi–Yoshida correlation by lag on venue clocks, August 14–21. A positive lag means the first series leads. Panels A and B divide each curve by its own peak so that shapes compare.

The Hayashi–Yoshida correlation between Binance spot trade prices and the Polymarket Up midpoint covers 1,950,016 midpoint changes over 192 hours.
- It peaks at **θ = +155 ms** (145–160), with a lead–lag ratio of 5.61 (4.72–6.63).
- The peak correlation is small (0.018), as expected at tick level from the Epps effect and bid–ask bounce. Its location is what carries information.
- The two estimators measure different things. The Hayashi–Yoshida peak is the lag of maximum co-movement across *all* price changes, while the event study times the *first* one-tick move after large shocks. Both put Binance first, by roughly 100–190 ms on venue clocks.

### 5.6 Clocks: what offsets and light allow

![Figure 4: clock offsets and the fiber bound](analysis/figure2-clocks.png)

**Figure 4.** Panel A: response by 250 ms when Polymarket's timestamps are shifted by an assumed offset, from −100 to +100 ms; placebo times in grey. Panel B: excess share of responses arriving within the 46.9 ms Tokyo–London fiber time, from two Binance anchors.

**Clock offsets.** If Polymarket's clock ran behind Binance's, its stamps would be early and the measured lags too short; the reverse would make them too long.
- Re-scoring every shock with Polymarket's timestamps shifted from −100 to +100 ms moves the 250 ms response share between 77.8% and 85.6% (Figure 4A).
- The placebo rate does not depend on alignment, so the excess stays above 62 points under every tested offset.
- Offsets change *when* the response appears, not *whether* it exists.
- The Hayashi–Yoshida peak moves one-for-one with any offset.

| Measured from | Shocks within 46.9 ms | Placebo | Excess, points (95% CI) |
| --- | ---: | ---: | ---: |
| Trigger | 21.9% | 4.2% | 17.7 (16.1–19.5) |
| Last trade | 19.9% | 4.4% | 15.5 (13.8–17.2) |
| Onset, the first trade of the move | 12.5% | 3.8% | 8.6 (7.4–9.9) |
| Onset, clean subset (exploratory) | 9.3% | 3.0% | 6.3 (5.1–7.5) |

*Table 4. Responses faster than the Tokyo–London fiber time, on venue clocks.*

**The fiber bound.** Suppose Binance's matching engine is in Tokyo and Polymarket's in London. Then no quote in London can react to a Tokyo trade sooner than 46.9 ms after it in true time, wherever the trader sits.
- Measured from the onset, 8.6 points more shocks than placebo times beat that bound.
- The clean subset removes events with Binance drift in the preceding 500 ms. It was defined after these results were seen, and it lowers the excess to 6.3 points.
- Shifting Polymarket's timestamps 100 ms later still leaves 3.9 points (3.1–4.9) on the onset anchor, and 1.5 points (0.6–2.5) on the clean subset.
- With Northern Virginia in place of London (53.29 ms), the onset excess is 10.2 points.

Three explanations remain, and the August data cannot separate them:
- **Clocks.** The venues' clocks disagree by tens of milliseconds or more.
- **Information.** Quoters react to information that precedes the Binance trades the detector sees: other venues, Binance order-book changes, or the same news.
- **Hosting.** The hosting reports are wrong.

The perpetual does not supply the earlier information: it moves together with spot (Section 6.2).

## 6. Robustness

| Sample | Shocks (scored) | Response by 250 ms | Placebo | Excess, points (95% CI) | Kaplan–Meier median (95% CI) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Main, Aug 14–21, spot | 6,570 (4,879) | 85.2% | 15.5% | 69.7 (67.5–72.1) | 97 ms (92–101) |
| Replication, Aug 8–13, spot | 890 (735) | 64.2% | 10.1% | 54.1 (49.8–58.2) | 191 ms (176–210) |
| Pooled, Aug 8–21, spot | 7,460 (5,614) | 82.5% | 14.8% | 67.7 (65.6–69.7) | 103 ms (99–108) |
| Perpetual shocks, Aug 14–21 | 8,405 (6,167) | 87.0% | 15.1% | 71.8 (70.1–73.6) | 92 ms (89–96) |
| Contract-matched, Aug 14–21 | 6,515 (4,857) | 85.4% | 15.5% | 69.9 (67.8–72.2) | 96 ms (92–100) |

*Table 5. Robustness summary. Scored shocks have a known 250 ms outcome.*

### 6.1 Out-of-sample replication

The frozen pipeline ran unchanged on six days not used before. All six fall under the 250 ms taker delay and the 30-second TWAP.
- The result holds: an excess of 54.1 points and a median of 191 ms.
- These numbers sit close to the main sample's own 250 ms cell (53.7 points, 184 ms). This suggests the main sample's faster response belongs to the 50 ms period rather than to chance.
- By 500 ms, the replication's excess is 74.1 points: responses there are slower, but no rarer.

### 6.2 The perpetual as a second Binance clock

The perpetual's prints bounce between bid and ask during fast moves. Its detector therefore uses a side-based midpoint, the average of the last buyer-initiated and last seller-initiated prints. This is a logged deviation.
- **Response.** Polymarket responds to perpetual shocks as strongly as to spot shocks: an excess of 71.8 points and a median of 92 ms.
- **Matched pairs.** Among 2,729 pairs of same-sign spot and perpetual shocks within ±500 ms of each other, the perpetual's move starts first in 57% of pairs, by a median of only 1.2 ms (interquartile range −21.8 to +27.4 ms).
- **Perpetual against spot.** The Hayashi–Yoshida peak is −15 ms (−25 to +10), with a lead–lag ratio of 0.88 (0.74–1.12). At this resolution, neither Binance market leads the other.
- **Joint shocks.** Shocks seen on both markets get the most responses (88.7%), against 82.8% for spot-only and 85.8% for perpetual-only shocks.
- **Against Polymarket.** On trade prices, the perpetual's Hayashi–Yoshida peak is +145 ms (145–175), next to spot's +155 ms.

![Appendix figure: Polymarket response to perpetual shocks](perp/analysis/figure1-response.png)

**Figure 5.** Figure 1 repeated with shocks detected on the Binance perpetual. Fair value always comes from Binance spot.

### 6.3 Other checks

- **Quiet placebo times.** Requiring a Binance 100 ms return under 0.5 bp selects *active* periods, because both grid prices must be fresh. These times respond more often (19.7% by 250 ms), and the excess over them is still 65.5 points.
- **Book agreement.** Requiring the rebuilt order book to agree with the published top of book changes the 250 ms share from 85.20% to 85.23% ([August report](august-event-study.md)).

## 7. One observer in December

![Appendix figure: live recording](live/appendix-live-run.png)

**Figure 6.** Live recording on one laptop, December 10, 21:30–23:30 UTC. Panel A: receipt time minus each venue's own stamp. Panel B: Kaplan–Meier response curves on venue clocks (solid) and the laptop's receipt clock (dashed), with August 14–21 for reference.

To see the same events on an observer's clock, both public feeds were recorded on one laptop in Champaign, Illinois.
- **Window.** Two hours on December 10, 21:30–23:30 UTC, covering 24 complete contracts under a 150 ms taker delay. The laptop slept after that, and the later data are excluded.
- **Receipt clock.** One monotonic clock, anchored to UTC at the first message. sntp measured the laptop clock's offset from UTC as +2 ms ± 26 ms before the run and −1 ms ± 27 ms at its end. Over the window, the monotonic clock drifted 14 ms against the NTP-disciplined wall clock.

**Delivery (Figure 6A).** Receipt minus a venue stamp mixes network delay, queueing and clock offsets, so the numbers below are not latencies.
- **Binance.** Trades arrived a median 59 ms after their trade time (p95 114 ms). Its median stayed between 55.5 and 65.1 ms in every five-minute contract.
- **Polymarket.** Messages arrived a median 52 ms after their timestamps, but with a long tail: p75 124 ms, p95 1.3 s, p99 3.2 s. The late arrivals came in bursts:
  - in five of the 24 contracts, 12–24% of rows arrived more than a second late; in seven, under 1% did;
  - Binance stayed steady through the same minutes, so the laptop as a whole did not stall.
  - The run cannot say whether the delays arose at Polymarket, on the network, or in the recorder's own Polymarket connection.
- **Geography.** The smallest differences are 53.6 ms for Binance and 36.6 ms for Polymarket. Each sits only a few milliseconds above the great-circle fiber time from the reported venue location: 50.3 ms from Tokyo and 32.0 ms from London.
  - Real routes are longer than great circles. So these minimums fit the reported locations only if the routes are nearly direct, or if the laptop's clock ran several milliseconds behind the venues' clocks.
  - Both are possible within the sntp uncertainty.

| Clock basis | Eligible shocks | Response by 250 ms | Placebo | Excess, points (95% CI) | By 1 s, shocks against placebo | Median (95% CI) | Hayashi–Yoshida peak (95% CI) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Venue clocks | 167 of 214 | 27.7% | 6.8% | 20.9 (13.2–27.9) | 78.9% against 19.4% | 413 ms (327–472) | +185 ms (160–440) |
| Laptop receipt clock | 163 of 212 | 22.7% | 10.8% | 11.9 (3.9–23.9) | 74.2% against 25.9% | 486 ms (399–588) | +410 ms (225–500) |

*Table 6. Live response on two clock bases. Eligible shocks have a valid baseline quote; one venue-clock shock is censored before 250 ms. Intervals resample five-minute contracts.*

**Response (Figure 6B, Table 6).**
- **Venue clocks.** Quotes still followed shocks far above chance, but slowly. The median of 413 ms is about four times August's.
- **Receipt clock.** The median was 486 ms.
- **Matched shocks.** Of the 214 venue-clock shocks, 167 matched a receipt-clock shock of the same sign within ±500 ms. In the median, the receipt-clock trigger came one 50 ms grid step after the venue-clock trigger, in line with the Binance receipt delay.
- **Lag difference.** For the 93 matched shocks with a response on both bases, the receipt-clock lag exceeded the venue-clock lag by a median of only 1.8 ms, with a wide spread (interquartile range −9.0 to +57.1 ms). This is consistent with Polymarket's bursty delivery.

**Why slower?** One evening cannot say. Several things differ from August, and any of them could matter:
- the taker delay (150 ms);
- the hour (US evening);
- the market's participants;
- the contracts' moneyness.

The recorder did not capture the Chainlink stream, so no dose can be computed. The December venue-clock median is closer to OpenMarket's 347 ms collector-clock median (February to May) than to the August numbers. This raises the possibility that the August days after the taker-delay cut were fast rather than typical.

## 8. Limitations

- **Apparent lags.** Every venue-clock lag includes the unknown offset between Binance's and Polymarket's clocks. The offset scenarios show sensitivity; they do not calibrate the offset.
- **Stamping stages.** Binance's `T` is a trade time, while Polymarket's `timestamp` marks an unspecified stage of its own processing. Even with perfect clocks, their difference is not a one-way delay.
- **Hosting evidence is indirect.** It rests on endpoint response times and documentation, not on matching-engine locations (Section 9).
- **Scope.**
  - The study covers one contract family, two weeks of August and two hours of December.
  - Three volatile days dominate the main sample.
  - The taker-delay change coincides with other differences, so the regime cells are descriptive.
- **Placebo design.**
  - Placebo times come from the calmer stretches of busy contracts: 2.92 per shock instead of 3.
  - The quiet placebo times show that base rates rise with activity, so the excess may overstate the share of responses caused by the shock itself, especially in the shortest windows.
- **Fair value.**
  - The dose uses a Brownian approximation and assumes the 60-second TWAP.
  - Contracts on August 8–13 settled on a 30-second TWAP, so replication doses are approximate.
  - The primary outcomes do not use fair value.
- **Archive coverage.** The two-second silence rule ends observation, but shorter capture gaps in PMData would go unnoticed.
- **Perpetual detector.** It uses a side-based midpoint because of bid–ask bounce. That midpoint can be stale: on August 20, the older of its two prints had a median age of 82 ms (p90 477 ms), which blurs timing at the scale of tens of milliseconds.
- **Live run.**
  - Timestamps came from user-space Python after each complete WebSocket message.
  - Other analyses ran on the same laptop during part of the run.
  - The sntp uncertainty is about ±26 ms, and the monotonic clock drifted 14 ms.
  - It covers one location and two hours.
- **Observation only.** The study never sees who quotes, and it sent no orders.

## 9. The professor's questions

| Question (paraphrased) | Evidence in this study | Status |
| --- | --- | --- |
| **Where are the systems hosted?** | **Third-party.** CCXT's July 2026 latency map: Binance's public order-book endpoint answers fastest from Tokyo (8 ms to first byte), Polymarket's from London (17 ms, against 32 ms from Frankfurt and 87 ms from New York). Polymarket's NEX documentation recommends AWS PrivateLink in London, "in the same zone as NEX". **Archive.** In the audited August 20 contract, PMData's receipt time minus Polymarket's timestamp has a median of 5.5 ms, which fits a collector close to Polymarket's publisher if the two clocks agree. **Live.** The minimum receipt differences sit just above the fiber times from Tokyo and London (Section 7). | Reported, not confirmed for the matching engines. Used only to set speed-of-light scenarios. |
| **Who sets the BTC reference, and when is it official?** | Chainlink BTC/USD, as a 60-second TWAP since August 14 (30 seconds from August 7). In the archive, observation timestamps fall on whole seconds, and on August 20 PMData received each report a median 1.400 s after observation (p95 2.018 s). Node identities, locations and quorum times are not in the archive. | Documented to the archive's limits. Chainlink sets the strike and fair value; it is not used as a clock. |
| **List every timestamp from both venues.** | Section 3.2 and the [timestamp audit](timestamp-audit.md): Binance `T` (and `E` live); Polymarket `timestamp`; PMData receipt; Chainlink observation, validity and receipt times; the laptop's wall-clock and monotonic receipt. Order-receipt, matching, send and NIC times are not available. | Complete for the available fields. |
| **A receipt time belongs to one observer.** | The live recorder scores the same events on venue and receipt clocks, matches shocks across the two, and measures each feed's receipt delay (Section 7). | One two-hour run in Champaign. A second recorder elsewhere is the next step. |
| **Use the prior IE 421 work on AWS, PTP and hardware timestamps.** | AWS's enhanced Time Sync Service gives supported Linux EC2 instances a local PTP hardware clock with microsecond-level accuracy, and its ClockBound daemon reports error bounds. A prior IE 421 project built a distributed recorder for crypto exchange feeds with nanosecond-accuracy timestamping. Recorders near Tokyo and London on such clocks would put both feeds on one bounded timebase at each site. | Not run: no cloud deployment within the project's scope. Proposed as the validation design. |

## 10. Conclusion

On the venues' own clocks, Polymarket's five-minute Bitcoin quotes follow Binance shocks quickly, in the shock's direction, and in proportion to the information the shocks carry. The response is about 70 points above chance within 250 ms, with a median near 100 ms and a Hayashi–Yoshida peak near 150 ms. The finding replicates out of sample and when the perpetual supplies the trigger.

What the study does not show is a precise one-way delay:
- the lags shift with any offset between the venues' clocks;
- a meaningful share of responses arrive faster than light could carry a Tokyo trade to London;
- a December observer saw slower responses, and feed-specific delivery delays of its own.

The step that would turn apparent lags into measured ones is a pair of recorders, one near each venue, with PTP-disciplined clocks and stated error bounds.

## References

Budish, E., Cramton, P., & Shim, J. (2015). The high-frequency trading arms race: Frequent batch auctions as a market design response. *The Quarterly Journal of Economics, 130*(4), 1547–1621. https://doi.org/10.1093/qje/qjv027

Epps, T. W. (1979). Comovements in stock prices in the very short run. *Journal of the American Statistical Association, 74*(366a), 291–298. https://doi.org/10.1080/01621459.1979.10482508

Hayashi, T., & Yoshida, N. (2005). On covariance estimation of non-synchronously observed diffusion processes. *Bernoulli, 11*(2), 359–379. https://doi.org/10.3150/bj/1116340299

Hoffmann, M., Rosenbaum, M., & Yoshida, N. (2013). Estimation of the lead-lag parameter from non-synchronous data. *Bernoulli, 19*(2), 426–461. https://doi.org/10.3150/11-BEJ407

Huth, N., & Abergel, F. (2014). High frequency lead/lag relationships — Empirical facts. *Journal of Empirical Finance, 26*, 41–58. https://doi.org/10.1016/j.jempfin.2014.01.003

Kaplan, E. L., & Meier, P. (1958). Nonparametric estimation from incomplete observations. *Journal of the American Statistical Association, 53*(282), 457–481. https://doi.org/10.1080/01621459.1958.10501452

Künsch, H. R. (1989). The jackknife and the bootstrap for general stationary observations. *The Annals of Statistics, 17*(3), 1217–1241. https://doi.org/10.1214/aos/1176347265

Young, G. (2026). OpenMarket: A synchronized Polymarket-Binance dataset for high-frequency prediction-market research. arXiv:2607.26245. https://arxiv.org/abs/2607.26245

**Data and documentation**

- Binance public data, spot and USD-M aggregate trades: https://data.binance.vision · schema: https://github.com/binance/binance-public-data
- Binance WebSocket streams: https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/ws-streams/
- PMData, Polymarket BTC 5-minute order-book tick data (release `f846bf0`): https://huggingface.co/datasets/mileswangs/polymarket-btc-updown-5m-orderbook-tick-data
- Polymarket changelog: https://docs.polymarket.com/changelog · NEX overview: https://docs.polymarket.com/nex/overview
- CCXT, "How far is your exchange?" (July 16, 2026): https://docs.ccxt.com/blog/how-far-is-your-exchange
- Amazon EC2 User Guide, Amazon Time Sync Service: https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configure-ec2-ntp.html
- Levinson, J., & Ridoux, J. (2023, November 16). "It's About Time: Microsecond-Accurate Clocks on Amazon EC2 Instances." AWS Compute Blog: https://aws.amazon.com/blogs/compute/its-about-time-microsecond-accurate-clocks-on-amazon-ec2-instances/
- Prior IE 421 distributed recorder: https://github.com/dCal10/Distributed-Real-Time-Crypto-Exchange-Recording-with-Nanosecond-Accuracy-Timestamping/blob/main/docs/final_report.md

## Appendix A. Reproducibility

Everything runs from the project root, in the project's Python 3.11 virtual environment. Raw data go to `data/local/`, which is not under version control. The bootstrap uses seed 421 and 2,000 draws, and placebo draws are seeded by date, so rerunning these commands on the same inputs reproduces the August numbers exactly. The live numbers also need the local recording, which stays in `data/local/`. Re-scoring the stored quote windows reproduced every stored shock and placebo outcome: 52,044 comparisons for August 14–21 and 7,120 for August 8–13.

| Output | Contents |
| --- | --- |
| `event-study-summary.json`, `events.csv.gz`, `placebo.csv.gz` | Main event study: every shock and placebo time with its outcome |
| `analysis/rigor-summary.json` | Placebo contrasts, Kaplan–Meier, paths, dose, regimes, clock offsets, speed of light |
| `analysis/hy-summary.json` | Hayashi–Yoshida curves and peaks for four pairs |
| `replication-aug08-13/`, `pooled-aug08-21/` | Replication and pooled analyses |
| `perp/`, `perp/perp-vs-spot.json` | Perpetual event study and matched timing |
| `live/live-summary.json` | Live recording on both clock bases, with per-contract delivery |
| `analysis-plan.md` | Pre-specified design and the logged changes after the freeze |
| `timestamp-audit.md`, `august-event-study.md` | Technical appendices: field audit and the original pooled report |

The commands below rebuild every output from the raw archives. The tests run with `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests`.

```bash
# Data: PMData pinned at f846bf0, Binance archives verified against their checksums
.venv/bin/python tools/fetch_speed_bump_data.py --start 2026-08-08 --end 2026-08-13
.venv/bin/python tools/fetch_speed_bump_data.py --start 2026-08-14 --end 2026-08-21
.venv/bin/python tools/fetch_speed_bump_data.py --start 2026-08-08 --end 2026-08-21 --perp

# Event studies: main sample, replication, perpetual
.venv/bin/python -m tools.speed_bump.lead_lag --workers 2
.venv/bin/python -m tools.speed_bump.lead_lag --first 2026-08-08 --last 2026-08-13 \
    --out reports/btc-lead-lag/replication-aug08-13
.venv/bin/python -m tools.speed_bump.lead_lag --venue um --out reports/btc-lead-lag/perp

# Placebo contrasts, Kaplan–Meier, paths, dose, regimes, speed of light
.venv/bin/python -m tools.speed_bump.lead_lag_rigor
.venv/bin/python -m tools.speed_bump.lead_lag_rigor --runs spot-2026-08-08_2026-08-13 \
    --out reports/btc-lead-lag/replication-aug08-13/analysis
.venv/bin/python -m tools.speed_bump.lead_lag_rigor --runs spot-2026-08-14_2026-08-21 \
    spot-2026-08-08_2026-08-13 --out reports/btc-lead-lag/pooled-aug08-21
.venv/bin/python -m tools.speed_bump.lead_lag_rigor --runs um-2026-08-14_2026-08-21 \
    --out reports/btc-lead-lag/perp/analysis

# Hayashi–Yoshida, perpetual against spot, live recording, this PDF
.venv/bin/python -m tools.speed_bump.hy_lead_lag
.venv/bin/python -m tools.speed_bump.perp_compare
.venv/bin/python -m tools.speed_bump.live_recorder --minutes 180
.venv/bin/python -m tools.speed_bump.live_analysis
.venv/bin/python -m tools.speed_bump.render_paper
```
