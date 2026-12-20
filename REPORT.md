# Signal and Delay: Measuring the Response of Polymarket Quotes to Bitcoin Prices with Uncertain Clocks

Shuming Zhao<sup>\*</sup>, Haohan Li, Sisi Chen and Chaozhi Geng

IE 421, Group 16, University of Illinois Urbana-Champaign  
December 2026

<sup>\*</sup>Contact: [zhaoshu@ethz.ch](mailto:zhaoshu@ethz.ch). LinkedIn: [linkedin.com/in/shumingsimonzhao](https://www.linkedin.com/in/shumingsimonzhao).

## Abstract

When the price of Bitcoin jumps on Binance, how long do the quotes of Polymarket's five-minute Bitcoin contracts take to follow? We study 20,102 jumps on 37 days of August, October and November 2026 and compare the quotes after each jump with quotes at control times in the same contract. Within 250 ms, quotes move in the direction of the jump by 3.96 cents more than at control times in the main August sample and by 1.15 cents more in autumn, and the average is positive on every day. The delay is harder to establish. Medians computed from the venues' timestamps lie between 95 and 278 ms, but a difference between two venues' timestamps contains clock error, and any difference in what the timestamps mark, in addition to elapsed time. When the same autumn messages are read on one server's clock, 19.4% of pairs change order. We therefore ask which findings hold for every clock error up to a stated size. The association withstands errors of up to 130 ms in the main August sample and 50 ms in autumn, even if each jump, together with its control times, is given the error that weakens the result most. The timing is less secure. Two of four falsification checks fixed before scoring fail in every sample, a prediction for the autumn delay was wrong, and some quotes move sooner than the distance between the venues' apparent locations allows. The records establish a short-horizon association between the two markets, but not which market moved first or how long the response takes.

## 1. Introduction

When the price of Bitcoin jumps on Binance, how long do Polymarket's quotes for five-minute Bitcoin contracts take to follow? The Up side of each contract pays one dollar if Bitcoin finishes a five-minute window at or above the level at which it started. A jump in the price of Bitcoin changes the chance that this will happen, so the contract's quotes should adjust, and the time they take is a simple measure of how closely the two markets are connected.

The question seems easy to answer. Both venues attach timestamps to their messages, and the delay appears to be the difference between two of them. We begin by taking that difference. The median time from a jump on Binance to the first matching quote on Polymarket is 190 ms between August 8 and August 17, 2026, 95 ms between August 17 and August 21, and 278 ms between October 17 and November 8.

These three numbers raise the problem that occupies the rest of the paper. Each is a difference between the readings of two clocks. Neither venue publishes the accuracy of its clock, and Polymarket does not say at which step of its processing it writes a timestamp. The recorded difference therefore combines the delay with the error between the clocks and with any difference in what the two timestamps mark. When it changes from one period to the next, any of the three may have changed.

The direct measurement runs two questions together, and we separate them. The first is whether quotes move with Bitcoin by more than they ordinarily would. The records can answer this, and the answer can be tested against every clock error up to a chosen size. Within 250 ms of a jump, quotes move in its direction by 3.96 cents more than at control times in the main August sample and by 1.15 cents more in autumn, and the daily average is positive on all 37 days. The result survives when every matched set of observations is given its own least favorable clock error, up to 130 ms in the main August sample and 50 ms in autumn.

The second question is how long the response takes and which market moves first. Here the records are not sufficient. In autumn one server recorded both feeds, and in 19.4% of the pairs in which the venue timestamps put the trade before the quote, the quote reached the server first. Two of our four falsification checks fail in every sample: quotes already lean in Bitcoin's direction before a jump, and Bitcoin is more likely to jump after quotes have moved. A prediction about the autumn delay, written down before the data were scored, was wrong. These results limit what can be concluded, and we report them alongside the favorable ones.

Several earlier studies are close to ours. Young (2026) pairs Polymarket and Binance data and also concludes that a recording made at one place leaves a constant offset between the two venue clocks unresolved. That study uses different contracts and measures, so its estimates cannot be compared directly with ours. Dai et al. (2026) study the manipulation of settlement in Polymarket's five-minute Bitcoin contracts and the same change of settlement rule that divides our August data. Hoffmann et al. (2013) develop the estimator of lead and lag for irregularly spaced data that we use in simulation. In network measurement, the standard for one-way delay treats the synchronization of clocks, their resolution and the place where a timestamp is written as separate sources of error (Almes et al., 2016, section 3.7). We apply the same distinction to market data.

The paper follows the order in which the questions arise. Section 2 describes the data and makes the direct measurements. Section 3 asks what a difference between timestamps measures and shows why the delay is not identified. Section 4 finds how much clock error the association can bear, and Section 5 examines other explanations for it. These sections contain the primary results. Section 6 uses changes in Polymarket's rules as secondary evidence on timing, and Section 7 looks for signs of clock error in the records themselves. Section 8 discusses implications and limits, and Section 9 concludes. Appendix C lists which analyses were fixed in advance and which were added later.

## 2. Data and a first measurement

### 2.1 The contracts and the two records

Each contract asks whether Bitcoin will finish a five-minute window at or above where it started. The Up side pays \$1 if it does, so its price in cents reads roughly as a probability in percent. The opening and closing prices are both averages of a Chainlink price feed, and a move in the final minute therefore counts only in part. Throughout the paper, the quote is the midpoint between the best bid and the best ask for the Up side.

We use two public records, summarized in Table 1. For August 8–21, 2026, the PMData archive holds every change in the Polymarket order book (PMData, 2026), and we combine it with Binance's own daily trade files (Binance, 2026). For October 17 to November 8, 2026, a public recording holds the messages of both venues, logged by one program on one server (Fahri-5, 2026). We call this the autumn record. In both records the Binance trades are spot trades of Bitcoin against USDT, a token pegged to the dollar. Both also keep the timestamps written by the venues, which we call stamps. The autumn record also gives the time at which each message arrived at the server, so that both feeds can be read on a single clock. Neither record can do the work of the other. The August record spans a change in Polymarket's trading rules, but it cannot show which message a trader would have seen first. The autumn record has the common clock, but the location of its server is unknown and it contains no change of rule.

**Table 1.** The two records and the three samples drawn from them. Dates and times are UTC here and throughout. A shock is a Binance price move of at least 1.5 basis points in 100 ms (Section 2.3).

<table>
<thead>
<tr><th align="left"></th><th align="left">August 8–13</th><th align="left">August 14–21</th><th align="left">October 17 – November 8</th></tr>
</thead>
<tbody>
<tr><td align="left">Polymarket quotes</td><td colspan="2" align="left">PMData archive: every order-book change</td><td align="left">Public recording: every change with its best prices</td></tr>
<tr><td align="left">Binance trades</td><td colspan="2" align="left">Binance's own daily files</td><td align="left">Logged by the same server as the quotes</td></tr>
<tr><td align="left">Clocks</td><td colspan="2" align="left">Each venue's own stamps</td><td align="left">Each venue's stamps, plus one arrival clock for both</td></tr>
<tr><td align="left">Hold on taker orders</td><td align="left">250 ms</td><td align="left">250 ms until August 17, 11:00, then 50 ms</td><td align="left">150 ms</td></tr>
<tr><td align="left">Shocks</td><td align="left">890 in 6 days</td><td align="left">6,570 in 8 days</td><td align="left">12,642 in 23 days</td></tr>
<tr><td align="left">Used for</td><td colspan="2" align="left">The rule change of August 17 and the full list of checks</td><td align="left">Replication, arrival order and the clock alarm</td></tr>
<tr><td align="left">Cannot show</td><td colspan="2" align="left">Which message a trader would have seen first</td><td align="left">Where the server was, or the effect of a rule change</td></tr>
</tbody>
</table>

Four dates in Polymarket's change notes matter for what follows (Polymarket, 2026a). Contracts settled on a 30-second average from August 7, just before the August record begins, and on a 60-second average from 00:00 on August 14, which divides that record into two samples. At 11:00 on August 17, inside the second of them, Polymarket cut its hold on incoming taker orders from 250 to 50 ms. The hold is the time the venue waits before it matches an order that would trade at once. At 14:00 on September 4, between the two records, the hold was raised to 150 ms. Prices confirm the settlement dates. An average of Binance's price over exactly the window that each rule names reproduces the recorded winners with the fewest mismatches, and the best window switches on August 14 (Appendix A).

### 2.2 One price move

The most direct way to look for a response is to follow one price move through the messages of both venues. Table 2 does so for August 20, 2026, when the price on Binance fell by 2.1 basis points in 100 ms. The midpoint of the Polymarket quote was down by a full tick 72 ms later, and the first Polymarket trade report was stamped at 80 ms.

**Table 2.** One price move and the messages around it, August 20, 2026. Times are the stamps written by each venue, with no adjustment between them.

| Message | Venue stamp | After the shock (ms) |
| :-- | --: | --: |
| Last quote before the shock, 38 cents bid and 39 cents ask | 10:10:09.649 | −1 |
| Bitcoin down 2.1 basis points in 100 ms | 10:10:09.650 | 0 |
| Quote midpoint down by a full tick | 10:10:09.722 | 72 |
| First Polymarket trade report | 10:10:09.730 | 80 |

Taken at face value, the quote answered in 72 ms. One episode cannot support that reading, however, because quotes move all the time and this one might have moved anyway. The first thing to check is therefore how often a quote moves by this much, in this direction, when Bitcoin has not just jumped.

### 2.3 Shocks, controls, and hits

Every 50 ms we compare the latest Binance trade price with the price 100 ms earlier. A move of at least 1.5 basis points (0.015%) is a *shock*, after which the detector waits five seconds before it can find another. The August record contains 7,460 shocks over 14 days, and the autumn record 12,642 over 23 days. For each shock we draw up to three *controls*, which are random moments in the same contract at least five seconds from any shock. A control borrows the direction of its shock. Unless stated otherwise, every result below is a shock's value less the value at its controls, so that ordinary movement in that direction is removed.

A shock is a *hit* if the quote moves by at least one price tick in the shock's direction within 250 ms, and a control is scored in the same way. The move is measured from the last quote strictly before the event. The tick is 1 cent, or 0.1 cent once a contract's tick size has changed. If the quote disappears or goes silent before a hit is seen, the outcome is unknown. Hit rates are shares of known outcomes, and Section 5.1 returns to the unknown ones. Events in the same hour share one market, so intervals are computed by redrawing whole UTC hours 2,000 times.

**Table 3.** Hits within 250 ms of a shock and of a control, on venue stamps. Hit rates are percentages of known outcomes. The excess is their difference in percentage points, with a 95% interval.

<table>
<thead>
<tr><th align="left"></th><th align="right"></th><th colspan="2" align="center">After a shock</th><th colspan="2" align="center">After a control</th><th align="left"></th></tr>
<tr><th align="left">Sample</th><th align="right">Shocks</th><th align="right">Known</th><th align="right">Hit (%)</th><th align="right">Known</th><th align="right">Hit (%)</th><th align="left">Excess (points)</th></tr>
</thead>
<tbody>
<tr><td align="left">August 8–13</td><td align="right">890</td><td align="right">735</td><td align="right">64.2</td><td align="right">2,154</td><td align="right">10.1</td><td align="left">+54.1 (49.8 to 58.2)</td></tr>
<tr><td align="left">August 14–21</td><td align="right">6,570</td><td align="right">4,879</td><td align="right">85.2</td><td align="right">13,681</td><td align="right">15.5</td><td align="left">+69.7 (67.5 to 72.1)</td></tr>
<tr><td align="left">October 17 – November 8</td><td align="right">12,642</td><td align="right">9,473</td><td align="right">45.6</td><td align="right">27,182</td><td align="right">13.1</td><td align="left">+32.5 (30.0 to 34.9)</td></tr>
</tbody>
</table>

Quotes move in the shock's direction far more often after a shock than at control times (Table 3). In the main August sample, August 14–21, the hit rate is 85.2% after a shock and 15.5% after a control, an excess of 69.7 percentage points. The excess is 54.1 points in the earlier August sample and 32.5 points in autumn. The three samples do not carry equal weight as evidence. We had studied the August data before designing these tests, and the method was fixed on them, so the August results are exploratory. The rules for autumn were fixed first, and the autumn record was then scored once with the same code and settings.

### 2.4 The size of the response

A hit shows that the quote moved but not how far, and a quote that was already drifting in the right direction would also count. We therefore measure the move in cents and subtract any trend that was already under way. Let $`m(t)`$ be the quote in force at Polymarket stamp $`t`$, in cents, and let $`m(t^-)`$ be the last quote stamped strictly before $`t`$. With time in milliseconds, define for an event at Binance stamp $`\tau`$ with direction $`\sigma\in\{-1,+1\}`$

```math
R(\tau,\sigma)=\sigma\bigl[m(\tau+250)-m(\tau^-)\bigr]-\sigma\bigl[m(\tau-250)-m((\tau-500)^-)\bigr]. \tag{1}
```

The first bracket is the move from just before the event to 250 ms after it. The second is the move over the quarter second that ended 250 ms before the event. If shock $`j`$ has controls $`k=1,\dots,K_j`$ with complete data, its *matched move* is

```math
y_j=R(\tau_j,\sigma_j)-\frac{1}{K_j}\sum_{k=1}^{K_j}R(\tau_{jk},\sigma_j), \tag{2}
```

and we report the mean of $`y_j`$ over shocks. A matched set, meaning a shock and its controls, needs unbroken quotes around the shock and at least one control. Each set counts equally.

**Table 4.** Matched move within 250 ms of a shock, in cents, on venue stamps. The 95% interval redraws UTC hours and holds simultaneously for quote clocks shifted by up to 100 ms. The lower rows change the weights, the controls, or the part of the contract's life that is used.

<table>
<thead>
<tr><th align="left"></th><th colspan="2" align="center">August 8–13</th><th colspan="2" align="center">August 14–21</th><th colspan="2" align="center">Oct. 17 – Nov. 8</th></tr>
<tr><th align="left"></th><th align="right">Cents</th><th align="right">Sets</th><th align="right">Cents</th><th align="right">Sets</th><th align="right">Cents</th><th align="right">Sets</th></tr>
</thead>
<tbody>
<tr><td align="left">Matched move</td><td align="right">+2.41</td><td align="right">705</td><td align="right">+3.96</td><td align="right">4,375</td><td align="right">+1.15</td><td align="right">8,630</td></tr>
<tr><td align="left">&emsp;95% interval</td><td colspan="2" align="center">1.94 to 2.89</td><td colspan="2" align="center">3.60 to 4.32</td><td colspan="2" align="center">1.01 to 1.29</td></tr>
<tr><td align="left">Every day weighted equally</td><td align="right">+2.33</td><td align="right">705</td><td align="right">+4.69</td><td align="right">4,375</td><td align="right">+1.22</td><td align="right">8,630</td></tr>
<tr><td align="left">Controls with similar recent activity</td><td align="right">+2.08</td><td align="right">371</td><td align="right">+3.50</td><td align="right">3,400</td><td align="right">+1.00</td><td align="right">6,142</td></tr>
<tr><td align="left">Controls with Bitcoin nearly still</td><td align="right">+1.96</td><td align="right">120</td><td align="right">+3.62</td><td align="right">1,730</td><td align="right">+1.00</td><td align="right">2,946</td></tr>
<tr><td align="left">Before the contract's last minute</td><td align="right">+2.13</td><td align="right">665</td><td align="right">+3.76</td><td align="right">4,193</td><td align="right">+1.00</td><td align="right">8,322</td></tr>
<tr><td align="left">In the last minute</td><td align="right">+7.12</td><td align="right">40</td><td align="right">+8.57</td><td align="right">182</td><td align="right">+5.29</td><td align="right">308</td></tr>
</tbody>
</table>

![Figure 1](reports/paper/figures/daily.png)

**Figure 1.** Average matched move within 250 ms of a shock, by UTC day, on venue stamps. The three panels hold 705, 4,375 and 8,630 matched sets. Some days rest on few of them.

Quotes move by 3.96 cents more after a shock than at control times in the main August sample, by 2.41 cents more in the earlier one, and by 1.15 cents more in autumn (Table 4). The average is positive on every one of the 37 days (Figure 1), although some days rest on few shocks. The two highest, August 15 and 18, have 19 and 72 matched sets.

August is uneven, because August 19–21 were volatile and supply 92% of the main sample's shocks. Weighting every day equally nevertheless keeps the sign and roughly the size in all three samples. The same holds when controls are chosen for similar recent quote activity, and when the only controls used are those during which Bitcoin moved by less than half a basis point. The last choice leaves fewer sets, and 34 of 36 days are then positive. Following Dai et al. (2026), we also separate the contract's last minute, in which the closing average is formed. The move is larger there, but it is present before the last minute as well.

![Figure 2](reports/paper/figures/response.png)

**Figure 2.** Average move of the quote after a shock, less the average at control times, by period. Time is measured on venue stamps. Shading gives pointwise 95% intervals. The curves use 907, 4,525 and 9,090 shocks for holds of 250, 50 and 150 ms, all with unbroken quotes from 500 ms before the shock to 3 s after it. Heights depend on the days sampled.

Figure 2 extends the window to three seconds and shows why the autumn value is smaller. After 250 ms the autumn quotes have covered 19% of the distance they cover in three seconds. The August quotes had covered 28% under the old order hold and 82% under the new one. After three seconds the autumn move of 6.7 cents lies between August's 4.9 and 10.0 cents. The autumn effect is smaller at 250 ms largely because the autumn response is slower.

### 2.5 The time of the response

This difference in pace returns us to the opening question. The most direct measure of the delay is the time from a shock to the first quote that has moved by at least one tick in its direction. Unlike the results above, it is measured after shocks alone. Figure 3 shows its median for each day. Over whole periods, the median is 190 ms in August before the hold was cut, 95 ms after it, and 278 ms in autumn. [^1]

[^1]: These are Kaplan–Meier medians. A shock whose quotes end, or whose first second ends, before a matching quote appears is treated as censored rather than dropped.

![Figure 3](reports/paper/figures/medians.png)

**Figure 3.** Median time from a shock to the first matching quote, by UTC day, on venue stamps. The medians use 5,646 shocks in August and 9,546 in autumn that had a two-sided quote just before. August 17 contains both holds. The highest day, October 24, has 331 usable shocks.

At face value, then, Polymarket's quotes follow Binance by one to three tenths of a second, and the delay varies between periods by a factor of almost three. Before these differences are interpreted, it is necessary to ask what has been measured. The hit rate and the matched move compare quotes with quotes. The two clocks matter only for placing the window, so an error that is small relative to the window should leave most of the response inside it, a conjecture that Section 4 tests. The delay is more exposed. It is itself the difference between a Polymarket stamp and a Binance stamp, and any disagreement between the two clocks enters it in full.

## 3. What a difference between timestamps measures

### 3.1 Recorded times and real times

To see what such a difference contains, we separate the recorded times from the real ones. Table 5 lists the times in our records and what we take each to mark. Let $`t_B`$ be the real time of a trade on Binance and $`t_P`$ the real time of a quote change on Polymarket. Venue $`v`$ writes its stamp at a processing step that lies $`\lambda_v`$ after the event, using a clock whose error is $`\varepsilon_v`$. Its stamp is therefore $`s_v=t_v+\lambda_v+\varepsilon_v`$. The message then reaches the recording server at $`a_v=t_v+d_v`$, where $`d_v`$ is the time it spends on the way. The two gaps that can be computed from the records are

```math
s_P-s_B=(t_P-t_B)+(\varepsilon_P-\varepsilon_B)+(\lambda_P-\lambda_B), \tag{3}
```

```math
a_P-a_B=(t_P-t_B)+(d_P-d_B). \tag{4}
```

The gap between two venue stamps in (3) is the real time between the events, plus the error between the two venue clocks, plus the difference in what the two stamps mark. The gap between two arrivals in (4) avoids the venue clocks but brings a new problem, because the two messages took different routes. Neither gap is the delay $`t_P-t_B`$ itself.

**Table 5.** The recorded times, who writes them, and what this paper takes them to mark.

| Recorded time | Written by | Taken to mark |
| :-- | :-- | :-- |
| Binance trade stamp, $`s_B`$ | Binance | The trade. Binance calls it the trade time. |
| Polymarket quote stamp, $`s_P`$ | Polymarket | A change in the order book. |
| Polymarket trade stamp | Polymarket | A trade report. Its distance from the quote stamp changed between August and October (Section 6.3). |
| Arrival time, $`a_B`$ or $`a_P`$ | The recording server | A message's arrival, on one clock for both feeds. Recorded for both venues only in autumn. |

Nothing in the records fixes the size of the extra terms. Neither venue publishes how accurate its clock is, and Polymarket does not say at which step it writes a stamp. A constant clock error shifts every gap in (3) by the same amount, so collecting more data cannot average it away. The difficulty can be stated exactly.

**Proposition 1.** Let $`c`$ be a constant, of either sign, no larger than the shortest delivery time $`d_B`$ among the Binance messages. Suppose that every Binance event happened $`c`$ later, that Binance's clock error was $`c`$ smaller, and that every Binance message spent $`c`$ less time on the way. Then every recorded stamp and arrival is unchanged, while every delay $`t_P-t_B`$ is $`c`$ shorter.

*Proof.* Replacing $`t_B`$, $`\varepsilon_B`$ and $`d_B`$ by $`t_B+c`$, $`\varepsilon_B-c`$ and $`d_B-c`$ leaves $`s_B=t_B+\lambda_B+\varepsilon_B`$ and $`a_B=t_B+d_B`$ as they were. Polymarket's messages are untouched, and the condition on $`c`$ keeps every delivery time nonnegative. ∎

No statistic computed from the recorded times alone can therefore determine the delay, however many messages are recorded. If the possible error exceeds the recorded gap, not even the order of the two events is determined.

![Figure 4](reports/paper/figures/histories.png)

**Figure 4.** One recorded pair under two clock histories, October 17, 2026, 02:08:06 UTC. Filled circles mark the events and open circles their arrivals at the server, in real time, if each stamp is written as its event happens. Both histories produce exactly the timestamps in the file.

Figure 4 applies the proposition to one pair of messages. It is the first pair on October 17 whose venue stamps lie less than 30 ms apart, a rule we fixed before scoring. The file says that the quote was stamped 13 ms after the trade and arrived 128 ms before it. If the two venue clocks agree, the trade came first by 13 ms. If Binance's clock runs 30 ms slow, the quote came first by 17 ms. Both histories fit the file, so nothing in it can choose between them.

### 3.2 The same messages on one clock

The example concerns one pair. The autumn record shows how much the choice of clock matters in general, because its server stamped every arrival with one clock. Of the autumn shocks, 8,055 have a matching quote within a second. For each we hold two messages fixed, the last Binance trade that the detector saw before it fired and the first matching quote, and we read the gap between them on both clocks. On venue stamps the trade comes first in every pair by construction.

![Figure 5](reports/paper/figures/pairs.png)

**Figure 5.** Gap between the same two messages on two clocks, for 8,055 autumn pairs. The outline uses venue stamps and the gray area uses arrivals at the server. The medians are 252 and 143 ms. The axis omits 28 pairs on venue stamps and 67 on arrivals that lie beyond its ends.

**Table 6.** How often the quote reaches the server before the trade, by the gap between the two venue stamps. The 8,055 autumn pairs are those of Figure 5. The 9 pairs that arrive in the same millisecond count as trade first.

| Gap in venue stamps (ms) | 0–50 | 50–100 | 100–150 | 150–200 | 200–300 | 300+ |
| :-- | --: | --: | --: | --: | --: | --: |
| Pairs | 507 | 746 | 860 | 906 | 1,785 | 3,251 |
| Quote arrives first (%) | 95.3 | 86.7 | 36.0 | 5.1 | 2.6 | 1.0 |

The two clocks disagree about both the size of the gap and its sign (Figure 5). The median gap is 252 ms on venue stamps and 143 ms on arrivals. The autumn median of 278 ms in Section 2.5 is larger because it also counts shocks without a matching quote. On arrivals the quote comes first in 19.4% of pairs (95% interval 17.3 to 21.7). If each pair starts instead from the first trade that completed the price move, the share is 17.5% (15.5 to 19.6).

The reversals come from the time between stamp and arrival, which mixes delivery with clock error. By this measure each day's fastest quotes took 8 to 13 ms, and its fastest Binance trades 112 to 127 ms. A quote that follows a trade by less than about 100 ms therefore usually overtakes it, as Table 6 shows.

The two readings answer different questions. Venue stamps describe what happened at the venues, up to the error terms in (3). Arrivals describe what this server could have known, and at this server Polymarket's quote was sometimes the first sign of a Bitcoin move. We had predicted two patterns before scoring, that most pairs with a gap under 100 ms would reverse and that Bitcoin moves would follow quote moves more often on arrivals than on venue stamps. Both held. The second excess, defined in Section 5.3, rises from 0.23 to 0.32 points. Arrival times also pick out other shocks, 14,109 and not 12,642, so this rise mixes two effects.

### 3.3 Recovering a known delay

One might still hope that a better statistic would recover what a simple gap cannot. Proposition 1 rules this out in principle. Two experiments in which the answer is known show how the failure looks in practice.

In the first, we take 12,801 quiet moments from the main August sample, add one artificial price tick exactly 100 ms after each, and run the detector of Section 2.3. We then repeat the exercise with every quote stamp wrong by 100 ms. With correct stamps the method finds a move in 93.6% of cases and places it within 25 ms of the truth in 84.9% (Table 7). With stamps that are 100 ms late or early it still finds a move in 89.5% and 99.9% of cases, but the share placed within 25 ms falls to 3.2% and 0.0%.

**Table 7.** Recovery of one price tick planted 100 ms after each of 12,801 quiet moments, August 14–21, on venue stamps. Entries are percentages of those moments.

| Error in the quote clock | Finds a move | Within 25 ms of the truth | Too early | Misses it |
| :-- | --: | --: | --: | --: |
| None | 93.6 | 84.9 | 6.3 | 6.4 |
| Stamps 100 ms late | 89.5 | 3.2 | 6.6 | 10.5 |
| Stamps 100 ms early | 99.9 | 0.0 | 99.8 | 0.1 |

**Table 8.** Estimated lag between two simulated price series, by the method of Hoffmann et al. (2013). Each row uses 512 simulated paths and reports the median estimate. The last column is the share of paths on which the method says that the first series leads.

| What is true | Clock error | Estimated lag (ms) | First said to lead (%) |
| :-- | :-- | --: | --: |
| The first series leads by 100 ms | None | +100.0 | 100 |
| Both move at the same time | +100 ms | +100.0 | 100 |
| The first series leads by 100 ms | −100 ms | 0.0 | 0 |
| The second series leads by 100 ms | None | −100.0 | 0 |
| Both move at the same time | Random delays | +67.5 | 100 |
| No relation | None | Not called | 0.4 |

In the second experiment, we simulate two price series with a known relation and estimate the lag between them with a standard method for irregular data. The first two rows of Table 8 give the same answer from different truths. One is a true lead of 100 ms. The other is a pair of simultaneous series read with a clock error of 100 ms. The fifth row is less expected. Random one-way delays turn two simultaneous series into a lead of 67.5 ms that the method reports on every path. Separating these cases takes outside knowledge of the clocks, and a better statistic on the same stamps cannot replace it.

The experiments also show what can be learned. A clock error of 100 ms hardly changes how often a response is found, but it almost never allows the response to be timed correctly. The association is easy to detect and the delay is easy to get wrong, so the two are best treated separately. For the association we need not know the size of the clock error. Given this pattern, the natural next question is how large an error the association could bear.

## 4. The association under bounded clock error

Suppose that the last two terms of (3) together amount to at most $`e`$ in absolute value. We do not know $`e`$. For any given value, however, we can ask which conclusions hold for every error that it permits.

### 4.1 The order of a single pair

The simplest conclusion is that a trade came before its matching quote. Under the bound this is certain whenever the recorded gap is larger than $`e`$, where $`e`$ must cover the clocks, the step at which each stamp is written, and rounding. Among the 8,055 pairs of Section 3.2, the trade is surely first in 99.5% if the total error is at most 10 ms, 97.7% if it is at most 25 ms, 93.5% at 50 ms, 84.1% at 100 ms, and 62.3% at 200 ms.

### 4.2 The matched move

The same reasoning applies to the association. Let $`y_j(\delta)`$ be the matched move in (2) after $`\delta`$ milliseconds have been added to every Polymarket stamp in set $`j`$. One shift applies to the whole set, that is, to the shock, its controls, and both windows in (1). The least favorable average under the bound is

```math
L(e)=\frac{1}{n}\sum_{j=1}^{n}\,\min_{|\delta|\le e}\,y_j(\delta). \tag{5}
```

This is a severe criterion. It allows every matched set its own error and always chooses the one that hurts the result most. The search covers every shift within each limit, the limits increase in steps of 5 ms, and the matched sample itself stays fixed.

![Figure 6](reports/paper/figures/worst.png)

**Figure 6.** Least favorable matched move $`L(e)`$ from (5), on venue stamps. Shading is a 95% band that holds along the whole line and redraws UTC hours. The marks show the first limit at which the band reaches zero. The panels hold 705, 4,375 and 8,630 matched sets.

**Table 9.** Clock error and the matched move, on venue stamps, for 705, 4,375 and 8,630 matched sets. Limits in Panel A are tested in steps of 5 ms. The hourly band redraws UTC hours and the daily band whole days. Panel B fixes the largest error at 150 ms in either direction.

<table>
<thead>
<tr><th align="left"></th><th align="right">August 8–13</th><th align="right">August 14–21</th><th align="right">Oct. 17 – Nov. 8</th></tr>
</thead>
<tbody>
<tr><td colspan="4" align="left"><em>Panel A. First limit e at which, in ms</em></td></tr>
<tr><td align="left">The estimate falls by half</td><td align="right">45</td><td align="right">70</td><td align="right">30</td></tr>
<tr><td align="left">The hourly 95% band reaches zero</td><td align="right">85</td><td align="right">135</td><td align="right">55</td></tr>
<tr><td align="left">The estimate itself reaches zero</td><td align="right">105</td><td align="right">145</td><td align="right">65</td></tr>
<tr><td align="left">The daily 95% band reaches zero</td><td align="right">85</td><td align="right">135</td><td align="right">50</td></tr>
<tr><td colspan="4" align="left"><em>Panel B. Matched move with errors up to ±150 ms, in cents</em></td></tr>
<tr><td align="left">Random errors, average result</td><td align="right">+2.65</td><td align="right">+3.31</td><td align="right">+1.20</td></tr>
<tr><td align="left">One constant error, worst case</td><td align="right">+0.88</td><td align="right">+1.53</td><td align="right">+0.38</td></tr>
<tr><td align="left">A different worst error in every hour</td><td align="right">+0.49</td><td align="right">+1.39</td><td align="right">+0.21</td></tr>
<tr><td align="left">A different worst error in every set</td><td align="right">−0.57</td><td align="right">−0.19</td><td align="right">−0.85</td></tr>
</tbody>
</table>

Figure 6 plots $`L(e)`$, and Panel A of Table 9 lists the limits at which the result weakens. The 95% band that redraws UTC hours, which we call the hourly band, stays above zero through 130 ms in the main August sample and through 50 ms in autumn. In the earlier August sample it first reaches zero at 85 ms. Redrawing whole days instead leaves both August limits unchanged and lowers the autumn limit by one step, so that the daily band reaches zero at 50 ms. This is the primary finding of the paper. To accept the association we need not know the clock error, only that it is smaller than these limits.

### 4.3 Different kinds of error

The criterion $`L(e)`$ assumes the worst. Panel B of Table 9 keeps the largest error at 150 ms and changes only the way in which errors may vary. If they are random, the average result stays close to the original. A single constant error, chosen to do the most damage, leaves between 0.38 and 1.53 cents. A different worst error in every hour leaves between 0.21 and 1.39 cents. Only a different worst error in every set makes the estimate negative.

There is thus no single level of noise at which the association fails. Random errors blur it, a constant error shifts it, and a worst-case error in every set can erase it. These figures say how much error the argument can bear, and they do not estimate how wrong the clocks were.

Clock error is only one way in which the association could mislead. A quarter of the outcomes in the two larger samples are unknown, the settings were our own choice, and the procedure might find an effect even where none exists. We take these possibilities in turn.

## 5. Other explanations for the association

### 5.1 Missing outcomes

An outcome is unknown when the quote fails or the contract ends before a hit could be seen. The least favorable assumption is that every unknown shock was a miss and every unknown control a hit. Each shock is allotted three controls, and one that could not be drawn also counts as unknown. If $`N`$, $`H`$ and $`U`$ count the events, hits and unknown outcomes among shocks ($`s`$) and controls ($`c`$), the excess hit rate is then at least

```math
\frac{H_s}{N_s}-\frac{H_c+U_c}{N_c}. \tag{6}
```

Over all shocks, the bound in (6) stays above zero in both August samples but not in autumn, where it is −3.6 points (Table 10).

**Table 10.** Worst-case excess hit rate when every unknown shock counts as a miss and every unknown control as a hit, on venue stamps. Excess is in percentage points with a 95% interval. The intervals for all shocks hold simultaneously over shifts of the quote clock, and those for quoted moments are pointwise.

|  | August 8–13 | August 14–21 | Oct. 17 – Nov. 8 |
| :-- | --: | --: | --: |
| All shocks | 890 | 6,570 | 12,642 |
| &emsp;with an unknown outcome | 155 | 1,691 | 3,169 |
| &emsp;worst possible excess | +25.5 (16.8 to 34.3) | +21.9 (15.2 to 28.6) | −3.6 (−8.4 to 1.3) |
| Bid and ask both quoted just before | 739 | 4,907 | 9,546 |
| &emsp;with an unknown outcome | 4 | 28 | 73 |
| &emsp;worst possible excess | +53.5 (49.2 to 57.7) | +69.0 (66.8 to 71.5) | +32.0 (29.5 to 34.4) |

Most of these outcomes, however, were never there to measure. In autumn 98% of the unknown shocks had no live bid and ask just before they occurred. We can instead keep only the moments at which both were quoted, a condition that looks only at the past. Hardly any outcome is then lost, and the worst case stays close to the main result, at +53.5 and +69.0 points in the two August samples and +32.0 points in autumn. Asking for both quotes five seconds earlier instead gives +49.3, +64.2 and +27.4 points.

The result therefore describes moments with a two-sided quote. In autumn these include 96% of the shocks with more than two minutes left in the contract but only 17% of those in the last minute, when the winner is often nearly decided.

### 5.2 Choice of settings

The estimates so far use one threshold, one window and one definition of a usable quote. To see whether one of these choices drives the result, we repeat the August analysis under 756 combinations of reasonable settings. They cover shocks of 1, 1.5 and 2 basis points, quote clocks moved by up to 100 ms in either direction, windows of 100, 250 and 500 ms, two ways to accept a quote, and two kinds of control. We do this for both August samples and for a third detector built on Binance's perpetual futures.

![Figure 7](reports/paper/figures/settings.png)

**Figure 7.** Excess hit rate in percentage points under 756 combinations of settings in each of three August analyses, sorted from lowest to highest. Quotes are read on venue stamps, moved by up to 100 ms. At the main threshold of 1.5 basis points the analyses hold 890 shocks for August 8–13, 6,570 for August 14–21 and 8,405 for the futures detector.

All 2,268 estimates are positive (Figure 7). Their 95% bands, widened to cover every setting at once, stay above zero in 756 of 756 settings for August 14–21, in 728 for August 8–13, and in 756 for the futures detector. The low end of each curve belongs to the 100 ms window, which is often too short for the response to finish. The settings share the same events, so the exercise shows that no single choice made the result, and it does not amount to 2,268 separate confirmations.

### 5.3 Falsification checks

A procedure that finds an effect everywhere would pass all the tests above. We therefore looked for the effect in four places where it should not exist. The first is the window from 500 to 250 ms before each shock. The second and third place the event ten seconds before and ten seconds after it. The fourth reverses the roles of the two markets: it starts from a quote move of at least 1 cent in 100 ms and asks whether Bitcoin then moves 1.5 basis points in the same direction within 250 ms. To pass, an estimate must lie within 5 points of zero and its 95% interval must include zero. This rule was written down before scoring.

![Figure 8](reports/paper/figures/checks.png)

**Figure 8.** Excess hit rate where none is expected, in percentage points. Estimates use venue stamps except in the rows marked arrivals. Known counts the shocks, or in the last check the quote moves, with a known outcome. Shading marks the tolerance of 5 points. After real shocks the excess is +54.1, +69.7 and +32.5 points on venue stamps.

Two of the four checks fail in every sample (Figure 8). Between 500 and 250 ms before a shock, quotes already move in its direction by 5 to 8 points more often than at control times. In the reverse direction the excess is small but its interval excludes zero. Both failures appear on venue stamps and on arrivals. The checks at ten seconds pass in the earlier August sample and in autumn and fail in the main August sample, where the estimates lie within the tolerance but their intervals exclude zero.

### 5.4 Why two checks fail

Part of the early movement exists because Bitcoin was already moving. If we keep only the shocks that follow a flat stretch of Bitcoin prices, the excess in the earlier window is −0.17 points (−1.62 to 1.33) in the main August sample and +2.29 points (1.30 to 3.36) in autumn. If the controls must be flat as well, +3.63 and +4.34 points remain. Earlier Bitcoin moves are therefore not the whole reason.

The excess in the reverse direction is below half a point because Bitcoin rarely jumps in a given quarter second. Yet a jump is 1.8 to 2.8 times as likely after a quote move as after a control. Quotes may sometimes react first, both markets may react to something else, or the clocks may be off, and the data do not separate these explanations.

Chance timing can be set aside. When we slide August's events by random amounts within their own minute, none of 1,999 tries gives an excess above 3.8 points.

The checks fix the limits of what we claim. The association survives clock errors up to the limits of Table 9 and the loss of outcomes wherever both sides were quoted, and its estimate is positive in every setting we tried. Quotes nevertheless lean in Bitcoin's direction before the shock, and Bitcoin is more likely to jump after quotes have moved. For these reasons we claim a link between the two markets and do not claim a measured lead.

## 6. Secondary evidence on timing: the order hold

The delay itself cannot be read from the records, but a comparison between two periods asks for less. If the clock error and the meaning of the stamps stay the same, they cancel from the comparison, and a change in the recorded delay is a change in the real one. Polymarket's changes to its order hold offer such comparisons. If quotes wait on the hold, a shorter hold should bring faster quotes.

### 6.1 The cut of August 17

At 11:00 UTC on August 17 the hold fell from 250 to 50 ms, and quotes sped up on the same day (Panel A of Table 11). Over August 14–18 the median time to the first matching quote fell from 184 to 75 ms, by 109 ms (95% interval 83 to 156). The fall is 105 ms when shocks are matched on time left, size and price, and 96 ms when all of August is used.

**Table 11.** The response before and after the hold was cut from 250 to 50 ms at 11:00 UTC on August 17, in milliseconds on venue stamps. Matched rows weight shocks to a common mix of time left, size and price. The last column gives the fall with a 95% interval. Panels B and C compare shocks with controls.

<table>
<thead>
<tr><th align="left">Sample</th><th align="left">Shocks, before / after</th><th align="right">Before</th><th align="right">After</th><th align="left">Fall</th></tr>
</thead>
<tbody>
<tr><td colspan="5" align="left"><em>Panel A. Median time to the first matching quote</em></td></tr>
<tr><td align="left">August 14–18, all shocks</td><td align="left">211 / 160</td><td align="right">184</td><td align="right">75</td><td align="left">109 (83 to 156)</td></tr>
<tr><td align="left">August 14–18, matched</td><td align="left">204 / 160</td><td align="right">180</td><td align="right">75</td><td align="left">105 (78 to 152)</td></tr>
<tr><td align="left">August 8–21, matched</td><td align="left">950 / 4,696</td><td align="right">190</td><td align="right">94</td><td align="left">96 (83 to 114)</td></tr>
<tr><td colspan="5" align="left"><em>Panel B. Time for the quote to go from 25% to 75% of its three-second move</em></td></tr>
<tr><td align="left">August 8–21</td><td align="left">907 / 4,525</td><td align="right">182</td><td align="right">120</td><td align="left">62 (43 to 79)</td></tr>
<tr><td colspan="5" align="left"><em>Panel C. Time for trades to reach half of their one-second response</em></td></tr>
<tr><td align="left">August 8–21</td><td align="left">1,165 / 6,281</td><td align="right">237</td><td align="right">43</td><td align="left">194 (87 to 247)</td></tr>
<tr><td align="left">August 14–18</td><td align="left">277 / 222</td><td align="right">300</td><td align="right">32</td><td align="left">268 (29 to 324)</td></tr>
</tbody>
</table>

![Figure 9](reports/paper/figures/cut.png)

**Figure 9.** The cut of August 17, on venue stamps. (a) Fall in the median time to the first matching quote when the 24 hours after 11:00 UTC on each date are compared with the 24 hours before, for shocks matched on time left, size and price (67 and 101 shocks on August 17). (b) Average move of the quote less its controls, as a share of its value at three seconds, before the cut (solid, 907 shocks) and after it (dashed, 4,525 shocks).

To see whether such a change is unusual, we make the same comparison at 11:00 UTC on every other date (Figure 9a). August 17 gives a fall of 151 ms (94 to 196). The only other large value, on August 16, has the opposite sign and compares only 6 shocks with 30.

The response also became shorter (Figure 9b). Before the cut, the average move took 182 ms to go from a quarter to three quarters of its three-second value. After it the same stretch took 120 ms, which is 62 ms less (43 to 79). The trades that follow a shock also came sooner. The time to half of their response fell from 237 to 43 ms over all of August and from 300 to 32 ms over August 14–18.

The length of the response is less exposed to clock error than its starting time, because a constant error moves the whole path. It is not immune, since the window in which the path is measured moves as well. If the quote clock is allowed to be off by up to 100 ms, by different amounts before and after the cut, the response is still at least 37 ms shorter (95% lower limit 16 ms).

The date fits the rule, and both measures agree. This is nevertheless a single change on a single date, three days after another change of rule, and it does not establish the cause.

### 6.2 A prediction for autumn

The autumn hold of 150 ms lies between the two August values and so offers a test. If the hold alone set the pace, the autumn median would fall between the August 14–18 medians of 75 and 184 ms. We recorded that range before scoring. The median was 278 ms.

**Table 12.** Response times under three order holds, in milliseconds on venue stamps, with 95% intervals. From top to bottom, the medians use 4,696, 9,546 and 950 shocks, the quote moves 4,525, 9,090 and 907, and the trades 6,281, 12,584 and 1,165.

| Hold | Dates | Median time to first matching quote | Quote move, 25% to 75% | Trades, half of response |
| :-- | :-- | --: | :-- | :-- |
| 50 ms | August 17–21 | 95 | 120 (112 to 131) | 43 (33 to 55) |
| 150 ms | October 17 – November 8 | 278 | 503 (462 to 548) | 220 (209 to 232) |
| 250 ms | August 8–17 | 190 | 182 (167 to 196) | 237 (124 to 289) |

The prediction therefore failed (Table 12). Matched on time left, shock size and price, autumn is still 85 ms slower than August's 250 ms period (64 to 105). A constant clock error does not explain the gap either, because the autumn response is stretched and not merely late. Autumn's quotes take 503 ms to go from a quarter to three quarters of their move, against 182 and 120 ms in August. We shifted the quote clock of each period separately through $`\pm300`$ ms in steps of 25 ms and measured again. Autumn's move still takes at least 294 ms longer than August's under the 250 ms hold (95% lower limit 221 ms).

The trades that follow a shock do come in the predicted order, at 43, 220 and 237 ms for holds of 50, 150 and 250 ms. The gap between the last two is unclear on the measure chosen beforehand, half of the one-second response (16 ms, −92 to 72). It is clear on a measure added later, half of the peak response (67 ms, 37 to 91).

Within August, then, the shorter hold came with faster quotes. Across months something else matters more. Different participants, calmer markets or a changed message system could each do it, and these data cannot tell them apart. The last possibility can be examined a little further, because a single trade on Polymarket can leave two stamps.

### 6.3 A change in what a stamp marks

When a trade uses up a quote, Polymarket sends two messages, a quote change and a trade report. Both stamps come from Polymarket, so an error between the venues cannot affect the gap between them. A change in the gap points instead to a change in how Polymarket writes its stamps. In August the report was typically stamped 107 ms after the quote change. By autumn the gap was 20 ms (Figure 10). Daily medians run from 87 to 128 ms in August and from 18 to 25 ms in autumn. Both messages also arrive soon after their stamps, with daily medians up to 10 ms in August and 31 ms in autumn. Polymarket's change notes for the period do not mention a change (Polymarket, 2026a).

![Figure 10](reports/paper/figures/stamps.png)

**Figure 10.** Gap between the two stamps that one trade leaves on Polymarket, in steps of 10 ms, for every sixth contract. The gray area is August (1.15 million trade reports) and the outline is autumn (1.51 million). Each report is paired with the nearest quote change that leaves the traded price on the right side of the book, less the pairings found when the reports are shifted by 10 s.

**Table 13.** A second test of the gap between the two stamps, matching price and exact size within one second in either order. Entries are the median of the trade report's stamp minus the quote change's stamp, in milliseconds. The share of pairs in which the quote change is stamped first is in parentheses, and the number of pairs in brackets.

|  | August, four days | Autumn, 13 contracts |
| :-- | :-- | :-- |
| Nearest match | 95 (91.3%) [906,650] | 20 (94.9%) [6,755] |
| One-to-one matches only | 110 (99.6%) [521,736] | 21 (99.5%) [3,421] |
| Control: reports moved 5 s either way | −11 and +14 | −3 and +4 |

These medians ignore size, so they count only quote changes stamped before the report. Counting later changes as well, which may only reflect the price moving on, would give 54 and −8 ms. A second test therefore pairs each report with a quote change of the same price and exact size within a second, in either order (Table 13). It agrees with the first. No shared identifier links the two messages, so these pairs are likely and not proven.

The size of the change is large enough to matter for the comparison between months. As an illustration, suppose that one of the two stamps moved by the full 87 ms. If it was the quote's, autumn's median of 278 ms becomes about 191 ms on August's terms, still no faster than the 190 ms of August's 250 ms period. If it was the trade's, autumn's trade response moves from 220 to about 307 ms, and the predicted order of trades in Table 12 disappears. Either way, the shorter hold does not show up as faster quotes across months. If the quote stamp moved, the change enters (3) through $`\lambda_P`$, which a comparison between periods assumes to be constant. Anyone who compares lags across months could mistake such a shift for a change in trading speed. This analysis was added after the main scoring.

## 7. Two diagnostics for the clocks

The evidence so far has asked what clock errors could do to the results. It remains to ask whether the records contain any sign of the errors themselves. Two sources of information are available beyond the stamps. Distance sets a floor under the delay that needs no clock, and arrival times show when a feed's delivery changes. Each can reveal a problem without naming its cause.

### 7.1 A floor from distance

Polymarket's documentation lists its primary servers in Amazon's London region (Polymarket, 2026b). We found no such statement from Binance, but in a public timing test its order book answers fastest from Tokyo (CCXT Team, 2026). The quickest access point may not be where orders are matched. If orders are matched in those cities, news of a trade in Tokyo needs at least 46.9 ms to reach London through optical fiber, or 31.9 ms at the speed of light in a vacuum. [^2] No quote in London can answer sooner. We count time from the first trade in the shock's 100 ms window, because any later trade leaves the quote even less time.

[^2]: The great-circle distance is 9,562.4 km, and the refractive index of fiber is taken as 1.47.

**Table 14.** Matching quotes that come sooner than news could travel from Tokyo to London, on venue stamps. The first two rows are percentages of known outcomes, with their numbers in brackets. Excess is in percentage points with a 95% interval.

|  | August 8–13 | August 14–21 | Oct. 17 – Nov. 8 |
| :-- | --: | --: | --: |
| Within 46.9 ms of a shock (%) | 8.8 [739] | 12.5 [4,907] | 6.1 [9,527] |
| Within 46.9 ms of a control (%) | 2.7 [2,158] | 3.8 [13,699] | 3.2 [27,229] |
| Excess within 46.9 ms | +6.1 (4.1 to 8.3) | +8.6 (7.4 to 9.9) | +2.9 (2.3 to 3.5) |
| Excess within 31.9 ms | +4.1 (2.4 to 6.1) | +5.6 (4.7 to 6.6) | +1.7 (1.3 to 2.2) |

![Figure 11](reports/paper/figures/distance.png)

**Figure 11.** Excess share of quotes that come within 46.9 ms of a shock, in percentage points, when every Polymarket stamp is moved later by the time shown. If a slow Polymarket clock were the only fault, the line would fall to zero at the true error. Shading is the 95% interval at each step. The denominators are those of Table 14.

Both records fail this test (Table 14). In the main August sample 12.5% of shocks have a matching quote within 46.9 ms, against 3.8% of controls, an excess of 8.6 points. The excess is 6.1 points in the earlier sample and 2.9 points in autumn, and part of it remains under the stricter limit for a vacuum. For autumn we had recorded the rules and a prediction before scoring, that the excess would be above zero and below August's 8.6 points, and it held.

Something in the simple account is therefore wrong: a clock, the meaning of a stamp, a location, or the idea that these quotes answer these trades. A Polymarket clock that runs steadily behind is not enough. After a correction of 200 ms, 4.3 and 3.0 points remain in the two August samples and 1.6 points in autumn (Figure 11). Nor are quotes simply busier near a shock, because moves against it are no more common than after controls. Some quotes had already begun to move the shock's way, which is the same early drift that fails the first check in Section 5.3. Distance can show that an account of the delays is wrong, but it cannot say which part is wrong.

### 7.2 An alarm for clock steps

The second diagnostic watches the autumn record for changes. In each minute we take the fastest deliveries of each feed, measured as the first percentile of arrival minus stamp, which we call the floor. An alarm rings when the gap between the two feeds' floors moves by more than 5 ms from its level at the start of a two-hour block and stays there for three minutes.

![Figure 12](reports/paper/figures/floors.png)

**Figure 12.** Fastest quote deliveries in each minute of two autumn blocks: the first percentile of arrival at the server minus venue stamp. The October line jumps when the next contract starts, every five minutes.

The alarm rings in 137 of 245 two-hour blocks, 108 of them in the first ten days. The quote feed had moved most in 77 and the Binance feed in 60. Jumps in the quote feed cluster where contracts change (Figure 12). Of the 936 minutes when its floor moved by more than 5 ms, 88% fall on a five-minute boundary, when a new contract starts, although only 20% of all minutes do. A new subscription may bring its own delay, but the files do not log them. Binance's steps show no such pattern, and their cause is unknown. An alarm therefore shows that something changed, and what changed need not be a venue's clock.

To learn what the alarm can catch, we delay all Binance arrivals from minute 60 of a block onward and see whether it rings within ten minutes. We use the 114 blocks that gave no warning in their first 70 minutes. A delay of 2 ms is caught in 2 of the 114 blocks and a delay of 5 ms in 55. Delays of 10, 30 and 60 ms are caught in all 114, typically three minutes later.

What the alarm can never catch follows from Proposition 1. If we add 30 or 60 ms to every Binance arrival in a block, none of the 245 verdicts changes. The floor moves, its baseline moves with it, and the difference stays the same. A clock that has been wrong all along looks exactly like a longer route. A monitor of this kind can therefore find a change in the clocks, whereas finding a constant error takes a second time source, such as logged exchanges with a time server or one event that both venues record.

## 8. Discussion

### 8.1 What each technique establishes

Averaging removes random noise, but it leaves a constant clock error, a changed timestamp and missing data untouched, and each of these needs its own test. Table 15 collects the techniques in the order in which the argument relies on them. The first three establish that there is a signal. The next three ask whether errors, gaps or choices could have produced it. The falsification checks then limit what may be claimed, and the last three measure how far its timing can be trusted. Using many techniques also carries a risk, because trying more of them makes it easier to find a result by chance. For this reason rules, thresholds and predictions were written down before scoring wherever possible, and later additions are labeled in Appendix C.

**Table 15.** Ten techniques, the question each answers, what it found here, and what it leaves open. August refers to the main sample, August 14–21. Lags are on venue stamps unless a second clock is named.

| Technique | Question | Finding | Left open |
| :-- | :-- | :-- | :-- |
| Matched controls | Is the move larger than usual? | Yes: +3.96 cents in August, +1.15 cents in autumn | Why they move together |
| Redrawing whole hours | Could a few busy hours explain it? | No: every main interval is above zero | Errors shared by all hours |
| Equal weight per day | Does one volatile day drive it? | No: positive on 37 of 37 days | Days not sampled |
| Worst-case clock errors | What shift does the hourly band tolerate? | Up to 130 ms in August, 50 ms in autumn | How wrong the clocks were |
| Worst-case missing data | Could missing quotes hide a zero? | Not where both sides were quoted just before | Moments without a two-sided quote |
| All reasonable settings | Did one choice make the result? | No: 2,268 of 2,268 estimates are positive | Choices nobody listed |
| Falsification checks | Does it find effects where none belong? | Yes: just before the shock and in reverse | Which explanation is right |
| Planted lags | Would it time a known lag? | 85% within 25 ms, or 3% with a clock error of 100 ms | The real lag |
| A second clock | Does order depend on the clock? | Yes: 19% of pairs reverse | Which clock is closer to the truth |
| Distance | Could the news arrive in time? | Not always: 8.6 and 2.9 points more than chance are too quick | Which part of the account is wrong |

### 8.2 Practices for joining two venues' data

Several practices follow from what went wrong, or could have gone wrong, in this study. They apply to anyone who merges feeds from different venues. The venue stamp and the arrival time should be stored side by side. One should never replace the other, and a difference taken across them should be identified as such. What each stamp marks should be written down and then checked regularly. The gap between two stamps of one trade shrank here by about 87 ms without notice, and following such a gap week by week would show it. A floor of arrival minus stamp, taken minute by minute, catches a step of 10 ms in about three minutes. A log of the recorder's own reconnections belongs next to it, because most jumps in this quote feed fell where a new contract starts.

Every reported lag should carry an error budget, meaning the clock error that would cancel the result, as in Table 9. If an error that large cannot be ruled out, the link can be reported and the lag should be left out. The analysis itself can be tested by adding an artificial tick, a step or a delay to a copy of the data and confirming that it is reported, and the test should be repeated whenever the code or the feed changes. The clock should also match the question. Arrival times are right for anything a program had to decide on the spot, and venue stamps, with their error budget attached, for a study of the market. Finally, no amount of feed data reveals a clock that was always wrong. That takes exchanges with a trusted time server, or an event that both venues stamp.

### 8.3 Limitations

The limits of this study come from the data, and more analysis of the same files would not remove them. The two records differ in month, collector and rules, so a difference between them has many possible causes. August has no common clock, and the location of the autumn recorder is unknown. The main result needs both a bid and an ask, which leaves out most of a contract's final minute. Three volatile days supply 92% of the main August sample. The August data had been studied before these tests were designed, so the August results are exploratory. The autumn rules were fixed first, and later additions are listed in Appendix C. Two of the four falsification checks fail in every sample. No orders were placed and no profit is measured.

## 9. Conclusion

How long do Polymarket's quotes take to follow a jump in Bitcoin on Binance? Read from the venues' stamps, the median is 95 to 278 ms, depending on the period. We do not offer any of these figures as the delay. Each depends on two clocks whose errors are unknown and on what the stamps mark, and the records contain no information that would remove that dependence.

What the records do establish is an association. Within 250 ms of a shock, quotes move in its direction by more than at control times in the same contract, by 3.96 cents in the main August sample and 1.15 cents in autumn, and the average is positive on all 37 days. The association survives a separate worst-case clock error in every matched set of up to 130 ms in August and 50 ms in autumn. Where both sides of the market were quoted, it also survives the least favorable treatment of missing outcomes. In August its estimate is also positive under all 756 combinations of settings, in both samples and with the futures detector.

Three matters remain unresolved. The first is which market moved first. One pair in five changes order on the server's clock, quotes lean in Bitcoin's direction before the shock, and some quotes move too soon to have answered the trades at all if the venues match orders where their servers appear to be. The second is the role of the order hold. Quotes became faster on the day Polymarket cut it, but the hold did not predict their pace in autumn, and the meaning of at least one stamp changed in between. The third is the delay itself. Settling it requires a source of time outside the feeds, such as logged exchanges with a time server or one event that both venues record.

These conclusions rest on 37 days from two public records that differ in month, collector and rules, and the August data had been studied before the tests were designed. The main result describes only moments with a two-sided quote, which leaves out most of a contract's final minute, and two of the four falsification checks fail in every sample. Within these limits the association is supported and the delay is not identified. Until a common source of time is available, a lag between these venues should be reported together with the clock that measured it and the clock error that would overturn it.

## Appendix A. Settlement windows

Polymarket's change notes say that contracts settled on a 30-second average from August 7 and on a 60-second average from August 14. Because this change divides our August record, we check it against prices. Table A1 compares the recorded winner of each August contract with the direction of Binance's price from open to close, where each end is the last trade, a 30-second average or a 60-second average. Averaging Binance over exactly the window that the rule names gives the fewest mismatches, and the best window switches on August 14. The prices therefore confirm the dates in the change notes, and Dai et al. (2026) report the same dates. Binance stands in here for the Chainlink feed that decides the contract, so some mismatches remain under any window. The comparison was prompted by Soler Gonz\'alvez (2026) and was added after the main scoring.

**Table A1.** Contracts in which the direction of Binance's price, read on Binance's stamps, disagrees with the recorded winner, out of the contracts with a recorded winner in each sample.

| Binance price compared with the winner | August 8–13 | August 14–21 |
| :-- | --: | --: |
| Last trade | 182 of 1,724 | 259 of 2,265 |
| 30-second average | 115 of 1,724 | 188 of 2,265 |
| 60-second average | 179 of 1,724 | 115 of 2,265 |

## Appendix B. Data quality and verification

Both records are public and imperfect. In August, trade messages stop for 301 minutes over four spells while quotes continue. In two other spells, of 109 and 114 minutes, message delays are unstable. Removing every one of these periods changes almost nothing (Table B1). The autumn files stop at 23:00 UTC on 20 of 23 days. Another 9 hours are nearly empty in at least one feed, such as Binance on October 18 from 12:01 to 13:00. The 39 shocks without a recorded contract are dropped, and a quote more than two seconds old counts as unknown.

**Table B1.** The August results before and after the flagged periods are removed, on venue stamps. Excess is the hit rate after shocks less controls within 250 ms, in percentage points. The median is the time to the first matching quote. Before the removal the samples hold 890, 6,570 and 8,405 shocks.

<table>
<thead>
<tr><th align="left"></th><th colspan="2" align="center">Excess</th><th colspan="2" align="center">Median (ms)</th><th align="right">Shocks</th></tr>
<tr><th align="left">Sample</th><th align="right">All</th><th align="right">Cleaned</th><th align="right">All</th><th align="right">Cleaned</th><th align="right">removed</th></tr>
</thead>
<tbody>
<tr><td align="left">August 8–13</td><td align="right">+54.10</td><td align="right">+54.67</td><td align="right">191</td><td align="right">189</td><td align="right">15</td></tr>
<tr><td align="left">August 14–21</td><td align="right">+69.68</td><td align="right">+69.74</td><td align="right">97</td><td align="right">96</td><td align="right">18</td></tr>
<tr><td align="left">August 14–21, futures trades</td><td align="right">+71.84</td><td align="right">+71.84</td><td align="right">92</td><td align="right">92</td><td align="right">13</td></tr>
</tbody>
</table>

We checked the data and the code in four ways. First, rebuilding the full order book of 8 autumn contracts from the raw messages gives the recorder's best prices in 613,178 of 613,180 cases. Second, the program that scored the autumn data was also run on August. It returns every published August figure exactly, including hits, matched moves, checks and clock-error limits. Third, an independent rebuild of August matches all 50,575,406 stored values, and a separate program that uses whole-number prices repeats all 753,630 event labels. Fourth, a manifest records hashes for the 99 August files and 46 autumn files. The autumn files keep 966 million of 2.06 billion source rows.

Some things cannot be verified. The August archive has no arrival times for Binance, so its two venue clocks cannot be compared. It also has no link between trades and fills. On four August days, 906,650 of 1.83 million trade reports have a quote change of the same price and size within a second, and some of those are cancellations.

## Appendix C. Analyses fixed in advance and analyses added later

The August data had been studied before any of these tests was designed. The falsification rule, the grid of 756 settings and the planted-tick experiment were written down on December 18, 2026, before they were run. The plan for autumn was recorded on December 19, 2026, at 20:09 UTC. By then we had examined the autumn record's coverage, contract boundaries, silences, tick changes, arrival delays and share of two-sided quotes, and the Bitcoin prices alone, but we had not compared any quote with a shock. The distance rules for autumn were recorded separately on December 20, before that check was scored. These plans are our own records, kept with the project in `challenge-plan.md`, and were not deposited with an outside registry. Table C1 gives the status of each analysis.

**Table C1.** Status of each analysis. Exploratory means that the data had been studied before the analysis was designed. Fixed means that the rule was written down before that record was scored.

<table>
<thead>
<tr><th align="left">Analysis</th><th align="left">Section</th><th align="left">August</th><th align="left">Autumn</th></tr>
</thead>
<tbody>
<tr><td align="left">Hit rates, matched move, daily averages</td><td align="left">2.3, 2.4</td><td align="left">Exploratory</td><td align="left">Fixed</td></tr>
<tr><td align="left">Split at the contract's last minute</td><td align="left">2.4</td><td align="left">Exploratory</td><td align="left">Fixed</td></tr>
<tr><td align="left">Controls with similar recent activity</td><td align="left">2.4</td><td align="left">Exploratory</td><td align="left">Same code as August; not named in the plan</td></tr>
<tr><td align="left">Controls with Bitcoin nearly still</td><td align="left">2.4</td><td align="left">Added later</td><td align="left">Added later</td></tr>
<tr><td align="left">Response curve and its 25% to 75% time</td><td align="left">2.4, 6</td><td align="left">Added later</td><td align="left">Added later</td></tr>
<tr><td align="left">Median time to the first matching quote</td><td align="left">2.5, 6</td><td align="left">Exploratory</td><td align="left">Fixed; the prediction failed</td></tr>
<tr><td align="left">Example pair</td><td align="left">3.1</td><td align="left">Not run</td><td align="left">Rule fixed</td></tr>
<tr><td align="left">Order of pairs on two clocks</td><td align="left">3.2, 4.1</td><td align="left">Not run</td><td align="left">Fixed; both predictions held</td></tr>
<tr><td align="left">Pairs from the first completing trade</td><td align="left">3.2</td><td align="left">Not run</td><td align="left">Added later</td></tr>
<tr><td align="left">Planted price tick</td><td align="left">3.3</td><td align="left">Rule fixed, data studied</td><td align="left">Not run</td></tr>
<tr><td align="left">Simulated lead and lag</td><td align="left">3.3</td><td colspan="2" align="left">No market data used</td></tr>
<tr><td align="left">Worst-case clock error in 5 ms steps</td><td align="left">4</td><td align="left">Exploratory</td><td align="left">Fixed</td></tr>
<tr><td align="left">Search over every shift within a limit</td><td align="left">4</td><td align="left">Added later</td><td align="left">Added later; it lowered the limit from 55 to 50 ms</td></tr>
<tr><td align="left">Bands that redraw whole days</td><td align="left">4</td><td align="left">Added later</td><td align="left">Added later</td></tr>
<tr><td align="left">Missing outcomes, all shocks</td><td align="left">5.1</td><td align="left">Exploratory</td><td align="left">Fixed</td></tr>
<tr><td align="left">Missing outcomes, both sides quoted</td><td align="left">5.1</td><td align="left">Added later</td><td align="left">Added later</td></tr>
<tr><td align="left">Grid of 756 settings</td><td align="left">5.2</td><td align="left">Grid fixed, data studied</td><td align="left">Not run</td></tr>
<tr><td align="left">Four falsification checks</td><td align="left">5.3</td><td align="left">Rule fixed, data studied</td><td align="left">Fixed</td></tr>
<tr><td align="left">Earlier window after flat Bitcoin prices</td><td align="left">5.4</td><td align="left">Exploratory</td><td align="left">Fixed</td></tr>
<tr><td align="left">Random slides within the minute</td><td align="left">5.4</td><td align="left">Exploratory</td><td align="left">Not run</td></tr>
<tr><td align="left">Trades at half of their one-second response</td><td align="left">6</td><td align="left">Rule fixed, data studied</td><td align="left">Fixed</td></tr>
<tr><td align="left">Trades at half of their peak response</td><td align="left">6.2</td><td align="left">Added later</td><td align="left">Added later</td></tr>
<tr><td align="left">Response length with a moved quote clock</td><td align="left">6</td><td align="left">Added later</td><td align="left">Added later</td></tr>
<tr><td align="left">Gap between the two stamps of a trade</td><td align="left">6.3</td><td align="left">Added later</td><td align="left">Added later</td></tr>
<tr><td align="left">Distance, limit for fiber</td><td align="left">7.1</td><td align="left">Exploratory</td><td align="left">Fixed; the prediction held</td></tr>
<tr><td align="left">Distance, limit for a vacuum and moves against the shock</td><td align="left">7.1</td><td align="left">Added later</td><td align="left">Added later</td></tr>
<tr><td align="left">Clock alarm</td><td align="left">7.2</td><td align="left">Not run</td><td align="left">Rule fixed</td></tr>
<tr><td align="left">Planted steps and steps at contract changes</td><td align="left">7.2</td><td align="left">Not run</td><td align="left">Added later</td></tr>
<tr><td align="left">Settlement windows</td><td align="left">A</td><td align="left">Added later</td><td align="left">Not run</td></tr>
</tbody>
</table>

## Appendix D. Code and reproduction

Every estimate and figure comes from hashed files in `reports/btc-lead-lag/evidence/`. The steps that produce them are described in `tools/signal_lab/README.md`, and Table D1 shows which program supports which section. This paper restates the project's report of December 2026, *Signal & Delay: What survives clock ambiguity?*, with the same data, estimates and limits. An earlier paper from the project, dated December 10, has not been revised, and the autumn recording replaces that paper's own recording of two hours.

**Table D1.** Programs behind the analyses, in `tools/signal_lab`.

| Step | Program | Sections |
| :-- | :-- | :-- |
| Two clocks for every message | `recorder.py` | 2.1, 3.1 |
| Arrival order and the meaning of stamps | `stamp_order.py` | 3.2, 6.3 |
| Error budget and missing data | `stress.py`, `bounds.py`, `review.py` | 4, 5.1, 6.2 |
| Planted lags and simulations | `injection.py`, `recovery.py` | 3.3 |
| Distance between the venues | `travel.py` | 7.1 |
| Alarm on the fastest deliveries | `recorder_monitor.py` | 7.2 |

## Use of AI tools

Codex and Claude Code wrote and cross-checked the code, ran the analyses and drafted text. Codex built most of the August extension and the interactive reader. Claude Code built the autumn analysis and the clock checks and drafted the original report, which Codex edited. Each recalculated the other's main results with separate code. Claude Code rewrote the report in its present form.

<!-- Biographies of the four authors, and contact details of the other three, can be added here. -->

## References

- Guy Almes, Sunil Kalidindi, Matthew Zekauskas, and Al Morton. A one-way delay metric for IP performance metrics (IPPM). RFC 7679, Internet Engineering Task Force, 2016. <https://www.rfc-editor.org/rfc/rfc7679.html>.

- Binance. Binance public data: spot and futures trades, 2026. Daily files, each checked against its published checksum. <https://github.com/binance/binance-public-data>.

- CCXT Team. How far is your exchange? Mapping crypto API latency around the world. CCXT blog, July 16, 2026. Response times from eight cities. <https://docs.ccxt.com/blog/how-far-is-your-exchange>.

- David Dai, Ruizhe Jia, and Shihao Yu. Settlement manipulation in prediction markets. Preprint, [arXiv:2606.31675](https://arxiv.org/abs/2606.31675), 2026.

- Fahri-5. updown-5m-polymarket-raw. Hugging Face dataset, revision `1b133075`, covering October 17 to November 8, 2026. CC0 1.0. Both venues' messages, logged by one program. <https://huggingface.co/datasets/Fahri-5/updown-5m-polymarket-raw>.

- Marc Hoffmann, Mathieu Rosenbaum, and Nakahiro Yoshida. Estimation of the lead-lag parameter from non-synchronous data. *Bernoulli*, 19 (2): 426–461, 2013. [arXiv:1303.4871](https://arxiv.org/abs/1303.4871).

- PMData. Polymarket BTC up/down five-minute order book tick data. Hugging Face dataset by `mileswangs`, revision `f846bf0a`, covering August 8–21, 2026. CC BY 4.0. Filtered, rebuilt and aggregated here. <https://huggingface.co/datasets/mileswangs/polymarket-btc-updown-5m-orderbook-tick-data>.

- Polymarket. Predictions changelog. Polymarket documentation, 2026a. Source for the dates of the settlement and taker-delay changes. <https://docs.polymarket.com/changelog/predictions>.

- Polymarket. Geographic restrictions. Polymarket documentation, 2026b. Names `eu-west-2`, Amazon's London region, for the primary servers. Read on December 20, 2026. <https://docs.polymarket.com/api-reference/geoblock>.

- A. Soler Gonzálvez. The magic window. Working paper, 2026.

- Gregory Young. OpenMarket: A synchronized Polymarket–Binance dataset for high-frequency prediction-market research. Preprint, [arXiv:2607.26245](https://arxiv.org/abs/2607.26245), 2026.
