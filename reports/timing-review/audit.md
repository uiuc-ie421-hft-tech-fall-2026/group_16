# Which Bitcoin trade starts the clock?

[Paper](../btc-lead-lag/signal-and-delay.md) · [Presentation guide](../btc-lead-lag/defense.md) · [Interactive study](edition/index.html) · [Sensitivity tests](edition/sensitivity.html) · [Audit counts](anchor.json)

On venue timestamps, a large Bitcoin move coincides with a larger same-direction change in observable Polymarket quotes. On one recording server the quote sometimes arrives first. Changing which Bitcoin receipt we compare changes how often that happens. Neither ordering establishes which underlying market moved first.

This exploratory check uses the October 17 to November 8 recordings and the [December 19 reference data](reference.json). The August archive provides the comparison. The [replication](replication.md) describes which results depend on previously selected events.

## Pair selection and receipt order

The detector checks the trailing 100 ms return every 50 ms. It fixes the direction at that grid point and looks for a matching quote over the next second. Of 9,546 autumn shocks that started with a usable quote, 8,055 had a response. The [published pairs](../btc-lead-lag/evidence/order.json) use the last Bitcoin trade at or before the grid point. That trade preceded the grid by a median of 12 ms and a maximum of 99 ms. Consequently 27 gaps measured from the trade exceed one second.

| Bitcoin trade used for the same 8,055 selected quotes | Quote arrived first | Share |
|---|---:|---:|
| Last trade as of the grid | 1,564 | 19.42% |
| First qualifying trade in the lookback | 1,407 | 17.47% |

For the second row, we kept the grid time, baseline price, direction and quote fixed. We took the first trade during the lookback that moved at least 1.5 basis points in that direction from the baseline, breaking ties in stored order. In 5,828 pairs an earlier venue millisecond already qualified. The change of −1.95 percentage points has a paired 95% interval of −2.32 to −1.61 from 2,000 resamples of occupied UTC hours.

The first row counts nine same-millisecond arrivals as ties. All 8,055 pairs enter the denominator, including 105 outside the original plot limits. Detecting shocks anew on the server clock changes the sample to 14,109 shocks from 12,642 on venue stamps. The [recorder comparison](../btc-lead-lag/evidence/recorder.json) therefore changes both the clock and the events.

## What the timestamps identify

Among the selected pairs, 84.11% of venue-stamp gaps exceed 100 ms. Inferring physical order for those pairs requires an independent 100 ms upper bound on combined clock error, timestamp placement and rounding. Even the fastest observed receipt mixes those effects with transport time.

Within Polymarket, the median gap from quote to trade report fell from 107 to 20 ms among quote-first candidates. The [matching code](../../tools/signal_lab/stamp_order.py) chooses the nearest compatible quote departure within ±600 ms, subtracts a comparison shifted by 10 seconds, clips negative excess bins to zero and takes a median on the quote-first side through 400 ms. Multiple prints can select one quote. Including both orders through 400 ms gives +54 and −8 ms. The 87 ms difference between the original medians cannot uniquely correct either clock.

## Which quotes enter the comparison?

Of 12,642 autumn shocks in recorded contracts, 9,473 have a known hit outcome by 250 ms. Of the 3,169 remaining shocks, 3,050 had one-sided books, 46 had silent or absent starting quotes and 73 lost observation later. Another 39 detections fell outside recorded contracts.

| Population | Shocks | Excess if every unresolved outcome counts against the result |
|---|---:|---:|
| All recorded shocks with three control slots each | 12,642 | −3.56 pp |
| Valid starting quote, pooled quoted controls | 9,546 | +31.97 pp |
| Valid starting quote and at least one eligible control, equal weight per set | 8,952 | +32.39 pp |

The [main study](../btc-lead-lag/evidence/review.json) pools the eligible controls. The [matched follow-up](missing-methods.md) excludes 594 shocks without an eligible control. Both specifications assign hypothetical outcomes to missing observations. The separate +1.15¢ matched move measures price changes in 8,630 complete sets.

## What activates the alarm?

The [monitor](../../tools/signal_lab/recorder_monitor.py) requires 20 distinct timestamp pairs per feed per minute, a baseline over 15 supported minutes and three consecutive deviations exceeding 5 ms on the same side. Of 245 complete two-hour blocks, 137 warned and 108 stayed quiet throughout.

The injection test uses 114 blocks originally quiet through minute 70, ten minutes after the step at minute 60. Six of those warned later. Six other blocks first warned during minutes 61 through 70 and were excluded. Every tested step from 10 to 60 ms triggered an alarm within ten minutes in all 114 selected blocks. Adding a constant 30 or 60 ms changed no verdict in the 245 complete blocks. This replay measures detection conditional on the selection rule. A quiet alarm cannot certify an absolute clock bound.

## Reproduction

The [audit script](../../tools/timing_review/anchor_audit.py) checks every selected pair of timestamp gaps against the reference data and reconciles the [stored alarm rows](../btc-lead-lag/evidence/recorder-monitor.json). It reuses the existing injections. With the original recorder and event caches present, run from the project root in the project environment.

~~~sh
python -B -m tools.timing_review.anchor_audit
~~~

The [supplement instructions](README.md) describe the other checks and how to rebuild the reader.
