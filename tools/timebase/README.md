# Cleaning cross-venue timestamps (`tools/timebase`)

A message from a venue carries two times: the venue's own stamp, read from the venue's clock, and the
receipt stamp, read from the receiver's clock. Their difference mixes two things that one-way data cannot
separate: the offset between the two clocks and the delivery delay. This package fits a statistical model
to that difference. It estimates what the data identify, bounds what they do not, flags messages that
cannot be trusted, and writes every message out again with cleaned times and an interval on each.

Nothing here sends orders or contacts a venue. It reads recorded files only.

## Run it

```bash
.venv/bin/python -I tools/clean_timestamps.py recorder --day 2026-11-07 --hour 4 --out data/local/timebase/autumn-2026-11-07
```

```bash
.venv/bin/python -I tools/clean_timestamps.py table my_feeds.csv --receiver-site "N. Virginia" --site binance=Tokyo --site polymarket=London --out data/local/timebase/mine
```

```bash
.venv/bin/python -m unittest tests.test_timebase
```

| Subcommand | Reads |
|---|---|
| `recorder` | Part of a day of the October 17 to November 8 recording that the study uses, once `tools/signal_lab/recorder_fetch.py` has downloaded it |
| `table` | Any CSV or Parquet file with a `feed` column, a receipt column (`recv`) and, where the feed has one, a venue-stamp column (`venue`). Times may be ISO text or integer nanoseconds |
| `live` | A run of this project's own recorder, `tools/speed_bump/live_recorder.py` |
| `simulate` | Nothing. It writes the same outputs for synthetic feeds whose clocks are known |

A run takes a few seconds per million messages.

## The model

For every message, receipt − venue stamp = δ(t) + D, with D ≥ 0.

- δ(t), the receiver's clock minus the venue's clock, moves slowly (drift) and sometimes jumps (a step).
- D, the delay from the venue's stamping point to the receiver's, is never negative.

Three things follow.

1. **The floor of the difference, per window, is δ plus the fastest messages' delay.** The floor is the
   1st percentile of a 60-second window's distinct (receipt, venue) pairs, so fills that share both stamps
   count once. A window that jumps away from its neighbours and back is replaced by the median of the five
   windows around it; a lasting step survives. The model never splits δ from the delay. It bounds them:
   - physics: the delay is at least the great-circle distance at the speed of light;
   - a route assumption: the fastest messages' delay is at most 2 × the fiber time plus 10 ms;
   - claimed clock errors, when given: |clock − true time| ≤ the claim.

   Each bound is a difference constraint between two clocks. The model solves them together as shortest
   paths in a small graph, one graph per window, with true time, the receiver and each venue as nodes. The
   result is the tightest interval they imply for every clock and every pair of clocks. A negative cycle
   means the evidence contradicts itself, and the window is flagged.
2. **Excess delay is clock-free.** Excess delay is the difference minus its floor: how late a message was
   compared with the fastest messages near it. The clock offset cancels.
3. **Two or more stamped feeds on one receiver separate the receiver's clock from the venues'.** All floors
   move with the receiver's clock. Their common movement, fitted by alternating medians, is the receiver's
   drift. Removing it gives a steadier reference clock for every feed of that receiver, receipt-only feeds
   included. What each floor does beyond the common movement shows how steadily the venue clocks, and the
   routes, held against each other.

A receipt-only feed gets one bound: the event happened no later than receipt minus the shortest possible
delay. The same lower-envelope idea goes back to Paxson (SIGMETRICS 1998) and to Moon, Skelly and Towsley
(INFOCOM 1999).

## Outputs

| File | What it holds |
|---|---|
| `summary.json` | Per feed: floors, bounds on receiver − venue clock and on venue − true time, excess-delay percentiles, flag shares. Per pair: floor gap, its p5–p95 stability and the clock-offset interval. The receiver: drift range, steps, clock bounds, contradictions. Plus the assumptions used. |
| `windows.csv` | Every window: message counts, raw and despiked floors, common drift, residuals, all bounds, late share, step and contradiction flags. |
| `tape.parquet` | Every message from every feed, in the order it reached the receiver. See below. |
| `diagnostics.png` | Four panels:<br>A. Floors, with the bounds that the assumptions give.<br>B. The floors' common movement. This is the receiver's drift only if the venue clocks and fast routes are steady; congestion shared by all feeds looks the same.<br>C. Each floor after removing that common movement and its own level.<br>D. Share of in-sequence messages more than 100 ms above the floor. |

`tape.parquet` columns: `feed`, `row` (the row in the input file); `recv_ns`, `venue_ns` (as recorded);
`known_ns` (receipt on the reference clock, the receiver's clock minus its estimated drift, which is
`drift_ms`); `event_lo_ns`, `event_hi_ns`, `event_ns` (the event on the reference clock: bounds, and their
midpoint, or the upper bound where nothing bounds the delay from above); `recv_minus_venue_ms`,
`floor_ms`, `excess_ms`; `offset_lo_ms`, `offset_hi_ms` (bounds on receiver − venue clock at that
message). Flags:

| Flag | Meaning |
|---|---|
| `late` | More than 100 ms behind the window's floor. |
| `out_of_sequence` | Its venue stamp is older than one the receiver already had from that feed. This is often a re-sent or snapshot quote. On a feed that carries several instruments, it can also be ordinary interleaving. |
| `stale` | Same as `out_of_sequence`; kept so older code keeps working. |
| `same_venue_stamp` | Same venue stamp as the feed's previous message. That alone does not make it a duplicate. |
| `suspect` | More than 100 ms ahead of the floor, faster than the fastest messages: the venue stamp is probably wrong. |
| `receipt_capped` | Its own receipt tightened the upper bound. Every message must satisfy event ≤ receipt − minimum delivery time, and here that cut more than the window's floor did. |
| `floor_imputed` | Its window had no floor of its own, so the floor came from the common term plus the feed's usual level. |
| `step_window` | Received in or next to a window where the floors' common term stepped; bounds there are not reliable. |
| `inconsistent` | Its bounds are empty: the clock claims or the minimum delivery time contradict the floors. |

Codex added `receipt_capped`, `same_venue_stamp`, `out_of_sequence` and `floor_imputed` on Dec 17, 2026, with tests.

Use `known_ns` as the as-of time in a backtest: it is when the message could first have been acted on. Use
the event interval to order events across venues. A lag between two venues measured on their own stamps
converts to a true lag by subtracting the pair's clock offset; `Fit.lag_interval_ms` does this.

## Assumptions to set

| Flag | Default | Role |
|---|---|---|
| `--receiver-site`, `--site FEED=SITE` | none | Both are needed for two-sided bounds. A name from `geo.SITES` or `lat,lon`. |
| `--propagation-index` | 1.0 | 1.0 is light in vacuum, which is pure physics; 1.47 assumes fiber all the way. |
| `--route-factor`, `--processing-ms` | 2.0, 10 | Cap on the fastest messages' delay. The upper bound on the delay is the weakest assumption, so try several. |
| `--clock-error NAME=MS` | none | A claimed clock error for a feed or for `receiver`, such as a PTP or chrony bound. |
| `--window-s`, `--quantile` | 60, 0.01 | Floor estimation. |
| `--late-ms` | 100 | Threshold for `late` and `suspect`. |
| `--no-dedrift` | off | Keep every time on the receiver's clock as recorded. |

## Validation

**Synthetic feeds with known clocks** (`tests/test_timebase.py`). The receiver's clock follows a
random walk plus 10 ms/h and steps by 40 ms. Delays are heavy-tailed and bursty and arrive in order, and
1 in 10,000 venue stamps is wrong. Results:

- The bounds contain the true clock offset and the true event time for every message with a correct venue
  stamp outside the step windows. A Dec 18 rerun over five seeds (1.62 million stamped messages) found the
  same.
- Empty bounds (`inconsistent`) mark only wrong stamps: across the five seeds, 182 of the 187 planted bad
  stamps and no correct ones. The other five got bounds that missed by up to 808 ms, so a non-empty
  interval does not prove a stamp right.
- Inside a step window the bounds can fail, which is why those windows are flagged. In one seed, 1,377
  Binance messages had a lower bound up to 11.7 ms above the truth (1 µs tolerance). A 40 ms step can lift a window's floor
  by up to 40 ms, and Binance's simulated fastest route sits only 28.1 ms under the model's route cap.
- The common movement tracks the receiver's clock within 1.4 ms (p99).
- The step is found at the right minute, sized 40 ms.
- `late` has precision and recall above 99.9%.
- A constant error in a venue's clock leaves every cleaned time unchanged.
- True clock claims tighten the bounds; claims that contradict the floors are flagged.
- A fixed delay beyond the cap goes unflagged without claims. With 60 ms more Binance processing, every
  interval stays nonempty, the same wrong stamps are flagged as before, and over 99% of the correct ones
  miss. Misses spread once the extra processing reaches the 28.1 ms between Binance's fastest route and
  the cap: 12% at +28 ms and 99.8% at +30 ms (`reports/btc-lead-lag/evidence/calibration.json`). True
  ±5 ms venue claims flag the delay from 69.2 ms, as the formula under Limits predicts. A receiver clock
  held at true time and claimed within 1 ms lowers that to 37.1 ms.

**Two blocks of the autumn recording**, each 04:00–06:00 UTC. One server stamped Binance trades and
Polymarket quotes on arrival, in whole milliseconds. Its location is not published, so every bound on a clock
offset is one-sided. The files also hold only one receipt clock, so nothing independent checks the drift
estimate here; the synthetic feeds above are the check on that.

| | November 7 | October 19 |
|---|---:|---:|
| Messages, Binance and Polymarket | 22,151 and 1,831,746 | 30,552 and 2,685,766 |
| Binance floor, median (p5–p95) | 127 ms (126–128) | 123 ms (119–132) |
| Polymarket floor, median (p5–p95) | 10 ms (9–11) | 29 ms (16–34) |
| Gap between the floors, median (p5–p95) | 117 ms (116–118) | 96 ms (88–115) |
| Common movement, range | 2 ms | 14 ms |
| Polymarket messages over 100 ms late | 0.9% | 1.0% |

- **November 7 is what a steady recording looks like.** Both floors hold within 2 ms for two hours.
- **October 19 is not, and the cause is visible.** Polymarket's floor jumps by more than 5 ms eleven times, and
  all eleven fall on a five-minute mark, when the recorder subscribes to the next contract. That timing points
  to the new subscription, not to either clock.
- **The model cannot tell that from a moving receiver clock.** With two stamped feeds it puts half of each jump
  into the common movement: an 18 ms fall at 05:05 becomes a 9 ms fall in the estimated drift. See Limits.
- The floors allow the receiver's clock to be at most 127 ms ahead of Binance's and at most 10 ms ahead of
  Polymarket's on November 7. With the server's location unknown, nothing here bounds either one from below.

The summaries and diagnostics are in [autumn-2026-11-07](../../reports/timebase/autumn-2026-11-07/summary.json)
and [autumn-2026-10-19](../../reports/timebase/autumn-2026-10-19/summary.json).

## An archive's own receipt clock (`pmdata.py`)

`pmdata.py` applies the same floors to the PMData archive behind the August study, Aug 8–21, 2026. That archive stamps every Polymarket message and Chainlink report with its collector's receipt time.

It answers two questions:
- **Did Polymarket's stamps shift against that clock when the taker delay changed?** This is the change from 250 to 50 ms on Aug 17 at 11:00 UTC. The same hour on every other day serves as a placebo.
- **When did the archive's own clock or capture misbehave?**

The findings are in `reports/timebase/pmdata-aug2026/README.md`:
- Polymarket's stamps moved by less than 0.1 ms across the switch.
- The archive's clock left its usual level for about two hours twice, on Aug 14 and Aug 19, by up to −53 ms and +59 ms.
- The archive missed most messages in seven stretches.

```bash
.venv/bin/python -I tools/timebase/pmdata.py --raw data/local/speed-bump/raw
```

## Limits

- The clock offset is bounded, never estimated: each feed's interval is as wide as the gap between its two
  delay bounds, and a pair's interval is the sum of both feeds' gaps. Only clock claims or a receiver near the
  venue narrow it. Differences between periods are identified when the offset holds still, which panel C
  shows.
- A fixed extra delay cannot be seen in one-way stamps. Make every delay of a feed c longer, its events c
  earlier and its clock c ahead, and every stamp pair stays the same. Floors, message order and gaps cannot
  separate the two histories, and neither can a second feed on its own clock. Combining the same one-way
  differences around a loop adds nothing, because the loop sums to zero by construction. Only an
  independent restriction helps: a clock claim, a message the venue receives and stamps, or a cause of
  known origin. When the shift changes slowly, a drifting route looks the same as a drifting venue clock.
  - Without claims, nothing can object. The clock graph is a star around the receiver, so no window can be
    inconsistent. Single messages still conflict with their floor, which is how wrong stamps are caught. A
    fixed delay, though, moves each message and its floor together.
  - Claims can catch it. Write v for how far a feed's floor delay exceeds its cap.
    - With a receiver claim e_R and a venue claim e_V, windows turn inconsistent once
      v > e_R + e_V − (receiver clock − venue clock).
    - Through a second venue W, with claims on the venue clocks only, v must exceed (W's floor delay − W's
      physical minimum) + e_V + e_W + (venue clock − W's clock).
  - A second stamp on the same clock locates part of the delay.
- With two stamped feeds, a change in one feed's route or clock moves the common drift by half its size, as
  on October 19. Three or more stamped feeds let the median reject it.
- The floor follows the receiver's clock to within one window. Congestion that lasts longer than two
  windows raises the floor and makes the lower bound too high; `late_share` in `windows.csv` shows where.
- What a venue stamp means matters: trade time, publish time or the time of a snapshot's last change.
  `stale` catches re-sent quotes, not every difference in meaning. It compares stamps within a feed, so
  a feed that mixes many instruments may deliver one instrument's older event after
  another's newer one; give each instrument its own feed when that matters.
