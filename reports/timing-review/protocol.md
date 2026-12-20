# Signal & Delay · exploratory addendum, December 19, 2026

Recorded before running the two new sweeps. We have seen the original August and autumn results, including the missing-outcome extrema and the original widths. This is a retrospective sensitivity study on the same files. Keep the December 10 baseline and the original C16 study unchanged.

## X26 · Does the response really take longer in autumn?

1. Use the original full August periods split at 11:00 UTC August 17 and the October 17–November 8 recording. Check all original unshifted counts and widths. Preserve the original event and control definitions and average signed response less the control curve. A positive offset adds time to the Polymarket quote stamp.
2. Shift by −300 through +300 ms in 25 ms steps. Fix event and control eligibility across the entire grid, report attrition, and separately show zero on this common set. Compare sliding the same measured curve to recomputing it. In each recomputation use the last price strictly before the shifted trigger, the shifted endpoint at three seconds and the first interpolated crossings of 25% and 75% on the original nonnegative grid. Record any clipping or loss of support.
3. Resample whole occupied hours 2,000 times. Report widths, differences in widths at the same offset and the least favorable differences if offsets may differ between periods. Use a simultaneous uncertainty bound across both comparisons and offset pairs. Report the ±100 ms subset as a sensitivity. Only claim slower response over a range when the lower bound on the difference stays positive throughout. This tests the estimator on a grid, not the true clocks.

## X25 · When could unscored events overturn the autumn hit excess?

1. Use the autumn venue-clock shocks and same-contract controls already drawn. Preserve the 250 ms one-tick outcome. Shift Polymarket by −300 to +300 ms in 5 ms steps using the original hit definition and frozen trigger ticks. Confirm zero labels, counts and published extreme bounds. Distinguish books missing a valid side, no usable update, and losses during the window. A one-sided book may have no defined midpoint. Treat its completion as a stress assumption.
2. Give every shock three control slots. Report the exact linear effect of independently choosing hit rates for unresolved shocks, unresolved drawn controls and undrawn slots. Split by time left at each anchor (under 60, 60 to under 120, 120 or more seconds). An undrawn slot has no time, so assign it its owner's stratum for scenario accounting only. Include the share of missing controls needed to erase the estimate when no unresolved shock hits.
3. Start with each side's observed hit rate within each time stratum. Move the unobserved shock rate toward zero and control rate toward one by a common fraction from 0 to 100% in five-point steps. Apply the same control rule to undrawn slots. Refit the stratum rates in each resample, falling back to the corresponding pooled observed rate if a cell is empty. Report the effect when all undrawn slots count as hits as a sensitivity.
4. Draw 2,000 bootstrap samples of occupied UTC hours with seed 421, keeping owners and controls together. Use the 95th percentile of the maximum absolute standardized deviation over the main shift and severity grid. Give separate thresholds for loss of positive lower band and loss of positive estimate. Check the original extrema with the original band family separately. This covers recorded shocks with a contract only. Missing hours and unrecorded shocks are outside the bound.

## Review

Audit sample selection, timing and inference, compare existing evidence across the paper, defense guide and offline reader, flag causal claims and assess the changed settlement window. Keep the main study observational. Use local files only. Report failed checks, distinguish planned and exploratory analyses, and record independent review requests on the project board.
