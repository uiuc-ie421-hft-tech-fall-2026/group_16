# How adverse do missing quotes have to be?

A jump is a Binance price move of at least 1.5 basis points over 100 ms, detected every 50 ms with a five-second cooldown. A hit means Polymarket's two-sided midpoint moved at least one tick in the same direction within the next 250 ms on venue stamps. We use the original trigger tick. The outcome becomes unknown at the first invalid quote, prolonged silence or expiry, except that a hit already observed is retained.

**The entire recorded sample does not have a guaranteed positive sign.** At the recorded stamps, 4,318 of 9,473 scored shocks hit, against 3,560 of 27,182 scored controls. The difference is +32.49 percentage points, with a pointwise 95% hourly interval of +30.04 to +34.91. Treating every unknown shock as a miss and every unresolved control slot as a hit gives −3.56 points. The opposite extreme is +49.84 points. These are bounds on hypothetical binary outcomes for 12,642 shocks with recorded contracts. No midpoint was inferred for a one-sided book.

## The denominator matters

Control slots are assigned three per shock. Of 37,926 possible slots, 37,272 were drawn and 654 remained undrawn. Of the drawn slots 10,090 were unscored. Shocks and controls have separate time-to-expiry distributions. An undrawn slot has no anchor, so its parent's time group is used only to choose the **control** hit rate.

| Time left at anchor | Shocks | Unknown | Drawn controls | Unknown | Undrawn slots by parent |
|---|---:|---:|---:|---:|---:|
| Under 60 seconds | 2,328 | 1,963 | 8,291 | 7,006 | 111 |
| 60 to under 120 seconds | 2,387 | 871 | 7,592 | 2,434 | 138 |
| 120 seconds or more | 7,927 | 335 | 21,389 | 650 | 405 |
| Total | 12,642 | 3,169 | 37,272 | 10,090 | 654 |

Among the unknown shocks, the quote strictly before the trigger was one-sided 3,050 times and silent or absent 46 times. The other 73 lost observation after a usable starting quote. The corresponding control counts are 9,981, 57 and 52. This distinction matters because a one-sided book has no two-sided midpoint to reconstruct.

There are 39 more detected shocks without recorded contracts. On 20 of the 23 dates the last UTC hour is missing and nine other hours are thin. Neither difficulty is corrected by this analysis.

## An exact tipping point at the original timestamps

Let s, c and u be hypothetical hit fractions from 0 to 1 among unknown shocks, unknown drawn controls and undrawn control slots respectively. The full-sample hit excess in percentage points equals

    100 × [(4,318 + 3,169 s) / 12,642 − (3,560 + 10,090 c + 654 u) / 37,926]
    = 24.7693 + 25.0672 s − 26.6044 c − 1.7244 u.

If no unknown shock hits and c = u, the estimate reaches zero at 9,394 of 10,744 unresolved controls, or **87.43%**. This is a stress calculation, not a probability estimate. The observed control hit rate is 13.10%. Selection by time and quote availability prevents us from assuming this rate applies to every missing state.

Move the quote stamp 100 ms later and the corresponding break-even rate falls to **55.37%**. The exact coefficients for all shifts are available in [missing.json](missing.json). A threshold above 100% means no feasible allocation under that scenario reaches zero.

## Joint experiment

Add a constant shift to every Polymarket timestamp from −300 to +300 ms in 5 ms steps. Positive shifts read earlier parts of the original quote path. Recompute hit, miss and unknown status each time, preserving the original shocks, controls, directions, tick thresholds and the earlier physical or shifted expiry. This isolates a timestamp shift, with no new shock detection.

For each side and time group g, estimate the hit rate among scored events at that shift. At severity λ between 0 and 1, an unknown shock receives (1 − λ) times the observed shock rate in g. An unresolved control receives (1 − λ) times the observed control rate in g plus λ. At λ = 0 we assume comparable hit rates within these groups. At λ = 1 every unobserved result works against the association. Severity is a chosen direction through many possible allocations of unknown outcomes. It is neither an estimated probability nor the percentage of missing data.

| Added quote time | Excess halfway, pp | Hourly 95% band, pp | Daily 95% band, pp | First hourly lower ≤ 0 | First daily lower ≤ 0 | First estimate ≤ 0 |
|---:|---:|---:|---:|---:|---:|---:|
| −100 ms | +23.54 | 18.99 to 28.08 | 17.14 to 29.93 | 100% | 95% | Never on grid |
| 0 ms | +15.09 | 10.83 to 19.35 | 9.33 to 20.85 | 80% | 80% | 95% |
| +50 ms | +9.59 | 5.70 to 13.48 | 4.20 to 14.99 | 70% | 65% | 80% |
| +100 ms | +4.13 | 0.87 to 7.40 | −0.45 to 8.71 | 55% | 50% | 65% |
| +150 ms | +0.37 | −2.58 to 3.31 | −3.58 to 4.31 | 45% | 40% | 55% |
| +200 ms | −2.30 | −5.17 to 0.57 | −5.75 to 1.15 | 35% | 35% | 45% |
| +300 ms | −6.11 | −8.68 to −3.54 | −8.94 to −3.28 | 25% | 25% | 30% |

The first tested crossing is reported at five percentage point steps. At zero shift, the starting scenario is +33.74 pp. It differs from +32.49 because the scenario reweights observed rates using group-specific missing counts. At 80% severity the point is still +3.90 pp. At 90% it is +0.17 pp and at 95% it is −1.69 pp. If we force all 654 undrawn slots to hit from the start, +33.74 becomes +32.27 and the first nonpositive estimate still occurs at 95%. At halfway severity, the first positive clock shifts where the lower band reaches zero are +115 ms by hour and +95 ms by day. The estimate first reaches zero or less at +155 ms.

### Sampling and validation

Use 2,000 bootstrap draws with seed 421. Each draw resamples 512 occupied UTC hours with replacement. Reuse the same weights for the 121 shifts and 21 severity settings and re-estimate each group's rate. All controls travel with their parent shock. If a group has no observed outcome, fall back to that side's pooled rate. No fallback was needed for the hourly fit. For each draw take the maximum absolute deviation from the point estimates, scaled by the bootstrap standard deviation at each cell. The 95th percentile gives a simultaneous band across all 2,541 cells. The whole-date extension resamples 23 dates, recalibrating the same band separately. Both treat their blocks as exchangeable and cannot correct systematic absence.

The original lower-bound band was −8.37 to +1.25 pp, reproduced from the original joint family of lower and upper extrema, including uniform and adverse shifts. Across the new severity family the same estimate has a band of −8.50 to +1.38. The two bands protect different collections of comparisons.

A second implementation evaluated all 6,039,594 event-by-shift labels from the underlying quote tapes via the first-crossing algorithm. Anchor rows, contract identifiers and every frozen-tick label matched the path-based sweep. Reading the tick anew at each shifted time affected 1,379 thresholds and 85 labels. The largest change in the scenario point estimates was below 0.008 pp. [Day and diagnostic evidence](missing-days.json)

## Narrower follow-up chosen after seeing the results

Keep shocks with a valid two-sided quote strictly before the trigger and at least one drawn control with a valid prior quote. This excludes 3,096 shocks without a valid baseline and 594 without an eligible control. Of 8,952 retained shocks and 20,835 controls, 70 and 28 lost follow-up. Give those shocks zero hits and those controls all hits. Average eligible controls within each shock, then give each retained shock one vote.

The lower estimate is **+32.39 pp** with a pointwise 95% hourly percentile interval of +30.05 to +34.69. This concerns observable two-sided starts and their subsequent losses. It neither recovers missing books nor changes the all-recorded bound. The [main study](../btc-lead-lag/evidence/review.json) pools controls with valid starts and keeps all 9,546 shocks with a starting quote, including the 594 that lack a qualifying control of their own. Its corresponding lower estimate is +31.97 pp. For the time-left breakdown, this supplement puts events at exactly 60 or 120 seconds into the longer time group. The main study assigns those boundary cases to the shorter group. Totals agree.

## Cross-review

Claude Code challenged the treatment of undrawn slots and the initial spread. The former uses control rates throughout. A separate [one-cent restriction](spread.json) tests sensitivity of the response widths to starting spread. A second response from Claude emphasized the risk of presenting the favorable restricted sample alone. The full recorded-shock bound appears first.

[Protocol](protocol.md) · [Post-score checks](followup.md) · [Interactive figure](edition/sensitivity.html#missing) · [Hourly CSV](missing.csv) · [Code](../../tools/timing_review/missing.py) · [Tape comparison](../../tools/timing_review/challenge_missing.py)
