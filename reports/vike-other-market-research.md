# Vike `other/other` market research

Experiment date: **2026-11-01**. All times in this report are UTC. Raw Vike
and Gamma responses remain under the ignored `data/local/` tree. No trade was
placed.

Evidence labels used below are:

- **Verified**: measured from Vike's live manifest, API, or downloaded sample.
- **Derived**: follows mechanically from structured market fields or settlement
  payoffs, subject to the stated scope.
- **Manual**: plausible from metadata, but the complete resolution text still
  needs human review before use in a certified constraint.

## A. Executive summary

**Recommendation: use Vike `other/other` as the principal historical market-data
layer, but build the research corpus by token through the API and pair it with a
versioned Polymarket metadata/rules table. Do not begin by downloading the whole
284.5 GiB catch-all archive.**

The archive contains several useful graph families, not merely isolated binary
markets. The strongest verified examples are two five-outcome Federal Reserve
partitions, a 17-candidate recorded subset of Brazil's presidential market, a
six-party recorded Russian-election subset, 23-contract monthly WTI threshold
ladders, seven simultaneously recorded NFL totals, and a three-outcome soccer
moneyline. These support exact-one hyperedges, mutual exclusions, and monotone
implications. Eleven recommended events comprise **75 binary conditions, 150
outcome-token books, and about 159.8 million recorded L2 rows**. At the observed
`other/other` compression ratio this is approximately **2.3–2.7 GiB** before
derived features and indexes.

Coverage must be measured rather than assumed. Gamma listed 32 Brazil
candidates, but Vike recorded both outcome books for 17, one book for two, and
no events for the remainder. Several high-volume Gamma event groups had no Vike
events because they stopped trading before the archive began. Conversely, the
Fed September and October groups have all ten required books and respectively
53.65 and 92.51 days when every book's recorded intervals overlap.

The L2 data is suitable for event-driven graph research after gap filtering and
snapshot reconciliation. In a ten-minute Fed sample, all 14 snapshots compared
while trusted matched the reconstructed state exactly, sequences had no missing
values, and median capture latency was 15 ms. The stored `best_bid` and
`best_ask` fields were zero on every row, so top of book must be reconstructed
from depth or taken from the L1 stream.

A preliminary Fed scan found a five-leg all-`No` basket with a **1.3 cent gross
edge per share** and at least 7,894 shares at the limiting displayed top level.
All ten snapshots were within 318 ms. The current documented economics fee
formula charges about 2.421 cents per share across the five legs, turning it
into a **1.121 cent loss**. A separate 58-valid-observation NFL totals test found
no positive gross implication trade. These are useful negative controls: quote
coherence must include fees, freshness, depth, and simultaneous state.

## B. Market universe and category breakdown

### Archive inventory

**Verified.** The Vike family manifest contains 98 consecutive `other/other`
daily partitions from **2026-07-26 through 2026-10-31**. The flat venue archive
starts one partial day earlier, on July 25. The catch-all family contains:

| Stream | Compressed size | Daily size, min / median / max |
|---|---:|---:|
| L2 `book_events` | 284.50 GiB; 17.983 billion rows | 1,814.7 / 2,943.9 / 4,045.5 MiB |
| Derived `l1_quotes` | 18.61 GiB | 120.7 / 193.2 / 330.0 MiB |
| Trades | 0.31 GiB | 2.14 / 3.19 / 6.10 MiB |

The L2 files used 15.39–17.91 compressed bytes per flattened row, with a 17.07
median. A flattened row is a snapshot, one price-level change, a status marker,
or an embedded trade; it is not one network message.

Vike does not expose a complete condition catalog for a family. Therefore the
exact 98-day count of unique conditions and tokens cannot be established
without scanning projected identifier columns from 284.5 GiB or receiving an
index from Vike. This is an API limitation, not evidence that a book is absent.

### Trade-active lower bound

**Verified.** I downloaded only the small trade partitions on eight dates,
roughly every two weeks. These count contracts with at least one recorded trade;
quiet L2 books are omitted.

| Date | Trade rows | Active conditions | Active tokens |
|---|---:|---:|---:|
| 2026-07-26 | 247,194 | 1,858 | 3,146 |
| 2026-08-01 | 284,256 | 1,921 | 3,168 |
| 2026-08-15 | 324,504 | 1,731 | 2,914 |
| 2026-09-01 | 210,486 | 1,772 | 2,905 |
| 2026-09-15 | 212,633 | 1,724 | 2,853 |
| 2026-10-01 | 244,998 | 1,749 | 2,888 |
| 2026-10-15 | 265,015 | 1,743 | 2,990 |
| 2026-10-31 | 302,916 | 1,930 | 3,308 |

Across those dates there were **6,030 unique condition IDs and 11,214 unique
token IDs**. Of the conditions, 2,381 occurred on multiple sampled days and 385
occurred on all eight; 3,649 occurred on only one. Thus contracts do span daily
partitions, and treating each condition-day as a new market would badly
overcount the universe.

Terminology matters:

- One Polymarket **binary condition** normally has two outcome-token books,
  `Yes` and `No`.
- An **underlying event** is a Gamma event/group containing one or more binary
  conditions.
- A candidate election represented as its own `Yes`/`No` condition is one
  graph node, even though the event has many candidates.
- “Active per day” above means traded, not merely quoted or unresolved.

### Category discovery sample

**Verified with a sampling caveat.** A volume-sorted Gamma sample of the top 200
closed events whose end dates fell inside the archive window contained 23,690
conditions and 47,380 advertised outcome tokens. This is a discovery sample,
not a population estimate. A mutually exclusive tag classification gave:

| Category | Events | Advertised conditions | Aggregate Gamma volume |
|---|---:|---:|---:|
| Sports | 160 | 22,794 | $1,452.9M |
| Politics/elections | 25 | 473 | $1,070.7M |
| Economics/finance | 5 | 137 | $148.1M |
| Crypto and crypto thresholds | 6 | 246 | $96.5M |
| Other | 4 | 40 | $38.1M |

The large sports count is driven by dense game menus: an Eagles/Bears event
advertised 330 conditions and Cavaliers/76ers advertised 401. The investigation
probed only the top 20 by volume for those events. Gamma market creation dates,
end dates, resolution sources, outcome labels, token IDs, fee type, game ID,
and structured sports type were retained. Actual Vike first/last timestamps are
used for historical availability because creation and end dates do not prove a
recorded book existed.

## C. Promising relationship graphs

### Relationship certification rules

1. **Venue-confirmed:** Gamma's `negRisk` event structure or an explicit
   three-way sports group establishes mutual exclusion/conversion semantics.
2. **Deterministically derived:** identical instrument, observation window,
   source, and settlement boundary establish a threshold implication. For
   example, hitting WTI $100 implies hitting $95 in the same month.
3. **Manual:** match/game/series relationships and similar titles remain outside
   certified calculations until the full rules, time zone, and void behavior are
   reviewed.
4. Duplicate labels, different dates, partial-token books, and missing members
   are excluded rather than guessed.

For threshold chains, the graph records adjacent implications; the transitive
closure can be derived when needed. This avoids inflating graph density with
redundant constraints.

### Measured graph structures

**Fed September and October.** Each is one connected component with five binary
condition nodes, ten outcome-token books, ten pairwise mutual-exclusion edges,
and one exact-one hyperedge. Every book overlaps for 53.65 days in September and
92.51 days in October. The relation is venue-confirmed and suitable for both
all-`Yes` and all-`No` partition portfolios.

**Brazil presidential election.** Seventeen fully recorded candidate
conditions form one component with 34 books and 136 pairwise exclusions under
the venue's negative-risk event. All 17 recorded pairs overlap for 39.35 days.
The group is **not certified exhaustive**: Gamma advertises 32 members, two are
one-sided in Vike, and 13 have no recorded events. It remains a strong packing
or mutual-exclusion graph, but an all-`No` exact-one payoff cannot be assumed for
the recorded subset.

**Russian parliamentary party.** Six fully recorded party conditions produce
12 books and 15 pairwise exclusions, with 44.84 days of all-book overlap. Gamma
advertises 34 conditions, so this also is not an exhaustive recorded partition.

**WTI monthly ladders.** July, August, and September each have 23 fully recorded
binary conditions. The useful nonredundant structure is two monotone chains:
“hit at least $x” and “hit at most $x.” At most 21/23, 21/23, and 16/23
condition pairs respectively have overlapping recorded intervals. Duplicate
labels appear in the source groups, including a second August `down $75`; only
one member of each duplicate is in the proposed certified core until the full
rules are compared. There is no exact-one hyperedge because several thresholds
can resolve `Yes`.

**Eagles/Bears.** All top-20 probed conditions had both books and a four-minute
common interval. The cleanest component is seven totals at 38.5, 40.5, 41.5,
42.5, 44.5, 49.5, and 57.5, giving six adjacent deterministic implications and
14 books. Spread titles occur in duplicates, so they require team/side and rules
normalization before joining their chains.

**Nottingham Forest/Arsenal.** Three moneyline conditions—Arsenal, Nottingham,
and draw—form a venue-confirmed exhaustive component: three exclusion edges,
one exact-one hyperedge, and six books. All overlap for 79.8 minutes.

**Cavaliers/76ers.** All ten top-volume probed conditions have both books and a
4.3-minute common interval. Five totals form a threshold component and four
spreads potentially form another; abbreviated spread labels make the latter a
manual relationship until the favored side and void rules are verified.

**Esports and baseball.** LoL has match winner, Games 1–4, and map handicap (six
recorded pairs, 24.7 minutes all-book overlap). Dota has match winner and Games
1, 2, and 4 (only three pairs overlap at once). These are rich dynamic graphs,
but series-win relations depend on best-of-five and void rules and are manual.
Dodgers/Braves has two deterministic total thresholds plus a separate moneyline
component; all six books overlap for 4.57 hours.

### Ranked groups

The score emphasizes verified structure, simultaneity, and replay value. It is
not based on the number of apparent arbitrages.

| Rank | Event (Gamma ID) | Category; recorded conditions | Graph and overlap | Book/activity assessment | Limitation | Score |
|---:|---|---|---|---|---|---:|
| 1 | Fed October (`606422`) | Economics; 5/5 | exact-one; 5 nodes, 11 constraints, 100%, 92.51 d | 27.45M events; long simultaneous history | zero-fee nominal edge failed tape-gap validation | 5 |
| 2 | Fed September (`481717`) | Economics; 5/5 | exact-one; 5 nodes, 11 constraints, 100%, 53.65 d | 22.20M; exact replay and deep quotes tested | documented 5% fees erased sampled gross edge | 5 |
| 3 | Brazil president (`45915`) | Politics; 17 full + 2 partial of 32 | 136 exclusions; 100%, 39.35 d | 62.01M events on full pairs | recorded subset is not exhaustive | 5 |
| 4 | Russia most seats (`149589`) | Politics; 6 full + 2 partial of 34 | 15 exclusions; 100%, 44.84 d | 32.53M events on full pairs | recorded subset is not exhaustive | 4 |
| 5 | WTI August (`746379`) | Finance; 23 full + 1 partial of 29 | two implication chains; max 21/23 simultaneous | 15.47M events | duplicate label and tail sparsity | 4 |
| 6 | Eagles/Bears (`870381`) | Sports; 20/20 probed of 330 | totals/spread chains; 100%, 4.1 min all-20 | 6.19M; implication quotes tested | duplicate spread labels; short common interval | 4 |
| 7 | Nottingham/Arsenal (`1134919`) | Sports; 3/3 | exact-one; 3 nodes, 4 constraints; 79.8 min | 0.90M; complete three-way group | small graph | 4 |
| 8 | Cavaliers/76ers (`1197295`) | Sports; 10/20 probed of 401 | totals and possible spreads; 100%, 4.3 min | 5.50M | only top 20 probed; spread side review | 4 |
| 9 | WTI September (`907966`) | Finance; 23 full + 1 partial of 41 | threshold chains; max 16/23 simultaneous | 20.99M events | duplicates; 70% max interval overlap | 3 |
| 10 | Fed July (`287395`) | Economics; 5/5 | exact-one; 100%, 4.68 d | 3.98M events | archive starts only four days before decision | 3 |
| 11 | LoL HLE/T1 (`936147`) | Esports; 6/20 probed of 73 | series/game graph; 100%, 24.7 min | 1.99M events | series implications are manual | 3 |
| 12 | Dodgers/Braves (`885348`) | Sports; 3/20 probed of 22 | one total implication + separate winner; 4.57 h | 1.60M events | partial menu | 3 |
| 13 | Florida GOP primary (`90434`) | Politics; 7/23 | 21 exclusions; 100%, 55.5 min | 12.02M events | incomplete candidate set | 3 |
| 14 | Israeli election (`425728`) | Politics; 6/39 | 15 exclusions; 100%, 38.0 min | 18.92M events | incomplete and very short all-book overlap | 3 |
| 15 | Dota Vision/Spirit (`893343`) | Esports; 4 full + 1 partial of top 20 | match/game graph; max 3/4 simultaneous | 2.18M events | missing Game 3/5 and manual semantics | 2 |
| 16 | WTI July (`631914`) | Finance; 23/33 | threshold chains; max 21/23 simultaneous | 10.85M events | left-truncated archive and duplicates | 2 |

The Israel-airspace deadline group was also tested. Four full pairs exist, but
no instant lies in all four recorded intervals, so it is excluded from the
initial corpus. The Dutch coalition, next Fed chair, Netherlands election, and
US/Iran agreement groups returned zero Vike events despite rich Gamma metadata;
their markets ended or ceased activity outside the usable archive window.

## D. Historical order-book quality

### Representative Fed tape

**Verified.** The `Yes` token for Fed September “No change” was queried from
2026-09-11 03:00:00 through 03:10:00:

| Measure | Result |
|---|---:|
| Rows | 885: 851 changes, 16 snapshots, 14 trades, 4 status rows |
| Capture latency | median 15 ms; p95 35 ms; p99 156 ms; max 4,529 ms |
| State sequence | 1,064,373–1,065,239; 867 unique; 0 missing |
| Snapshot interval | median 27.37 s; max 121.11 s |
| Gap markers | 2 `gap_start`, 2 `live_resume` |
| Snapshot reconciliation | 14/14 exact while trusted; 1/1 exact while uncertain |
| Stored top of book | nonzero on 0 rows |

The historical tape call succeeded more than 30 days after the event. This is
evidence that targeted old L2 retrieval works. It is one token and ten minutes,
so it does not prove every selected token has identical integrity.

The prior full-day BTC/4h audit remains relevant because Vike uses the same
schema and capture process: absolute level sizes, zero-size deletions, snapshot
resets, occasional source/local/sequence inversions, and gap markers. It found
801/803 trusted snapshots exact on a representative token and a 12 ms median
capture latency. Together, the samples support these replay rules:

1. Apply price changes as absolute sizes; zero deletes a level.
2. Preserve file order and retain source timestamp, local timestamp, and
   sequence for diagnostics.
3. Mark state uncertain at `gap_start` and restore trust only at an authoritative
   full snapshot; reconcile every snapshot and reset to it.
4. Derive best bid/ask from reconstructed depth. Do not interpret stored zeros
   as illiquidity.
5. Reject cross-market observations whose required books exceed the chosen age
   or snapshot-skew limit.

The data is aggregated L2. It supports displayed-price/depth feasibility but
cannot recover individual queue position, cancellations ahead of the strategy,
or guaranteed fills. Capture latency is not exchange latency.

## E. Preliminary arbitrage evidence

### Fed exact-one partition

**Verified quote state; venue-confirmed relationship.** Forty-eight evenly
spaced timestamps were queried over the Fed September common interval with a
60-second maximum age and skew. Only three passed the strict simultaneous-state
filter. No valid observation had a positive all-`Yes` gross edge; all three had
a positive all-`No` gross edge. The best candidate was re-queried exactly at
**2026-09-11 03:09:34.110**:

| `No` leg | Ask | Displayed ask size |
|---|---:|---:|
| No change | 0.620 | 11,313.90 |
| 25 bp decrease | 0.996 | 1,089,520.38 |
| 25 bp increase | 0.380 | 11,873.20 |
| 50+ bp increase | 0.992 | 7,894.04 |
| 50+ bp decrease | 0.999 | 964,866.82 |
| **Basket** | **3.987** | **7,894.04 limiting shares** |

Exactly one `Yes` pays, so four of five `No` shares pay: gross payoff 4.000 and
gross edge 0.013 per share. All ten books were present; their as-of timestamps
were no more than 318 ms old and 318 ms apart.

Polymarket's fee documentation gives
`fee = shares × feeRate × price × (1-price)`. Gamma labels these markets
`economics_fees`, reports fees enabled, and preserves rate 0.05, exponent 1,
and taker-only charging on all five members. The official changelog introduced
category fees before this event was created. At the documented 5% rate, the
five taker fees total 0.02420595 per share, giving a net edge of
**-0.01120595**. Even a 4% rate would give -0.00636476. This is therefore not a
validated ordinary-taker arbitrage. An effective-dated Gamma snapshot or decoded
fill remains the strongest check against an undocumented temporary fee holiday.

The 7,894-share figure is only displayed top-level capacity. A replay must also
allow for capture delay, cross-leg execution, adverse book changes, tick/rounding
rules, and queue uncertainty.

### Eagles totals implication

**Verified quote state; deterministically derived relation.** For thresholds
`low < high`, `Over(high)` implies `Over(low)`. Buying `Over(low)` and
`Under(high)` therefore pays at least 1. Across 24 timestamps and six adjacent
threshold pairs there were 144 observations; 58 passed the 60-second freshness
and skew filter. There were **zero positive gross edges** and zero edges after
the current sports fee.

The best observation was 41.5/42.5: cost 1.03, gross edge -0.03, current fee
0.006055, net edge -0.036055, and 300 shares of limiting displayed depth. Its
maximum age was 18.293 seconds and cross-book skew 12.578 seconds.

These probes demonstrate the feasibility pipeline and two common false-positive
classes: fees erase a gross partition discrepancy, and stale/asynchronous books
eliminate most nominally sampled graph states. They do not estimate opportunity
frequency; the scan is deliberately small and coarse.

## F. Recommended initial research corpus

### Exact selection

Collect the following **11 underlying events and 75 conditions** first. Every
condition below had both Vike outcome books. Date ranges are inclusive UTC dates
derived from Vike first/last timestamps, not only Gamma dates.

| Event | Dates to extract | Conditions | Recorded L2 rows | Purpose |
|---|---|---:|---:|---|
| Fed September `481717` | 2026-07-25–09-16 | 5 | 22,198,557 | exact-one development and fee tests |
| Fed October `606422` | 2026-07-25–10-28 | 5 | 27,451,405 | long exact-one replay |
| Brazil president `45915` | 2026-07-25–10-26 | top 10 recorded | 48,298,482 | dense mutual-exclusion graph |
| Russia most seats `149589` | 2026-07-25–09-21 | 6 | 32,528,244 | incomplete partition handling |
| WTI August `746379` | 2026-07-28–08-31 | 16 de-duplicated liquid thresholds | 15,311,349 | implication chains |
| Eagles/Bears `870381` | 2026-09-23–09-29 | 7 totals | 1,853,720 | sports threshold replay |
| Nottingham/Arsenal `1134919` | 2026-10-18 | 3 | 896,736 | small exhaustive sports partition |
| LoL HLE/T1 `936147` | 2026-09-01–09-02 | 6 | 1,988,311 | manual series/game graph |
| Dota Vision/Spirit `893343` | 2026-08-23 | 4 | 2,175,426 | incomplete series negative control |
| Dodgers/Braves `885348` | 2026-08-27–08-28 | 3 | 1,595,091 | totals implication plus separate winner |
| Cavaliers/76ers `1197295` | 2026-10-22–10-23 | 10 | 5,503,364 | dense sports menu normalization |
| **Total** | 2026-07-25–10-28 union | **75** | **159,800,685** | 150 outcome books |

Gamma's event-level start and scheduled end fields for this selection are shown
below. They are useful metadata boundaries, but Vike first/last timestamps above
are the measured data boundaries. Every retained market's own start/end fields
are also preserved in the event-probe JSON because a condition can differ from
its parent event.

| Event ID | Gamma start | Gamma scheduled end |
|---|---|---|
| `481717` Fed September | 2026-05-13 21:23 | 2026-09-16 00:00 |
| `606422` Fed October | 2026-06-17 23:34 | 2026-10-29 03:59 |
| `45915` Brazil president | 2025-09-18 20:07 | 2026-10-26 03:59 |
| `149589` Russia most seats | 2026-01-07 21:34 | 2026-09-20 00:00 |
| `746379` WTI August | 2026-07-25 04:02 | 2026-09-01 03:59 |
| `870381` Eagles/Bears | 2026-08-18 12:00 | 2026-09-29 00:15 |
| `1134919` Nottingham/Arsenal | 2026-10-05 04:00 | 2026-10-18 15:30 |
| `936147` LoL HLE/T1 | 2026-08-30 12:20 | 2026-09-02 14:00 |
| `893343` Dota Vision/Spirit | 2026-08-23 04:19 | 2026-08-23 12:15 |
| `885348` Dodgers/Braves | 2026-08-21 13:00 | 2026-09-03 23:15 |
| `1197295` Cavaliers/76ers | 2026-10-16 00:51 | 2026-10-22 23:00 |

#### Condition IDs

Fed September:

```text
0xa3b36b2d6104d34af4e6c6215fc818e43352e78a748fbfb0b85e3a35f71dec9a  No change
0xac02cbb049e46d6a3627c0fdf52fa554982a9025d45968207b362acb6ca4b830  25 bp decrease
0x876506d8b2bd7a0d3fa4fe18c024eee6e1dd81ee24c26795dadd6cfe4a7b5d0d  25 bp increase
0x2e4b58fc18dbffd74d5275d89fb076943f21992763c45dcadd81391b83bde13c  50+ bp increase
0x5e464d85eb49f22d876f3ed6168a7db5e2288e9ae1eb91effd2758e994676f86  50+ bp decrease
```

Fed October:

```text
0xdf9bf27ee5757c55b44b8b9826ddc9ec3a8809aa3278634c45edbb7fc8f1a3e3  No change
0x12aa13b3da17ceae1b0a59b5d5b77121e91bb79b4bb0b52bf6543ed3f8d0953b  25 bp increase
0xde5d75ab7702875623ba509bc923241e1211da74a113521b3b70ddac930d7316  50+ bp increase
0x9cf563d7b55aa9aa876d5d7e55126347eee473f0ae56d799e325fdef2bf25297  25 bp decrease
0xa69ef420d8b4075ad8ba8611d02c63cb2ece46f5c8c643af223c272689b0c96f  50+ bp decrease
```

Brazil top ten recorded candidates by Gamma volume:

```text
0x1a01bf78f56a507fcb666d564d8c8b91b0750679163ed6e96746102c9b7d285d  Flávio Bolsonaro
0xdf8e2dc5860027decbe6164555c3c1c9645c3bd33e16b9dc57ca87125047d4a8  Luiz Inácio Lula da Silva
0x05297f854d3b757d5e51a1a29c7f225a80b14b2a161d6b7f9a61677da7a80ced  Renan Santos
0xa59bb6bb91e5c1e4d533864520fbd3bb75d6d0ebb813b4cd8a8b88479bfa8966  Ratinho Júnior
0xe1d5733322fd2215f136412f419d9ff805d097f78c68de3261515ff736895f2b  Eduardo Bolsonaro
0xd0536d9612e041312235baceac52bde48821e8aad4607533513b3782904b7d49  Geraldo Alckmin
0x70f1a7d2cd490b640676d5e31470bcbe16fef40087de1af8b6f6e44e299b5784  Eduardo Leite
0xbca3d70ec52a5a441ccc365a3b1b48b9cd0f08dfff4bc5871e2cd92d0d92caa1  Ronaldo Caiado
0xdd3d104667774208eae2239f576122ecdd1c04ba81cc14d26d22a36b33887977  Fernando Haddad
0x054725b2a7971376f7924a7021221b12acc50fe78d97817824fe411704d5b5a2  Romeu Zema
```

Russian party group:

```text
0x502a94e5c525766d5ee7f16c6568131ba1b2cbadb69c703af05a6ef00336ed64  United Russia
0xc9615bb82d6535d630ff98e8094060bc767d8b9446516e98f84d2001a35e50e7  New People
0xa04f9a5818493b03a94d86c6323b7c9d8e060fa86b7e1ed3c0a2ad9a5517425b  A Just Russia–For Truth
0x7b91997c6c8ca00643ab322f63af50acf1a0e9b86be130b67e5a19005215e252  Communist Party
0xc65fb00eb998335039e5120dc390967576c4bfaee22a2342a17ced0fbc2c7e4e  Yabloko
0x247eabb5ea2c716c277c52c35c91e65e5c7d016318e85b91e9f9e78411568034  Civic Platform
```

WTI August de-duplicated core:

```text
0x55937e321733f53af84a7c74884fc86801b97def5b14be888250e7d5057f4be8  up 90
0x8c773ddca5739e30a49cd8aa214a2f7e99b96784b7155a1997f4fe0d9586c11d  up 95
0xf9eb9af27f46431e719ebcd980e236b774f7b0ea5f661ed6f88d9b7925fdf6e7  up 100
0xec434465660cb7b6c5d586bed962f4a808d70216a20aa7e2ea05907c1503ebee  up 105
0xc752e32989f20cbf584e00df9e63946d3e0dcd198cb43bd7e6b7a429c76b1045  up 110
0x4f9f35d7cab72e8db1181d1c5080d8145ddc7106394a0ab57ffffefc921b2f32  up 115
0xda060c4d2df6d6237d04480db15f121fa753ad72099fe5d7ed1e9607b7e51f81  up 120
0x1fcd2f7f384f2f28f1f5e13e74224795d99753eb3e9dff0258f9f0e54f328d8d  up 130
0x8891b0406ea0b853a407e9df0ae210d4736ef32b950031eaab673645ac38f307  up 140
0xe06b3de145ee4e9f5dc434a395715f228fbde8d6e49b09d7dd934985af35fd77  up 150
0xc86f6e583dadafbaa991c5514b7d54fa2e56656b04e39c7d867202d3ef78bbfd  down 55
0x4ca4c2914ffc92a7e686e6b732da62cc6440242895df5c527225cb7b62255615  down 60
0x87b9b8d69f3d45bf24576e35afbd9ce9432b027c03bb46d937661b604f6c67e2  down 65
0xb529e8dbe7fff34143a5a79396a1bd5d5c3b9c810d1829d0ad2c483ee5858981  down 70
0x9a3ff64dc7b27e7f084e9e87a23bd02d5299fd102108f370a58fcbac51963dc4  down 75
0xa92876ed8804d382b482e897b15461bf83eaf415a6b69b19fe19df4fdfc7a410  down 85
```

Sports conditions:

```text
# Eagles/Bears totals
0xcb729e9fa0003afb3e86eee1b9cf90bb1ac899e403b3f23bd27e6ab897fa2ee7  38.5
0x0b2bc2072c22e9e8956b2604a7493a6e63cff238f1803ca358f8077923d907b1  40.5
0xf8aec9bc10dc40eb2c82609b49feb5b6c5b22ef4c86d02f1472669301ef8502e  41.5
0xb4512057edc0229700519f36948e32a556d3dd4991afbee8122830aaebe33e38  42.5
0x4ef00d18043db1e5a54521dbf34e08b1db0cfbe4b5ff2bb83c0a2aa22ead417c  44.5
0xcb0b272834eb1f59bde83de51699e5819f56905262ce988bc6c92a7177ae1db0  49.5
0xcdf074e0a3da36efdf15267825687da88b183b18c62ed6953ba6706a66c18eae  57.5

# Nottingham Forest / Arsenal
0x7ed35c6b3e0afd120e291f434b0e220970906b7b91572c1490c657e89f2d3d17  Arsenal
0xc574b31821a5a83d9268766deb4f3585139c06c62e3addcfd1fc978a8d6b276c  Nottingham Forest
0xd4464c142d47fbb1fa7aad7d136de113ed6e75dda138350df94c1c0cbbe14f17  Draw

# LoL HLE / T1
0x04cfc9a4750296502a38b7dd244e7d7c7e277576f62a56e7fdff8ae9d4e27fd2  match winner
0x94a6e49bbc0ba2ae8aa09a85a9caeee001de2ff9cb113e4462f023e8f0507ec8  game 1
0x8c0f372e4fb8e37989767b89d645a5f04e8efd8f254991fa099ca847360ff336  game 2
0xeddae0f2f2687eaeb55990ab09c7f6403dd3536a7c17fae8ab4d83163377bdf6  game 3
0x34a73ece03776416b9240d6871f3df7c12272a97b8610d0d5b4aa3060f77c9f0  game 4
0xf78d29fb82bee51abda688c578b7a6381b8689b695474457f8eff6f371cd7ce4  map handicap

# Dota Vision / Spirit
0x0ba31a59ae7b92571ff0f2a6f5bf8843fa88d5c9f4d0d962d21917ba0b2bdb42  match winner
0x177fcd5b490112c7c2ad7553b860dfd38a30efb1a10416df5ed67274ab45fb38  game 1
0xb86abf01049c3cceb57acbfedf906bd844f3cc7631e0ae623d517b8097e37850  game 2
0x82055068a53a93e1d184950aa796a2834bc8df3ef7e16d259180d3f3550a5e13  game 4

# Dodgers / Braves
0x280093bfc0537118b85c5ed9e63e022dc904e4b3e32c0e3b4aaca5c62e8059bd  moneyline
0xe2000201df4102cc9aea5d2a7971857d3a26f34ea05d74c2d04b6feadb30e51e  total 6.5
0xb500ec5edd7dd018217cacc8e9c3dff6feb4680cf33ae3eb02019477e724f477  total 7.5

# Cavaliers / 76ers
0xfa657d6b58e1b7cb79969d206b46093a17d6b16b8789c9308f46e4b87d7da056  moneyline
0x3faa9080a057b17670e3281d6a1c6a7ed990611f835bba7e5b89b666d63fd330  spread 76ers -2.5
0x3b9b2e4526991af7bbad2425c277b70c74dde43ca61967932ed014610f1335cb  spread -3.5
0x55fe8ef81eae5222303f1db75d648bef052a26744fa5d8b10d915e7f624445ff  spread -5.5
0x56fecc4840c61c05948384d983f6ee432b388f6a82241cd80aee17bc8608a73c  spread -4.5
0xf8efa6421ae46159173be78a651ff8f421fa5087568959756b19e921b4c36349  total 227.5
0x8b3f16fd5e082c0d6dfd25a25cd3d552d1826d76ccf657616c15ca97f6a95d8b  total 232.5
0xa4b27f1811e93f2ebb2c8c67a90cd5541a87da483468b7caffea2d2220943b0e  total 235.5
0xca437858051e3ba72b49495ca1d87ab1002c1c5b4d530150845cb3e482f52857  total 236.5
0x699be10b4de19a5df21a4c3701801a7df8812501e708db20d6ef0da267fd446a  total 237.5
```

The event probe JSON contains the exact `Yes` and `No` token IDs for each
condition; extraction should be keyed by those tokens and then validated back
to the condition ID.

### Acquisition and compute plan

Use `polymarket_market_stats` first to delimit each token. Then retrieve token
windows with `polymarket_tape`, preserving status and snapshot rows. The MCP
interface returns at most 1,000 rows per page; its published schema describes a
50,000-row limit on the REST events route. At 159.8M rows the latter is roughly
3,200 full pages. Verify the REST route and checkpoint pagination before a bulk
run. The MCP route is appropriate for short development windows and audit
samples, not 160M-row extraction.

If the REST route cannot be used reliably, full daily family files are the
fallback. Because Fed October spans nearly the whole archive, selecting its
dates would still require almost every `other/other` day—close to 284.5 GiB—to
filter down to a 2–3 GiB corpus. Ask Vike for server-side token projection or an
identifier index before taking that path.

Store raw token tapes as Parquet partitioned by `event_id/condition_id/token_id/date`.
Budget **2.3–2.7 GiB compressed raw**, about **5–8 GiB total** with metadata,
reconciled states, graph features, and temporary files. A streaming replay keeps
one depth map per active token, so 16 GB RAM and four CPU cores are sufficient;
avoid loading 160M rows into pandas at once. Processing time has not yet been
benchmarked end-to-end. A reasonable planning range is **1–4 hours** for one
streaming validation/feature pass on a four-core workstation, with API transfer
likely dominating the first build. Record actual rows/s and peak RSS on the
first Fed event before scheduling the remainder.

Immediate implementation can cover: metadata normalization; exact-one and
implication constraint generation; status-aware replay; snapshot reconciliation;
synchronized quote joins; fee-aware depth sweeps; and incremental re-optimization
when a graph node's quote changes. Add Brazil and esports semantic constraints
only after independent rule review.

## G. Further research questions

1. Can an incremental solver update feasible portfolios faster than rebuilding
   the LP/MIP after each quote change, especially on dense negative-risk groups?
2. How should uncertainty propagate through a graph when one token enters a
   marked gap while neighboring constraints remain current?
3. Does using authoritative snapshots as periodic graph-state checkpoints bound
   false opportunities from missed updates?
4. What share of gross violations survive synchronized quotes, displayed depth,
   current and historical fees, tick rounding, and a conservative legging model?
5. Can the minimal adjacent-edge representation of threshold chains reduce solve
   time without changing the arbitrage polytope?
6. How often does a venue's event grouping fail to provide an exhaustive
   recorded partition, and can graph construction represent missing outcomes
   without silently creating an all-`No` arbitrage?
7. Can rule text, structured sports fields, and settlement outcomes support a
   reproducible confidence score for automatically generated logical edges?
8. How sensitive are opportunity counts to timestamp choice (`ts` versus
   `local_ts`), freshness bound, snapshot skew, and state uncertainty?

These extend the static payoff-constraint framework toward data-quality-aware,
incremental optimization on asynchronous historical books.

## H. Reproducibility

### Inputs and retained artifacts

- Live family manifest: `data/local/vike/manifest.json`
- Gamma discovery response: `data/local/vike/other-research/gamma-top200-ended-window.json`
- Event/Vike probes: `data/local/vike/other-research/vike-{fed,politics,finance-deadline,sports}-events.json`
- Fed scan and exact candidate: `data/local/vike/other-research/fed-september-{partition-scan,exact-candidate}.json`
- Eagles scan: `data/local/vike/other-research/eagles-totals-implication-scan.json`
- Fed tape sample: `data/local/vike/other-research/fed-september-tape-sample.json`
- Trade-day inventory: `reports/vike-other-trade-day-inventory.json`
- Fed tape audit: `reports/vike-other-fed-tape-quality.json`

Raw files are ignored by `.gitignore`; no raw market archive should be committed
or uploaded. Vike archive attribution: “Polymarket L2 archive (c) Vike
(vike.io/data), CC BY 4.0.”

### Reusable commands

The event probe joins Gamma metadata to Vike token statistics without exposing
the API key:

```bash
source .venv/bin/activate

python tools/vike_other_event_probe.py \
  --gamma-events data/local/vike/other-research/gamma-top200-ended-window.json \
  --event-id 481717 --event-id 287395 --event-id 606422 \
  --output data/local/vike/other-research/vike-fed-events.json

python tools/vike_partition_scan.py \
  --event-probe data/local/vike/other-research/vike-fed-events.json \
  --event-id 481717 --samples 48 --max-age-ms 60000 \
  --output data/local/vike/other-research/fed-september-partition-scan.json

python tools/vike_partition_scan.py \
  --event-probe data/local/vike/other-research/vike-fed-events.json \
  --event-id 481717 --timestamp-ms 1789096174110 --max-age-ms 60000 \
  --output data/local/vike/other-research/fed-september-exact-candidate.json
```

The eight trade partitions were downloaded with the existing archive probe,
changing only the date:

```bash
python tools/vike_archive_probe.py \
  --manifest-file data/local/vike/manifest.json \
  --download-date 2026-10-31 --family other/other --stream trades \
  --max-bytes 10485760 \
  --json-output reports/vike-other-trades-2026-10-31.json
```

Validation for every accepted event should check: two mapped outcome tokens per
binary condition; nonzero Vike event counts on both; exact rules scope and time
zone; full-book overlap; status gaps; sequence continuity; snapshot agreement;
noncrossed reconstructed quotes; quote age/skew; displayed depth on every leg;
fee schedule by effective date; and eventual settlement outcome.

Run the focused and existing tests with:

```bash
python -m unittest discover -s tests -v
```

Useful public references are the [Vike archive page](https://vike.io/data/polymarket-historical-data),
the [Polymarket Gamma API](https://gamma-api.polymarket.com/), and
[Polymarket fee documentation](https://docs.polymarket.com/trading/fees).

## Final decision

Proceed with Vike `other/other` as the principal L2 corpus for this project,
using the 11-event token-level subset above. Begin implementation on the two Fed
partitions, WTI August, Eagles totals, and the Nottingham three-way market; they
provide the cleanest exact-one and implication constraints. Add the two
incomplete election groups to test missing-outcome graph handling, and use the
remaining sports/esports groups for semantic-normalization experiments.

The missing pieces are a complete Vike condition index, verified access to the
50,000-row REST extraction route, automated effective-dated fees across every
market category, versioned
resolution text, and replay audits beyond the sampled Fed token. Those gaps are
manageable and do not justify replacing Vike; they define the first data
engineering and validation milestones.
