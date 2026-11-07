# Dynamic discovery of logically related Polymarket contracts

Research and prototype run: **November 7, 2026 UTC**

## What the four-group result means

The earlier count of four replay-ready groups was not a claim that Vike contains
only four related baskets. It was the intersection of three filters:

1. the 23 events selected for the Vike probes;
2. standard, non-augmented negative-risk groups in that selection; and
3. every member's YES and NO tokens having recorded Vike data over a common
   interval.

Five selected events passed the second filter. Fed July, September, October,
and Nottingham Forest/Arsenal passed the third. The 34-member Dutch coalition
group did not: all 68 exact token IDs returned zero events. This is a coverage
failure for that instrument and archive period, not a failure to identify its
token IDs.

I repeated the test through `polymarket_market_stats` using one exact Dutch YES
token and one exact Fed September YES token as a control:

| Exact token query | Total events | Snapshots | First/last exchange time |
|---|---:|---:|---|
| Dutch: “PVV + JA21” YES | 0 | 0 | none |
| Fed September first condition YES | 1,223,230 | 23,371 | 2026-07-25 04:32:21.678 UTC to 2026-09-16 20:08:37.082 UTC |

Knowing a condition or token ID lets us query Vike directly. It cannot create
history that the archive did not record. For each discovered graph the data
pipeline should therefore query every exact token immediately:

1. `polymarket_market_stats` establishes whether Vike has any observations and
   gives its time bounds.
2. `polymarket_tape` retrieves targeted event-level windows for research.
3. Daily `other/other` Parquet is used for complete replay when the targeted
   graph is worth testing.
4. A basket is replay-ready only during the intersection of all required book
   intervals, after snapshot and gap validation.

Zero or incomplete coverage can arise because a market predates Vike's July 25,
2026 start, ended before capture, produced no recorded activity, has only some
tokens captured, or lacks a common valid interval. A broader Gamma crawl will
find more candidate graphs, but it does not guarantee Vike history for each.

## Why a changing relation graph is valuable

The trading unit should be a versioned connected component of logical
relations, rather than a hand-written Fed basket. A new market can join an
existing component, connect two components, or invalidate an old relation when
its displayed rules change. A book update then needs to reoptimize only the
affected component.

The relation pipeline has separate stages:

```mermaid
flowchart LR
    G[Gamma census and lifecycle events] --> N[Normalized contract nodes]
    N --> V[Venue and typed deterministic relations]
    N --> R[Lexical and phrase candidate retrieval]
    R --> P[LLM relation proposals]
    P --> A[Two independent rule audits]
    A --> C[Programmatic schema, evidence, and rules-hash checks]
    V --> X[Versioned relation graph]
    C --> X
    X --> S[Exact token Vike and live-feed subscriptions]
    S --> O[Component optimizer]
```

This separation matters. A missed valid relation reduces detection power. A
false relation can remove a feasible settlement state and turn a losing trade
into an apparent guaranteed arbitrage. The LLM is therefore a search tool, not
an authority for executable graph edges.

## Implemented prototype

[`tools/dynamic_relation_graph.py`](../tools/dynamic_relation_graph.py) now
implements the first complete offline loop:

- flattens a Gamma event catalog into binary YES-condition nodes;
- hashes each node's question, description, dates, and resolution source so a
  later metadata change invalidates stale proposals;
- builds word and adjacent-word-pair TF-IDF features;
- retrieves up to eight cross-event and three same-event neighbors per node,
  excluding same negative-risk groups and known non-overlapping listing times;
- forms 3–12-node LLM batches from events and retrieval components;
- emits venue negative-risk groups conservatively as `at_most_one`; exact-one
  requires proof that the rules exclude an all-NO settlement;
- supplies pair and multivariate prompts that demand relation direction, exact
  quotes, and counterexample analysis; and
- compiles a semantic relation only when two distinct auditors confirm the
  same signature, every quote is an exact substring, every condition is known,
  and every rules hash is current.

The graph compiler preserves the evidence, auditor names, and rules hashes and
assigns a content-derived graph version. Re-running preparation after a Gamma
refresh creates a new metadata snapshot; old LLM answers fail validation when
the rules changed.

Two experiments now separate prototype validation from current-universe scale.
The bounded 200-event catalog completed in about nine seconds:

| Item | Count |
|---|---:|
| Gamma events in supplied catalog | 200 |
| Binary YES-condition nodes | 7,093 |
| Retrieved pair candidates | 25,802 |
| 3–12-node candidate batches | 2,237 |
| Negative-risk `at_most_one` groups | 49 |

These are retrieval candidates, not certified relations. The input catalog is
volume-selected and contains 23,690 market records, many of which are not
binary YES/NO contracts. It is still not a paginated universe census.

The new keyset crawl did complete the **active, open, non-archived Gamma
catalog** as of the retrieval time. It took 201 pages and produced this broader
result:

| Item | Count |
|---|---:|
| Active/open Gamma events | 20,014 |
| Market records | 412,105 |
| Binary YES-condition nodes | 265,151 |
| Possible unordered node pairs | 35,152,393,825 |
| Retrieved pair candidates | 786,921 |
| …cross-event | 509,036 |
| …same-event | 277,885 |
| 3–12-node candidate batches | 75,085 |
| Negative-risk `at_most_one` groups | 7,304 |

Normalization and retrieval ran in about 3 minutes 6 seconds after the catalog
download. The pair scores ranged from the configured 0.20 floor to 0.955603.
High-ranked examples include identical Occidental Petroleum earnings questions
in two events, multiple deadline ladders for FDA action, IAEA site visits, an
EU diesel ban, and merger completion. These are useful neighborhoods for rule
analysis; even an identical title remains a candidate until dates, sources,
fallbacks, and full criteria are audited.

This snapshot is comprehensive for the endpoint and filters at that retrieval
time. It is not a census of closed historical contracts, other protocol
versions that Gamma may omit by default, or instruments absent from Gamma. The
dynamic service should retain successive active snapshots and separately crawl
recently closed events so graph history does not disappear when trading ends.

The implementation follows the attached paper's scale strategy closely. The
paper used weighted word and phrase overlap to reduce 277 billion possible
pairs to 704,450 pairs and 13,894 groups, kept at most eight cross-event and
three same-event neighbors, and then sent 3–12-contract groups to proposal
models. Its low independent-confirmation rates show why the audit boundary is
necessary: 18.8%–64.6% for pair proposals and 3.6%–21.7% for group proposals,
depending on the proposal model.

## Running it

Raw candidate packets remain under ignored `data/local/`:

```bash
python tools/dynamic_relation_graph.py fetch \
  --closed false \
  --output data/local/relation-discovery/gamma-active.json

python tools/dynamic_relation_graph.py prepare \
  --catalog data/local/relation-discovery/gamma-active.json \
  --output-dir data/local/relation-discovery/active
```

The fetch command uses Gamma's opaque `after_cursor` keyset rather than the
shallow offset endpoint, which rejects offsets above 3,000. Preparation writes
`nodes.json`, prompt templates, pair and group JSONL batches,
conservative venue relations, and a summary. An external LLM runner joins each
batch's condition IDs to `nodes.json`, keeping retrieval output compact without
omitting the rule text. Its proposals must carry exact evidence, current
`rules_hashes`, and two audit records before compilation:

```bash
python tools/dynamic_relation_graph.py validate \
  --nodes data/local/relation-discovery/active/nodes.json \
  --proposals data/local/relation-discovery/active/audited-proposals.jsonl \
  --venue-relations data/local/relation-discovery/active/venue-relations.json \
  --output data/local/relation-discovery/active/graph.json
```

## Next production iteration

The full service should paginate all active and recently closed Gamma events,
save each raw metadata snapshot, and listen for `new_market` and
`market_resolved` lifecycle events. Candidate retrieval should run only for new
or changed nodes. Deterministic parsers should certify standardized thresholds,
deadlines, and typed sports score states before LLM review; these relations are
both cheaper and easier to verify.

For semantic candidates, prices should be withheld from the proposal model so
an attractive edge cannot bias its interpretation. Two auditors from different
model families should each search explicitly for a feasible counterexample.
Only their agreement should enter the research graph. Higher-risk relation
types such as exact partitions and conjunctions should also receive a frozen
rule-text or on-chain ancillary-data check before trading.

Once a graph version is accepted, exact token coverage is measured in Vike and
the live CLOB, components are subscribed dynamically, and each authoritative
book update queues only that component for fee-aware, depth-aware optimization.
Historical Vike replay estimates opportunity frequency and duration; the live
feed supplies execution decisions. Neither source makes a multi-leg CLOB trade
atomic, so the execution layer must still model leg risk, latency, fill
probability, and stale-book invalidation.
