# Challenge tests for Signal & Delay

**Recorded December 18, 2026 UTC, before running this additional set of tests.** This addendum does not replace the original plan (project file `analysis-plan.md`) or the first extension (project file `extension-design.md`). The original paper, both August samples, October comparison, December 10 observer fits, clock sweeps, missingness bounds, simulator and delivery perturbations were already known. Treat these checks as exploratory. In particular the August data cannot be turned back into untouched holdouts.

**Retired data, added December 20, 2026 UTC.** On December 19 at 20:00 UTC Simon limited the study to PMData for August 8–21 and a public recording of October 17 to November 8. The December 10 laptop recording and the October 25 Kalshi Eye files are out of the paper, the site and `evidence/`. Entries below that use them stay as a record of what was run. Their code, results and notes as they stood are in `data/local/retired/2026-12-19/`, a local folder that Git ignores. The December 10 paper keeps its own live recording.

## Primary claim

BTC shocks mark unusual repricing in five-minute Up quotes. Absolute delay is only partially identified. A second question concerns the forecasting value of BTC already received on one machine. The units of success differ. A statement about the sign of a measured conditional response does not establish the direction of causation, and exposure to another market is not evidence of an executable opportunity.

## Falsification rules fixed for this round

- Main test statistic is an excess hit rate in percentage points at 250 ms. Use the August 14–21 spot detector at 1.5 bp, then the August 8–13 and perpetual comparisons. Jointly resample occupied UTC hours, seed 421, 2,000 draws. Report denominators. The proposed screening rule passes only when the absolute point estimate is below 5 percentage points **and** the two-sided pointwise 95% interval contains zero. Also show whether the entire interval lies inside ±5 points. These are distinct criteria. Report negative results. No window may be substituted for a failing test.
- Compare signed one-tick hits in the earlier interval [−500, −250] ms and windows anchored at −10 s and +10 s with equally displaced original controls. Retain the same sign and contract. Clip at contract boundaries and treat unresolved observations as missing. No post hoc removal of another shock near a shifted anchor. Time shifts can pick up serial correlation or overlap with unrelated events.
- Run the reverse detector on the 50 ms grid. An Up midpoint change of at least 1¢ over 100 ms with endpoints no older than 100 ms starts a five-second cooldown. Test a signed 1.5 bp Binance trade-price follow-through by 250 ms against same-contract placebo times away from reverse triggers, using a BTC baseline strictly before the detector. Report both spot periods and the perpetual comparator. The reverse direction tests asymmetry. A common driver can produce a genuine reverse association, so it is not a guaranteed null.
- For the four main challenges, show a simultaneous band in addition to the pointwise screen. A failed negative control weakens a timing interpretation. It cannot be repaired by widening the declared tolerance post hoc.

## Specification curve

Use three archival samples (spot main, earlier spot and main USD-M perpetual), thresholds 1.0, 1.5 and 2.0 bp over 100 ms, shifts from −100 through +100 ms by 10 ms, horizons 100, 250 and 500 ms, published touch or a reconstructed-book agreement requirement, and regular or quiet controls (absolute BTC move below 0.5 bp). This gives 2,268 dependent cells. Re-detect signals and draw seeded controls at each threshold. Use the actual tick at each shifted baseline, preserve any unresolved rows, and keep the unshifted control rate as in the original frozen protocol. Show a second version that shifts controls too. Verify the overlapping cells against the original tables. Do not count the fraction positive as a probability of replication.

Use the same threshold and horizon grid separately on the December 10 raw venue and monotonic receipt clocks. Do not manufacture a second independent reconstruction from live snapshots. Use the available published touch. Check a raw-receipt quality screen without backdating messages. Report affected denominators and whether the sign changes.

## Additional probes

- On real recorded background paths, plant an aligned move at known lags including zero and reverse. Compare the measured response to the paired untreated path using identical support. Estimate early hits, missed injections, and recovery within a 25 ms margin. A second version changes the relative stamp while leaving the latent path fixed. A directional prior can cause a false early hit or hide an aligned injected move.
- Separate event ordering from identification. For fixed messages, compute whether the PM quote is certainly later, certainly earlier, or unresolved under an assumed clock interval. For events with observed responses show cumulative timing bounds from earliest and latest feasible endpoints. Keep unresolved censoring distinct from uncertainty in the same identified messages. No receipt distribution is deconvolved as if its absolute delay were known.
- Assess the 184 to 76 ms comparison for composition, endpoint definition and dependence on a stable offset. Report the changes in settings and contemporaneous market conditions. No causal treatment claim without credible assignment and continuity.
- Reconcile clock diagnostics against the archived CSV and the later Parquet release independently. Distinguish shared floor movement from proven receiver drift. A server time probe bounds the responding server relative to the client only if its timestamp is fresh and generated between request and response, with rounding accounted for. It cannot certify the matching engine's clock.

## Prospective receiver check

If a new recording is made, freeze the December 10 feature set, scaling, ridge strength 0.01, strict receipt cutoffs, and 250 ms loss definitions before opening the test data. Fit on all 24 older contracts once. Report **both** mean squared and mean absolute errors, relative to own-history and no-change forecasts, on every eligible new decision. Do not tune on the new data. Also test the fixed three-class probability model with and without BTC. Show counts, downtime, quality exclusions, spread, serial dependence and clock probes. Require at least eight complete contracts for the contract bootstrap. Treat a shorter capture as a field check. Neither a single fresh session nor any of the other tests establishes profitable execution.

## Implementation details fixed before scoring

Reverse tests use the corresponding Binance reference prices (raw spot aggregate trades or the perpetual side-based midpoint). Use a strictly prior within-contract baseline and the same two-second silence rule. Include same-stamp hits and the endpoint. In December use the already detected receipt times. As a sensitivity check, require the last PM frame strictly before the trigger and both BTC detector inputs to be within 100 ms of their feed’s recent first-percentile receipt-minus-venue value. Require 20 prior observations over the preceding complete 60 seconds or available shorter history. A rejected observation is removed from both numerator and denominator. All later response messages stay in their original receipt order. The filtered sample may differ in market activity.

The user chose the existing recordings. The optional collector and field protocol are prospective only. No new live run is part of these estimates.

## December 18, 2026, 21:49 UTC · Follow-up to Claude Code’s review

These checks follow inspection of the original challenge results. They do not change the four screens. All extensions here are exploratory and are recorded before scoring them.

- **X1.** At 1.5 bp on each August reference, measure signed log returns on the 50 ms grid from −1,000 to −250 ms. Both endpoint ages must be ≤100 ms. Separate flat (absolute move <0.5 bp), aligned, opposite and unavailable shocks. For each, compare its own inherited control set at −500 and at 0 ms, both with a 250 ms horizon. Also match each control on its own return category to test sensitivity to selecting the prior trend. Report unmatched controls and sparse cells. A net flat return does not exclude intrawindow activity. The trend window overlaps the pretest. This is a diagnosis, without causal interpretation.
- **X2.** Show both original screens and risk ratios. Use paired resampling of UTC hours, 2,000 draws, seed 421. A 95% band inside ±5 points is a practical tolerance check. Excluding zero is evidence against the point null even for a small association.
- **X3.** Count same-sign neighbours within 2 s of each ±10 s shifted anchor, excluding the event itself. Then retain only shocks without another same-sign shock within ±20 s and their originally assigned controls. Use the whole source sample, including date boundaries, with contract-clipped response windows. Show the isolated and original results together.
- **X4.** Reproduce the Kaplan–Meier change in source-stamped response around 11:00 UTC August 17, both on the historical calm-day sample and with ±24 hours. Standardize on overlapping strata of remaining lifetime, absolute shock size and prior Up midpoint. Show support, uncertainty, and placebo changes at 11:00 on other dates in the full spot archive, marking incompletely observed windows. Do not infer a causal effect.
- **X6–X7.** Use the exact seven low-throughput stretches and the two clock episodes in Claude’s PMData summary, counting inclusive final minutes. Intersect [trigger, trigger + 1 s] with each episode on nominal UTC stamps. Exclude affected shocks, their linked controls and affected controls. Rerun 250 ms excess, response median and matched endpoint contrasts, including the left-side history used for the latter. Distinguish the three broader spans from the seven runs. Audit receipt-dependent calculations and compare tie ordering. Treat low counts as possible degradation. No data repair or backfill.

### December 18, 21:50 UTC · Review of the pretest

Claude Code suggested a within-minute timestamp shuffle to distinguish synchronized activity from a broad co-movement. After seeing X1–X3, use a stronger-preservation variant. Hold the detected signs, shock–control assignments and actual book fixed. Rotate every anchor in a UTC minute by the same random multiple of 50 ms modulo that minute. Preserve the circular spacing, as individual timestamp scrambling would manufacture new BTC returns. Include the identity shift and all 1,200 offsets. Evaluate the original tick rule by 250 ms at each shifted time, including updated tick, baseline, censoring and expiry. Draw 1,999 independent sets of minute offsets with seed 421. Report actual minus shuffled hit rates for the real anchors, the rotated shock-minus-control contrast, its central 95% reference range and the plus-one upper-tail fraction. Match the zero rotation to every original label. This is a timing diagnostic. A randomization p-value would require phase exchangeability within minutes, which trends and contract expiry can violate.

### December 18, 21:52 UTC · Rotation sensitivity

The standard rotation gave a main mean contrast of 1.51 points against 69.68 observed. Claude raised clock-boundary dependence. Recut each contract into 30, 60, 60, 60, 60 and 30 second intervals, keeping the same seed and draw count. Compare the results without extending past contract edges. Only a sampled upper-tail fraction is reported. Neither circular stationarity nor phase exchangeability is established.

### December 18, 22:36 UTC · X9 and X10, recorded by Claude before scoring

Codex reached its usage limit at 22:01 UTC. Simon asked Claude to keep the work moving, so Claude records these two extensions before computing either. Both are exploratory sensitivity checks. Neither changes the four screens or any earlier addendum.

- **X10.** X1 could not classify 4,461 of 6,570 main shocks, because an endpoint print was more than 100 ms old. Reclassify every shock with the same −1,000 to −250 ms window, 0.5 bp flat threshold, inherited controls, pre and post windows, matched variant and hour resampling (2,000 draws, seed 421). Change only the reference print used at each endpoint:
  - (a) the last print at or before the endpoint, whatever its age. A window without a new print counts as flat;
  - (b) as (a), with both ages at most 1,000 ms;
  - (c) for the two spot samples, the USD-M perpetual's side-based midpoint at or before each endpoint, with X1's 100 ms age limit and, separately, with no age limit.

  Report every class and how many X1-unavailable shocks each variant moves into each class. Reading, fixed now: if the flat class's pretest interval contains zero, prior movement in that reference covers the pre-trigger association for the classified shocks. If it excludes zero, prior movement in that reference does not explain it, and other venues, the clock alignment or Polymarket moving first remain possible. Variant (c) asks whether the perpetual's prior move accounts for what spot prints miss. None of these readings is causal.
- **X9.** Add C4's second-level spans to X6, keeping every X6 result. Build each span from `reports/timebase/pmdata-aug2026/edges.json` as the union of a low stretch and the interval from the last Polymarket trade before it to the first trade after it, rounded outward to whole seconds. Merge spans less than five minutes apart, matching X6's bridging, and keep the two clock episodes unchanged. Rerun the hit, median and matched results with these spans, with and without the clock episodes. Intersect [trigger − 1 s, trigger + 1 s] instead of [trigger, trigger + 1 s] for the hit and median reruns, and also rerun X6's minute spans with that window. The matched contrasts keep their −801 to +1,050 ms support. Describe the stretches as Polymarket order flow nearly stopping while the collector stayed connected, not as capture loss.

### December 18, 22:50 UTC · C6, recorded by Claude before scoring

X10 left a residual: against controls that were also flat, flat main shocks show +3.63 points. Classified on fresh perpetual quotes instead, the residual is +0.29. C6 asks whether it vanishes when neither Binance reference moved.
- **Design.** For the two spot samples, combine X10's any-age classes on spot prints and on the perpetual's side-based midpoint:
  - flat when both are flat;
  - aligned when at least one is aligned and neither is opposite;
  - opposite when at least one is opposite and neither is aligned;
  - otherwise, when the two references disagree, unavailable.
- **Unchanged from X10:** windows, controls, the matched variant and resampling (2,000 hour draws, seed 421).
- **Reading, fixed now.**
  - If the matched pretest interval for jointly flat shocks contains zero, movement visible on at least one Binance reference covers the residual.
  - If it excludes zero, a residual remains that neither reference explains: another venue, the clock alignment or Polymarket moving first.
  - Neither reading is causal.

### December 19, 03:04 UTC · X14, recorded before scoring

Claude's C6 residual of +1.55 percentage points in the main sample compares pooled hit rates. Each real shock can have zero to three scored controls. A shock can contribute to the real rate even when all its qualifying controls lack a known outcome, and vice versa.

Hold the original detector, signs, regular controls, source clocks and both C6 net returns fixed. Require both references to be flat (absolute log return below 0.5 bp from −1,000 to −250 ms, last observed value at any age). Score the −500 to −250 ms and 0 to +250 ms hit windows on exactly the same shocks and controls. Keep a shock only if its two labels and those of at least one qualifying control are known. Compute the mean control hit within each set, give every shock one vote and resample occupied UTC hours 2,000 times with seed 421. Report the before, after and after-minus-before estimates together, their pointwise 95% intervals and every leave-one-date-out estimate in both spot samples.

Treat an interval crossing zero as inconclusive. A positive pretest still counts against a simple timing interpretation. If it weakens, compare the pooled result on the same complete sets to separate attrition from weighting. This is an exploratory check selected after seeing C6. Its timing windows overlap the trend definition and cannot establish causation. The December 18 screens stay frozen.

### December 19, 03:06 UTC · X14 sensitivity after the first paired results

After seeing the main pretest's lower endpoint of +0.038 pp, Claude Code suggested removing the five largest shocks. Instead, bound the effect of omitting any five completed sets on each point estimate by sorting the individual contrasts. Keep the initial matched sets fixed. This includes the five largest moves. Recompute the pointwise intervals by resampling occupied four-hour blocks and UTC dates. Six or eight dates give a coarse diagnostic. The original hour intervals remain visible.

Separately check the trade-print pairing rule over the same four days used in the timebase analysis. Report duplicate use of candidate reductions, mutual uniqueness and ±5 s time displacement. Equal prices and sizes cannot establish fill identity even with no competing candidates.

### December 19, 03:15 UTC · Clock calibration under a wrong route assumption

Claude's five-seed clock validation found failures during clock steps. For an exploratory stress test, use the default two-hour synthetic feeds for seeds 0–4. Increase the synthetic Binance processing time by 0, 20, 25, 28, 30, 35 and 40 ms. Keep the assumed fast-path cap unchanged. Refit the minute model. For correctly stamped Binance messages outside estimated step windows, count missed event intervals (1 µs numerical tolerance), empty intervals and the largest miss. Report pooled counts and each seed. The simulation asks whether a violated upper cap is self-diagnosing. The simulated crossing is conditional on the chosen route and does not calibrate the recorded links.

**Follow-up, 03:16 UTC.** The original cap fails silently in the simulation near +30 ms. As a positive control, repeat each fit on those same synthetic messages after increasing the assumed processing allowance by exactly the planted extra delay. This oracle knows the intervention. A real analyst does not. Keep all other rules fixed.

### December 19, 08:25 UTC · Auditing a clock without knowing the event time

Claude's C10 review found an observable within Binance messages, the event stamp minus the trade stamp. It also suggested that three consecutive high minutes might reject a stable feed. We have already seen the historical samples and the original five calibration seeds. Treat these diagnostics as exploratory.

1. **Contradiction.** Use distinct (receipt, stamp) pairs from completed receipt minutes, at least 20 per feed. In each minute apply the physical minimum to all messages and the assumed fast-route cap to the lower empirical first percentile. Intersect the implied relative clock ranges in time order, assuming one relative offset. Record the first contradiction, any minute that fails alone, and the range when valid. Repeat with ±1 ms per stamp and the original route alternatives. A failure rejects the joint assumptions. It does not identify a culprit.
2. **Warning.** Freeze the median of the first 15 completed minute differences in receipt-minus-stamp first percentiles. Require three consecutive subsequent differences more than 5 ms from that baseline on the same side. Reset a streak on an unsupported minute and report abstentions separately. Use only arrivals available by each verdict. Report sensitivity at 2 and 10 ms too. Keep the history fixed even after an alert.
3. **December replay.** Use the 120 complete minutes, laptop monotonic receipts, and repeat the unchanged diagnostic on wall-clock receipts. Compare October Bitstamp and Kalshi CSVs on their own recorder for relative change only. Split October into non-overlapping two-hour recordings. No silent recentering within a recording. Count observed warnings, never label real warnings false without independent truth.
4. **Counterfactuals.** Delay Binance receipts after minute 60, rebucket and preserve queue order. Include a two-minute pulse, ramp, both feeds delayed and a persistent offset present at startup. Contrast with an advance of the clock behind Binance stamps in the opposite sign convention (an earlier stamp raises the observed gap). Compare the conditional effect of a known 30 ms change with 0, 2, 5, 10, 60, 120 and 150 ms. An exact constant shift of latent events, delay and venue clock can leave every observation identical. This sets a hard limit on detection.
5. **Alarm budget.** Use 300 new independent two-hour synthetic runs (seeds 100–399) with the simulator’s default bursts, step and bad stamps. No added persistent delay is the null. Test a warning budget of 1% per run. Report a one-sided 95% exact binomial upper limit, treating whole simulated runs as units. Replay an extra 30 ms on the same seeds from startup and after the first hour. Score the fraction warned within five minutes of onset, prior alarms and time to warning. A transient or timestamp error under the null can be real trouble yet still count as a false alarm for the persistent-delay target.
6. **Independent evidence.** Keep the three-minute E minus T rule from C10, with the known location and transfer limits. Vary independent offset bracket widths without reading true time in the rejection rule. Compare the original exclusion with the retrospective step guards separately, holding the underlying fit fixed.

### December 19, 08:29 UTC · Follow-up after the first monitor run

All 300 null simulations triggered the raw contradiction check. Some minutes were unsupported. Separate complete warmups from abstentions for the alert budget. As a sensitivity, generate a second family with the corruption rate set to zero from the outset, keeping clock steps, bursts and variable delay. Check the +30 ms shift again at minute 80 to separate it from the simulator's clock step. Use the same seed range. Inspect the four-minute December excursion by component and with alternative percentiles. These checks were chosen after observing the alert.

Here ±1 ms means a per-message bound on the measured receipt-minus-stamp **gap** on each stream. If both timestamps can each err by 1 ms independently, also report ±2 ms per gap.

**Second sensitivity, 08:31 UTC.** A review found that October warnings depend on the baseline reset schedule. Compare the original two-hour blocks with one uninterrupted same-day baseline. Separate the direction of each simulated warning, the first single-feed and first joint contradiction, and repeat the unchanged simulation without either corrupted stamps or congestion bursts. This last variant follows the 194/300 conflicts when only corruption was removed. Keep all original denominators and thresholds.

**Overlap test, 08:32 UTC.** The 22:45 title has an elevated floor while adjacent titles are present. Check same-receipt-second contrasts between incoming and outgoing price-change messages at every eligible transition. Require 20 pairs on each side and test balancing counts. Following Claude Code’s suggestion, compare a synthetic delay on one contract throughout its life with a delay shared by both titles for four minutes. A high pooled floor can reflect the changing mix of contracts. Do not label the historical warning a false positive without external evidence.

**Downstream sensitivity, 08:38 UTC.** The elevated 22:45 contract was identified from the receiver timing audit. Reproduce the original frozen forecast scores, then omit that five-minute contract from scoring. Report matched MSE and MAE with and without it and compare with leaving out each test contract. Keep training histories and all decisions unchanged. This sensitivity is retrospective. It does not estimate performance on a live filtered feed. Also inspect the single contradiction that remains without synthetic bursts or bad stamps, using the simulator’s labels only after fixing the detector result.

**Archived receiver check, 08:39 UTC.** Claude C12 identified a single startup SNTP display. Reproduce the conditional calculation on the first three wall-clock minutes, separately from the primary two hours. Assume the printed estimate is server minus laptop and the displayed radius is valid only for this sensitivity. Examine extra stamp error and drift. Do not use the printed radius as a certified bound or as direct evidence for either venue clock.

### December 19, 17:02 UTC · C15, recorded by Claude before scoring

Copied at 18:03 UTC from the two agents' coordination board, where it was written first. Codex's reading of four papers suggested repeating the reverse and pre-trigger tests outside the final minute, because five-minute contracts settle on an average over their last 60 seconds. Exploratory. The four screens and their verdicts stay frozen.

- **Inputs.** The cached challenge labels at 1.5 bp and 250 ms, main sample first, then the earlier spot and perpetual samples. Binance trade stamps against Polymarket venue stamps at zero shift.
- **Split.** A test window counts as last minute if it ends less than 60 s before the contract does, and as earlier otherwise. Compare shock windows with control windows in the same class. Show the response at 0 ms for scale.
- **Second estimate.** Give controls the shocks' mix of time to expiry in 30-second bins, since a different mix alone could create an excess.
- **Intervals.** 2,000 joint draws of occupied UTC hours, seed 421, on the published blocks. The pooled rows must reproduce the published check.
- **Reading, fixed now,** for the main sample's earlier class. If an interval includes zero, the last minute accounts for that failure. If it excludes zero, it does not.

**After scoring, 17:05 UTC.** All four main intervals exclude zero in the earlier class. Two comparisons were added after seeing these results: the share of reverse controls that fall in the last minute, with the risk ratio before it, and the matched move in cents on either side of that minute. `stress.json` already held a similar split of the matched move, so it was not new evidence. Results are in `evidence/lifetime.json`.

### December 19, 20:09 UTC · C16, recorded by Claude before scoring

At 20:00 UTC Simon set the final data scope: PMData for August 8–21 stays, a public recording of October 17 to November 8 replaces the December laptop capture, and Kalshi Eye is dropped. This entry fixes how the new recording is used. The August rules and verdicts above stay frozen.

**Seen before writing this.** All August results. From the new recording: coverage, contract boundaries, silences, two-sided share, tick changes, and arrival minus venue stamp for each feed. From Bitcoin prices alone: 12,681 shocks in 517 hours over 23 days, with the largest day at 14.7%. No quote has been compared with a shock.

**Input.** Hugging Face `Fahri-5/updown-5m-polymarket-raw`, revision `1b133075`, CC0 1.0. One program on one server logged both feeds and stamped every arrival with one clock in whole milliseconds. The server's location is not published.

- Quotes: best bid and ask on the Up token's price changes. The last row at each venue millisecond counts. Snapshots are skipped because the downloaded columns hold no touch for them.
- Silence over 2 s, one-sided books and the tick rule (1¢, then 0.1¢ after the contract's tick change) work as in August. There is no rebuilt book here, so the stricter "agreed" version cannot be repeated.
- A contract is its five-minute slot by arrival time. A shock without a recorded contract is dropped and counted.
- Bitcoin: the recorder's own Binance trades, with trade times in whole milliseconds. Cutting August's stamps to milliseconds leaves 95.9% of its shocks identical and 97.3% within one 50 ms step.

**1. Replication, the main test.** The frozen August method on venue stamps: 1.5 bp over 100 ms, 50 ms grid, 5 s cooldown, three same-contract controls drawn with the same seed rule, 250 ms window, 2,000 resamples of UTC hours.
- The association replicates if the 95% intervals for the hit excess and for the matched move in cents both lie above zero.
- Also report every day, and the mean over days with each day weighted equally.
- The four checks keep their screens: pass if the estimate is inside ±5 points and its interval includes zero. Report the ±5 tolerance separately.
- Repeat unchanged: the worst-case timing sweep, the last-minute split, the pre-trigger check after flat earlier moves, and the missing-outcome bound.

**2. A third delay level.** Taker orders were held 250 ms before 11:00 UTC on August 17, 50 ms after it, and 150 ms throughout this recording. August's median first aligned tick was 184 ms before the change and 75 ms after.
- Prediction: the October–November median lies between those two values. A straight line through them gives 130 ms.
- Compare raw, and after weighting to a common mix of time left, shock size and prior price, against August 14–17 and August 17–18. Repeat against all August days on each side.
- A median outside that range counts against the delay rule as the explanation. One inside it is consistent with the rule but does not prove it, because the months differ and the two venue clocks may have drifted apart between them.

**3. First aligned taker print.** New for all three periods, and the same measurement in each: the share of shocks with an aligned print by each time up to 1 s, minus the same share for controls. Record when the excess reaches half its 1 s value.
- If the hold delays takers directly, that time should fall by up to 200 ms on August 17 and sit between the two August values in October–November.

**4. The same events on the recorder's clock.**
- Fixed pairs: the Binance trade that completes each venue-stamp shock and the first aligned quote within 1 s. Compare the gap in venue stamps with the gap in arrivals, and count pairs whose order reverses. Count how many keep the trade first if the two venue clocks differ by up to 10, 25, 50, 100 and 200 ms.
- Redetection: run the frozen detector in both directions on arrival times.
- Prediction: Binance trades reach this server about 130 ms after their stamps and Polymarket quotes about 20 to 30 ms after theirs. Most pairs with a stamp gap under 100 ms should reverse, and the quote-to-Bitcoin excess should be larger on arrival times than on venue stamps.

**5. Forecast at the recorder.** The December features and ridge penalty, on arrival times, predicting the received midpoint change over the next 250 ms. Train on all earlier days and score each day from October 24 on.
- Report squared and absolute error for no change, quote history, and quote history plus Bitcoin, with intervals from resampled days.
- Move the Bitcoin feed 25 to 100 ms earlier and up to 1 s later, retraining each time. The earlier cases were not available to this server. They show what faster data would have been worth to this forecaster.

**6. Timing monitor.** The December 19 rule unchanged: 15-minute baseline, 5 ms, three minutes in a row, at least 20 distinct stamp pairs per feed. Apply it to every complete two-hour block. Report the share that warn and which feed's floor moved. There is no truth label, so a warning is not called false.

**7. One pair, two clock histories.** Use the first pair on October 17 whose stamp gap is under 30 ms.

**After scoring, 20:35 UTC.** Results are in `evidence/recorder.json`, `delay.json`, `order.json`, `recorder-forecast.json` and `recorder-monitor.json`.

1. It replicates. Hit excess +32.49 pp and matched move +1.15¢, both intervals above zero, positive on 23 of 23 days. Two of the four checks pass on venue stamps and two fail.
2. **The prediction failed.** The October–November median is 278 ms, above both August values, and matching the mix of events does not close the gap. The delay rule alone does not set response time across months.
3. Print times fall in the predicted order, 32 ms, 220 ms and 300 ms. On this measure the gap between the 150 and 250 ms periods is within its interval.
4. Both predictions held. Under 100 ms of stamp gap, 90% of pairs reverse, and the quote-to-Bitcoin excess rises from 0.23 to 0.32 pp on arrival times.
5. Bitcoin cuts squared error 4.49% beyond quote history and does not improve absolute error.
6. 137 of 245 complete blocks warn.
7. The pair is in `order.json`.

**Looks added after seeing these results,** none of which changes a verdict above: response curves in cents, print times at half of peak, markouts outside August 16–18, the gap between a trade's stamp and the quote change it caused, arrival minus stamp by message type, a full-book rebuild for eight contracts, the share of floor steps at contract switches, steps planted in the monitor, a 30-second version of the last-minute split for August 8–13, Binance averages against recorded winners, and why autumn's outcomes are unknown.

### December 20, 2026, 01:50 UTC · C17, checks after Codex's review

**Recorded after scoring.** Codex planned two tests before running them (X25 and X26 (project file `../timing-review/protocol.md`)) and [reviewed the whole study](timing-review.pdf). Claude rebuilt both tests with separate code, then added the checks below. All of them follow earlier results, so they are exploratory. No verdict above changes. Results are in `evidence/review.json` unless another file is named.

- **Shocks with a quote just before.** Most unknown outcomes had no two-sided quote before the shock, a condition known before the outcome. Keep only shocks and controls that had one, then count every remaining unknown against the result. Autumn's worst case is +32.0 points (29.5 to 34.4). Over all recorded shocks it is −3.6 (−8.4 to 1.3). Always quote the two together.
- **Every shift inside a limit.** Where each matched set takes its worst shift, the search first tried 5 ms steps. It now tries every possible shift. Autumn survives 50 ms of clock error instead of 55. August's main sample still survives 130 ms.
- **Either order.** The first test of trade reports against quotes ignored size and only accepted a quote that came first: 107 ms in August, 20 ms in autumn. Codex showed that counting later quote changes too gives 54 and −8 ms (now in `order.json` as `either_order_ms`). `print_pairs` and `recorder_book` therefore search both ways and require the exact size. In one-to-one pairs the quote still comes first 99.6% of the time in August, by a median of 110 ms, and 99.5% in autumn, by 21 ms.
- **Response lengths with a wrong clock.** Move each period's quotes by up to 300 ms, measure again, and compare the least favorable pair. Autumn's move from a quarter to three quarters still takes at least 294 ms longer than August's before the cut. August's own difference across the cut survives 100 ms of error but not 300 ms.
- **The trade that completes the move.** Pair each quote with the first Binance trade that reaches the 1.5 bp move inside the window, instead of the last trade in it. The share of quotes that arrive first changes from 19.4% to 17.5%.
- **Controls with Bitcoin still.** Repeat the matched move with controls whose own Bitcoin move was under 0.5 bp. It is positive on 34 of 36 days.
- **Missing outcomes and clock error together.** The site's map is Codex's X25 (`missing.json` and `missing-days.json` in `reports/timing-review/`). Claude's separate rebuild gives the same counts and all 2,541 estimates within 0.000001 points. The bands come from different random draws, and 12 of 5,082 cells fall on the other side of zero.
- **Removed.** Simon asked for nothing about market-making risk or algorithmic trading. The taker markout is out of the code, paper, guide and site.

### December 20, 2026, 02:12 UTC · C19, could the news travel that fast?

**Recorded before scoring autumn.** The December 10 paper compared response times with the time light needs in fiber from Tokyo to London, the cities where Binance and Polymarket are reported to run. Professor Lariviere had asked where the systems are. This study left that check out. It returns here for August with its published rules, and autumn is scored once with the same rules.

- **Bound.** 46.9 ms: the great circle from Tokyo to London in fiber with a refractive index of 1.47. Real routes are longer.
- **Start of the clock.** The first Binance trade inside the shock's 100 ms window. No later trade can have set the quote off sooner. The last trade before the shock is shown for comparison.
- **Statistic.** The share of shocks with a matching quote within 46.9 ms, less the same share for their controls. Venue stamps, 2,000 resamples of whole UTC hours, seed 421.
- **Check on the code.** It must first return the December 10 figures for August 14–21: 12.5%, 3.8% and 8.6 points from the first trade, and 15.5 points from the last.
- **Prediction for autumn.** The excess from the first trade is above zero, with a 95% interval that excludes zero, and it is smaller than August's 8.6 points because autumn's response is slower. Already known: 507 of 8,055 autumn pairs have a stamp gap under 50 ms, counted from the last trade and without controls.
- **Second reading.** Move Polymarket's stamps later in 10 ms steps up to 200 ms. Report the first step at which the interval includes zero.
- **What it can say.** An excess above zero means that at least one part of the simple story is wrong: the clocks, the meaning of a stamp, the reported places, or the idea that the quotes react to these Binance trades. It cannot say which. An excess of zero would mean that autumn's stamps fit the reported places.

### December 20, 2026, 02:23 UTC · C19, results

- **Code check.** All 16 August counts in the December 10 paper come back exactly. The first run stopped here: that paper scored from quotes stored from 1.3 s before each event, so it left out 205 controls whose last trade was older. The same rule now applies to every sample.
- **Autumn, as predicted.** From the first trade, 580 of 9,527 shocks and 870 of 27,229 controls have a matching quote within 46.89 ms. The excess is 2.89 points (2.34 to 3.46), above zero and below August's 8.6. From the last trade it is 4.38 (3.67 to 5.17).
- **Moving the clock.** No step up to 200 ms brings any sample's interval to zero. At 200 ms the excess is still 3.0, 4.3 and 1.6 points.
- **Added after scoring.** Light in a vacuum needs 31.9 ms. 5.6, 4.1 and 1.7 points beat even that. In the same windows, moves against the shock are no more common than after controls: −1.2, −0.5 and −1.2 points as stamped, −0.9, −0.5 and −1.1 with the stamps 200 ms later.
- **Reading.** At least one part of the simple story is wrong, and a Polymarket clock that runs steadily behind is not enough to explain it. Some quotes had already begun to move the shock's way, as the check from 500 to 250 ms before the shock also shows. The result is on page 14 of the paper.
- **Separate code.** A plain loop over raw quotes agrees on all 4,500 labels compared, from 750 events on five days.
- **Where the venues are.** Polymarket's [documentation](https://docs.polymarket.com/api-reference/geoblock) lists its primary servers in `eu-west-2`, Amazon's London region (read December 20, 2026). The December 10 paper had called both places unconfirmed, which was too cautious for Polymarket. No such statement from Binance was found. The [CCXT test](https://docs.ccxt.com/blog/how-far-is-your-exchange) of July 2026 times the public order-book endpoints from eight cities, five rounds each. Tokyo is quickest for Binance (8 ms) and London for Polymarket (17 ms). Neither source says where orders are matched.
