import json
from pathlib import Path
import sys
import tempfile
import unittest


TOOLS = Path(__file__).parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

import dynamic_relation_graph as graph  # noqa: E402


def market(condition, question, description="Rules text", neg_group=None):
    return {
        "conditionId": condition, "question": question, "description": description,
        "outcomes": '["Yes", "No"]', "negRiskMarketID": neg_group,
        "startDate": "2026-01-01T00:00:00Z", "endDate": "2026-12-31T00:00:00Z",
    }


class DynamicRelationGraphTests(unittest.TestCase):
    def setUp(self):
        self.events = [
            {"id": 1, "title": "Acme valuation", "markets": [
                market("a", "Will Acme valuation exceed $100B?", neg_group="g1"),
                market("b", "Will Acme valuation exceed $200B?", neg_group="g1"),
                market("c", "Will Acme valuation exceed $300B?", neg_group="g1"),
            ]},
            {"id": 2, "title": "Acme company valuation", "markets": [
                market("d", "Will Acme valuation exceed $400B?", "Specific source rules"),
            ]},
        ]
        self.nodes = graph.flatten_catalog(self.events)

    def test_retrieval_finds_cross_event_neighbor_and_excludes_same_neg_risk(self):
        pairs = graph.retrieve_pairs(self.nodes, min_score=.05, max_posting=20)
        ids = [set(pair["condition_ids"]) for pair in pairs]
        self.assertTrue(any("d" in pair and pair & {"a", "b", "c"} for pair in ids))
        self.assertFalse(any(pair <= {"a", "b", "c"} for pair in ids))

    def test_venue_group_is_only_at_most_one_without_rule_audit(self):
        relations = graph.venue_relations(self.nodes)
        self.assertEqual(len(relations), 1)
        self.assertEqual(relations[0]["relation_type"], "at_most_one")
        self.assertEqual(relations[0]["members"], ["a", "b", "c"])

    def test_validator_requires_exact_evidence_current_hashes_and_two_auditors(self):
        nodes = {node["condition_id"]: node for node in self.nodes}
        signature = {"relation_type": "implies", "antecedent": "d", "consequent": "a"}
        proposal = {
            "proposal_id": "p1", **signature,
            "rules_hashes": {key: nodes[key]["rules_hash"] for key in ("d", "a")},
            "evidence": {"d": ["exceed $400B"], "a": ["exceed $100B"]},
            "audits": [
                {"auditor": "model-one", "decision": "confirm", "relation_signature": signature},
                {"auditor": "model-two", "decision": "confirm", "relation_signature": signature},
            ],
        }
        self.assertEqual(graph.validate_proposal(proposal, nodes), [])
        proposal["evidence"]["a"] = ["invented quote"]
        self.assertIn("missing or non-exact evidence: a", graph.validate_proposal(proposal, nodes))

    def test_prepare_writes_versioned_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            catalog = Path(directory) / "catalog.json"
            output = Path(directory) / "out"
            catalog.write_text(json.dumps(self.events))
            summary = graph.prepare(catalog, output, 8, 3, .05, 20)
            self.assertEqual(summary["node_count"], 4)
            self.assertEqual(len(summary["metadata_snapshot"]), 64)
            self.assertTrue((output / "pair-candidates.jsonl").exists())
            self.assertTrue((output / "venue-relations.json").exists())

    def test_compile_keeps_audited_provenance(self):
        nodes = {node["condition_id"]: node for node in self.nodes}
        signature = {"relation_type": "implies", "antecedent": "d", "consequent": "a"}
        proposal = {
            "proposal_id": "p1", **signature,
            "rules_hashes": {key: nodes[key]["rules_hash"] for key in ("d", "a")},
            "evidence": {"d": ["exceed $400B"], "a": ["exceed $100B"]},
            "audits": [
                {"auditor": "model-one", "decision": "confirm", "relation_signature": signature},
                {"auditor": "model-two", "decision": "confirm", "relation_signature": signature},
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            nodes_path, proposals_path, output = (directory / name for name in
                                                   ("nodes.json", "proposals.jsonl", "graph.json"))
            nodes_path.write_text(json.dumps(self.nodes))
            proposals_path.write_text(json.dumps(proposal) + "\n")
            compiled = graph.compile_graph(nodes_path, proposals_path, None, output)
        self.assertEqual(compiled["accepted_semantic_count"], 1)
        self.assertEqual(compiled["relations"][0]["auditors"], ["model-one", "model-two"])
        self.assertEqual(len(compiled["graph_version"]), 64)

    def test_gamma_fetch_follows_opaque_cursor(self):
        class Response:
            def __init__(self, value):
                self.value = value

            def raise_for_status(self):
                return None

            def json(self):
                return self.value

        class Session:
            def __init__(self):
                self.params = []

            def get(self, _url, params, timeout):
                self.params.append(params)
                if len(self.params) == 1:
                    return Response({"events": [{"id": 1, "markets": [{}]}],
                                     "next_cursor": "opaque-token"})
                return Response({"events": [{"id": 2, "markets": [{}, {}]}]})

        with tempfile.TemporaryDirectory() as directory:
            session = Session()
            metadata = graph.fetch_gamma_catalog(Path(directory) / "events.json", session=session)
        self.assertEqual(metadata["event_count"], 2)
        self.assertEqual(metadata["market_record_count"], 3)
        self.assertEqual(session.params[1]["after_cursor"], "opaque-token")
        self.assertTrue(metadata["complete"])


if __name__ == "__main__":
    unittest.main()
