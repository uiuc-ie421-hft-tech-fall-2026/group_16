# Shi–Zhai combinatorial-arbitrage replication

Checked 2026-11-06 (America/Chicago). This is a bounded research replica of
Hongjian Shi and Daojing Zhai, *Combinatorial Arbitrage in Prediction Markets*,
arXiv:2610.23517v3 (20 October 2026). It uses one historical Vike partition
snapshot and one 21-second Polymarket WebSocket capture. It does not reproduce
the paper's market-wide return estimate and it does not place orders.

## Result

The implementation recovers a real **gross logical-price violation** in a
venue-confirmed five-outcome Federal Reserve partition. At 2026-09-11
03:09:34.110 UTC, selling one YES share in every bucket collected $1.013 while
the portfolio's worst settlement liability was $1. The gross guarantee was
$0.013 per five-leg basket.

That is not an executable net opportunity under the current economics-contract
fee sensitivity used here. Applying the current 5% fee formula to the same
portfolio reduces proceeds to $0.98879405 and guaranteed profit to
**-$0.01120595 per basket**. The optimizer therefore trades zero when allowed to
choose the fee-aware position. The 5% schedule is a present-day sensitivity,
not a claim about the fee actually charged at this historical instant.

Vike's as-of API returned up to 25 levels per side for all five books. The
snapshots were at most 318 ms old and had 318 ms cross-book skew. Walking the
available bids produced a gross optimum of 11,873.2 shares per leg, $12,017.98
of proceeds, a $11,873.20 worst-case liability, and **$144.78 gross guaranteed
profit**. With the same 5% fee sensitivity, the optimum is again zero. The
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
| Fed five-way partition, unit bounds | 5 | $0.013 per basket | -$0.01120595 for the fixed basket | Gross violation; no fee-aware trade |
| Fed partition, saved top levels | 5 | $119.72 | $0 optimized | Gross violation; no fee-aware trade |
| Fed partition, Vike depth up to 25 levels | 5 | $144.78 | $0 optimized | Gross violation; no fee-aware trade |
| Live midterm graph, certified relations | 5 | $0 across 63 states | $0 | No window observed |
| Live midterm graph, stronger hypothesis | 4 | $0 across 63 states | $0 | No window observed |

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
- historically effective fee schedules and negative-risk conversion mechanics;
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
