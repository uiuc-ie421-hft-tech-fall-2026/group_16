# Shi–Zhai combinatorial-arbitrage replication

Checked 2026-11-06 (America/Chicago). This is a bounded research replica of
Hongjian Shi and Daojing Zhai, *Combinatorial Arbitrage in Prediction Markets*,
arXiv:2610.23517v3 (20 October 2026). It uses three historical Vike partition
scans, one dense one-hour follow-up, one 25-level depth snapshot, and one
21-second Polymarket WebSocket capture. It does not reproduce the paper's
market-wide return estimate and it does not place orders.

## Result

The implementation recovers a real **gross logical-price violation** in a
venue-confirmed five-outcome Federal Reserve partition. At 2026-09-11
03:09:34.110 UTC, selling one YES share in every bucket collected $1.013 while
the portfolio's worst settlement liability was $1. The gross guarantee was
$0.013 per five-leg basket.

That is not an executable net opportunity for an ordinary taker. Polymarket's
changelog introduced category fees on 2026-03-30 and directed clients to each
market's `feeSchedule` on 2026-03-31. The event was created on 2026-05-13, and
Gamma preserves the same rate 0.05, exponent 1, and taker-only schedule on all
five members. The schedule therefore predates the 2026-09-11 observation.
Applying it reduces proceeds to $0.98879405 and guaranteed profit to
**-$0.01120595 per basket** before fee rounding. The optimizer trades zero when
allowed to choose the fee-aware position.

Vike's as-of API returned up to 25 levels per side for all five books. The
snapshots were at most 318 ms old and had 318 ms cross-book skew. Walking the
available bids produced a gross optimum of 11,873.2 shares per leg, $12,017.98
of proceeds, a $11,873.20 worst-case liability, and **$144.78 gross guaranteed
profit**. With the documented 5% taker fee, the optimum is again zero. The
gross result is evidence that the detector and historical data work together;
it is not evidence that all five legs could have been filled atomically.

The live experiment reconstructed 63 complete quote states from 141
`price_change` messages and ten book snapshots between 05:11:20.892 and
05:11:42.246 UTC on 2026-11-02. Neither the conservative election graph nor a
clearly labeled stronger hypothesis produced a positive gross or fee-adjusted
window. This negative result is useful: the graph logic by itself does not
manufacture a trade from coherent books.

| Experiment | Feasible payoff states | Best gross guarantee | Fee sensitivity | Outcome |
|---|---:|---:|---:|---|
| Fed five-way partition, unit bounds | 5 | $0.013 per basket | -$0.01120595 before rounding | Gross violation; no ordinary-taker trade |
| Fed partition, saved top levels | 5 | $119.72 | $0 optimized | Gross violation; no fee-aware trade |
| Fed partition, Vike depth up to 25 levels | 5 | $144.78 | $0 optimized | Gross violation; no fee-aware trade |
| Fed partition, maximum 50% taker-rebate sensitivity | 5 | $144.78 | $7.08 at 7,894.04 shares/leg | Account-conditional; rebate is not universal |
| Live midterm graph, certified relations | 5 | $0 across 63 states | $0 | No window observed |
| Live midterm graph, stronger hypothesis | 4 | $0 across 63 states | $0 | No window observed |

## Transaction-cost verification

The official fee formula is `C × feeRate × p × (1-p)`. At the five bids, the
unrounded fee for one share per leg is $0.02420595. Polymarket rounds fees to
five decimal places; rounding each unit leg produces $0.02421 and a net result
of **-$0.01121**. Rounding cannot change the sign. The fee coefficient that
exactly consumes the $0.013 gross edge is 0.0268529019, well below 0.05.

| Cost item | Treatment | Effect on the September unit basket |
|---|---|---:|
| Bid/ask spread | Already included by selling at displayed bids | Included in $0.013 gross edge |
| Economics taker fee | Documented rate 0.05, exponent 1, taker-only | -$0.02421 after per-leg rounding |
| Maker fee | Officially zero | A passive fill avoids taker fees but does not guarantee five-leg execution |
| Negative-risk conversion | Atomic NO-to-all-other-YES conversion; no separate conversion fee found | Makes a complete five-YES set capital-efficient |
| Gas | Deposit Wallet operations can use Polymarket's relayer | No exchange fee modeled; direct-wallet gas and operational setup remain wallet-specific |
| Deposit/withdrawal | Polymarket says it charges no fee; intermediaries may | Excluded from per-trade edge |
| Slippage and depth | Price-level LP walks displayed bids | Included up to the 25-level API cap |
| Legging, cancel and latency risk | Five books cannot be taken atomically through the CLOB | Unpriced downside; weakens execution claim |
| Capital lock and settlement time | Not a protocol transaction fee | Excluded from the dollar guarantee calculation |

This is high-confidence historical evidence, but it is not a per-fill fee
receipt. Gamma exposes the schedule currently preserved on the closed market,
and the public trade feed does not include the charged fee. An archived Gamma
response from 2026-09-11 or decoded on-chain fills would be the strongest final
check against an undocumented, temporary event-specific fee holiday. No such
holiday was found in the official changelog. The conclusion is also robust to a
4% coefficient; the basket only breaks even below 2.6853% before rebates.

Polymarket's taker-rebate program began on 2026-05-28. Its current table ranges
from 3% to 50%; rebates depend on an account's rolling 30-day weighted volume,
apply only after a tier is reached, pay daily, require a $1 accrued minimum, and
can change. The maximum 50% tier reduces the effective coefficient to 0.025.
Under that special
case, the rounded unit result is about **+$0.00090**, and the 25-level model
finds **$7.08** at 7,894.04 shares per leg. The 44% tier remains negative. The
50% case is an account-conditional rebate opportunity rather than a universal
arbitrage guarantee.

The CLOB fee endpoint currently returns `base_fee: 1000` for the token. Under
CLOB V2, fees are set at match time and signed orders no longer carry
`feeRateBps`; the official changelog says to use `feeSchedule`. The value 1000
must not be interpreted as a 10% user fee.

Primary sources checked on 2026-11-06 America/Chicago:

- [Polymarket fees](https://docs.polymarket.com/trading/fees)
- [Predictions changelog](https://docs.polymarket.com/changelog/predictions)
- [Taker rebates](https://docs.polymarket.com/programs/taker-rebates)
- [Negative-risk mechanics](https://docs.polymarket.com/concepts/negative-risk)
- [Order lifecycle](https://docs.polymarket.com/concepts/order-lifecycle)
- [Gamma event 481717](https://gamma-api.polymarket.com/events/481717)
- [Data API token lookup](https://data-api.polymarket.com/v2/tokens?condition=0x128d7d75905674954c484aa559fd18435376720a91f4614a2a5c2b60aa94c900)

An independent-model prompt with the identifiers, required evidence, and
falsification checks is in
[transaction-cost-cross-validation-prompt.md](transaction-cost-cross-validation-prompt.md).

## Representation implemented from the paper

For contracts \(I\), every admissible joint resolution is a binary payoff
vector \(z \in \{0,1\}^{I}\). Logical relations compile into \(Fz \leq g\), and
the feasible payoff set is \(\Phi\). For a position \(y\) and quote vector
\(p\), a best-quote opportunity satisfies

```text
min(z in Phi) y'z - p'y > 0.
```

The code uses separate buy variables at asks and sell variables at bids. It
enumerates feasible payoff vectors in a component, then solves the master LP
with SciPy/HiGHS. This follows the bounded-block enumeration described in the
paper's empirical implementation. The standalone prototype caps components at
20 contracts; larger systems need the paper's cutting-plane integer oracle.

The relation compiler supports:

| Relation | Payoff constraint |
|---|---|
| Mutual exclusion | `z_A + z_B <= 1` |
| Exhaustive partition | `sum(z_i) = 1` |
| Implication, A implies B | `z_A <= z_B` |
| Conjunction, C = A and B | `z_C <= z_A`, `z_C <= z_B`, `z_C >= z_A + z_B - 1` |
| Custom relation | Any supplied linear upper bound |

For a single price vector and the bound `|y_i| <= 1`, the implementation also
computes the L1 distance from prices to the coherent set `conv(Phi)`. A test
verifies the paper's equivalence between that distance and optimal guaranteed
profit.

Depth optimization creates one bounded decision variable per displayed price
level. For price \(p\), fee rate \(r\), and \(C\) shares, it uses the paper's
taker fee \(r C p(1-p)\). After best-quote detection, the replica can restrict
the depth LP to the opening trade direction, as in the paper. It stops when the
next level no longer improves guaranteed profit.

## Historical graph: Federal Reserve decision partition

Vike event 481717, “Fed Decision in September?”, contains five mutually
exclusive and exhaustive YES contracts:

1. 50+ basis-point increase
2. 25 basis-point increase
3. No change
4. 25 basis-point decrease
5. 50+ basis-point decrease

The graph has five nodes connected by one exact-partition relation. Its
admissible payoff vectors are the five one-hot vectors. At the selected
historical observation, the respective YES bids in the list above were 0.008,
0.620, 0.380, 0.004, and 0.001, which sum to 1.013. Selling all five YES claims
is therefore the licensed partition trade from the paper: one outcome pays $1,
while the collected gross proceeds exceed $1.

The Vike depth query returned these level counts:

| Contract | Bid levels | Ask levels |
|---|---:|---:|
| 50+ bp increase | 8 | 25 |
| 25 bp increase | 25 | 25 |
| No change | 25 | 25 |
| 25 bp decrease | 4 | 25 |
| 50+ bp decrease | 1 | 25 |

The least liquid leg bounds the balanced full-depth sale. The API's 25-level
cap may truncate additional depth on the two liquid legs, but extra depth there
cannot enlarge this basket without matching liquidity in every necessary leg.

The cross-book state is near-synchronous rather than atomic. The measured
318 ms skew is small enough for detection research and still large enough for
quotes to disappear before a five-leg taker order reaches the venue. A trading
claim requires replaying the updates between each book's `as_of_ts` and the
modeled arrival time, then requiring every leg to fill.

The September basket membership is comprehensive for that event. Five
independent structural checks agree:

1. Gamma event 481717 returns exactly five markets.
2. Data API v2 resolves the negative-risk market ID to exactly ten tokens: one
   YES/NO pair at each question index 0–4. Its settlement records show exactly
   one winning YES, the 25 bp increase at index 3.
3. Every member is binary Yes/No, has a unique condition ID and question ID,
   and shares negative-risk market ID
   `0x128d7d75905674954c484aa559fd18435376720a91f4614a2a5c2b60aa94c900`.
4. The event is standard negative risk, with `negRiskAugmented=false`; there is
   no mutable placeholder or `negRiskOther` member.
5. Group indices run from 0 through 4, and the common rules cover 50+ decrease,
   25 decrease, no change, 25 increase, and 50+ increase. Intermediate changes
   are rounded into a listed bucket, and no statement defaults to no change.

Vike recorded both YES and NO books for all five conditions over a 53.65-day
common interval. A two-minute event-tape gap query found no gap between any of
the five YES snapshots and the September candidate; snapshot ages were 0–318 ms.
This certifies the logical basket and the captured state. It does not make a
five-order CLOB execution atomic.

## Discovery breadth and edge-size audit

The current research is broad enough to validate this basket, but it is not a
comprehensive Polymarket discovery system. A structural audit of the bounded
top-200 ended-event catalog produced these counts:

| Scope | Events/groups | Contracts/market records | Result |
|---|---:|---:|---|
| Supplied Gamma top-event catalog | 200 events | 23,690 market records | Bounded by selection; not a universe census |
| Strict standard negative-risk exact-one groups | 32 groups | 174 contracts | 25 three-way, four five-way, and one each of 19, 26, and 34 members |
| Selected Vike event probes | 23 events | — | Hand-selected research subset |
| Complete exact-one groups with all books and common overlap | 4 groups | 18 contracts | Fed July/September/October and Nottingham/Arsenal |

The strict audit rejects augmented negative-risk groups, placeholders, member
ID mismatches, non-binary outcomes, duplicate identifiers, and groups with
fewer than two markets. That prevents unsafe exact-one assumptions. It still
does not discover semantic implications and conjunctions between separate
events, venue-derived sports relations, every paginated Gamma event, or every
Vike instrument. A comprehensive implementation must maintain a full event
census and versioned relation graph rather than start from top-volume events.

The observed Fed edges are consistently small, but the scans are samples rather
than maxima over every message:

| Basket and scan | Valid synchronized observations | Largest gross sell-all-YES edge | Fee result |
|---|---:|---:|---|
| Fed July, 48 times over common history | 5 | 0.009 | Negative at documented 5% economics fee |
| Fed September, 48 times over common history | 3 | 0.013 | Negative at documented 5% economics fee |
| Fed September, 30-second grid over one hour | 17 | 0.013 | 13 gross-positive; zero positive after 5% fee |
| Fed October, 48 times over common history | 3 | 0.002 nominal | Zero-fee metadata, but candidate rejected after tape-gap validation |

In the dense September hour, valid gross edges ranged from -0.008 to +0.013;
the median was +0.003. Fee-adjusted values ranged from -0.0321467 to
-0.01120595. The 1.3¢ candidate appeared at two consecutive 30-second samples.
This supports “small in the observations tested.” It does not prove that 1.3¢
was the event-wide maximum. That claim requires event-driven replay of all
22.20 million recorded messages with gap invalidation.

The October case demonstrates the validation boundary. Its as-of snapshots
showed a zero-fee 0.2¢ gross edge and a 25-level LP found $1.74. Full tape replay
then found a recorded `gap_start` after every last snapshot and no authoritative
post-gap snapshot before the candidate. Even though price changes resumed and
the reconstructed top prices still summed to 1.002, the complete state remained
uncertain, so the candidate is rejected rather than counted as arbitrage.

## Live graph: connected 2026 midterm contracts

The live sample contains three YES contracts:

- Democratic Party controls the House after the 2026 midterms (`dem_house`)
- Republican Party controls the Senate after the 2026 midterms (`rep_senate`)
- Republican Party wins a government trifecta / sweep (`rep_sweep`)

The certified graph encodes two conservative facts from the resolution rules:

```text
rep_sweep => rep_senate
rep_sweep + dem_house <= 1
```

It retains five payoff states. In particular, `(dem_house=0,
rep_senate=1, rep_sweep=0)` remains feasible. The stronger experiment adds

```text
rep_senate AND NOT dem_house => rep_sweep
```

and removes that state. This reverse implication is only a hypothesis because
`NOT dem_house` is not independently certified as `Republican House` in the
three-node graph. It is intentionally excluded from the certified result. The
distinction follows the paper's key error asymmetry: a false relation can create
a false guarantee, while omitting a true relation can only hide an opportunity.

The feed parser applies full `book` messages as authoritative resets,
`price_change` sizes as absolute quantities, and zero sizes as deletions. The
capture starts with all required books and stays connected for only about 21
seconds, so it tests the online state path but says little about opportunity
frequency over a day.

## What has and has not been replicated

Implemented:

- binary payoff-state graphs and linear logical relations;
- best-bid/best-ask arbitrage LP with separate buy and sell directions;
- L1 coherence distance;
- fee-aware fixed-portfolio evaluation;
- price-level depth LP with an opening-direction restriction;
- Vike as-of historical depth ingestion;
- conservative standard negative-risk group discovery audit;
- Polymarket WebSocket snapshot/change replay;
- positive-window accounting;
- tests for relation semantics, licensed partition trades, fees, depth, and
  absolute-size feed updates.

Still needed for a paper-scale result:

- incremental connected-component maintenance across the full market universe;
- the cutting-plane master LP plus integer worst-state oracle for large blocks;
- the paper's five-leg mixed-integer cap;
- market-wide historical replay with gap invalidation and snapshot
  reconciliation;
- a shared consumed-depth ledger so overlapping portfolios cannot reuse the
  same displayed liquidity;
- settlement joins, capital reuse, and return calculations;
- modeled 100 ms–1 s order delays, partial fills, cancel races, and per-leg
  venue acknowledgements;
- automated effective-dated fee histories for every market category;
- audited semantic relation discovery with source text and confidence tiers.

The paper reports 491,827 detected windows and 125,095 executed windows from
73.22 billion messages over 2026-06-23 through 2026-08-03. Its 3.5% weekly
idealized return depends on that broad replay, settlement, depth-consumption,
capital, and delay machinery. The small results above should not be compared to
that return estimate.

## Reproduction

Install the added solver dependency and run the focused tests:

```bash
python -m pip install -r requirements.txt
python -m unittest tests.test_combinatorial_arbitrage -v
```

The generic detector accepts a relation specification and quote document:

```bash
python tools/combinatorial_arbitrage.py \
  --spec RELATIONS.json --quotes QUOTES.json --output RESULT.json
```

The experiment uses ignored raw inputs under `data/local/`:

```bash
python tools/audit_relation_discovery.py \
  --catalog data/local/vike/other-research/gamma-top200-ended-window.json \
  --probe data/local/vike/other-research/vike-fed-events.json \
  --probe data/local/vike/other-research/vike-finance-deadline-events.json \
  --probe data/local/vike/other-research/vike-politics-events.json \
  --probe data/local/vike/other-research/vike-sports-events.json \
  --output data/local/vike/other-research/relation-discovery-audit.json

python tools/fetch_vike_partition_depth.py \
  --candidate data/local/vike/other-research/fed-september-exact-candidate.json \
  --depth 25 \
  --output data/local/vike/other-research/fed-september-depth25.json

python tools/replicate_shi_zhai.py \
  --fed-events data/local/vike/other-research/vike-fed-events.json \
  --fed-candidate data/local/vike/other-research/fed-september-exact-candidate.json \
  --fed-depth data/local/vike/other-research/fed-september-depth25.json \
  --live-frames data/local/live-integration-2026-11-02-freshness/WS_frames.jsonl.gz \
  --output data/local/shi-zhai-replication.json
```

The Vike response, live frames, and complete generated result remain ignored.
No raw order-book data is committed.
