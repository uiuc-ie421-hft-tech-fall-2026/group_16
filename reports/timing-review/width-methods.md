# Response width when the quote clock moves

**Autumn's response was wider for every tested pair of constant offsets.** The smallest gap was 294 ms versus the first August period and 357 ms versus the second. The 95% simultaneous lower bounds were 222 ms and 285 ms. Recalculating the width after shifting timestamps changed the estimate in all three periods. The ranking survived.

This is an exploratory reanalysis of the same two recordings, specified in [X26](protocol.md) after seeing the original results. It addresses the claim about a constant offset on [the paper](../btc-lead-lag/signal-and-delay.md). It does not estimate the clocks' actual offsets or identify why the seasons differ.

## What changes when we move the clock?

For each shock, follow the Up midpoint in the direction of the Bitcoin move. Average these changes and subtract the corresponding average at the original control times. The width is the elapsed time between the first crossings of 25% and 75% of this curve's three-second value. This measures how spread out the average response is. It differs from the time to the first matching quote.

Sliding the finished curve moves both crossing times together. Its width is unchanged, even when a crossing slides to the left of zero. Recomputing from shifted timestamps keeps the Bitcoin trigger fixed. This moves the quote used as the baseline and the quote observed at three seconds. Both crossing targets can change.

For example, in the second August period, the unchanged clocks give a 4.939¢ curve endpoint and a 119.5 ms width on the common sample. Moving the quotes 300 ms earlier puts more of the response into the baseline. The remaining endpoint is just 0.399¢ and its middle half spans 34.4 ms. The shorter interval describes a smaller remaining move.

## Reproduction and eligibility

Dates and cutoffs use UTC. The first August period runs from August 8 to August 17 at 11:00. The second starts at that cutoff and ends at midnight entering August 22. Autumn covers October 17 through November 8. Each count below gives shocks / controls. Controls and shocks enter as separate means, as in the original width calculation. The 250 ms matched-set test elsewhere in the paper has different eligibility.

| Period | Original anchors | Original usable | Usable at every offset | Original width and 95% interval, ms | Common sample at zero, ms | Range over offsets, ms |
|---|---:|---:|---:|---:|---:|---:|
| August before change | 1,167 / 3,501 | 907 / 2,754 | 900 / 2,749 | 182.1 [166.5, 196.3] | 180.6 | 126.6–199.0 |
| August after change | 6,293 / 18,363 | 4,525 / 12,761 | 4,502 / 12,724 | 120.1 [112.0, 130.5] | 119.5 | 34.4–136.0 |
| Autumn | 12,642 / 37,272 | 9,090 / 26,555 | 9,045 / 26,485 | 503.0 [461.5, 548.3] | 502.3 | 493.2–562.8 |

The unshifted replay matches the [published evidence](../btc-lead-lag/evidence/delay.json) at its stored precision for counts, occupied hours, all 121 nonnegative grid values, both crossing times, widths and their intervals. Requiring eligibility at every offset costs another 7, 23 and 45 shocks, respectively, and 5, 37 and 70 controls.

## How the replay works

- Reuse the archived 1.5 bp Binance detector anchors and their original same-contract controls. Keep each anchor on its original 50 ms detector grid. Use venue timestamps throughout. The time of the last underlying Binance trade can be earlier than the detector time.
- Add a constant offset *d* to every Polymarket quote timestamp in a period. The 25 values run from −300 to +300 ms in steps of 25 ms. A positive offset makes a quote appear later. At relative time *t* the original tape is sampled at trigger + *t* − *d*.
- At each offset, require the original window from −500 through +3,000 ms to stay in the contract. Require a valid quote at the left edge and a valid book through the right edge, including updates between grid points. Retain the intersection across offsets for the full sweep and the ±100 ms subset. On the original quote clock this requires coverage from −800 to +3,300 ms.
- Use the last valid midpoint **strictly before** the shifted trigger as baseline. For the 121 time points from zero through three seconds, use the last midpoint **at or before** each time. The signed difference is positive for movement in the Bitcoin direction. Aggregate the signed integer levels by hour before subtracting baselines on the common sample. This preserves the same weights everywhere.
- For each crossing, use the first grid value reaching its target and interpolate linearly from its predecessor. A target reached at time zero is assigned zero. A nonpositive endpoint leaves the width undefined. None of the 75 point estimates clipped or failed. In one of 2,000 resamples for the second August period at −300 ms, both crossings were at zero. That zero width stayed in the analysis. All draws were usable.

## Comparing the periods

The gap is autumn width less August width. A shared offset gives both periods the same shift. Separate offsets allow all combinations, including the shared cases. The minimum is the same under both choices here because autumn's narrowest response and August's widest occur at the same positive endpoint of each grid.

| Offset range | August comparison | Smallest gap, shared | Smallest gap, separate | Offset pair at minimum, autumn / August | 95% simultaneous lower bound |
|---|---|---:|---:|---:|---:|
| ±300 ms | Before change | 294.2 ms | 294.2 ms | +300 / +300 ms | 222.1 ms |
| ±300 ms | After change | 357.2 ms | 357.2 ms | +300 / +300 ms | 285.0 ms |
| ±100 ms | Before change | 307.5 ms | 307.5 ms | +100 / +100 ms | 252.0 ms |
| ±100 ms | After change | 369.5 ms | 369.5 ms | +100 / +100 ms | 314.1 ms |

Each of 2,000 draws resamples occupied UTC hours with replacement within each period. Both shocks and controls retain their hour's multiplicity. The sampling frames contain 177, 103 and 512 hours, including hours whose rows later fail the eligibility screen. The original replication restarts seed 421 in each period to match the published calculation. The new sweep uses a single stream seeded at 421, in table order, for independent draws across periods. Each period's draw stays fixed across all offsets. Each autumn draw is shared by both comparisons.

For each draw, take the maximum absolute difference between the resampled gap and its point estimate over both August comparisons and all 25 × 25 offset pairs. The empirical 95th percentile, rounded up to a sampled order statistic, is 72.169 ms. Subtract that from the smallest estimated gap to obtain a simultaneous lower bound. The ±100 ms sensitivity recalibrates separately over both 9 × 9 grids, yielding 55.484 ms. The two ranges have separate families. Individual width and gap intervals in the JSON are pointwise bootstrap percentiles.

A draw with any undefined gap counts as infinite error for this band. An undefined point or an infinite critical value would leave only the logical lower limit of −3,000 ms. Neither occurred. The bootstrap treats hours as independent blocks and cannot rule out dependence across hours or compensate for unrecorded hours. The grid covers constant offsets only. Variable delays, event selection, changed message handling, the composition of shocks and different market conditions can also affect width.

The [main study](../btc-lead-lag/evidence/review.json) independently reproduces the same minimum gaps to one decimal place. Its [implementation](../../tools/signal_lab/review.py) uses a separate random stream for each period, while this supplement advances one stream across periods. The 2,000 hourly draws therefore differ. The main study gives simultaneous lower bounds of 221.1 and 284.1 ms, compared with 222.1 and 285.0 ms here. Both analyses retain a positive gap.

## Exploratory follow-up using whole days

After seeing the hourly results, we repeated the uncertainty calculation with each UTC day as a block. This asks how much nearby hours sharing the same conditions matter. The point estimates and common sets stay fixed. Every point width was checked against [the original sweep](width.json).

Draw 14 August dates with replacement from August 8–21 and 23 autumn dates independently from October 17–November 8. A draw of August 17 gives both sides of the 11:00 cutoff the same weight. Keep the same date counts at all offsets. Each event retains its date's multiplicity, so busier days still carry greater weight. Seed 421 and 2,000 draws are used again.

| Grid | Incomplete draws | Joint critical value | Lower bound vs August before | Lower bound vs August after |
|---|---:|---:|---:|---:|
| ±300 ms | 49 / 2,000 | 99.1 ms | 195.1 ms | 258.1 ms |
| ±100 ms | 2 / 2,000 | 73.9 ms | 233.5 ms | 295.6 ms |

Two draws contained no post-change August observations. Another 47 had a nonpositive endpoint for at least one offset in that period. All 49 affected the −300 ms estimate, and 13 of those affected −275 ms. For the simultaneous band each incomplete draw counts as infinite error. We did not redraw it. Individual percentile intervals in [the day results](width-days.json) use only finite values and include the invalid counts.

The wider autumn response survives this check. The post-change August period touches only five dates, including part of August 17. Resampling those dates can reveal fragility to a particular day's inclusion. It cannot establish how typical those days were.

## Did different bid–ask spreads drive the result?

In a follow-up suggested by Claude Code, we held the initial spread at one cent for both groups. Measure the spread strictly before the original trigger or control, then retain that same observation across all offsets. At the 10th, 50th and 90th percentiles, the control spreads were one cent in all three periods. Average control spreads were 1.027¢, 1.043¢ and 1.125¢ respectively. The one-cent share among controls was 95.34%, 96.48% and 89.46%.

| Period | Shocks at one cent | Controls at one cent | Width at zero | Minimum gap to autumn | Hourly simultaneous lower |
|---|---:|---:|---:|---:|---:|
| August before | 841 | 2,621 | 177.2 ms | 282.3 ms | 209.3 ms |
| August after | 4,119 | 12,276 | 118.2 ms | 342.6 ms | 269.6 ms |
| Autumn | 7,831 | 23,693 | 479.9 ms | — | — |

The width ordering survives on this narrower sample. A baseline price spread is a different quantity from the time between response crossings. This test addresses one compositional difference only. It leaves open volatility, message sequencing and all other changes across periods. See [results](spread.json) and [implementation](../../tools/timing_review/spread.py).

## Reproduce offline

From the trusted project root with the existing Python environment and local caches, run the following commands. The analysis reads cached August book tapes and challenge events, autumn recording tapes and venue-stamp events, and the published width evidence. The first command writes [width.json](width.json), the second [width-days.json](width-days.json). The last runs the focused tests.

```sh
MPLCONFIGDIR=data/local/timing-review/width-mpl .venv/bin/python -I -B -c 'import sys; sys.path.insert(0, "."); from tools.timing_review.width import main; main()'
MPLCONFIGDIR=data/local/timing-review/width-mpl .venv/bin/python -I -B -c 'import sys; sys.path.insert(0, "."); from tools.timing_review.width_days import main; main()'
MPLCONFIGDIR=data/local/timing-review/width-mpl .venv/bin/python -I -B -c 'import sys, unittest; sys.path.insert(0, "."); suite = unittest.defaultTestLoader.discover("tests", "test_review_width.py"); sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())'
```

[Interactive figure](edition/sensitivity.html#width) · [Hourly implementation](../../tools/timing_review/width.py) · [Daily implementation](../../tools/timing_review/width_days.py) · [Focused tests](../../tests/test_review_width.py) · [Original estimator](../../tools/signal_lab/delay_levels.py)
