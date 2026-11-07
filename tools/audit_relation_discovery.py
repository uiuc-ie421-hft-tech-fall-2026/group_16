#!/usr/bin/env python3
"""Audit venue-certified exact-one groups in Gamma metadata and Vike probes."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from typing import Any, Iterable


def _outcomes(value: Any) -> list[str] | None:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return None
    return value if isinstance(value, list) else None


def certify_standard_neg_risk(event: dict[str, Any]) -> tuple[bool, list[str]]:
    """Apply conservative structural checks for an exact-one event group."""
    reasons = []
    markets = event.get("markets") or []
    group_id = event.get("negRiskMarketID")
    if not event.get("negRisk"):
        reasons.append("event is not negative-risk")
    if event.get("negRiskAugmented"):
        reasons.append("augmented negative-risk membership can change")
    if not group_id:
        reasons.append("event has no negative-risk market ID")
    if len(markets) < 2:
        reasons.append("event has fewer than two markets")

    condition_ids = [market.get("conditionId") for market in markets]
    if any(not value for value in condition_ids):
        reasons.append("a member has no condition ID")
    if len(set(condition_ids)) != len(condition_ids):
        reasons.append("condition IDs are duplicated")
    question_ids = [market.get("questionID") for market in markets]
    if any(not value for value in question_ids):
        reasons.append("a member has no question ID")
    if len(set(question_ids)) != len(question_ids):
        reasons.append("question IDs are duplicated")

    for market in markets:
        if _outcomes(market.get("outcomes")) != ["Yes", "No"]:
            reasons.append("a member is not binary Yes/No")
        if not market.get("negRisk") or market.get("negRiskMarketID") != group_id:
            reasons.append("a member does not share the event negative-risk ID")
        if market.get("negRiskOther"):
            reasons.append("a member is a negative-risk placeholder")
    return not reasons, sorted(set(reasons))


def audit_catalog(events: Iterable[dict[str, Any]]) -> dict[str, Any]:
    events = list(events)
    certified = []
    rejection_counts: Counter[str] = Counter()
    for event in events:
        accepted, reasons = certify_standard_neg_risk(event)
        if accepted:
            certified.append({
                "event_id": str(event["id"]),
                "title": event.get("title"),
                "market_count": len(event["markets"]),
                "negative_risk_market_id": event["negRiskMarketID"],
            })
        else:
            rejection_counts.update(reasons)
    return {
        "event_count": len(events),
        "market_record_count": sum(len(event.get("markets") or []) for event in events),
        "certified_group_count": len(certified),
        "certified_contract_count": sum(value["market_count"] for value in certified),
        "certified_size_histogram": dict(sorted(Counter(
            value["market_count"] for value in certified
        ).items())),
        "rejection_counts": dict(sorted(rejection_counts.items())),
        "certified_groups": certified,
    }


def audit_vike_probes(events: Iterable[dict[str, Any]]) -> dict[str, Any]:
    events = list(events)
    standard_groups = []
    replay_ready = []
    for event in events:
        if not event.get("neg_risk") or event.get("neg_risk_augmented"):
            continue
        summary = {
            "event_id": str(event["event_id"]),
            "title": event.get("title"),
            "market_count": int(event["event_market_count"]),
            "recorded_market_count": int(event["recorded_market_count"]),
            "recorded_token_count": int(event["recorded_token_count"]),
            "common_overlap_ms": event.get("common_overlap_ms"),
        }
        standard_groups.append(summary)
        if (summary["recorded_market_count"] == summary["market_count"]
                and summary["recorded_token_count"] == 2 * summary["market_count"]
                and (summary["common_overlap_ms"] or 0) > 0):
            replay_ready.append(summary)
    return {
        "probed_event_count": len(events),
        "standard_negative_risk_group_count": len(standard_groups),
        "replay_ready_exact_one_group_count": len(replay_ready),
        "replay_ready_contract_count": sum(value["market_count"] for value in replay_ready),
        "standard_groups": standard_groups,
        "replay_ready_groups": replay_ready,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True,
                        help="Gamma event array, such as a bounded top-event catalog")
    parser.add_argument("--probe", type=Path, action="append", default=[],
                        help="Vike event-probe array; repeat for multiple files")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    catalog = json.loads(args.catalog.read_text())
    if not isinstance(catalog, list):
        parser.error("--catalog must contain a JSON array")
    probes = []
    for path in args.probe:
        value = json.loads(path.read_text())
        if not isinstance(value, list):
            parser.error(f"probe must contain a JSON array: {path}")
        probes.extend(value)
    result = {
        "scope_warning": (
            "This audits only the supplied bounded Gamma catalog and Vike probes; "
            "it is not a complete Polymarket-universe census."
        ),
        "catalog": audit_catalog(catalog),
        "vike_probes": audit_vike_probes(probes),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "scope_warning": result["scope_warning"],
        "catalog": {key: value for key, value in result["catalog"].items()
                    if key not in ("certified_groups", "rejection_counts")},
        "vike_probes": {key: value for key, value in result["vike_probes"].items()
                        if key not in ("standard_groups", "replay_ready_groups")},
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
