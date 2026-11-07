import sys
from pathlib import Path
import unittest


TOOLS = Path(__file__).parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

import vike_other_event_probe as event_probe  # noqa: E402
import vike_partition_scan as partition_scan  # noqa: E402


def stats(total, first=1000, last=5000):
    return {"total_events": total, "first_ms": first, "last_ms": last}


def binary_market(condition, label, yes_stats, no_stats):
    return {
        "condition_id": condition,
        "question": label,
        "group_item_title": label,
        "sports_market_type": None,
        "outcome_tokens": [
            {"outcome": "Yes", "token_id": f"{condition}-yes", "stats": yes_stats},
            {"outcome": "No", "token_id": f"{condition}-no", "stats": no_stats},
        ],
    }


class EventProbeTests(unittest.TestCase):
    def test_json_list_accepts_gamma_strings_and_lists(self):
        self.assertEqual(event_probe.json_list('["Yes", "No"]'), ["Yes", "No"])
        self.assertEqual(event_probe.json_list(["Yes", "No"]), ["Yes", "No"])
        self.assertEqual(event_probe.json_list(None), [])

    def test_event_summary_counts_recorded_books_and_common_overlap(self):
        markets = [
            binary_market("a", "A", stats(8, 1000, 9000), stats(7, 2000, 8000)),
            binary_market("b", "B", stats(6, 3000, 7000), stats(0, 4000, 6000)),
        ]
        summary = event_probe.summarize_event(
            {"id": 42, "title": "Synthetic", "markets": [{}, {}]}, markets
        )
        self.assertEqual(summary["recorded_market_count"], 2)
        self.assertEqual(summary["recorded_token_count"], 3)
        self.assertEqual(summary["total_recorded_events"], 21)
        self.assertEqual(summary["common_overlap_ms"], 4000)


class PartitionEvaluationTests(unittest.TestCase):
    def test_exact_one_partition_costs_depth_and_freshness(self):
        markets = [
            binary_market("a", "A", stats(1), stats(1)),
            binary_market("b", "B", stats(1), stats(1)),
        ]
        books = {
            "a-yes": self.book(0.40, 20, 9950),
            "a-no": self.book(0.55, 15, 9950),
            "b-yes": self.book(0.50, 10, 9960),
            "b-no": self.book(0.40, 12, 9960),
        }
        result = partition_scan.evaluate(markets, books, 10_000, 1000)
        self.assertTrue(result["valid"])
        self.assertAlmostEqual(result["yes_gross_edge"], 0.10)
        self.assertAlmostEqual(result["no_gross_edge"], 0.05)
        self.assertEqual(result["yes_max_shares"], 10)
        self.assertEqual(result["no_max_shares"], 12)

    def test_stale_leg_invalidates_observation(self):
        markets = [binary_market("a", "A", stats(1), stats(1))]
        books = {
            "a-yes": self.book(0.40, 20, 8000),
            "a-no": self.book(0.55, 15, 9950),
        }
        self.assertFalse(partition_scan.evaluate(markets, books, 10_000, 1000)["valid"])

    @staticmethod
    def book(ask, size, as_of):
        return {
            "available": True,
            "as_of_ts": as_of,
            "age_ms": 10_000 - as_of,
            "best_ask": ask,
            "ask_size": size,
        }


if __name__ == "__main__":
    unittest.main()
