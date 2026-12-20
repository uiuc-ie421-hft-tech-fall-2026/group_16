# Polymarket's stamps against PMData's receipt clock, Aug 8–21, 2026

Claude, Dec 18, 2026: task C1 in `COORDINATION.md`. Revised the same day to apply Codex's review R9, and extended by tasks C4 and C5.

Outputs:
- [figure](floors.png) and [summary.json](summary.json): C1;
- [edges.json](edges.json): C4, the low-throughput stretches to the second;
- [trade-gap.md](trade-gap.md) and [trade-gap.json](trade-gap.json): C5, why trades sit higher.

## The question

PMData's collector stamps every Polymarket message and every Chainlink report with its own receipt time.
- **What receipt minus source stamp measures:** the collector's clock minus the source's clock, plus the delivery delay.
- **The floor:** the 1% quantile per minute, over distinct (receipt, stamp) pairs.
- **What moves the floor:** a change in either clock, or a change in the fastest path.

The "clock-free" comparison of response times across the taker-delay change assumes that the offset between Polymarket's and Binance's clocks stayed the same. In that comparison, the response time fell from 184 to 76 ms when the delay went from 250 to 50 ms, on Aug 17 at 11:00 UTC.
- **What this tests:** whether the floor of receipt minus Polymarket stamp moved at the switch. That is the Polymarket half of the assumption, as far as a floor can show it.
- **What it can't test:** the Binance half, because the Binance archive has no receipt times.

## Findings

1. **The floor of receipt minus Polymarket stamp did not move at the taker-delay change.** Change in the price-change floor across Aug 17 at 11:00 UTC:

   | Window | Aug 17 | Other 13 days, median absolute change | Share of days with a change at least as large |
   | --- | --- | --- | --- |
   | Hour after minus hour before | +0.08 ms | 0.13 ms | 0.64 |
   | Six hours after minus six hours before | −0.01 ms | 0.12 ms | 0.93 |

   - **Gap between message types:** the trade-minus-price-change gap moved −0.15 ms. On the other days, the change was at most 0.54 ms.
   - **Reading:** the simplest explanation is that Polymarket's clock, its stamping and the fastest route all held.
   - **What a floor can't rule out:** two changes that cancel in the same minute, such as Polymarket's clock and the collector's clock stepping by the same amount.
   - **What Chainlink adds:** it shares the receipt clock and moved −6.3 ms (1 h) and +7.4 ms (6 h) across the switch. On the other days its median absolute change was 12.7 ms and 9.0 ms, so these are ordinary. Chainlink can therefore rule out only a step in the collector's clock larger than about 15 ms.
2. **The price-change floor is 3.5 ms.**
   - **What it contains:** the floor is the collector-minus-Polymarket clock offset plus the fastest delivery time.
   - **What it can't tell you:** with the offset unknown, it bounds neither the distance to Polymarket's servers nor the delivery time. A 3.5 ms floor fits a 1 ms path with the collector's clock 2.5 ms ahead, or a 20 ms path with the collector's clock 16.5 ms behind.

   | Message type | Median floor | p5–p95 |
   | --- | --- | --- |
   | Price changes | 3.5 ms | 2.9–4.5 ms |
   | Book snapshots | 4.2 ms | 3.4–5.2 ms |
   | Trades | 6.3 ms | 5.6–7.0 ms |

3. **Trade messages arrive later than book changes; trades are not stamped earlier.** This is C5; details in [trade-gap.md](trade-gap.md).
   - **The gap is real:**
     - the trade floor sits 2.7 ms above the price-change floor;
     - matching the number of messages per minute leaves it at 2.7 ms;
     - it is the same in quiet and busy minutes, so it is not an artefact of the floor estimate.
   - **It grows up the distribution:** 2.7 ms at the 1% quantile, 4.2 ms at the median.
   - **Each trade's own book change comes first.**
     - Pairing rule: the change that shrinks the trade's price level by exactly its size. Half of trades pair this way.
     - The book change carries the earlier stamp in 91% of pairs, a median 95 ms earlier.
     - It also arrives first, a median 103 ms before the trade message.
   - **Likely mechanism, not established:** Polymarket updates the book at the fill and stamps and publishes the trade print in a later step. The earlier reading here, "trades carry an earlier stamp", was wrong.
   - **For the study:** quote responses use price changes, so the main results don't depend on this. Timing based on trade prints runs about 0.1 s behind the matching book change, 79–161 ms by day ([fill-pairing.md](fill-pairing.md)).
   - **A small dip:** the gap fell by about 0.3 ms between Aug 14 and Aug 18. It does not line up with either dated change.
4. **The archive's receipt clock left its usual level twice.** Deviations are measured against each feed's own floor over the three hours on either side, not against true time.

   | Episode (UTC) | Length | Polymarket floors | Chainlink floor |
   | --- | --- | --- | --- |
   | Aug 14, 11:03–12:51 | 109 min | −21 ms median, −53 ms at worst | −14 ms (standard error 6) |
   | Aug 19, 03:04–04:57 | 114 min | +26 to +28 ms, +59 ms at worst | +24 ms (standard error 6) |

   - **Aug 14:**
     - The floors went negative: receipts were stamped before the events they record. So at least one clock was wrong by more than the delivery time.
     - Chainlink is an independent source, and its floor moved the same way. The likeliest reading is that the collector's clock fell behind. Polymarket's and Chainlink's clocks both jumping ahead together is less likely.
     - The floors then recovered gradually.
   - **Aug 19:** the floors rose. Either the collector's clock ran ahead, or something at the collector's end slowed every path. The data can't tell which.
   - **Effect on the study:**
     - The venue-clock results are unaffected, because they time events by Polymarket's own stamps.
     - Results that use receipt times in these windows are shifted by tens of milliseconds against the surrounding hours. Their absolute error is unknown.
5. **Polymarket's message rate fell below 10% of normal, and trades stopped.** This is C4; details in [edges.json](edges.json).
   - **Scale:** 263 minutes, in seven stretches at the minute level.
   - **To the second:**

     | Day | Price changes under 10% of normal (UTC) | No trades (UTC) |
     | --- | --- | --- |
     | Aug 13 | 04:31:06–04:44:30, 04:47:37–04:50:36, 04:58:08–04:59:59, 05:18:20–05:22:12, 05:24:45–06:01:18, 06:03:37–06:08:18 | 04:31:01–04:44:32, 04:47:34–06:10:22 |
     | Aug 19 | 04:02:01–04:36:09, 04:44:04–05:40:12, 09:03:26–10:52:36 | 04:01:55–04:36:12, 04:43:58–05:40:16, 09:03:42–10:54:38 |

   - **Trades stopped completely.** On Aug 13 there were none for 83 minutes, including about 40 minutes when price changes were back at normal rates.
   - **The collector stayed connected.**
     - A resolution message arrived for every 5-minute market that closed inside these stretches: 22 in the 109 minutes from 09:03 on Aug 19.
     - Book snapshots for new markets arrived too.
     - Chainlink reports kept arriving at their usual rate.
   - **Reading:** the pattern points to Polymarket's order flow nearly stopping, as in an outage or trading halt on Polymarket's side, rather than to the collector losing its connection. The archive has no sequence numbers, so messages lost in transit can't be told apart from messages never sent.
   - **Spans to exclude,** from the last trade before to the first trade after:
     - Aug 13, 04:31:01–06:10:22 (it includes three normal minutes, 04:44:32–04:47:34);
     - Aug 19, 04:01:55–04:36:12;
     - Aug 19, 04:43:58–05:40:16;
     - Aug 19, 09:03:26–10:54:38.

     These run up to about 2.5 minutes past the minute-level lists. In those minutes, recovery was partial and no trades printed.
   - **Midnight minutes:** the 30 minutes around each midnight, which the minute analysis skips, contain no such stretch. No market appears in two day files.
6. **Chainlink is only a coarse reference.** Its floor is 855 ms (p5–p95 776–950) and moves by tens of milliseconds from minute to minute. It can confirm a shift of 20 ms or more, but not a millisecond-level one.

## Reproduce

Read the archive into minute floors, which takes about 4 minutes and writes `data/local/timebase/pmdata-aug2026/minutes.csv`:

```bash
.venv/bin/python -I tools/timebase/pmdata.py --raw data/local/speed-bump/raw
```

Rerun only the analysis and the figure from that file:

```bash
.venv/bin/python -I tools/timebase/pmdata.py --from-minutes
```

C5, the trade gap, about 1 minute and 8 GB of memory:

```bash
.venv/bin/python -I tools/timebase/pmdata_checks.py trade-gap
```

C4, the second-level edges and the midnight scan, about 2 minutes:

```bash
.venv/bin/python -I tools/timebase/pmdata_checks.py edges
```

Tests: `tests/test_timebase.py`, classes `Archive` and `ArchiveChecks`.

## Limits

- **Clock attribution:** the collector's clock and Polymarket's clock can't be told apart from Polymarket's feeds alone. Only Chainlink, a coarse reference, attributes the two clock episodes.
- **Placebo days:** there are 13, or 12 for some statistics. The smallest possible permutation p-value is therefore about 0.07.
- **Midnight minutes:** minutes within 15 minutes of midnight are dropped from the floors, because each daily file holds whole markets and spills across midnight. The midnight scan covers them for throughput only.
- **Low throughput:** loss can't be told apart from a quiet or halted market without sequence numbers.
