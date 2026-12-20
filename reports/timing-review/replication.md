# Independent review of the original measurements

This review concerns the December 19 version of Signal & Delay, before subsequent revisions. [Independent code](../../tools/timing_review/independent.py) reads existing event windows, labels, recordings and August settlement inputs without importing the original analysis modules. The shock identities and cached books still come from the original pipeline. This tests the scoring and interpretation conditional on those inputs. It is not a fresh sample or a second full reconstruction of both feeds. See the [numerical transcript](replication.txt) and [separate audit of the recorder](audit.md).

## What replicated

The program verifies the original 250 ms hit labels from quote paths, owner and contract alignment, at most three controls per shock, and at least five seconds between a control and any detected shock in its sample. A positive daily mean is descriptive. It does not mean that each day individually clears an uncertainty threshold.

| Venue-time sample | Complete matched sets | Matched move | After replacing the trend window | Leave one date out, range | Positive dates with original controls |
|---|---:|---:|---:|---:|---:|
| August 8–13 | 705 | +2.413¢ | +2.043¢ | 2.100–2.690¢ | 6 of 6 |
| August 14–21 | 4,375 | +3.959¢ | +3.519¢ | 3.856–4.274¢ | 8 of 8 |
| October 17–November 8 | 8,630 | +1.151¢ | +0.979¢ | 1.105–1.186¢ | 23 of 23 |

The original contrast subtracts the move in the interval from 500 to 250 ms before the detector. The alternative subtracts the immediately preceding quarter second. All 37 daily means stay positive under that alternative. The second August sample concentrates 92.4% of shocks on three dates. Omitting those dates together leaves 347 matched sets averaging +5.23¢.

### The word “quiet” changes the sample

The headline uses non-shock comparison times in the same contract, most of which do not pass the separate quiet criterion of a fresh absolute 100 ms Bitcoin return below 0.5 bp. Applying that extra criterion changes which sets retain any eligible controls. It tests a different comparison population.

| Sample | Quiet draws / all draws | Matched sets retained | Mean | Positive / supported dates |
|---|---:|---:|---:|---:|
| August 8–13 | 188 / 2,670 | 120 | +1.96¢ | 6 / 6 |
| August 14–21 | 4,245 / 19,194 | 1,730 | +3.62¢ | 6 / 7 |
| Autumn | 7,063 / 37,272 | 2,946 | +1.00¢ | 22 / 23 |

Two means are nonpositive, August 16 (one set) and October 24 (87 sets). One August date has no retained set. Keep the original 37 of 37 finding tied to its exact sampling rule.

## What does a clock threshold mean?

Hold the complete matched sets fixed. For every set choose one relative clock shift shared by its shock and controls, independently across sets, that minimizes the signed contrast in cents. The December 19 adverse curve tried shifts in 5 ms steps. The [current paper](../btc-lead-lag/signal-and-delay.md) uses the refined search below. An integer millisecond quote can enter at the exact left edge while the baseline must be strictly earlier. For a noninteger shift, the result is constant until the next integer. We therefore checked each integer and a representative half-millisecond inside each interval. This enumerates all possible shifts of the stored millisecond paths, given the estimator. We still report the first **tested radius** on a 5 ms grid.

| Sample | Original lower band reaches zero | Refined hourly lower reaches zero | Refined point reaches zero | Refined daily lower reaches zero |
|---|---:|---:|---:|---:|
| August 8–13 | ±85 ms | ±85 ms | ±105 ms | ±85 ms |
| August 14–21 | ±135 ms | ±135 ms | ±145 ms | ±135 ms |
| Autumn | ±60 ms | ±55 ms | ±65 ms | ±50 ms |

On the autumn path the refined estimate at ±50 ms is +0.1909¢, with an hourly band from +0.0555 to +0.3264. At ±55 ms it is +0.1204¢, with a band from −0.0127 to +0.2534. The point remains positive after the interval includes zero. Whole-date resampling is less reassuring. The simultaneous family keeps the original fixed and uniform grid curves and adds the refined adverse minima. These are within-sample sensitivity calculations with 2,000 draws, seed 421. This threshold cannot be applied to the binary hit rates in [the missing-outcome experiment](missing-methods.md).

## Falsification and timing

All 12 venue-clock falsification intervals reproduce from cached labels using whole-hour resampling. Excess in percentage points follows below. The prior test ends 250 ms before the shock. It is not the final 250 ms before the shock.

| Sample | −500 to −250 ms | Shift −10 s | Shift +10 s | Reverse |
|---|---:|---:|---:|---:|
| August 8–13 | +7.80 | +0.16 | +0.94 | +0.09 |
| August 14–21 | +6.03 | +2.77 | +2.09 | +0.32 |
| Autumn | +5.09 | +0.77 | +0.38 | +0.23 |

The pre-trigger and reverse checks fail the original screen throughout. All four fail in the main August sample. A small reverse excess is compatible with a low unconditional Bitcoin jump rate. A shifted window result speaks to that null only. A detector built on a trailing return also need not mark the beginning of the price move.

The August 17 comparison inside August 14–18 used 211 and 160 eligible anchors from 277 and 222 detections. Counting hits before censoring at ties gives 184 and 75 ms. Full August gives 190 and 95 ms. Using only completed responses gives 172.5 and 65.5 ms in the narrow window. The autumn median from 9,546 eligible anchors with 8,055 observed responses is 278 ms with censoring and 232 ms among responders. Measuring completed pairs from the last Bitcoin trade rather than the detector grid gives 252 ms. The first-response estimate requires assumptions about censoring and must not be treated as a physical latency.

## Is the apparent 87 ms change a clock correction?

The timing statistic is a median of excess histogram mass from candidate pairings. Keep the nearest compatible price departure, the +10 s comparison and the published interpolation. Vary which bins enter. Values below are calculated from the released rounded histogram, with positive values meaning the print was stamped later than the quote.

| Candidate bins | August | Autumn |
|---|---:|---:|
| Quote first, within 400 ms | +107.35 ms | +20.24 ms |
| Both orders, within 400 ms | +53.80 ms | −8.16 ms |
| Both orders, within 600 ms | +41.84 ms | −15.92 ms |

Of the positive excess mass in the full histogram, 40.0% in August and 57.1% in autumn lie on the quote-later side. Conditioning on one order hides that mass. The distributions differ. The files do not identify an 87 ms change in the meaning of either clock or a unique timestamp correction. Multiple prints can select a single quote. The [IETF discussion of synchronization, resolution and timestamp location](https://www.rfc-editor.org/rfc/rfc7679.html#section-3.7) explains why clock and measurement errors must be considered separately from transport.

### A separate matching check

The [four August dates](../btc-lead-lag/evidence/print-pairs.json) and [13 autumn contracts](../btc-lead-lag/evidence/recorder-book.json) in the main study provide a second check. Requiring the same price and size, allowing either order and using one-to-one assignments gave medians of +110 and +21 ms. The nearest matches gave +95 and +20 ms. The checks use narrower samples than the histogram above. They support a decline among closely matched candidates. Without a shared execution identifier, the matching remains provisional. Claude Code also reviewed the one-to-one comparison.

## Settlement and benchmark definition

The [official changes](https://docs.polymarket.com/changelog/predictions) move the five-minute reference from 30 seconds to 60 seconds at 00:00 UTC on August 14. The hold changes on August 17 and September 4 are separate events. Using time-weighted Binance prices and the stored winner, the matching window has fewer disagreements on every date. Removing the final 30 seconds of the early sample leaves +2.34¢ versus +2.13¢ removing the full minute. Only seven matched sets remain inside the final 30 seconds.

| Period | Comparison set | Last Binance | 30 s Binance | 60 s Binance | 60 s Chainlink |
|---|---|---:|---:|---:|---:|
| August 8–13 | All 1,724 eligible winners | 182 | 115 | 179 | — |
| August 8–13 | 1,569 exact pairs | 172 | 107 | 165 | 96 |
| August 14–21 | All 2,265 eligible winners | 259 | 188 | 115 | — |
| August 14–21 | 2,019 exact pairs | 238 | 176 | 110 | 0 |

Exact pairs require archived 60-second Chainlink values at both boundaries. We use the earliest received value for an identical observation timestamp. The 60-second oracle is an alternate benchmark before August 14. Agreement with the later settlement feed is expected by construction. The 110 remaining Binance mismatches demonstrate that matching an averaging window does not make two price feeds identical. Contract outcomes provide no independent validation of millisecond synchronization.

## Interpretation for presentation

A wider autumn response survives the tested constant shifts. It cannot distinguish changes in message handling, the distribution of shocks or the economics of the quotes. The study identifies repeatable association on recorded data and the limits of ordering messages. It cannot assign a causal lag to the rule change. The autumn first-response median of 278 ms exceeded the prespecified August range of 75 to 184 ms.
