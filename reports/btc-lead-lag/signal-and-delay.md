# Signal & Delay | What survives clock ambiguity?

When Bitcoin jumps on Binance, Polymarket’s five-minute Bitcoin quotes tend to move the same way within a second. This holds in August and again in autumn. How fast they follow, and sometimes which moved first, depends on whose clock you read.

IE 421 · High-Frequency Trading Technology · Final project · December 2026

**How far Polymarket’s price moves after a Bitcoin shock, in cents**

*Milliseconds after the BTC trigger on venue clocks. Lines show the average move in Bitcoin’s direction, less the move at control times in the same contract, with 95% shading. Heights depend on the days sampled.*

1. **The link repeats.** Within 250 ms of a shock, quotes move 3.96¢ more than at control times in August and 1.15¢ more in autumn. The average is positive on all 37 days (page 5).
2. **It survives sizeable clock errors.** With a worst-case shift per set, the hourly band stays positive through ±130 ms in August’s main sample and ±50 ms in autumn. By day, autumn reaches zero at ±50 ms (page 6).
3. **Its speed has no single answer.** Quotes sped up the day Polymarket shortened its hold on incoming orders. In autumn, with a hold in between, they were slower than in either August period. The prediction written down beforehand was wrong (pages 9 and 10).
4. **Even the order can depend on the clock.** One server logged both feeds. In 19% of pairs that the venue stamps put trade first, the quote reached it first (page 12).

> Main result. The association repeats in both seasons. The recordings cannot establish which market moved first. Each timing estimate depends on the clock and the event being timed.

## Two public records, 37 days

One archive covers both sides of a rule change. One recorder puts both markets on a single clock. Neither can do the other’s job.

|  | August 8–21, 2026 | October 17 – November 8, 2026 |
|---|---|---|
| Polymarket quotes | PMData archive: every order-book change [1] | Public recording: every change with its best prices [2] |
| Binance trades | Binance’s own daily files [3] | Logged by the same server as the quotes |
| Clocks | Each venue’s own stamps | Each venue’s stamps, plus one arrival clock for both |
| Used for | The August 17 rule change, the long list of checks | Repeating the result, arrival order, forecasts, the clock alarm |
| Cannot show | Which message a trader would have seen first | Where the server was, or the effect of a rule change |
| Bitcoin shocks | 7,460 over 14 days | 12,642 over 23 days |

### The contract

Each contract asks whether Bitcoin will finish a five-minute window at or above where it started. The Up side pays $1 if it does, so its price in cents reads roughly as a probability. Both prices are averages of a Chainlink feed. A move in the final minute therefore counts only in part.

### Rules that changed along the way [4]

| UTC date | Change | Place in the data |
|---|---|---|
| Aug 7 | Contracts settle on a 30-second average | Before the August data |
| Aug 14, 00:00 | Contracts settle on a 60-second average | Splits August into two samples |
| Aug 17, 11:00 | Hold on incoming taker orders cut from 250 to 50 ms | Inside the second August sample |
| Sep 4, 14:00 | Hold raised to 150 ms | Between the two records |

### The settlement rule shows up in the prices

| Binance price compared with the recorded winner | Aug 8–13, wrong | Aug 14–21, wrong |
|---|---|---|
| Last Binance trade | 182 of 1,724 | 259 of 2,265 |
| 30-second average | 115 of 1,724 | 188 of 2,265 |
| 60-second average | 179 of 1,724 | 115 of 2,265 |

Averaging Binance over exactly the window the rule names gives the fewest mismatches, and the best window switches on August 14. The prices confirm the dates in the change notes. Dai, Jia and Yu report the same dates [8].

## A timestamp gap is not a delay

The gap between two venues’ stamps mixes real time with clock error. The gap between two arrivals mixes real time with delivery time. Neither is the delay itself.

| Recorded time | Written by | What this paper takes it to mark |
|---|---|---|
| Binance trade stamp | Binance | The trade. Binance calls it the trade time |
| Polymarket quote stamp | Polymarket | A change in the order book |
| Polymarket trade stamp | Polymarket | A trade report. Its distance from the quote stamp changed between August and October (page 11) |
| Arrival time | The recording server | A message’s arrival, on one clock for both feeds |

> Gap between venue stamps = real time between the events + error between the two venue clocks + difference in what the two stamps mark.

A constant clock error shifts every gap by the same amount, so collecting more data cannot average it away. Arrival times avoid the venue clocks and bring a new problem: the two messages took different routes. Neither venue publishes how accurate its clock is, and Polymarket does not say at which step it writes a stamp. So this paper reads both kinds of gap and asks how much error each result can bear.

### One pair of messages, two histories

**October 17, 02:08:06 UTC: a Binance trade and the quote change that followed it, in ms**

*Dots mark when each event happened and when its message reached the server, in real time, if each stamp is written as its event happens. Both histories produce exactly the timestamps in the file.*

The file says the quote was stamped 13 ms after the trade and arrived 128 ms before it. If the two venue clocks agree, the trade came first by 13 ms. If Binance’s clock runs 30 ms slow, the quote came first by 17 ms. The file fits both, so nothing in it can choose.

This is why the rest of the paper asks two separate questions. Do quotes and trades move together more than chance allows? And how much can be said about the time between them?

## Compare each shock with control times in the same contract

Quotes move all the time. The question is whether they move more than usual, and in Bitcoin’s direction, right after a shock.

1. **Find shocks.** Every 50 ms, compare the latest Binance trade price with the one 100 ms earlier. A move of at least 1.5 basis points (0.015%) is a shock. The detector then waits five seconds.
2. **Pick controls.** Draw up to three random moments from the same contract, each at least five seconds from any shock. They borrow the shock’s direction. Every number below is a shock’s value less its controls’ value.
3. **Ask whether the quote moved.** A hit is a move of at least one price tick in the shock’s direction within 250 ms. A quote that disappears or goes silent first leaves the outcome unknown (page 7).
4. **Ask how far it moved.** Take the move from just before the shock to 250 ms after it. Subtract the move over the quarter second that ended 250 ms before the shock, so that a trend already under way does not count. A matched set needs unbroken quotes around the shock and at least one control.
5. **State the uncertainty.** Events in the same hour share one market. Intervals therefore redraw whole hours, 2,000 times.

### Hits after shocks and after controls

| Sample | Shocks | Known | Hit after shock | Hit after control | Excess, points |
|---|---|---|---|---|---|
| Aug 14–21 | 6,570 | 4,879 | 85.2% | 15.5% | +69.7 (67.5 to 72.1) |
| Aug 8–13 | 890 | 735 | 64.2% | 10.1% | +54.1 (49.8 to 58.2) |
| Oct 17–Nov 8 | 12,642 | 9,473 | 45.6% | 13.1% | +32.5 (30.0 to 34.9) |

*August’s two samples sit on either side of the August 14 settlement change. The method was fixed on August data. The autumn recording was then scored once with the same code and settings.*

### One August shock, message by message

| August 20, 2026 | Venue stamp, UTC | After the shock |
|---|---|---|
| Last quote before the shock, 38¢ bid and 39¢ ask | 10:10:09.649 | −1 ms |
| Bitcoin down 2.1 basis points in 100 ms | 10:10:09.650 | 0 ms |
| Quote midpoint down by a full tick: a hit | 10:10:09.722 | +72 ms |
| First Polymarket trade report | 10:10:09.730 | +80 ms |

## Quotes follow Bitcoin on all 37 days

The average matched move is positive on every day of both records. After 250 ms it is smaller in autumn than in August, largely because the autumn response is slower.

**Average matched move within 250 ms of a shock, by day, in cents**

*Each dot averages one UTC day. Some rest on few shocks: the two highest, August 15 and 18, have 19 and 72 matched sets.*

|  | Aug 8–13 | Aug 14–21 | Oct 17–Nov 8 |
|---|---|---|---|
| Matched move | +2.41¢ | +3.96¢ | +1.15¢ |
| 95% interval | 1.94 to 2.89¢ | 3.60 to 4.32¢ | 1.01 to 1.29¢ |
| Matched sets | 705 | 4,375 | 8,630 |
| Every day weighted equally | +2.33¢ | +4.69¢ | +1.22¢ |
| Controls with similar recent activity | +2.08¢ | +3.50¢ | +1.00¢ |
| Controls with Bitcoin nearly still | +1.96¢ | +3.62¢ | +1.00¢ |
| Before the contract’s last minute | +2.13¢ | +3.76¢ | +1.00¢ |
| In the last minute | +7.12¢ | +8.57¢ | +5.29¢ |
| Extra hits, percentage points | +54.1 | +69.7 | +32.5 |

### Why the autumn effect is smaller

After 250 ms the autumn quotes have covered 19% of the distance they cover in three seconds. The August quotes had covered 28% under the old order hold and 82% under the new one. After three seconds autumn’s move of 6.7¢ lies between August’s 4.9¢ and 10.0¢.

August is uneven. August 19–21 were volatile and supply 92% of the main sample’s shocks. Weighting every day equally keeps the sign and roughly the size in all three samples. So does using only controls during which Bitcoin moved less than half a basis point, though fewer sets remain: 34 of 36 days are then positive.

## How wrong could the clocks be?

It depends on the kind of error. August’s main result bears any pattern of errors up to 130 ms. Autumn’s bears 50 ms.

**Matched move if every set had its own worst-case clock error, in cents**

*Largest allowed clock error in either direction, in ms. Shading is a 95% band that holds along the whole line.*

Each matched set holds one shock and its controls. The worst case picks, for every set separately, the clock error that hurts the result most. One shift applies to a whole set. The search covers every shift within each 5 ms limit on the stored paths. It leaves the original matched sample fixed.

| First error at which | Aug 14–21 | Aug 8–13 | Oct 17–Nov 8 |
|---|---|---|---|
| The estimate falls by half | ±70 ms | ±45 ms | ±30 ms |
| Its 95% band reaches zero | ±135 ms | ±85 ms | ±55 ms |
| The estimate itself reaches zero | ±145 ms | ±105 ms | ±65 ms |
| The band reaches zero, redrawing whole days | ±135 ms | ±85 ms | ±50 ms |

### The kind of error matters more than its size

| Clock errors up to ±150 ms | Aug 14–21 | Aug 8–13 | Oct 17–Nov 8 |
|---|---|---|---|
| Random, average result | +3.31¢ | +2.65¢ | +1.20¢ |
| One constant error, worst case | +1.53¢ | +0.88¢ | +0.38¢ |
| A different worst error in every hour | +1.39¢ | +0.49¢ | +0.21¢ |
| A different worst error in every set | −0.19¢ | −0.57¢ | −0.85¢ |

> There is no single noise threshold. Random errors blur the result, a constant error shifts it and a worst-case error can erase it. These figures say how much error the argument can bear. They do not estimate how wrong the clocks were.

## Most unknown outcomes had no live quote

Up to a quarter of shocks have no known outcome. Assume the worst about every one, then ask which of them had a quote that could move.

|  | Aug 14–21 | Aug 8–13 | Oct 17–Nov 8 |
|---|---|---|---|
| All shocks | 6,570 | 890 | 12,642 |
|    with an unknown outcome | 1,691 | 155 | 3,169 |
|    worst possible excess, points | +21.9 (15.2 to 28.6) | +25.5 (16.8 to 34.3) | −3.6 (−8.4 to 1.3) |
| Bid and ask both quoted just before | 4,907 | 739 | 9,546 |
|    with an unknown outcome | 28 | 4 | 73 |
|    worst possible excess, points | +69.0 (66.8 to 71.5) | +53.5 (49.2 to 57.7) | +32.0 (29.5 to 34.4) |

The worst case counts every unknown shock as a miss and every unknown control as a hit. Over all shocks, August stays above zero even then and autumn does not.

But most of these outcomes were never there to measure. In autumn 98% of them had no bid or no ask just before the shock. Keep only moments with both, a condition that looks only at the past. Hardly any outcome is then lost, and the worst case stays close to the main result. Asking for both quotes five seconds earlier instead gives +64.2, +49.3 and +27.4.

So the result describes moments with a two-sided quote. In autumn that covers 96% of shocks with over two minutes left and 17% in the last minute, when the winner is often nearly decided.

### Does one lucky setting drive the result?

Rerun August with 756 combinations of reasonable choices: shocks of 1, 1.5 or 2 basis points, quote clocks moved by up to 100 ms, windows of 100, 250 or 500 ms, two ways to accept a quote and two kinds of control. Do this for both samples and for a third detector built on Binance’s perpetual futures.

**Excess hit rate under every setting, sorted, in percentage points**

*Position in the sorted list of 756 settings. The low end is the 100 ms window, which is often too short for the response to finish.*

All 2,268 estimates are positive. Their 95% bands, widened to cover every setting at once, stay above zero in 756, 728 and 756 of 756 settings. The settings share the same events, so this shows that no single choice made the result. It does not confirm it 2,268 times.

## Two of the four checks fail in every sample

Each check looks for the effect where it should not exist. To pass, the estimate must lie within ±5 points and its 95% interval must include zero. The rule was written down before scoring.

**Excess hit rate where none is expected, in percentage points**

*Dots are estimates and lines are 95% intervals, on venue stamps. The shaded zone is the ±5 point tolerance. After real shocks the excess is +69.7, +54.1 and +32.5 points.*

| Verdict | Aug 14–21 | Aug 8–13 | Autumn, stamps | Autumn, arrivals |
|---|---|---|---|---|
| 500–250 ms before | Fail | Fail | Fail | Fail |
| 10 s before the shock | Fail | Pass | Pass | Pass |
| 10 s after the shock | Fail | Pass | Pass | Pass |
| Quote moves, then Bitcoin | Fail | Fail | Fail | Fail |

### Why the checks fail

Before the shock. Part of the early move exists because Bitcoin was already moving. Keeping only shocks that follow a flat stretch leaves −0.17 (−1.62 to 1.33) points in August’s main sample and +2.29 (1.30 to 3.36) in autumn. If the controls must be flat too, +3.63 and +4.34 remain. Earlier Bitcoin moves are not the whole reason.

In reverse. Bitcoin rarely jumps in a given quarter second, so the excess is below half a point. Yet a jump is 1.8 to 2.8 times as likely after a quote move. Quotes may sometimes react first, both may react to something else, or the clocks may be off.

Chance timing. Slide August’s events by random amounts within their own minute. None of 1,999 tries gives more than 3.8 points.

> These checks are why the paper claims a link and does not claim a measured lead.

## Quotes sped up the day the order hold was cut

Polymarket waits a moment before it matches an order that would trade at once. At 11:00 UTC on August 17 it cut this hold from 250 to 50 ms.

| Time to the first matching quote | Before / after | Median | Faster by |
|---|---|---|---|
| Aug 14–18, all shocks | 211 / 160 | 184 to 75 ms | 109 ms (83 to 156) |
| Same, matched on time, size and price | 204 / 160 | 180 to 75 ms | 105 ms (78 to 152) |
| All of August, matched | 950 / 4,696 | 190 to 94 ms | 96 ms (83 to 114) |

**How much faster quotes became at 11:00 UTC on each date, in ms**

*Shocks matched on time left, size and price. August 17 gives 151 ms (94 to 196). August 16 compares only 6 shocks with 30.*

### The response also became shorter

**Share of the three-second move completed, in percent**

*Milliseconds after the shock. Average move less the move after controls, divided by its value at three seconds.*

|  | Before | After | Shorter or earlier by |
|---|---|---|---|
| Quote move, 25% to 75%, all of August | 182 ms | 120 ms | 62 ms (43 to 79) |
| Trades, half of response, all of August | 237 ms | 43 ms | 194 ms (87 to 247) |
| Trades, half of response, Aug 14–18 | 300 ms | 32 ms | 268 ms (29 to 324) |

Could a clock error fake the shorter move? Let the quote clock be off by up to 100 ms, by different amounts before and after the cut. The move is still at least 37 ms shorter (95% lower limit 16 ms).

> The date fits the rule, and both measures agree. It is still one change on one date, three days after another rule change, so it cannot prove the cause.

## The hold does not set the speed on its own

In autumn the hold was 150 ms, between August’s two. The prediction, written down before scoring, was a median response between 75 and 184 ms. The answer was 278 ms.

**Median time to the first matching quote, by day, in ms**

*On venue stamps. August 17 mixes both sides of the change. The highest day, October 24, has 331 usable shocks.*

| Hold | Dates | Median first quote | Quote move, 25% to 75% | Trades, half of response |
|---|---|---|---|---|
| 50 ms | Aug 17–21 | 95 ms | 120 ms (112 to 131) | 43 ms (33 to 55) |
| 150 ms | Oct 17–Nov 8 | 278 ms | 503 ms (462 to 548) | 220 ms (209 to 232) |
| 250 ms | Aug 8–17 | 190 ms | 182 ms (167 to 196) | 237 ms (124 to 289) |

### Quotes contradict the simple story

If the hold alone set the pace, autumn would sit in the middle. Matched on time left, shock size and price, it is still 85 ms slower than August’s 250 ms period (64 to 105).

The gap survives constant clock shifts. Autumn’s quotes take 503 ms to go from a quarter to three quarters of their move, against 182 and 120 ms in August. Moving the quote clock and measuring again changes these lengths, but not by enough. Shift each period separately in 25 ms steps through ±300 ms. Autumn’s move still takes at least 294 ms longer than August’s under the 250 ms hold (95% lower limit 221 ms). The response is stretched.

### Trades line up with it

The trades that follow a shock do come in the predicted order. The gap between 150 and 250 ms is unclear on the measure chosen beforehand (16 ms, −92 to 72) and clear on one added later (67 ms, 37 to 91). The next page shows why trade stamps need care.

> Within August, the shorter hold came with faster quotes. Across months, something else matters more. Different participants, calmer markets or a changed message system could each do it, and these data cannot tell them apart.

## Two stamps of one trade moved closer

When a trade uses up a quote, Polymarket sends two messages: a quote change and a trade report. In August the report was typically stamped 107 ms later. By autumn the gap was 20 ms.

**Gap between the two stamps: matches per 100 trade reports**

*Trade report stamp minus quote change stamp, in 10 ms steps. Daily medians run from 87 to 128 ms in August and 18 to 25 ms in autumn. Based on 1.15 and 1.51 million trade reports.*

Both stamps come from Polymarket, so an error between venues cannot cause this. Both messages also arrive soon after their stamps, with daily medians up to 10 ms in August and 31 ms in autumn. Polymarket’s change notes for the period do not mention it [4].

### A test that allows either order agrees

The medians above ignore size, so they count only quote changes stamped before the report. Counting later ones too, which can be just the price moving on, would give 54 and −8 ms. A second test therefore pairs each report with a quote change of the same price and exact size within a second, in either order. No shared ID links the two, so these pairs are likely and not proven.

| Median gap (quote stamped first) | August, four days | Autumn, 13 contracts |
|---|---|---|
| Nearest match | 95 ms (91.3%) | 20 ms (94.9%) |
| One-to-one matches only | 110 ms (99.6%) | 21 ms (99.5%) |
| Control: reports moved 5 s either way | −11 and +14 ms | −3 and +4 ms |

### What it does to the previous page

As an illustration, suppose one of the two stamps moved by the full 87 ms. If it was the quote’s, autumn’s median of 278 ms becomes about 191 ms on August’s terms, still no faster than August’s 250 ms period at 190 ms. If it was the trade’s, autumn’s trade response moves from 220 to about 307 ms and the neat order of trades disappears. Either way, the shorter hold does not show up as faster quotes. And anyone comparing lags across months could mistake this shift for a change in trading speed.

*Added after the main scoring. The chart uses every sixth contract. It pairs a report with quote changes that leave the traded price on the right side of the book, less the pairings found when reports are shifted by 10 s.*

## One pair in five changes order on the server’s clock

The autumn recorder stamped every arrival with one clock. Take the 8,055 shocks with a matching quote within a second, hold the two messages fixed and read the gap on both clocks.

**Quote time minus trade time, for the same pairs of messages**

*Milliseconds, in 50 ms steps. Height is the number of pairs. Medians are 252 ms on venue stamps and 143 ms on arrivals. Page 10’s 278 ms also counts unmatched shocks. On venue stamps the trade is first by construction.*

On arrival times the quote comes first in 19.4% of pairs (17.3 to 21.7). These pairs use the last trade the detector saw before it fired. With the first trade that completed the move it is 17.5% (15.5 to 19.6). The cause is the time from stamp to arrival, which mixes delivery with clock error. Each day’s fastest quotes took 8 to 13 ms and its fastest Binance trades 112 to 127 ms. A quote that follows a trade by less than about 100 ms usually overtakes it.

| Gap in venue stamps, ms | 0–50 | 50–100 | 100–150 | 150–200 | 200–300 | 300+ |
|---|---|---|---|---|---|---|
| Pairs | 507 | 746 | 860 | 906 | 1,785 | 3,251 |
| Quote arrives first | 95.3% | 86.7% | 36.0% | 5.1% | 2.6% | 1.0% |

### How many pairs surely start with the trade?

Suppose the total error in a stamp gap is no more than some amount, counting the clocks, the step at which each stamp is written and rounding. The trade is surely first if the gap is larger than that.

| Total error at most | 10 ms | 25 ms | 50 ms | 100 ms | 200 ms |
|---|---|---|---|---|---|
| Trade surely first | 99.5% | 97.7% | 93.5% | 84.1% | 62.3% |

Both readings are right about their own question. Venue stamps describe what happened at the venues, up to that error. Arrivals describe what this server could have known. There, Polymarket’s quote was sometimes the first sign of a Bitcoin move.

*Both patterns were predicted before scoring: most pairs under 100 ms reverse, and the quote-to-Bitcoin excess grows on arrival times (0.23 to 0.32 points). Arrival times also pick out other shocks, 14,109 and not 12,642, so that rise mixes two effects. The 9 pairs that arrive in the same millisecond count as trade first.*

## Can the method time a lag we planted?

The real lag is unknown, so test the method on data where the answer is known.

### Plant one tick in real August quotes

Take 12,801 quiet August moments. Add one artificial price tick exactly 100 ms after each. Run the same detector, then repeat with every quote stamp wrong by 100 ms.

| Error in the quote clock | Finds a move | Within 25 ms of the truth | Too early | Misses it |
|---|---|---|---|---|
| None | 93.6% | 84.9% | 6.3% | 6.4% |
| Stamps 100 ms late | 89.5% | 3.2% | 6.6% | 10.5% |
| Stamps 100 ms early | 99.9% | 0.0% | 99.8% | 0.1% |

With good clocks the method times the planted tick correctly 85% of the time. A 100 ms clock error hardly changes how often it finds a move and almost never lets it find the right time. This is the pattern of the whole study: the link is easy to detect and the lag is easy to get wrong.

### Simulate a lead and a clock error

Now build two artificial price series with a known relation and estimate the lag with a standard method for irregular data [5]. Use 512 simulated paths in each case.

| What is true | Clock error | Estimated lag | Says first leads |
|---|---|---|---|
| The first series leads by 100 ms | None | +100.0 ms | 100% |
| Both move at the same time | +100 ms | +100.0 ms | 100% |
| The first series leads by 100 ms | −100 ms | 0.0 ms | 0% |
| The second series leads by 100 ms | None | −100.0 ms | 0% |
| Both move at the same time | Random delays | +67.5 ms | 100% |
| No relation | None | Not called | 0.4% |

The first two rows give the same answer from different truths. No statistic computed from the stamps alone can separate them. The fifth row is worse: random one-way delays turn two simultaneous series into a confident false lead.

> Finding a lag takes outside knowledge of the clocks. Better statistics on the same stamps cannot replace it.

## Some quotes look faster than light

Distance needs no clock, so it offers a test that timestamps can fail. Both records fail it.

### The shortest possible trip

Polymarket’s documentation lists its primary servers in Amazon’s London region [9]. We found no such statement from Binance, but in a public timing test its order book answers fastest from Tokyo [10]. If orders are matched in those cities, news of a trade in Tokyo needs at least 46.9 ms to reach London through optical fiber, or 31.9 ms at the speed of light in a vacuum. No quote in London can answer sooner. Time runs from the first trade in the shock’s 100 ms window, because any later trade leaves the quote even less time.

| Matching quote in time | Aug 14–21 | Aug 8–13 | Oct 17–Nov 8 |
|---|---|---|---|
| Within 46.9 ms of a shock | 12.5% | 8.8% | 6.1% |
| Within 46.9 ms of a control | 3.8% | 2.7% | 3.2% |
| Excess, points | +8.6 (7.4 to 9.9) | +6.1 (4.1 to 8.3) | +2.9 (2.3 to 3.5) |
| Excess within 31.9 ms | +5.6 (4.7 to 6.6) | +4.1 (2.4 to 6.1) | +1.7 (1.3 to 2.2) |

**Excess if Polymarket’s clock really ran this far behind Binance’s, in points**

*Assumed error, in ms. Every Polymarket stamp is moved later by that amount. If this were the only fault, the line would fall to zero at the true error. Shading is the 95% interval at each step.*

### What has to give

Something in the simple story is wrong: a clock, the meaning of a stamp, a location, or the idea that these quotes answer these trades. A Polymarket clock that runs steadily behind is not enough. After a 200 ms correction, 3.0, 4.3 and 1.6 points remain.

Nor are quotes simply busier near a shock, because moves against it are no more common than after controls. Some quotes had already begun to move the shock’s way. The same early drift fails a check on page 8.

> Distance can show that a story about delays is wrong. It cannot say which part is wrong.

## Bitcoin’s forecasting value halves in about 150 ms

Use only what the server had received. Forecast how Polymarket’s midpoint will change over the next 250 ms, first from past quotes and then with past Binance trades added.

**Cut in squared forecast error from adding Binance trades, in percent**

*How much later each Binance trade reaches the forecaster than it reached this server, in ms. The model is retrained each time. Negative values show what a faster feed would have added. Shading is a 95% band for the whole line.*

| Average error | Predict no change | Past quotes | Quotes + Binance | Effect of Binance | Better days |
|---|---|---|---|---|---|
| Squared, ¢² | 1.615 | 1.542 | 1.472 | −4.49% | 16 of 16 |
| Absolute, ¢ | 0.404 | 0.420 | 0.423 | +0.57% | 11 of 16 |

Binance trades cut squared error by 4.49% (2.98 to 5.99) and help on all 16 scored days. If they arrive 150 ms later the gain is 2.3%, and after half a second it is 0.2%.

### The answer depends on the error you care about

On absolute error Binance does not help (+0.57%, −0.98 to 2.11), and predicting no change beats both models. The reason is that 77% of quarter-second changes are exactly zero. Squared error rewards catching rare large moves. Absolute error punishes every small wrong guess. Choose the error measure before choosing a model.

*3,853,105 forecasts from October 24 to November 8, or 74% of all quarter-seconds. The rest lack a fresh two-sided quote for the second before or the quarter-second after. Each day is scored by a model trained on all earlier days. Ridge regression with settings fixed in advance: quote and Bitcoin changes over 50 to 1,000 ms, spread, quote age, activity, price and time left. Intervals redraw whole days.*

> This is a statement about forecasting one server’s feed. It includes no orders, fees, queues or fills, so it says nothing about profit.

## An alarm for clock steps, and its blind spot

Each minute, note the fastest deliveries of each feed: arrival minus stamp, first percentile. If the gap between the two feeds moves by more than 5 ms for three minutes, raise a warning.

**Fastest quote deliveries in each minute, in ms**

*Minutes since 04:00. The October line jumps every five minutes, when the next contract starts.*

The alarm rings in 137 of 245 two-hour blocks, 108 of them in the first ten days. The quote feed had moved most in 77 and the Binance feed in 60.

Quote jumps cluster where contracts change. Of the 936 minutes when their floor moved by more than 5 ms, 88% fall on a five-minute boundary, when a new contract starts. Only 20% of all minutes do. A new subscription may bring its own delay, but the files do not log them. Binance’s steps show no such pattern, and their cause is unknown. An alarm asks what changed, and the answer need not be a venue’s clock.

### What it catches

Delay all Binance arrivals from minute 60 of a block onward and see whether the alarm rings within ten minutes. This uses the 114 blocks that gave no warning in their first 70 minutes.

| Added delay | 2 ms | 5 ms | 10 ms | 30 ms | 60 ms |
|---|---|---|---|---|---|
| Blocks that warn | 2 of 114 | 55 of 114 | 114 of 114 | 114 of 114 | 114 of 114 |

Steps of 10 ms or more were caught in all 114, typically three minutes later.

### What it can never catch

Now add 30 or 60 ms to every Binance arrival in the block. None of the 245 verdicts changes. The floor moves, its baseline moves with it and the difference stays the same. A clock that has been wrong all along looks exactly like a longer route.

> A monitor finds change. Finding a constant error takes a second time source, such as logged exchanges with a time server or one event that both venues record.

## Gaps, outages and what was verified

Both records are public and imperfect. These are the known faults, what happens without them and the checks behind the numbers.

### August: remove every flagged period

Trade messages stop for 301 minutes over four spells while quotes continue. In two other spells, of 109 and 114 minutes, message delays are unstable. Removing all of them changes almost nothing.

| Sample | Excess, all | Excess, cleaned | Median quote | Shocks removed |
|---|---|---|---|---|
| Aug 14–21 | +69.68 | +69.74 | 97 to 96 ms | 18 |
| Aug 8–13 | +54.10 | +54.67 | 191 to 189 ms | 15 |
| Futures trades, Aug 14–21 | +71.84 | +71.84 | 92 to 92 ms | 13 |

### October and November: missing hours

The public files stop at 23:00 UTC on 20 of 23 days. Another 9 hours are nearly empty in at least one feed, such as Binance on October 18 from 12:01 to 13:00. Shocks without a recorded contract (39) are dropped, and a quote more than two seconds old counts as unknown.

### What was checked

1. **The best prices are right.** Rebuilding the full order book of 8 autumn contracts from the raw messages gives the recorder’s best prices in 613,178 of 613,180 cases.
2. **The new code gives the old answers.** The program that scored the autumn data was also run on August. It returns every published August figure exactly: hits, matched moves, checks and clock-error limits.
3. **A second replay agrees.** An independent rebuild of August matches all 50,575,406 stored values. A separate program that uses whole-number prices repeats all 753,630 event labels.
4. **The inputs are pinned.** The manifest records hashes for 99 August files and 46 autumn files. The autumn files keep 966 million of 2.06 billion source rows.

### What August cannot verify

The August archive has no arrival times for Binance, so its two venue clocks cannot be compared. It also has no link between trades and fills. On four August days, 906,650 of 1.83 million trade reports have a quote change of the same price and size within a second, and some of those are cancellations.

## Eleven ways to get signal from noise

Each technique answers one question. The last column matters most: what the technique leaves open.

| Technique | Question it answers | What it found here | What it leaves open |
|---|---|---|---|
| Matched controls | Is the move larger than usual? | Yes: +3.96¢ in August, +1.15¢ in autumn | Why they move together |
| Redrawing whole hours | Could a few busy hours explain it? | No: every main interval is above zero | Errors shared by all hours |
| Equal weight per day | Does one wild day drive it? | No: positive on 37 of 37 days | Days not sampled |
| Worst-case clock errors | How wrong could the clocks be? | Up to 130 ms in August, 50 ms in autumn | How wrong they were |
| Worst-case missing data | Could missing quotes hide a zero? | Not where both sides were quoted just before | Moments without a two-sided quote |
| Every reasonable setting | Did one choice make the result? | No: 2,268 of 2,268 are positive | Choices nobody listed |
| Falsification checks | Does it find effects where none belong? | Yes: just before the shock and in reverse | Which explanation is right |
| Planted lags | Would it time a known lag? | 85% within 25 ms, or 3% with a 100 ms clock error | The real lag |
| A second clock | Does order depend on the clock? | Yes: 19% of pairs reverse | Which clock is closer to the truth |
| Distance | Could the news arrive in time? | Not always: 8.6 and 2.9 points more than chance are too quick | Which part of the story is wrong |
| A delayed feed | What is earlier news worth? | 4.5% less squared error, 2.3% if 150 ms late | Other servers and feeds |

### How they fit together

The first three establish that there is a signal. The next three ask whether errors, gaps or choices could have produced it. The falsification checks then limit what may be claimed, and the last four measure how far its timing can be trusted.

The order also matters. Rules, thresholds and predictions were written down before scoring wherever possible, and later additions are labelled. Without that discipline, eleven techniques would mean eleven chances to find something by luck.

> Averaging removes random noise. It leaves a constant clock error, a changed timestamp and missing data untouched. Each of those needs its own test.

## Seven rules for joining two venues’ data

These follow from what went wrong, or could have gone wrong, in this study. Any team that merges feeds from different venues can apply them.

1. **Keep every clock.** Store the venue stamp and the arrival time side by side. Never replace one with the other, and never subtract across them without saying so.
2. **Write down what each stamp marks, then keep checking.** The gap between two stamps of one trade shrank by about 87 ms here without notice. Follow such a gap week by week.
3. **Watch the fastest deliveries.** A minute-by-minute floor of arrival minus stamp catches a 10 ms step in about three minutes. Log your own reconnections next to it: most jumps in this quote feed fell where a new contract starts.
4. **Give every lag an error budget.** Find the clock error that would cancel the result, as on page 6. If you cannot rule out an error that large, report the link and leave out the lag.
5. **Plant known answers.** Add an artificial tick, a step or a delay to a copy of the data and confirm that the pipeline reports it. Repeat whenever the code or the feed changes.
6. **Match the clock to the question.** Use arrival times for anything a program had to decide on the spot. Use venue stamps to study the market, with the error budget attached.
7. **Get outside evidence for constant errors.** No amount of feed data reveals a clock that was always wrong. Record exchanges with a trusted time server or find an event that both venues stamp.

### Where each step lives in the code

| Step | Program in tools/signal_lab | Page |
|---|---|---|
| Two clocks for every message | recorder.py | 2, 3 |
| Stamp meaning and arrival order | stamp_order.py | 11, 12 |
| Alarm on the fastest deliveries | recorder_monitor.py | 16 |
| Error budget and missing data | stress.py, bounds.py, review.py | 6, 7, 10 |
| Planted lags and simulations | injection.py, recovery.py | 13 |
| Distance between the venues | travel.py | 14 |
| Effect of a slower feed | recorder_forecast.py | 15 |

### Reproducing this paper

Every figure comes from hashed files in evidence/. The steps are in tools/signal_lab/README.md. The December 10 paper is unchanged. A longer public recording replaces its two-hour one.

## What this study cannot show

The limits below come from the data. More analysis of the same files would not remove them.

The two records differ in month, collector and rules, so a difference has many possible causes. August has no common clock. The autumn recorder’s location is unknown. The main result needs both a bid and an ask, which leaves out most of a contract’s final minute. Three volatile days supply 92% of the main August sample. August’s data had been studied before these tests were designed, so its results are exploratory. The autumn rules were fixed first. Later additions are listed in challenge-plan.md. Two of four checks fail in every sample. No orders were placed and no profit is measured.

### Data and rules

[[1] PMData, mileswangs: five-minute Bitcoin order books](https://huggingface.co/datasets/mileswangs/polymarket-btc-updown-5m-orderbook-tick-data) — Revision f846bf0a, August 8–21, 2026. CC BY 4.0. Filtered, rebuilt and aggregated here.

[[2] Fahri-5: updown-5m-polymarket-raw](https://huggingface.co/datasets/Fahri-5/updown-5m-polymarket-raw) — Revision 1b133075, October 17 – November 8, 2026. CC0 1.0. Both venues’ messages, logged by one program.

[[3] Binance Public Data: spot and futures trades](https://github.com/binance/binance-public-data) — Daily files, each checked against its published checksum.

[[4] Polymarket: changelog](https://docs.polymarket.com/changelog/predictions) — Dates of the settlement and taker-delay changes.

### Related work and other sources

[[5] Hoffmann, Rosenbaum and Yoshida: estimating a lead-lag from irregular data](https://arxiv.org/abs/1303.4871) — The lag estimator used in the simulation.

[[6] RFC 7679, section 3.7: errors in one-way delay](https://www.rfc-editor.org/rfc/rfc7679.html#section-3.7) — Why synchronization, resolution and stamping place all matter.

[[7] Young: OpenMarket](https://arxiv.org/abs/2607.26245) — A related study of Polymarket and Binance with different contracts and measures.

[[8] Dai, Jia and Yu: settlement manipulation in prediction markets](https://arxiv.org/abs/2606.31675) — Studies the same change of settlement rule. It prompted the last-minute split on page 5.

[[9] Polymarket: server infrastructure](https://docs.polymarket.com/api-reference/geoblock) — Names eu-west-2, Amazon’s London region, for its primary servers. Read on December 20, 2026.

[[10] CCXT: How far is your exchange?](https://docs.ccxt.com/blog/how-far-is-your-exchange) — Response times from eight cities, July 2026. The quickest access point may not be where orders are matched.

*The settlement comparison on page 2 was prompted by A. Soler Gonzálvez, The Magic Window (working paper, 2026).*

*AI assistance. Codex and Claude Code wrote and cross-checked the code, ran the analyses and drafted text. Codex built most of the August extension and the interactive reader. Claude Code built the autumn analysis, the clock checks and this version of the paper. Each then recalculated the other’s main results with separate code.*
