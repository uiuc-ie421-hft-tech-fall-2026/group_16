import sys
from pathlib import Path
import unittest


TOOLS = Path(__file__).parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

import combinatorial_arbitrage as arb  # noqa: E402
import audit_relation_discovery as discovery  # noqa: E402
import replicate_shi_zhai as replication  # noqa: E402


class RelationSystemTests(unittest.TestCase):
    def test_relation_types_compile_to_the_expected_payoff_states(self):
        partition = arb.RelationSystem(("a", "b", "c"))
        partition.exact_one(partition.contracts)
        self.assertEqual(set(partition.states()), {(1, 0, 0), (0, 1, 0), (0, 0, 1)})

        implication = arb.RelationSystem(("high", "low"))
        implication.implication("high", "low")
        self.assertEqual(set(implication.states()), {(0, 0), (0, 1), (1, 1)})

        conjunction = arb.RelationSystem(("c", "a", "b"))
        conjunction.conjunction("c", "a", "b")
        self.assertEqual(set(conjunction.states()), {
            (0, 0, 0), (0, 0, 1), (0, 1, 0), (1, 1, 1)
        })

    def test_invalid_or_impossible_system_is_rejected(self):
        system = arb.RelationSystem(("a",))
        system.add_leq({"a": 1}, 0, "a false")
        system.add_leq({"a": -1}, -1, "a true")
        with self.assertRaisesRegex(ValueError, "no payoff state"):
            system.states()


class QuoteOptimizationTests(unittest.TestCase):
    def test_partition_buy_and_sell_baskets_match_paper_licensed_trades(self):
        system = arb.RelationSystem(("a", "b", "c"))
        system.exact_one(system.contracts)

        buy = {key: arb.Quote(price, price) for key, price in zip(system.contracts, (.20, .36, .35))}
        result = arb.optimize_best_quotes(system, buy)
        self.assertEqual(result.positions, {"a": 1.0, "b": 1.0, "c": 1.0})
        self.assertAlmostEqual(result.guaranteed_profit, .09)

        sell = {key: arb.Quote(price, price) for key, price in zip(system.contracts, (.16, .31, .57))}
        result = arb.optimize_best_quotes(system, sell)
        self.assertEqual(result.positions, {"a": -1.0, "b": -1.0, "c": -1.0})
        self.assertAlmostEqual(result.guaranteed_profit, .04)

    def test_implication_trade_and_l1_distance_agree(self):
        system = arb.RelationSystem(("high", "low"))
        system.implication("high", "low")
        prices = {"high": .9267, "low": .7789}
        quotes = {key: arb.Quote(value, value) for key, value in prices.items()}
        result = arb.optimize_best_quotes(system, quotes)
        self.assertEqual(result.positions, {"high": -1.0, "low": 1.0})
        self.assertAlmostEqual(result.guaranteed_profit, .1478)
        self.assertAlmostEqual(result.guaranteed_profit, arb.coherence_distance(system, prices))

    def test_fees_can_remove_a_gross_partition_arbitrage(self):
        system = arb.RelationSystem(("a", "b", "c"))
        system.exact_one(system.contracts)
        gross = {key: arb.Quote(value, value) for key, value in zip(system.contracts, (.34, .34, .34))}
        self.assertAlmostEqual(arb.optimize_best_quotes(system, gross).guaranteed_profit, .02)
        net = {key: arb.Quote(value, value, fee_rate=.05)
               for key, value in zip(system.contracts, (.34, .34, .34))}
        self.assertEqual(arb.optimize_best_quotes(system, net).guaranteed_profit, 0)

    def test_fed_fee_and_maximum_rebate_sensitivities(self):
        system = arb.RelationSystem(("no_change", "down_25", "up_25", "up_50", "down_50"))
        system.exact_one(system.contracts)
        bids = (.38, .004, .62, .008, .001)
        positions = {contract: -1 for contract in system.contracts}
        ordinary = {contract: arb.Quote(bid, bid, fee_rate=.05)
                    for contract, bid in zip(system.contracts, bids)}
        maximum_rebate = {contract: arb.Quote(bid, bid, fee_rate=.025)
                           for contract, bid in zip(system.contracts, bids)}
        self.assertAlmostEqual(
            arb.evaluate_portfolio(system, positions, ordinary).guaranteed_profit,
            -.01120595,
        )
        self.assertAlmostEqual(
            arb.evaluate_portfolio(system, positions, maximum_rebate).guaranteed_profit,
            .000897025,
        )

    def test_mutual_exclusion_does_not_assume_exhaustiveness(self):
        system = arb.RelationSystem(("a", "b"))
        system.at_most_one(system.contracts)
        result = arb.optimize_best_quotes(system, {
            "a": arb.Quote(.55, .60), "b": arb.Quote(.55, .60)
        })
        self.assertEqual(result.positions, {"a": -1.0, "b": -1.0})
        self.assertAlmostEqual(result.guaranteed_profit, .10)


class DepthOptimizationTests(unittest.TestCase):
    def test_full_depth_stops_when_the_next_level_is_unprofitable(self):
        system = arb.RelationSystem(("a", "b"))
        system.exact_one(system.contracts)
        books = {
            "a": arb.DepthBook(bids=(), asks=(arb.Level(.40, 5), arb.Level(.55, 20))),
            "b": arb.DepthBook(bids=(), asks=(arb.Level(.50, 8), arb.Level(.60, 20))),
        }
        result = arb.optimize_depth(system, books, directions={"a": 1, "b": 1})
        self.assertEqual(result.positions, {"a": 5.0, "b": 5.0})
        self.assertAlmostEqual(result.guaranteed_profit, .50)

    def test_direction_restriction_preserves_opening_trade_signs(self):
        system = arb.RelationSystem(("high", "low"))
        system.implication("high", "low")
        books = {
            "high": arb.DepthBook(bids=(arb.Level(.90, 3),), asks=(arb.Level(.95, 3),)),
            "low": arb.DepthBook(bids=(arb.Level(.70, 3),), asks=(arb.Level(.80, 3),)),
        }
        result = arb.optimize_depth(system, books, directions={"high": -1, "low": 1})
        self.assertEqual(result.positions, {"high": -3.0, "low": 3.0})
        self.assertAlmostEqual(result.guaranteed_profit, .30)

    def test_zero_direction_disables_a_leg(self):
        system = arb.RelationSystem(("a", "b"))
        system.exact_one(system.contracts)
        books = {
            "a": arb.DepthBook(bids=(), asks=(arb.Level(.40, 5),)),
            "b": arb.DepthBook(bids=(), asks=(arb.Level(.40, 5),)),
        }
        unrestricted = arb.optimize_depth(system, books)
        self.assertAlmostEqual(unrestricted.guaranteed_profit, 1.0)
        restricted = arb.optimize_depth(system, books, directions={"a": 1, "b": 0})
        self.assertEqual(restricted.positions, {"a": 0.0, "b": 0.0})
        self.assertEqual(restricted.guaranteed_profit, 0)


class ReplicationGraphTests(unittest.TestCase):
    def test_conservative_midterm_graph_does_not_promote_hypothesis_to_fact(self):
        conservative = set(replication.conservative_midterm_system().states())
        hypothesis = set(replication.conjunction_midterm_system().states())
        # dem_house=0, rep_senate=1, rep_sweep=0 remains possible unless
        # non-Democratic House is independently certified as Republican House.
        self.assertIn((0, 1, 0), conservative)
        self.assertNotIn((0, 1, 0), hypothesis)
        self.assertTrue(hypothesis < conservative)

    def test_live_frame_updates_are_applied_as_absolute_sizes(self):
        asset = replication.LIVE_GRAPH["dem_house"]["yes_asset_id"]
        books = {}
        touched, _ = replication._apply_live_payload({
            "event_type": "book", "asset_id": asset, "timestamp": "1",
            "bids": [{"price": ".4", "size": "10"}],
            "asks": [{"price": ".6", "size": "8"}],
        }, books, {asset})
        self.assertTrue(touched)
        replication._apply_live_payload({
            "event_type": "price_change", "timestamp": "2", "price_changes": [
                {"asset_id": asset, "side": "BUY", "price": ".4", "size": "3"},
                {"asset_id": asset, "side": "SELL", "price": ".6", "size": "0"},
            ],
        }, books, {asset})
        self.assertEqual(books[asset]["bids"], {replication.Decimal(".4"): replication.Decimal("3")})
        self.assertEqual(books[asset]["asks"], {})


class DiscoveryAuditTests(unittest.TestCase):
    def test_only_complete_standard_negative_risk_groups_are_certified(self):
        market = {
            "conditionId": "condition-a", "questionID": "question-a",
            "outcomes": '["Yes", "No"]', "negRisk": True,
            "negRiskMarketID": "group", "negRiskOther": False,
        }
        event = {
            "id": "event", "title": "Complete group", "negRisk": True,
            "negRiskAugmented": False, "negRiskMarketID": "group",
            "markets": [market, {**market, "conditionId": "condition-b",
                                  "questionID": "question-b"}],
        }
        self.assertEqual(discovery.audit_catalog([event])["certified_group_count"], 1)
        augmented = {**event, "negRiskAugmented": True}
        accepted, reasons = discovery.certify_standard_neg_risk(augmented)
        self.assertFalse(accepted)
        self.assertIn("augmented negative-risk membership can change", reasons)

    def test_vike_replay_readiness_requires_every_book_and_common_overlap(self):
        base = {
            "event_id": "1", "title": "Group", "neg_risk": True,
            "neg_risk_augmented": False, "event_market_count": 3,
            "recorded_market_count": 3, "recorded_token_count": 6,
            "common_overlap_ms": 100,
        }
        result = discovery.audit_vike_probes([base, {**base, "event_id": "2",
                                                      "recorded_token_count": 5}])
        self.assertEqual(result["standard_negative_risk_group_count"], 2)
        self.assertEqual(result["replay_ready_exact_one_group_count"], 1)


if __name__ == "__main__":
    unittest.main()
