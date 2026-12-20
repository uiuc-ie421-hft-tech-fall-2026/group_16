# Signal & Delay · Presentation guide

**IE 421 · Group 16 · Shuming Zhao, Haohan Li, Sisi Chen, Chaozhi Geng**

**The thesis**  
When Bitcoin jumps on Binance, Polymarket’s five-minute Bitcoin quotes tend to move the same way within a second. This holds in August and again in autumn 2026. How fast they follow, and sometimes which moved first, depends on whose clock you read.

[Paper](signal-and-delay.pdf) · [Open the offline study](../timing-review/edition/index.html) · [Rebuild guide](../../tools/signal_lab/README.md) · [Test log](challenge-plan.md)

The main comparison uses random non-shock controls. All 37 daily averages are positive. Requiring nearly still BTC prices leaves 34 positive dates among 36 with eligible observations.

[3D order book](../timing-review/edition/orderbook-3d.html) · [Interactive sensitivity tests](../timing-review/edition/sensitivity.html) · [Technical review](../timing-review/edition/timing-review.pdf)

## A three-minute demonstration

Double-click `../timing-review/edition/index.html` before you start. It needs no internet and no server.

| Time | View | What to show |
| --- | --- | --- |
| 0:00–0:35 | [Replay](../timing-review/edition/index.html#replay) | Choose the **Audited drop** card. Bitcoin falls and the quote follows 72 ms later. Apply **−100 ms** to Polymarket’s stamps. The quote now appears 28 ms earlier than the trade. |
| 0:35–1:05 | [Research](../timing-review/edition/index.html#research) | The matched move is positive on all 37 days. It averages +3.96¢ in August’s main sample and +1.15¢ in autumn. |
| 1:05–1:40 | [Clock audit](../timing-review/edition/index.html#clocks) | Choose **Clocks agree**, then **30 ms slow**. The timestamps stay fixed and the order flips. Below, one pair in five changes order on arrival. |
| 1:40–2:10 | [Noise tests](../timing-review/edition/index.html#stress) | With a separate worst-case error for every matched set, the hourly lower bound stays above zero up to 130 ms in August’s main sample and 50 ms in autumn. |
| 2:10–3:00 | [Delay change](../timing-review/edition/index.html#delay) | In the August 14–18 sample, median response time fell from 184 to 75 ms across the August 17 cut. The autumn median of 278 ms falls outside the 75 to 184 ms range predicted before scoring. |

## Questions to rehearse

Cover each answer and give your own before reading it.

### 1. Did you choose the most ambiguous pair?

It is the first pair whose stamp gap is under 30 ms, so it was chosen to be close. The median gap is 252 ms on venue stamps. (The 278 ms in the delay result also counts shocks that got no match.) If the clocks, the stamping step and rounding add up to at most 25 ms of error, the trade is surely first in 97.7% of 8,055 pairs. At 100 ms it is 84.1%.

The quote arrives first in 19.4% of pairs. Timed from the first trade that completed the move, not the last one the detector saw, it is 17.5%. [Pairs](evidence/order.json) · [First trade](evidence/review.json)

### 2. Why not synchronize to the fastest message?

Arrival minus stamp holds both the clock error and the delivery time. The fastest message still took time, and nobody has published how much. In a simulation with known clocks, a wrong guess about that minimum made nearly every interval wrong without any warning. [Simulation](evidence/calibration.json)

### 3. How much noise makes the signal disappear?

It depends on the kind of error. These are the first limits, in 5 ms steps, at which each event occurs when every matched set gets its own worst case.

| | Aug 14–21 | Aug 8–13 | Autumn |
| --- | ---: | ---: | ---: |
| The estimate halves | ±70 ms | ±45 ms | ±30 ms |
| Hourly 95% band reaches zero | ±135 ms | ±85 ms | ±55 ms |
| Daily 95% band reaches zero | ±135 ms | ±85 ms | ±50 ms |
| The estimate reaches zero | ±145 ms | ±105 ms | ±65 ms |

Random errors of up to 150 ms leave most of the effect. [August](evidence/stress.json) · [Autumn](evidence/recorder.json)

### 4. Why trust a result whose checks fail?

Two of the four checks fail in every sample: the window from 500 to 250 ms before the shock, and quote moves followed by Bitcoin. That is why the paper claims a link and not a measured lead. After real shocks the excess is +69.7, +54.1 and +32.5 points. Of 1,999 random slides of August’s events within their minute, none gives more than 3.8. [Rotations](evidence/rotation.json)

### 5. Can missing quotes explain it?

Not where there was a quote to follow. In autumn, 98% of the unknown outcomes had no bid or no ask just before the shock. Keep only shocks and controls with both, and count every lost outcome against the result. At least +69.0, +53.5 and +32.0 points remain in the three samples.

Over all shocks, the same worst case leaves +21.9 and +25.5 points in August and −3.6 (−8.4 to 1.3) in autumn. So the claim covers moments with a two-sided quote, which leaves out most of a contract’s last minute. [Quoted moments](evidence/review.json) · [All shocks](evidence/bounds.json)

### 6. Did the shorter hold cause faster quotes?

The date fits, and the response also became shorter. Going from a quarter to three quarters of the move took 182 ms before the cut and 120 ms after. It is still one change on one date, three days after another rule change. Autumn shows that the hold alone does not set the speed. [Delay levels](evidence/delay.json)

### 7. Why did the autumn prediction fail?

The 75 to 184 ms range comes from August 14–18, around the rule change. Using all August observations gives medians of 95 and 190 ms, still below autumn’s 278 ms. Different participants, calmer markets or a changed message system could each explain the difference. The data cannot distinguish them.

The gap persists under the tested constant shifts. Autumn’s response is stretched: 503 ms from a quarter to three quarters of the move. Move the quote clocks by up to 300 ms, differently in each period, and measure again. Autumn’s move still takes at least 294 ms longer than August’s under the 250 ms hold (95% lower limit 221 ms). [Moved clocks](evidence/review.json)

### 8. Did one of Polymarket’s stamps change?

The gap between them did. When a trade uses up a quote, the trade report was stamped about 107 ms after the quote change in August and 20 ms after it in autumn. That count ignores size and leaves out later quote changes. With them it would be 54 and −8 ms. So a second test matches price and exact size and allows either order. It gives 95 and 20 ms. The data cannot say which stamp moved, and the change notes mention neither. [Stamp gaps](evidence/order.json) · [Autumn size matches](evidence/recorder-book.json)

### 9. Is a hobbyist’s recording good enough?

Its best prices match a full rebuild of the order book in 613,178 of 613,180 cases, and its files are pinned by hash. Its limits are real: the server’s location is unpublished, the files miss the hour from 23:00 UTC on 20 of 23 days, and it covers only one order hold.

### 10. What can the clock alarm not see?

A constant error. Adding 30 or 60 ms to every Binance arrival changed none of 245 verdicts. Steps of 10 ms or more were caught in all 114 blocks that had given no warning before. Most jumps in the quote feed, 88%, fall on the five-minute boundary when a new contract starts. [Alarm](evidence/recorder-monitor.json)

### 11. What would change the conclusion?

A logged time reference at the recorder, or one event that both venues stamp, could rule out one of the two histories. A recording with two connections to the same contract would separate the contract from its route. No new recording was made.

## Questions your professor has already asked

These five came up in an earlier discussion. The December 10 paper answers them in [Section 9](questions.md). The answers below use the final data.

### Where are the systems hosted?

Polymarket says London. Its [documentation](https://docs.polymarket.com/api-reference/geoblock) lists its primary servers in `eu-west-2`, Amazon’s London region. We found no such statement from Binance. A [public timing test](https://docs.ccxt.com/blog/how-far-is-your-exchange) from July 2026 gets its fastest answers from Tokyo for Binance (8 ms) and from London for Polymarket (17 ms). Neither source says where orders are matched. The autumn recording fits the same map. Each day’s fastest quotes arrived 8 to 13 ms after their stamps and its fastest Binance trades 112 to 127 ms after theirs, though clock error is part of both numbers.

If both places are right, light needs at least 46.9 ms between them through optical fiber. Some quotes look faster than that: 8.6 points more shocks than controls in August’s main sample and 2.9 points more in autumn. Moving Polymarket’s stamps up to 200 ms later does not remove the excess. So some part of the simple story is wrong, and distance cannot say which part. See page 14. [Distance check](evidence/travel.json)

### Who sets the Bitcoin reference, and when is it official?

Chainlink. Each contract settles on an average of its Bitcoin feed, over 60 seconds since August 14 and 30 seconds in the week before. Each report names the second it describes. In August, PMData received a typical report 1.3 to 1.4 seconds after that second. The files do not show which Chainlink nodes took part, where they are or when they agreed. This study never uses Chainlink as a clock. [Receipt delays](evidence/travel.json)

### Which timestamps exist?

| Time | August | Autumn |
| --- | --- | --- |
| Binance trade time | Yes | Yes |
| Polymarket quote and trade stamps | Yes | Yes |
| Arrival of Polymarket’s messages | At PMData’s collector | At the recording server |
| Arrival of Binance’s messages | No | At the same server |
| Chainlink reports: second described, start of validity, receipt | Yes | Not used |
| Order receipt, matching, sending, network card | No | No |

Missing steps stay missing. [Timestamp audit](timestamp-audit.md)

### Would another recorder see the same order?

Not always. An arrival time belongs to one place. Autumn is one server, and 19.4% of pairs change order there, so the arrival results describe that server only. A second recorder in another city, listening to both feeds, would show how much the order depends on location.

### What would a PTP clock or hardware timestamps add?

A recorder whose own clock is right to within microseconds, with a logged error limit. [Amazon offers one](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configure-ec2-ntp.html) on some of its servers. Hardware stamps mark when a packet reaches the network card, before any program sees it. Neither corrects the venues’ own clocks. Two such recorders, near Tokyo and near London, could bound each feed’s delay. We did not build them, because this study uses existing data only.
