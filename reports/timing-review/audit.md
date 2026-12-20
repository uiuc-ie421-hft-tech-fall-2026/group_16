# Scientific review of Signal & Delay

Reviewed the December 19 paper, presentation guide and offline reader against the local October 17–November 8 tapes, stored results and scoring code. The August archive provides the comparison. This review adds no recordings. Its [anchor comparison](anchor.json) is exploratory.

**Defensible headline.** On venue timestamps, large Bitcoin moves are associated with larger same-direction changes in observable Polymarket quotes. On one recorder, the apparent order sometimes reverses. Which message counts as the Bitcoin event affects the result. The data do not identify an absolute market lead.

Line references below use [the paper](../btc-lead-lag/signal-and-delay.md), [the guide](../btc-lead-lag/defense.md), [the reader](../btc-lead-lag/signal-lab/dist/) and [the analysis modules](../../tools/signal_lab/) as reviewed. The publication files remain unchanged by this review.

## High priority

**1. Name the Bitcoin trade and the clock.** The site says “the trade that completes” the move. The code uses the **last trade as of the 50 ms grid point**. That print precedes the grid by a median 12 ms and as much as 99 ms. The one-second search starts at the grid, so 27 trade-to-quote gaps exceed a second. In 5,828 of 8,055 pairs a trade at an earlier venue millisecond already met the threshold. See `tools/speed_bump/tape.py` lines 108–117 and 233–239, `stamp_order.py` lines 40–57, paper lines 287–310 and `clocks.js` lines 38–45 and 75.

| Bitcoin trade used for the same 8,055 selected quotes | Quote arrives first | Share |
|---|---:|---:|
| Original last trade as of the grid | 1,564 | 19.42% |
| First qualifying trade in the lookback | 1,407 | 17.47% |

I reproduced every published pair of gaps. Keeping the original decision time, direction, baseline price, quote and inclusion fixed, I found the first trade in the preceding 100 ms that moved at least 1.5 bp in that direction from the baseline. Ties follow the stored order. This changed the share by −1.95 percentage points, with a paired 95% interval of −2.32 to −1.61 from 2,000 resamples of occupied UTC hours. This tests only which Bitcoin receipt is compared. It does not redetect shocks, find their true onset or establish latency. Report both shares with this selection condition. Redetection on arrivals instead gives 14,109 shocks versus 12,642 on venue stamps, so the change in reverse excess from 0.23 to 0.32 points also reflects sample changes. See [recorder results](../btc-lead-lag/evidence/recorder.json).

**2. Separate recorded order from physical order.** Paper lines 65–75 and 293–308 acknowledge timestamp stages but attribute reversals to delivery and call some trades certainly first. The 84.1% figure means that 84.1% of the selected stamp gaps exceed 100 ms. Ordering the underlying events requires a bound on the combined clock, timestamp-stage and rounding error. The daily minimum receipt-minus-stamp gaps mix these effects with transport. For the diagram, explicitly assume that the receipt and Polymarket clocks agree and that stamps mark the events drawn. Replace “sent” with “stamped event” in `clocks.js` lines 28–30 and 82–98. The two possible histories remain useful.

**3. The 107 to 20 ms change is a matching result.** Each print is associated with the nearest compatible quote departure within ±600 ms. The code subtracts a +10 s comparison, clips negative bin excess to zero and computes a median only on the quote-before-print side out to 400 ms. Multiple prints can select the same change. These are neither linked fills nor direct measurements of send times. Short receipt-minus-stamp gaps cannot establish exactly when a venue stamps messages. Suggested heading “The gap between candidate quote and trade messages shrank.” Describe allocating 87 ms across timestamps as an illustrative sensitivity. Other joint changes remain possible. See `stamp_order.py` lines 129–158 and 170–215, paper lines 263–283, `clocks.js` lines 47–54 and 119–121, and `delay.js` lines 45–49 and 96–98. The separate 906,650 matches among 1,833,308 prints at paper line 423 concern four guarded days only, August 9, 12, 16 and 20. See `print_pairs.py` lines 24–26 and 192–205.

**4. Qualify the population.** Of 12,642 autumn shocks in recorded contracts, 9,473 have a known 250 ms hit outcome. A strictly prior quote check confirmed 3,050 one-sided books, 46 silent or absent baselines and 73 subsequent interruptions among the 3,169 unknowns. A one-sided book lacks a defined two-sided midpoint. Assigning hits and misses to such cases is a sensitivity assumption. The extreme lower estimate is −3.56 points, so the positive observed excess does not establish the result for every recorded shock. Neither extreme covers 39 shocks outside recorded contracts or outages. The +1.15¢ estimate uses 8,630 matched sets and answers a different question. The eight-contract book check sampled sections of five days. It supports the reported touch in those sections only. See paper lines 91–97, 116–121, 161–175 and 410–419, `recorder_study.py` lines 168–186, `recorder_book.py` lines 27–29 and 39–76, and `study.js` line 200.

## Medium priority

**5. The alarm detects changes in relative timing.** The rule requires 20 distinct timestamp pairs per feed per minute, a median baseline over 15 supported minutes and three consecutive deviations over 5 ms on the same side. The 137 warnings among 245 complete blocks leave 108 quiet throughout. The injection test selects 114 blocks with no original warning **through minute 70**, ten minutes beyond the minute-60 intervention. Six selected blocks warn later. Six others first warn in minutes 61–70 and are excluded. At each tested positive step from 10 through 60 ms, 114 of 114 selected blocks warned within ten minutes. This conditional replay cannot estimate operational sensitivity or false alarms. The 30 and 60 ms constant shifts changed no first warning. No warning cannot certify a clock bound.

Of 936 quote-floor jumps, 824 occurred at scheduled five-minute boundaries. The code identifies boundaries by minute number, without subscription logs. Say “concentrated at rollovers” and leave the cause open. The slider changes minute summaries, while offline injections shift individual arrivals before regrouping. Label the slider illustrative. See `recorder_monitor.py` lines 40–105, 128–147 and 166–214, paper lines 368–394, guide line 64 and `clocks.js` lines 59–72 and 123–140.

**6. Report forecast eligibility and the loss being optimized.** No future feature leakage was evident at recorded speed. Earlier daily fits use strictly prior arrivals. Of 5,218,565 grid points in scored contracts, 3,858,567 qualified at decision time and 5,462 then lost a valid label. Of the 3,853,105 scored, 53,580 had no new quote group and retained the previous midpoint. State that the target is the observed feed over a fixed interval. Negative delay settings use subsequently recorded messages and describe hypothetical earlier delivery only.

A separate ridge solve on the original features and labels reproduces all 16 daily comparisons. Adding BTC reduces pooled squared error 4.49% versus quote history and raises mean absolute error 0.57%. The latter band includes zero. No change wins on average absolute error. These models were trained for squared error. Bands resample 16 scored days with fits fixed, leaving dependence across days and training uncertainty open. The 150 ms “half” is approximate at a tested delay. Correct `forecast.js` line 28 to say BTC returns interact with midpoint sensitivity, 4p(1−p). Time left enters separately. See paper lines 345–366 and `recorder_forecast.py` lines 34–101, 135–146 and 182–223.

**7. Narrow claims about direction and mechanism.** The pre-trigger and reverse screens fail in every sample. All four fail in August 14–21. The randomizations challenge the chosen within-minute null only. Replace “chance timing is ruled out” with “none of the 1,999 within-minute rotations reached the observed excess.” Keep the August 17 timing change descriptive. Remove the speculative cancellation mechanism and taker-performance digression from the clock argument. Label the narrow and full August windows separately for the print times, since the planned 32/220/300 ms and displayed 43/220/237 ms use different windows. See paper lines 187–210, 218–235 and 245–261, [challenge plan](../btc-lead-lag/challenge-plan.md) lines 159–165 and 180–190, and [delay results](../btc-lead-lag/evidence/delay.json).

## Reader and reproducibility checks

- `clocks.js` lines 103–113 classify nine same-millisecond arrivals as trade-first and clip 105 pairs outside the plotted ranges. Add a tie category and extend the axes or annotate the omitted points. All pairs remain in the source data.
- The 20 manifest-tracked result hashes matched, their JSON values matched the reader, both paper PDFs were byte-identical, and all 12 ZIP entries matched the reader files. These checks verify packaging. I did not rebuild the raw archive, retrieve remote book snapshots or test the live browser.
- All 12 tests in `tests/test_signal_recorder_forecast.py` passed. The [audit script](../../tools/timing_review/anchor_audit.py) checks the selected pairs against the original timestamps and refits the recorded-speed forecast using the existing feature extraction. It reconciles the published alarm rows without regenerating the injections. Run from the trusted project root with the existing recorder and event caches.

```sh
OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python -I -B -c '
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from tools.timing_review.anchor_audit import main
main()
'
```
