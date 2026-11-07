#!/usr/bin/env python3
"""Prepare LLM relation candidates and compile independently audited proposals.

The preparation stage is deliberately recall-oriented.  The validation stage is
precision-oriented: an LLM proposal cannot enter the graph without exact-text
evidence, current rule hashes, and two independent confirming audits.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any, Iterable


PAIR_TYPES = {"equivalent", "implies", "disjoint"}
GROUP_TYPES = {
    "at_most_one", "at_least_one", "exactly_one",
    "complete_partition_of_parent", "incomplete_partition_of_parent",
    "union_equivalent", "intersection_equivalent",
}
WORD_RE = re.compile(r"[a-z0-9]+(?:['’][a-z0-9]+)?")

PAIR_PROMPT = """You propose logical relations between prediction-market YES outcomes.
Use only the supplied as-of-retrieval question, description, dates, and resolution source.
A relation must hold in every world allowed by the rules; topic similarity is insufficient.
Return equivalent, implies (with antecedent and consequent), disjoint, or abstain. Quote exact
text for every involved condition and explain a possible counterexample before proposing an
edge. Your output is an untrusted proposal that requires two independent audits."""

GROUP_PROMPT = """You propose irreducible multivariate relations among supplied prediction-
market YES outcomes. Allowed labels are at_most_one, at_least_one, exactly_one,
complete_partition_of_parent, incomplete_partition_of_parent, union_equivalent, and
intersection_equivalent. Missing members, Other/None outcomes, cancellation, deadlines,
sources, and fallback rules matter. Do not infer completeness from a displayed subset. Quote
exact evidence for every member. Your output is untrusted and requires two independent audits."""


def _json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return []
    return parsed if isinstance(parsed, list) else []


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _hash(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _iso_timestamp(value: Any) -> float | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def flatten_catalog(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    nodes = []
    for event in events:
        event_id = str(event.get("id") or "")
        for market in event.get("markets") or []:
            condition_id = market.get("conditionId")
            outcomes = _json_list(market.get("outcomes"))
            if not condition_id or outcomes != ["Yes", "No"]:
                continue
            fields = {
                "condition_id": str(condition_id),
                "event_id": event_id,
                "event_title": event.get("title") or "",
                "question": market.get("question") or "",
                "description": market.get("description") or "",
                "group_title": market.get("groupItemTitle") or "",
                "resolution_source": market.get("resolutionSource") or event.get("resolutionSource") or "",
                "start_date": market.get("startDate") or event.get("startDate"),
                "end_date": market.get("endDate") or event.get("endDate"),
                "neg_risk_group": market.get("negRiskMarketID") or event.get("negRiskMarketID"),
                "sports_market_type": market.get("sportsMarketType"),
                "tags": sorted(tag.get("label") for tag in event.get("tags", []) if tag.get("label")),
            }
            fields["rules_hash"] = _hash({key: fields[key] for key in (
                "question", "description", "resolution_source", "start_date", "end_date"
            )})
            nodes.append(fields)
    return sorted(nodes, key=lambda node: node["condition_id"])


def _terms(node: dict[str, Any]) -> set[str]:
    text = " ".join(str(node.get(key) or "") for key in
                    ("event_title", "question", "group_title")).lower()
    words = WORD_RE.findall(text)
    return set(words) | {f"{a}::{b}" for a, b in zip(words, words[1:])}


def _overlap(a: dict[str, Any], b: dict[str, Any]) -> bool:
    a0, a1 = _iso_timestamp(a.get("start_date")), _iso_timestamp(a.get("end_date"))
    b0, b1 = _iso_timestamp(b.get("start_date")), _iso_timestamp(b.get("end_date"))
    if None in (a0, a1, b0, b1):
        return True
    return max(a0, b0) <= min(a1, b1)


def retrieve_pairs(nodes: list[dict[str, Any]], max_cross: int = 8, max_same: int = 3,
                   min_score: float = .2, max_posting: int = 256) -> list[dict[str, Any]]:
    features = [_terms(node) for node in nodes]
    postings: dict[str, list[int]] = defaultdict(list)
    for index, terms in enumerate(features):
        for term in terms:
            postings[term].append(index)
    count = len(nodes)
    idf = {term: math.log((count + 1) / (len(indices) + 1)) + 1
           for term, indices in postings.items()}
    norms = [math.sqrt(sum(idf[term] ** 2 for term in terms)) for terms in features]
    pairs: dict[tuple[int, int], dict[str, Any]] = {}
    for index, terms in enumerate(features):
        dot: Counter[int] = Counter()
        for term in terms:
            indices = postings[term]
            if len(indices) > max_posting:
                continue
            weight = idf[term] ** 2
            for other in indices:
                if other != index:
                    dot[other] += weight
        ranked = []
        for other, shared in dot.items():
            left, right = nodes[index], nodes[other]
            if left.get("neg_risk_group") and left.get("neg_risk_group") == right.get("neg_risk_group"):
                continue
            if not _overlap(left, right):
                continue
            score = shared / (norms[index] * norms[other]) if norms[index] and norms[other] else 0
            if score >= min_score:
                ranked.append((score, other))
        same = sorted((item for item in ranked if nodes[item[1]]["event_id"] == nodes[index]["event_id"]),
                      reverse=True)[:max_same]
        cross = sorted((item for item in ranked if nodes[item[1]]["event_id"] != nodes[index]["event_id"]),
                       reverse=True)[:max_cross]
        for score, other in same + cross:
            key = tuple(sorted((index, other)))
            previous = pairs.get(key)
            if previous is None or score > previous["retrieval_score"]:
                pairs[key] = {
                    "candidate_id": f"pair:{nodes[key[0]]['condition_id']}:{nodes[key[1]]['condition_id']}",
                    "retrieval_score": round(score, 6),
                    "condition_ids": [nodes[key[0]]["condition_id"], nodes[key[1]]["condition_id"]],
                }
    return sorted(pairs.values(), key=lambda item: (-item["retrieval_score"], item["candidate_id"]))


def _windows(values: list[int], size: int = 12, stride: int = 6) -> Iterable[list[int]]:
    if len(values) <= size:
        if len(values) >= 3:
            yield values
        return
    for start in range(0, len(values), stride):
        window = values[start:start + size]
        if len(window) >= 3:
            yield window
        if start + size >= len(values):
            break


def build_groups(nodes: list[dict[str, Any]], pairs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_condition = {node["condition_id"]: index for index, node in enumerate(nodes)}
    groups: dict[tuple[str, ...], dict[str, Any]] = {}
    by_event: dict[str, list[int]] = defaultdict(list)
    for index, node in enumerate(nodes):
        by_event[node["event_id"]].append(index)
    for event_id, indices in by_event.items():
        for window in _windows(indices):
            ids = tuple(sorted(nodes[index]["condition_id"] for index in window))
            groups[ids] = {"origin": "same_event", "event_id": event_id}

    adjacency: dict[int, set[int]] = defaultdict(set)
    for pair in pairs:
        a, b = (by_condition[condition_id] for condition_id in pair["condition_ids"])
        adjacency[a].add(b)
        adjacency[b].add(a)
    seen: set[int] = set()
    for root in adjacency:
        if root in seen:
            continue
        queue, component = deque([root]), []
        seen.add(root)
        while queue:
            current = queue.popleft()
            component.append(current)
            for other in adjacency[current]:
                if other not in seen:
                    seen.add(other)
                    queue.append(other)
        component.sort(key=lambda index: nodes[index]["condition_id"])
        for window in _windows(component):
            ids = tuple(sorted(nodes[index]["condition_id"] for index in window))
            groups.setdefault(ids, {"origin": "retrieval_component"})

    output = []
    for ids, metadata in groups.items():
        members = [nodes[by_condition[condition_id]] for condition_id in ids]
        event_ids = {node["event_id"] for node in members}
        complete = len(event_ids) == 1 and len(members) == len(by_event[next(iter(event_ids))])
        output.append({
            "candidate_id": "group:" + _hash(ids)[:16],
            **metadata,
            "group_complete_view": complete,
            "condition_ids": list(ids),
        })
    return sorted(output, key=lambda item: item["candidate_id"])


def venue_relations(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for node in nodes:
        if node.get("neg_risk_group"):
            groups[node["neg_risk_group"]].append(node["condition_id"])
    return [{
        "relation_id": "venue:" + _hash((group, sorted(members)))[:20],
        "relation_type": "at_most_one",
        "members": sorted(members),
        "source": "venue_negative_risk_group",
        "warrant": "exchange_collateral_mechanism",
    } for group, members in sorted(groups.items()) if len(members) >= 2]


def fetch_gamma_catalog(output: Path, closed: str = "false", limit: int = 100,
                        max_pages: int | None = None, session: Any = None) -> dict[str, Any]:
    """Fetch the active, non-archived Gamma catalog with opaque keyset pagination."""
    if session is None:
        import requests
        session = requests.Session()
    endpoint = "https://gamma-api.polymarket.com/events/keyset"
    events, cursor, seen_cursors, pages = [], None, set(), 0
    next_cursor, batch = None, []
    while max_pages is None or pages < max_pages:
        params: dict[str, Any] = {
            "closed": closed, "include_markets": "true", "market_projection": "full",
            "limit": limit, "order": "id", "ascending": "true",
        }
        if cursor:
            params["after_cursor"] = cursor
        response = session.get(endpoint, params=params, timeout=60)
        response.raise_for_status()
        page = response.json()
        batch = page.get("events") or []
        events.extend(batch)
        pages += 1
        next_cursor = page.get("next_cursor")
        if not batch or not next_cursor:
            break
        if next_cursor == cursor or next_cursor in seen_cursors:
            raise RuntimeError("Gamma returned a repeated keyset cursor")
        seen_cursors.add(next_cursor)
        cursor = next_cursor
    ids = [str(event.get("id")) for event in events]
    if len(ids) != len(set(ids)):
        raise RuntimeError("Gamma keyset pagination returned duplicate event IDs")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(events, separators=(",", ":"), sort_keys=True) + "\n")
    metadata = {
        "endpoint": endpoint, "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "closed_filter": closed, "page_count": pages, "event_count": len(events),
        "market_record_count": sum(len(event.get("markets") or []) for event in events),
        "complete": not bool(next_cursor and batch and max_pages is not None and pages >= max_pages),
        "output": str(output.resolve()),
    }
    output.with_suffix(output.suffix + ".meta.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n")
    return metadata


def prepare(catalog: Path, output_dir: Path, max_cross: int, max_same: int,
            min_score: float, max_posting: int) -> dict[str, Any]:
    events = json.loads(catalog.read_text())
    if not isinstance(events, list):
        raise ValueError("catalog must contain a JSON array")
    event_count = len(events)
    nodes = flatten_catalog(events)
    del events
    pairs = retrieve_pairs(nodes, max_cross, max_same, min_score, max_posting)
    groups = build_groups(nodes, pairs)
    venues = venue_relations(nodes)
    snapshot = _hash([{key: node[key] for key in ("condition_id", "rules_hash")} for node in nodes])
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "nodes.json").write_text(json.dumps(nodes, indent=2, sort_keys=True) + "\n")
    (output_dir / "prompts.json").write_text(json.dumps({
        "pair_system_prompt": PAIR_PROMPT, "group_system_prompt": GROUP_PROMPT,
        "proposal_status": "untrusted_until_independently_audited",
    }, indent=2) + "\n")
    for name, values in (("pair-candidates.jsonl", pairs), ("group-candidates.jsonl", groups)):
        (output_dir / name).write_text("".join(json.dumps(value, sort_keys=True) + "\n" for value in values))
    (output_dir / "venue-relations.json").write_text(json.dumps(venues, indent=2, sort_keys=True) + "\n")
    summary = {
        "catalog": str(catalog.resolve()), "catalog_event_count": event_count,
        "node_count": len(nodes), "pair_candidate_count": len(pairs),
        "group_candidate_count": len(groups), "venue_relation_count": len(venues),
        "metadata_snapshot": snapshot,
        "safety_boundary": "LLM candidates are not graph relations until two independent audits confirm them.",
    }
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


def _involved(proposal: dict[str, Any]) -> list[str]:
    relation_type = proposal.get("relation_type")
    if relation_type == "implies":
        return [proposal.get("antecedent"), proposal.get("consequent")]
    return list(proposal.get("members") or []) + ([proposal["parent"]] if proposal.get("parent") else [])


def _signature(proposal: dict[str, Any]) -> dict[str, Any]:
    relation_type = proposal.get("relation_type")
    if relation_type == "implies":
        return {"relation_type": relation_type, "antecedent": proposal.get("antecedent"),
                "consequent": proposal.get("consequent")}
    return {"relation_type": relation_type, "members": sorted(proposal.get("members") or []),
            "parent": proposal.get("parent")}


def validate_proposal(proposal: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> list[str]:
    reasons = []
    relation_type = proposal.get("relation_type")
    if relation_type not in PAIR_TYPES | GROUP_TYPES:
        reasons.append("unknown relation type")
    involved = _involved(proposal)
    if any(not value or value not in nodes for value in involved):
        reasons.append("unknown or missing condition ID")
    if len(set(involved)) != len(involved):
        reasons.append("condition IDs must be distinct")
    if relation_type in PAIR_TYPES and len(involved) != 2:
        reasons.append("pair relation must involve exactly two conditions")
    if relation_type in GROUP_TYPES and len(proposal.get("members") or []) < 2:
        reasons.append("group relation needs at least two members")
    parent_types = {"complete_partition_of_parent", "incomplete_partition_of_parent",
                    "union_equivalent", "intersection_equivalent"}
    if relation_type in parent_types and not proposal.get("parent"):
        reasons.append("relation type requires a parent")
    if relation_type in GROUP_TYPES - parent_types and proposal.get("parent"):
        reasons.append("relation type does not accept a parent")
    hashes = proposal.get("rules_hashes") or {}
    for condition_id in involved:
        if condition_id in nodes and hashes.get(condition_id) != nodes[condition_id]["rules_hash"]:
            reasons.append(f"stale or missing rules hash: {condition_id}")
    evidence = proposal.get("evidence") or {}
    for condition_id in involved:
        if condition_id not in nodes:
            continue
        quotes = evidence.get(condition_id) or []
        text = "\n".join(str(nodes[condition_id].get(key) or "") for key in
                         ("event_title", "question", "description", "group_title", "resolution_source"))
        if not quotes or any(not quote or quote not in text for quote in quotes):
            reasons.append(f"missing or non-exact evidence: {condition_id}")
    signature = _signature(proposal)
    auditors = {audit.get("auditor") for audit in proposal.get("audits") or []
                if audit.get("decision") == "confirm"
                and audit.get("relation_signature") == signature}
    auditors.discard(None)
    if len(auditors) < 2:
        reasons.append("fewer than two independent matching audit confirmations")
    return sorted(set(reasons))


def compile_graph(nodes_path: Path, proposals_path: Path, venue_path: Path | None,
                  output: Path) -> dict[str, Any]:
    node_list = json.loads(nodes_path.read_text())
    nodes = {node["condition_id"]: node for node in node_list}
    proposals = [json.loads(line) for line in proposals_path.read_text().splitlines() if line.strip()]
    venue = json.loads(venue_path.read_text()) if venue_path else []
    accepted, rejected = [], []
    for proposal in proposals:
        reasons = validate_proposal(proposal, nodes)
        if reasons:
            rejected.append({"proposal_id": proposal.get("proposal_id"), "reasons": reasons})
        else:
            relation = {**_signature(proposal), "source": "semantic_llm_dual_audit",
                        "proposal_id": proposal.get("proposal_id"),
                        "rules_hashes": proposal.get("rules_hashes"),
                        "evidence": proposal.get("evidence"),
                        "auditors": sorted({audit["auditor"] for audit in proposal.get("audits", [])
                                            if audit.get("decision") == "confirm"})}
            relation["relation_id"] = "semantic:" + _hash(relation)[:20]
            accepted.append(relation)
    relations = venue + accepted
    graph = {
        "graph_version": _hash({"nodes": [(node["condition_id"], node["rules_hash"]) for node in node_list],
                                "relations": relations}),
        "node_count": len(node_list), "relations": relations,
        "accepted_semantic_count": len(accepted), "rejected_proposals": rejected,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(graph, indent=2, sort_keys=True) + "\n")
    return graph


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser("fetch")
    fetch.add_argument("--output", type=Path, required=True)
    fetch.add_argument("--closed", choices=("false", "true", "any"), default="false")
    fetch.add_argument("--limit", type=int, default=100)
    fetch.add_argument("--max-pages", type=int)
    prep = commands.add_parser("prepare")
    prep.add_argument("--catalog", type=Path, required=True)
    prep.add_argument("--output-dir", type=Path, required=True)
    prep.add_argument("--max-cross", type=int, default=8)
    prep.add_argument("--max-same", type=int, default=3)
    prep.add_argument("--min-score", type=float, default=.2)
    prep.add_argument("--max-posting", type=int, default=256)
    validate = commands.add_parser("validate")
    validate.add_argument("--nodes", type=Path, required=True)
    validate.add_argument("--proposals", type=Path, required=True)
    validate.add_argument("--venue-relations", type=Path)
    validate.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "fetch":
        result = fetch_gamma_catalog(args.output, args.closed, args.limit, args.max_pages)
    elif args.command == "prepare":
        result = prepare(args.catalog, args.output_dir, args.max_cross, args.max_same,
                         args.min_score, args.max_posting)
    else:
        result = compile_graph(args.nodes, args.proposals, args.venue_relations, args.output)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
