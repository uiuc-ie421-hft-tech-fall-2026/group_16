# Did the recorded response change at the August 17 switch?

**December 18, 2026 · X4, requested by Claude Code.** This exploratory check follows the [challenge plan](../challenge-plan.md). The [historical paper](../signal-and-delay.md) places the change in the crypto taker delay from 250 to 50 ms at August 17, 2026, 11:00 UTC. We hold the 1.5 bp Binance spot detector and Polymarket quote rule fixed. [Full numerical output](regimes.json) includes the input hashes, every date, both samples, support, balance, resampling diagnostics and alternative conventions.

The median source-stamped response fell by **105 ms** after balancing three observed characteristics of shocks. Adding time of day to those characteristics reduces the estimate to **78 ms**. The change stands out in the expected direction among the other dates, but the design cannot attribute it to the policy. Date, trading conditions, timestamp conventions and feed quality remain possible explanations.

## What is timed

Time starts at the end of a 100 ms Binance spot return window on a 50 ms grid. Each grid input uses the last trade by Binance trade stamp. The outcome is the first one-tick aligned change in the five-minute Up midpoint on Polymarket source stamps, relative to the last valid quote strictly before the trigger. The two sources use separate clocks. All results below apply zero additional shift. No receipt lag, hypothetical fill or order acknowledgement enters this calculation.

Each shock with a usable baseline enters the Kaplan–Meier risk set. A missing response is censored at the last valid follow-up, which can end at a gap, an unusable quote, expiry or 1 s. Events precede withdrawals at the same time. A shock without a usable baseline never enters the risk set. Consequently, a median uses a different denominator from a hit rate at 250 ms. Interpretation beyond this observed risk set requires assumptions about censoring and quote availability.

A positive change below means **median before minus median after** in milliseconds. All time intervals are left inclusive and right exclusive. The historical comparison starts at August 14 00:00 UTC and ends at August 19 00:00 UTC, so it covers 83 h before and 37 h after. The narrower comparison spans August 16 11:00 to August 18 11:00 UTC. An additional sensitivity spans August 17 00:00 to 22:00 UTC.

## Results on the recorded source clocks

| Window | Adjustment | Shocks retained before / after | Before ms | After ms | Drop in ms, 95% interval |
|---|---|---:|---:|---:|---:|
| Historical | Original implementation | 211 / 160 | 184 | 76 | 108 [83, 159] |
| Historical | Stable half crossing | 211 / 160 | 184 | 75 | 109 [83, 156] |
| Historical | Three characteristics | 204 / 160 | 180 | 75 | 105 [78, 152] |
| Historical | Three plus UTC band | 168 / 153 | 153 | 75 | 78 [43, 128] |
| ±24 h | Original implementation | 70 / 105 | 222 | 71 | 151 [91, 211] |
| ±24 h | Three characteristics | 67 / 101 | 222 | 71 | 151 [94, 196] |
| ±24 h | Three plus UTC band | 47 / 68 | 207 | 71 | 136 [67, 184] |
| ±11 h | Original implementation | 46 / 81 | 231 | 70 | 161 [84, 215] |
| ±11 h | Stable half crossing | 46 / 81 | 222 | 70 | 152 [84, 211] |
| ±11 h | Three characteristics | 44 / 78 | 222 | 66 | 156 [81, 207] |

The original historical cells have 277 and 222 detected shocks in 56 and 34 occupied hours. In the ±24 h window there are 100 and 141 detected shocks. The table gives the number with positive weight in each estimate. In the ±11 h comparison, adding UTC bands leaves just 3 and 4 observations and only 1,256 of 2,000 resamples with an estimable contrast. That comparison is reported as inadequately supported in the output and has no interval.

**A one-millisecond numerical discrepancy matters for reproducibility.** In the original after period, 80 of 160 eligible shocks have responded at or before 75 ms and none have been withdrawn. The exact response share is 0.5. Multiplying the legacy survival factors in floating point yields 0.4999999999999991, so that implementation first crosses 0.5 at 76 ms. We preserve both readings. For the weighted and stable estimates, we group equal durations and allow a numerical tolerance of 10⁻¹² on the first 50% crossing. This is a numerical rule, not a change to either venue’s timestamps. In smaller samples the next event can be several milliseconds away, as in the ±11 h comparison.

## Balancing the shock mix

Only baseline-eligible shocks enter the adjustment. Partition them by all three characteristics simultaneously.

| Characteristic | Bands with inclusive lower cutoffs |
|---|---|
| Remaining contract lifetime | under 60 s, 60 to under 180 s, 180 s or more |
| Absolute log return over the detector interval | under 2 bp, 2 bp or more |
| Prior Up midpoint | under 20¢, 20 to under 80¢, 80¢ or more |
| Optional UTC clock time | [00,06), [06,12), [12,18), [18,24) |

If a stratum has counts *a* before and *b* after, each before observation receives *b* / (*a* + *b*) and each after observation receives *a* / (*a* + *b*). This gives the stratum total weight *ab* / (*a* + *b*) in both periods. A stratum present only once receives zero weight. We take the median of each period’s weighted product-limit curve, using weighted response and risk counts, then difference those medians. This targets the overlapping observed mix. Removing unsupported cells changes the population being compared.

For the historical period 16 of 18 observed strata overlap, of which six have fewer than five shocks on at least one side. The effective sample sizes from squared weights are 190.4 and 153.0 before and after. Absolute mean differences divided by pooled baseline standard deviations are at most 0.037 after adjustment. Adding time bands leaves 38 shared cells, 33 sparse. In the ±24 h window the three-way adjustment leaves a lifetime difference of 0.199 standard deviations, and every shared four-way cell is sparse. Exact balance in categories leaves some imbalance within categories. The three baselines can themselves be associated with the regime. Weighting does not make policy assignment random.

We resample all occupied UTC hours independently within each side of each cutoff, preserving shocks in the same hour together. Each draw recalculates stratum counts and weights. We use 2,000 draws, seed 421 and pointwise percentile limits, rounded to the nearest millisecond in the tables. A draw without support or a median contributes no finite difference. We suppress an interval if fewer than 95% of draws are estimable and retain the finite counts in the output. This resampling describes variation within these two observed periods and does not model clock uncertainty, possible dependence across the split or uncertainty in the date selected.

As an additional sensitivity to serial dependence, we group occupied observations in nonoverlapping three- and six-hour blocks anchored to the switch. The historical three-characteristic estimate has intervals [73, 152] and [81, 160] ms. Only 14 and 7 six-hour blocks contribute before and after, with partial blocks at the sample edges. Coarser resampling is a diagnostic with limited precision.

## Would a different date look similar?

The table applies the same ±24 h comparison at 11:00 UTC on every date. Each cell gives the apparent drop in milliseconds and its pointwise 95% hour-block interval. The dates marked partial lack full coverage at the archive edges and are excluded from rankings.

| August 2026 | Eligible before / after | Original | Matched before / after | Three-characteristic adjustment |
|---|---:|---:|---:|---:|
| 8, partial | 7 / 26 | −68 [−200, −13] | 5 / 7 | −82 [−239, −20] |
| 9 | 26 / 107 | 9 [−61, 99] | 24 / 96 | 9 [−52, 113] |
| 10 | 107 / 153 | 17 [−43, 81] | 103 / 145 | 13 [−59, 72] |
| 11 | 153 / 155 | −1 [−45, 57] | 153 / 153 | 7 [−45, 64] |
| 12 | 155 / 188 | 16 [−42, 58] | 154 / 188 | 24 [−23, 72] |
| 13 | 188 / 145 | −14 [−65, 39] | 184 / 145 | −18 [−61, 31] |
| 14 | 145 / 92 | 40 [−12, 102] | 145 / 89 | 17 [−35, 76] |
| 15 | 92 / 7 | 13 [−134, 117] | 54 / 7 | 16 [−137, 144] |
| 16 | 7 / 70 | −82 [−194, 57] | 6 / 30 | −173 [−333, −22] |
| **17, actual** | **70 / 105** | **151 [91, 211]** | **67 / 101** | **151 [94, 196]** |
| 18 | 105 / 67 | −8 [−40, 41] | 96 / 65 | −14 [−56, 35] |
| 19 | 67 / 1,293 | −22 [−63, 9] | 67 / 1,175 | −13 [−53, 22] |
| 20 | 1,293 / 2,101 | 5 [−6, 13] | 1,293 / 2,101 | 5 [−5, 12] |
| 21, partial | 2,101 / 1,130 | 8 [−2, 17] | 2,101 / 1,130 | 7 [−2, 15] |

August 17 has the largest drop among the 12 fully covered dates. By **absolute** change it ranks first on the original measure and second after matching. The larger opposite change on August 16 rests on only six retained pre-cut shocks. No date is removed for having a sparse sample. The ±11 h exercise in the JSON covers all 14 dates and also ranks August 17 first by positive drop, although the original August 15 estimate of 153 ms is nearly as large with only two eligible post-cut shocks.

Adjacent ±24 h comparisons reuse an entire day. The dates also differ in activity and coverage, and the archive spans a separate resolution-rule change on August 14. The rankings are a descriptive check on the choice of cutoff. No randomization probability follows from them. The archive’s Polymarket receipt-minus-source floor is informative about stability of the combined clock and delivery path. It cannot verify the Binance component. The reported reduction can coexist with uncertainty about order, stamping stage and the policy’s causal contribution.

## Reproduction

Run from the repository root with Python 3.11 or later and the project dependencies. These commands read only local files. The tests use simulated arrays and exact rational arithmetic.

```bash
.venv/bin/python -I -c 'import sys,runpy; from pathlib import Path; sys.path.insert(0,str(Path.cwd())); runpy.run_module("tools.signal_lab.regimes",run_name="__main__")'
.venv/bin/python -I -c 'import sys,unittest; from pathlib import Path; sys.path.insert(0,str(Path.cwd())); sys.path.insert(1,str(Path.cwd()/"tests")); unittest.main(module=None,argv=["unittest","test_signal_regimes","-v"])'
```

The JSON names the pointwise methods `raw`, `tie_stable`, `overlap` and `overlap_time`. The scripts preserve the original event tables and [historical analysis plan](../analysis-plan.md).
