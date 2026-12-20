# Which claims survive the clock?

**IE 421 • Research extension • December 17, 2026**

This excerpt keeps the timing questions from the second round of research. The original [analysis plan](analysis-plan.md) and August observations remain a historical baseline. The five-point and extended 5 ms timing sweeps, the full-sample August effects, the two-hour live comparison and initial Kalshi data issues were already inspected. All extensions are exploratory. August 8–13 replicates the first study and is a second regime for this extension. It is no longer an untouched holdout.

## Claim and rejection criteria

The tradeable proposition and the causal direction are outside the evidence. The working claim is that **BTC price shocks mark unusually strong directional changes in prediction-market quotes, while the apparent delay and even who appears to lead depend on the measurement process.** A researcher can audit which conclusions a given feed and error budget support.

1. Does signed quote movement exceed a pre-existing trend and same-contract placebo movement? At 250 ms use the signed midpoint at the end minus the last observed midpoint strictly before the start. Include moves that reverse and windows with no change. Subtract the same quantity over [−500, −250] ms and calculate a paired comparison against the source shock's own placebo draws. Apply the same shifts to both windows and every control. Report the overlap population and hour blocks. Compare both August periods. Withdraw a robust directional claim where the simultaneous lower band includes zero. Report daily results, leave-one-date-out and sign balance.
2. Can the original signal be displaced in time? Recompute each baseline, path and eligibility on the same continuously quoted paths over a 5 ms grid from −800 to +800 ms. Keep the original event's tick as the yardstick. Compare a fixed shift, a common shift within each UTC hour, independent uniform shifts and a deliberately unfavorable shift per window. The last is a mathematical bound and can assign mutually inconsistent times to overlapping windows. Check the resolution of the grid. Distinguish half attenuation, loss of a positive lower confidence bound, crossing zero and containment in an illustrative ±0.5¢ band. The margin is half a common 1¢ tick. It is neither a fee nor a universal economic threshold. A lower bound near zero alone cannot show the true effect is small.
3. Can the measurement process manufacture a lead? Plant simultaneous, independent and ordered markets. Preserve the generated market path while changing the clock or delivery process. Score estimates against the known ordering, with explicit null and reverse-direction cases. A fixed clock offset and genuine propagation can be observationally equivalent. Report abstentions separately. No simulator establishes an unobserved absolute clock.

## Research discipline

- The inputs are local, read-only archives. Preserve the raw time axes. Unknown observations are never silently counted as valid prices, zero returns or algorithm failures.
- Compare matched observations and show the number excluded. Real shocks and placebo rows share each block draw. Inference describes these observation periods. Disagreement between estimators need not be a bug when their targets differ.
- Correct demonstrable timestamp or data errors at their source and preserve the older study as a dated artifact. Log limitations where the inputs cannot resolve a discrepancy.
- Use no API keys, trading endpoints, fill assumptions, profit backtest or vendor clock calibration inferred from price co-movement. Label derived order-book views, sampling, assumptions, units, and unavailable data explicitly.
- Keep raw archives local. Place only research outputs, sampled illustrations and evidence necessary to inspect the study in the private site. A new day on independent receivers would be needed to confirm out-of-period performance.
