# Independent cross-validation prompt: Polymarket basket costs and coverage

Use the following prompt with another research-capable model. It is deliberately
written so the reviewer must reproduce the evidence rather than accept this
repository's conclusions.

```text
Independently audit a claimed combinatorial-arbitrage observation on Polymarket.
Do not assume any supplied conclusion is correct. Use primary sources, quote the
relevant source text, preserve retrieval dates, and distinguish historical facts
from current metadata.

Claim to audit
--------------
Event: “Fed Decision in September?”
Gamma event ID: 481717
Negative-risk market ID:
0x128d7d75905674954c484aa559fd18435376720a91f4614a2a5c2b60aa94c900
Historical timestamp: 2026-09-11 03:09:34.110 UTC

Five YES best bids, in resolution order:
- 50+ bp increase: 0.008
- 25 bp increase: 0.620
- No change: 0.380
- 25 bp decrease: 0.004
- 50+ bp decrease: 0.001

The bids sum to 1.013. Selling one YES share in every outcome therefore has a
claimed gross edge of 0.013, assuming exactly one outcome resolves YES and the
negative-risk mechanism permits a complete five-YES set to be created for $1.

Required work
-------------
1. Verify basket membership and settlement logic from the Gamma event endpoint,
   every market's rules, negative-risk ID, question ID/index, outcome labels,
   augmented-negative-risk and placeholder flags. Search for hidden, archived,
   “Other,” added, or separately listed outcomes. Decide whether the five states
   are mutually exclusive and exhaustive at that date.
2. Establish the fee schedule that actually applied on 2026-09-11. Use the
   official Polymarket predictions changelog, fee documentation, event/market
   `feeSchedule`, and any effective-dated or on-chain evidence available. Do not
   infer the percentage from `takerBaseFee` or the CLOB `base_fee: 1000` response
   without documenting its protocol meaning.
3. Recompute taker fees using the official formula and rounding rule. Current
   documentation says:
       fee = shares × feeRate × price × (1-price)
   with USDC fees rounded to five decimals. Check whether the historical formula,
   exponent, currency, rounding, minimum fee, and buy/sell treatment were the same.
4. Verify maker fees, maker rebates, taker rebates and their effective dates.
   Determine whether any rebate is universal, account-specific, volume-tiered,
   paid later, revocable, or subject to a minimum payout. Treat non-guaranteed
   rebates separately from guaranteed execution economics.
5. Verify the cost and mechanics of constructing the sell basket: split/mint,
   negative-risk NO-to-other-YES conversion, approvals, relayer or Polygon gas,
   pUSD funding/withdrawal, capital lockup, and settlement/redemption. Separate
   protocol fees from wallet, bridge and opportunity costs.
6. Include spread, displayed depth, fee rounding per fill, tick/size constraints,
   partial fills, legging risk, order delay, cancellation, and snapshot skew.
   Explain which costs are already embedded in selling at bids.
7. Audit discovery breadth. A bounded local audit found 32 structurally certified
   standard negative-risk groups (174 contracts) in a top-200 ended-event catalog,
   but complete simultaneous Vike books for only four exact-one groups among 23
   selected probes. Determine whether this catalog/probe design can support a
   comprehensive-market claim. Propose a paginated all-event census and checks for
   augmented groups, incomplete archives and semantic relations outside venue
   groups.
8. Try to falsify the edge-size claim using event-level replay, not only nearest
   as-of snapshots. In a local check, 17 synchronized samples in a dense one-hour
   September window had gross sell-basket edges from -0.008 to +0.013; none was
   positive after a 5% fee. A nominal zero-fee October edge was rejected because a
   recorded feed gap occurred after the last full snapshots. Independently assess
   gap handling and look for larger windows.

Numbers to reproduce, not trust
-------------------------------
- Gross unit edge: 0.013.
- At fee rate 0.05, unrounded total taker fee: 0.02420595 and net:
  -0.01120595. Rounding each of five unit-leg fees to 0.00001 gives total
  0.02421 and net -0.01121.
- Break-even fee coefficient before rebates: approximately 0.0268529019.
- The current maximum 50% account-specific taker rebate would imply an effective
  coefficient of 0.025 and rounded unit net near +0.00090. Verify eligibility and
  whether such a rebate existed at the timestamp before accepting this scenario.
- A Vike query capped at 25 levels per side gave $144.77944 gross at 11,873.2
  shares per leg; the fee-aware optimum at 5% was zero. At an effective 2.5%
  coefficient, the modeled optimum was about $7.08115 at 7,894.04 shares per leg.

Preferred primary sources
-------------------------
- https://docs.polymarket.com/trading/fees
- https://docs.polymarket.com/changelog/predictions
- https://docs.polymarket.com/programs/taker-rebates
- https://docs.polymarket.com/concepts/negative-risk
- https://docs.polymarket.com/concepts/order-lifecycle
- https://gamma-api.polymarket.com/events/481717
- https://data-api.polymarket.com/v2/tokens?condition=0x128d7d75905674954c484aa559fd18435376720a91f4614a2a5c2b60aa94c900
- Public CLOB market and fee endpoints for all five token/condition IDs
- Relevant deployed contracts and transaction/event records if they can prove
  historical fees or conversion costs

Deliverables
------------
A. Evidence table with claim, primary-source URL, exact field or quotation,
   effective date, retrieval date, and confidence.
B. Independent arithmetic for one share and for the supplied depth.
C. Cost stack split into guaranteed, account-specific, execution-risk and
   funding/capital items.
D. Basket-completeness verdict and discovery-coverage verdict.
E. Final classification: executable guaranteed arbitrage, account-conditional
   opportunity, gross-only violation, stale/gapped-data artifact, or unresolved.
F. A list of evidence that would change the verdict.
```
