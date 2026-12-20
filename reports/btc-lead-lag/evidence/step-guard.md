# What does a wider clock-step exclusion buy?

**December 19, 2026 · X17, retrospective diagnostic**

## Design

Claude found that the calibration misses at 20 and 25 ms sat just before windows flagged for a clock step. The following checks use the same estimated minute floors, interpolation and bounds. All exclusions use only the fit's step flags and receipt times. The simulated event time and planted bad-stamp indicators enter only the scoring step.

- **Original.** Reproduce all seven added Binance processing delays in [calibration.json](calibration.json) with seeds 0–4. Each two-hour simulation includes a 40 ms receiver step at minute 60.
- **Off-grid.** Repeat on seeds 5–9 with the same step 23 seconds later. This changes the clock-step phase relative to the minute grid, but on different seeds, so the comparison cannot separate phase from the simulated path.
- **No step.** Remove the step with the same seeds 5–9. A systematic delay can violate the cap without creating a change for the step detector to find.

Compare three exclusions, each applied to the existing fitted intervals.

1. The original exclusion omits receipt windows marked by the model. It flags both sides of a jump over 20 ms in the estimated common floor.
2. Claude’s wider exclusion also omits the receipt minute immediately before and after each flagged run.
3. An interpolation check omits the original windows and any other receipt whose fitted floor assigns a positive interpolation weight to a flagged window center. For consecutive populated windows this can remove half of each adjacent minute. Empty floor windows are skipped as in the underlying fit.

All three exclusions are retrospective. A jump detected in a later minute can change earlier eligibility. A live process would have to delay a verdict or mark revised observations explicitly.

A miss exceeds 1 µs beyond a bound, or the interval is empty. Calculations subtract integer nanoseconds before conversion. The denominator includes correctly stamped Binance messages outside the original flagged windows. Report the extra messages excluded, the misses left, the distance to the nearest endpoint among misses with nonempty intervals, and interval width among all eligible nonempty intervals. Quantiles pool messages, with no claim of independent trials.

This follow-up was designed after inspecting the original calibration. Its fresh simulated paths evaluate those specific interventions only.

## Findings

At +20 and +25 ms all misses outside the original guard occur in seed 3, one minute before the first flagged minute. Both additional exclusions remove all of them. The interpolation rule removes roughly half as many observations as widening by one full minute. This is a fix for a narrow pattern within these simulations. With no added processing, either guard discards thousands of correctly covered events for no reduction in misses.

| Added processing | Original eligible | Original misses | Wider guard removed | Wider misses left | Interpolation removed | Interpolation misses left |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 ms | 1,061,789 | 0 | 17,907 | 0 | 8,974 | 0 |
| 20 ms | 1,061,787 | 489 | 17,905 | 0 | 8,975 | 0 |
| 25 ms | 1,061,788 | 728 | 17,904 | 0 | 8,976 | 0 |
| 28 ms | 1,061,787 | 129,961 | 17,903 | 127,538 | 8,975 | 128,312 |
| 30 ms | 1,061,788 | 1,059,852 | 17,903 | 1,041,949 | 8,976 | 1,050,876 |
| 35 ms | 1,061,790 | 1,061,790 | 17,903 | 1,043,887 | 8,977 | 1,052,813 |
| 40 ms | 1,061,790 | 1,061,790 | 17,895 | 1,043,895 | 8,976 | 1,052,814 |

To find a filtered miss rate, divide remaining misses by original eligible messages less the removed count. Both removal columns include only correctly stamped events. The JSON also gives raw counts of all additional rows withheld, including corrupted stamps.

At **+30 ms**, 99.82% of the original eligible intervals miss the true event. The median distance beyond the interval among misses is **1.598 ms**, the 95th percentile is **2.147 ms**, and the maximum is **21.692 ms**. Median interval width is **76.403 ms**. A high miss frequency and a small typical error can coexist. Widening the step guard still leaves 1,041,949 misses out of 1,043,885 retained events (99.81%).

On the additional off-grid runs, neither +20 nor +25 ms has a miss even before widening. These runs use other seeds, and all original misses came from seed 3, so this does not show that the step’s phase matters. Each full-minute expansion discards 17,998 eligible observations. At +30 ms, 1,040,996 misses remain after widening. On the paired no-step runs the model flags no step at all. At +30 ms, 1,076,814 of 1,078,668 eligible intervals (99.83%) miss the true time.

**Use in practice.** Report original and filtered results together, alongside the fraction withheld. A step exclusion handles local ambiguity near jumps. A persistent cap error can pass every step check. Evaluating a cap requires independent timing evidence or explicit sensitivity analysis. These simulated rates do not estimate real-world prevalence.

## Reproduce

After `signal_lab.calibration`, run `run_ie421_module signal_lab.step_guard` using the [project setup](../../../tools/signal_lab/README.md). The [analysis](../../../tools/signal_lab/step_guard.py) checks each original run’s eligible count, misses, empty intervals and maximum miss against the existing calibration. [Results](step-guard.json) include all per-seed counts and pooled summaries. [Tests](../../../tests/test_signal_step_guard.py) cover guard edges, overlapping runs, missing centers, interpolation weights, precision and denominators.
