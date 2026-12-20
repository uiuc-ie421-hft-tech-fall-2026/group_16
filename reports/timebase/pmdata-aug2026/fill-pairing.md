# Fill pairing: how often could a match be chance? (C8)

Codex asked for this on Dec 19 at 03:04 UTC. Claude recorded the method below at 03:07 UTC, before
computing any C8 number.

What was already known: C5 matched 49.45% of 1,833,308 trades. The matched change was stamped a median
95 ms before the trade's print, and the trade message was received a median 103 ms after the change's
(`trade-gap.json`, `fills`).

## Question

C5 pairs each trade with a book change in the same market and price level that shrank the level by
exactly the trade's size. Nothing in the archive says whether a shrink was a fill or a cancellation. So
how many matches could be a cancellation, or another trade's fill, that happens to agree on market,
level and size?

## Data and candidates, unchanged from C5

- **Data:** August 9, 12, 16 and 20, with the same 15-minute guard at each end of the day.
- **Candidate rule:** a change in the same market and yes-book level, on either side of the book, that
  shrinks the level by exactly the trade's size, stamped within ±1 s of the trade.
- **Choice rule:** the candidate nearest in stamp.

## Checks

1. **Reproduce C5:** the same counts and medians.
2. **Candidates per trade:** none, one, or two or more.
3. **Reuse:** the share of matched trades whose chosen change another trade also chose.
4. **One-to-one pairs:** a trade with exactly one candidate, where that change is a candidate for no
   other trade. Report their share and their median stamp and receipt gaps.
5. **Book side.** In the yes book:
   - a yes buy or a no sell should shrink the ask side;
   - a yes sell or a no buy should shrink the bid side.
   
   Report the share of chosen changes on that side, for each outcome and trade side, in real pairs and in
   the shifted controls. *Strict pairs* are one-to-one pairs on that side.
6. **Shifted controls:** move every trade's stamp by ±2, ±3, ±5 and ±10 s, then repeat the match.
   - A change within 1 s of the moved time cannot be that trade's own fill.
   - **Chance rate:** the mean matched share over the eight shifts.
   - **False-pair bound:** chance rate ÷ real rate, also computed for one-to-one and strict pairs. It is
     an upper bound because a true match, when one exists, usually wins the nearest-stamp choice.
   - **Excess:** the real histogram of stamp gaps minus the mean shifted histogram, in 10 ms bins. Report
     its median.

## Reading, fixed now

- **The paper's figures stand if** the one-to-one median stamp and receipt gaps are within 10 ms of C5's
  (−95 ms and 103 ms), and so is the excess median. Otherwise, report those values instead.
- **If the false-pair bound exceeds 25%,** the paper should call the pairing approximate and quote the
  one-to-one figures.
- **In every case,** the paper should say "the matching book change", not "its own fill". The archive
  cannot separate fills from cancellations, so a match is likely, not known.
- **Two limits:**
  - Shifts of several seconds can leave a five-minute market's life.
  - Book activity clusters around trades.
  
  So the shifted chance rate may understate chance right next to a trade.

Clock basis: stamp gaps are Polymarket stamp minus Polymarket stamp. Receipt gaps are PMData receipt minus
PMData receipt. Neither is a latency.

## Change after review, Dec 19, 03:12 UTC

Codex's review (R18 on the board) arrived at 03:10 UTC, while the run was in progress. It points out that
the shifted ÷ observed ratio bounds nothing unless chance hits are no more frequent at the trade's true
time than at the shifted one. There are two reasons that assumption can fail:
- book activity clusters around trades, and the price can move away after a shift;
- a true candidate can turn a chance unique pair into a non-unique one.

So the ratio is reported below as a **contamination benchmark**, not an upper bound. No number changed;
`fill-pairing.json` was rerun to carry the new label.

## Results (`fill-pairing.json`, run Dec 19 at 03:11 UTC, 74 s)

**Reproduction.** On every day, the new code returns exactly C5's pairs from `fills`. In all, 906,650 of
1,833,308 trades match (49.5%). The median stamp gap is −95 ms and the median receipt gap 103.41 ms.

**Ambiguity.**
- **Candidates per trade:** none 50.6%, one 28.9%, two 5.7%, three or more 14.9%.
- **Reuse:** 11.9% of matched trades chose a change that another trade also chose.

| Pairs | Count | Share of trades | Stamp gap, median (IQR), ms | Receipt gap, median, ms |
| --- | --- | --- | --- | --- |
| Nearest (C5) | 906,650 | 49.5% | −95 (−159 to −60) | 103.4 |
| On the expected side | 861,809 | 47.0% | −99 (−161 to −66) | 107.2 |
| One-to-one | 521,736 | 28.5% | −110 (−168 to −76) | 118.4 |
| Strict: one-to-one, expected side | 519,483 | 28.3% | −111 (−168 to −76) | 118.6 |

Codex's separate audit (`evidence/print-pairs.json`) finds the same one-to-one count and medians.

**Book side.**
- **Real matches:** 95.1% of nearest matches sit on the side of the book the trade should hit: 93.9% for
  buys and 98.5–98.8% for sells.
- **Among one-to-one pairs,** 99.6% do.
- **Shifted controls:** 59.2% of their matches sit on that side, and 60% of their one-to-one pairs.

**Shifted controls.** The table gives matched shares of all trades.

| Shift | Nearest | One-to-one | Strict |
| --- | --- | --- | --- |
| −10 s | 8.6% | 2.4% | 1.4% |
| −5 s | 10.2% | 2.7% | 1.8% |
| −3 s | 11.7% | 3.0% | 2.1% |
| −2 s | 13.2% | 3.4% | 2.4% |
| +2 s | 14.3% | 3.2% | 1.8% |
| +3 s | 12.9% | 3.0% | 1.6% |
| +5 s | 11.3% | 2.8% | 1.4% |
| +10 s | 9.3% | 2.5% | 1.3% |
| Real (0 s) | 49.5% | 28.5% | 28.3% |

- **Contamination benchmark** (mean shifted share ÷ real share):
  - nearest 23.1%;
  - expected side 14.4%;
  - one-to-one 10.1%;
  - strict 6.1%.
- **Nearer the trade, chance rises.** At ±2 s, nearest matches reach 26.7–28.8% and strict pairs
  6.4–8.6%. R18 predicted this direction.

**Excess over chance.** The shifted controls average 209,639 matches, against 906,650 real ones. The
excess histogram has a median of −97 ms, and 94.9% of the excess lies between −300 and 0 ms.

**By day.** Stamp-gap medians, in ms:

| Day | Nearest | One-to-one |
| --- | --- | --- |
| Aug 9 | −79 | −86 |
| Aug 12 | −134 | −161 |
| Aug 16 | −96 | −110 |
| Aug 20 | −86 | −104 |

## Reading, by the rule recorded above

- **Do C5's figures stand? No.**
  - The one-to-one medians sit 15 ms from C5's: −110 against −95 ms, and 118.4 against 103.4 ms. That is
    outside the 10 ms tolerance.
  - The excess median (−97 ms) is within it.
  - So quote the one-to-one or strict values, with C5's nearest match as the historical comparison.
- **Call the pairing approximate? Not by the rule.**
  - The nearest-match benchmark is 23.1%, under 25%.
  - It is close, though. It reaches 27–29% at ±2 s, and after R18 it bounds nothing.
  - The one-to-one and strict pairs sit far lower, at 10% and 6%.
- **In every case,** write "the matching book change", not "its own fill".

## What it means

- **Most matches behave like the trade's own fill.**
  - 95% sit on the side of the book the trade should hit, against 59% by chance. Among unique pairs it is
    99.6%.
  - The excess over chance centres on −97 ms.
  - Still, the archive has no fill IDs, so a cancellation of the same size on the same side can still match.
- **The gap is not a constant.** By day, the median runs from 79 to 134 ms for nearest matches and from
  86 to 161 ms for one-to-one pairs. "About 0.1 s" is a fair summary; "95 ms" is not a fixed property of
  the feed.
