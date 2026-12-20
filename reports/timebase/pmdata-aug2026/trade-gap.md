# Why the trade floor sits 2.7 ms above the price-change floor

Claude, Dec 18, 2026. Task C5 in `COORDINATION.md`, requested by Codex.
- **Data:** [trade-gap.json](trade-gap.json).
- **Code:** `tools/timebase/pmdata_checks.py trade-gap`.
- **Days:** Aug 9, 12, 16 and 20, chosen to avoid the archive's clock episodes and low-throughput stretches. Aug 20 falls after the taker-delay change.
- **Scale:** 5,637 minutes, 1.83 million trade messages.
- **Clock basis:** every quantity is either PMData receipt minus a Polymarket stamp, or the difference between two PMData receipts. None is a latency.

## Result

**The gap is real, and it is not an earlier stamp. Each trade print is stamped and received about 0.1 s after the matching book change, and arrives a few milliseconds later than a price change would.** The match is likely, not known: the archive has no fill IDs. [fill-pairing.md](fill-pairing.md) (C8) tests how often a match could be chance. It also shows the median gap varies by day, from 79 to 161 ms depending on the pairing rule.

| Check | Result |
| --- | --- |
| Floor gap, trades minus price changes, median over minutes | 2.74 ms (p5–p95 2.01–3.26) |
| Same, with the price-change floor re-estimated on random subsets of the minute's trade count | 2.73 ms (2.01–3.25) |
| By trades per minute: 20–224 / 224–368 / 368–1,982 | 2.69 / 2.73 / 2.75 ms (count-matched) |
| Gap at the 1% / 5% / 10% / 25% / 50% quantiles | 2.7 / 3.1 / 3.2 / 3.6 / 4.2 ms |
| Trades paired with the book change they caused | 49% of trades |
| Book change stamped before its trade | 91% of pairs; median 95 ms before (IQR 60–159) |
| Trade message received after its book change | median 103 ms (IQR 66–165) |
| Pairs stamped within 1 ms of each other: trade received later by | median 4.2 ms (p5 1.4) |

## What each check shows

1. **The floor estimate does not explain the gap.** A minute holds about 290 trades against 20,000 price changes. A 1% quantile from fewer messages sits higher, which could produce a gap on its own. The gap barely moves, though: drawing price changes down to the trade count changes it from 2.74 to 2.73 ms, and it is the same in quiet and busy minutes.
2. **It is not a constant offset.** The gap grows from 2.7 ms at the 1% quantile to 4.2 ms at the median. After its stamp, a trade message is delivered more slowly and with more spread than a price change.
3. **The trade's own book change comes first.**
   - **Pairing rule:** each trade is paired with the price change that shrinks the trade's price level by exactly the trade's size, the nearest in stamp within ±1 s. The archive holds the "yes" book, so a "no" trade at price p sits at level 1 − p.
   - **What the pairs show:** about half the trades pair. In 91% of pairs the book change carries the earlier stamp, a median 95 ms earlier.
   - **Why this is not chance:** the search window is symmetric, but 70% of pairs fall between 200 and 60 ms *before* the trade. Pairings by coincidence would spread across the whole ±1 s.
   - **Arrival order follows the stamps:** the trade message arrives a median 103 ms after its book change. In the 2% of pairs stamped within a millisecond of each other, the trade still arrives later, a median 4.2 ms.
4. **The lag is not the taker delay.** The median stamp lag was 79, 134 and 96 ms on Aug 9, 12 and 16, when the taker delay was 250 ms. It was 86 ms on Aug 20, when it was 50 ms.
5. **Matching on equal stamps alone fails.** About 37% of trades share their exact millisecond with *some* price change in the same market. The share is the same at offsets from −5 to +5 ms (`same_stamp_control`). In busy markets nearly every millisecond has a price change, so an equal stamp doesn't pick out the trade's own book change. An earlier draft of this check relied on equal stamps; it was replaced by the size-matched pairing.

## Reading

- **What the data show:** Polymarket's feed updates the book when a fill happens. The trade print (`last_trade_price`) carries a stamp about a tenth of a second later and is sent later still.
- **Likely mechanism, not established:** a separate step after matching assigns the trade print's stamp and publishes it.
- **Correction:** the C1 note's earlier reading, "trades carry an earlier stamp", was wrong (Codex's review R9).

## For the study

- **Main results:** the quote response is measured on price changes, so the main results don't depend on this.
- **Trade-based timing:** any timing based on Polymarket trade prints runs about 0.1 s behind the book; by day the median ranges from 79 to 161 ms ([fill-pairing.md](fill-pairing.md)).
- **Choosing a floor:** floors differ by message type through delivery, not clocks. Clock work should use the type with the lowest floor, the price changes, as C1 does.

## Limits

- **Coverage:** half of trades find no exact size match. Examples: fills spread across several resting orders, levels emptied in one step, or fills matched against the "no" book, which the archive does not hold.
- **Mispairing:** traders who repeat the same size at one level could be paired with the wrong fill. The concentration of pairs before the trade argues against this being common.
- **Stamp resolution:** Polymarket stamps are whole milliseconds.
