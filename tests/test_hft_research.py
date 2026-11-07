import unittest
import contextlib
import csv
import io
from pathlib import Path
import tempfile

import hft_research as research


def snapshot():
    return {"event_type": "book", "asset_id": "123", "hash": "initial", "timestamp": "1000",
            "bids": [{"price": "0.40", "size": "10"}],
            "asks": [{"price": "0.60", "size": "20"}]}


class StreamTests(unittest.TestCase):
    def test_source_to_receive_latency_excludes_snapshots_and_records_clock_inversions(self):
        frames = [
            {"received_at_utc": "2026-11-02T00:00:01+00:00", "payload": snapshot()},
            {"received_at_utc": "2026-11-02T00:00:01.100000+00:00", "payload": {
                "event_type": "price_change", "timestamp": "1793577601050",
                "price_changes": [],
            }},
            {"received_at_utc": "2026-11-02T00:00:01.200000+00:00", "payload": {
                "event_type": "price_change", "timestamp": "1793577601210",
                "price_changes": [],
            }},
        ]
        result = research.source_to_receive_latency(frames)
        self.assertEqual(result["count"], 2)
        self.assertAlmostEqual(result["p50"], 20)
        self.assertEqual(result["negative"], 1)

    def test_microprice_and_imbalance_are_size_weighted(self):
        result = research.features(research.sides_from_raw(snapshot()))
        self.assertAlmostEqual(result["midpoint"], .5)
        self.assertAlmostEqual(result["microprice"], 14 / 30)
        self.assertAlmostEqual(result["imbalance"], -1 / 3)
        self.assertFalse(result["crossed"])

    def test_update_during_request_is_not_classified_as_stale_at_request_start(self):
        frames = [{"received_ns": 1, "payload": snapshot()},
                  {"received_ns": 4, "payload": {"event_type": "price_change", "timestamp": "1001", "price_changes": [
                      {"asset_id": "123", "side": "BUY", "price": ".4", "size": "5", "hash": "changed"}]}}]
        rest = [{"sent_ns": 3, "received_ns": 5, "books": [snapshot()]},
                {"sent_ns": 5, "received_ns": 6, "books": [snapshot()]}]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            with contextlib.redirect_stdout(io.StringIO()):
                research.analyze_freshness(path, rest, frames, ["123"], None)
            with (path / "REST_comparisons.csv").open() as handle:
                rows = list(csv.DictReader(handle))
        self.assertEqual(rows[0]["classification"], "matches_latest_WS_at_request_start")
        self.assertEqual(rows[0]["matches_latest_WS_at_response"], "False")
        self.assertEqual(rows[1]["classification"], "matches_only_an_older_observed_WS_state")

    def test_canonical_ignores_decimal_formatting_and_wire_order(self):
        first = snapshot()
        second = snapshot()
        second["bids"] = [{"price": ".4", "size": "10.00"}]
        self.assertEqual(research.canonical(research.sides_from_raw(first)),
                         research.canonical(research.sides_from_raw(second)))

    def test_stream_changes_replace_size_and_zero_removes_level(self):
        frames = [
            {"received_ns": 1, "payload": [snapshot()]},
            {"received_ns": 2, "payload": {"event_type": "price_change", "timestamp": "1001", "price_changes": [
                {"asset_id": "123", "side": "BUY", "price": "0.4", "size": "5", "hash": "changed"}]}},
            {"received_ns": 3, "payload": {"event_type": "price_change", "timestamp": "1002", "price_changes": [
                {"asset_id": "123", "side": "SELL", "price": "0.6", "size": "0", "hash": "removed"}]}}
        ]
        states, events = research.reconstruct(frames, {"123"})
        expected = snapshot()
        expected["bids"][0]["size"] = "5"
        expected["asks"] = []
        self.assertEqual(len(states), 3)
        self.assertEqual(states[-1]["fingerprint"], research.canonical(research.sides_from_raw(expected)))
        self.assertEqual(events["price_change"], 2)

    def test_updates_before_initial_snapshot_are_not_used_as_complete_books(self):
        frames = [{"received_ns": 1, "payload": {"event_type": "price_change", "price_changes": [
            {"asset_id": "123", "side": "BUY", "price": ".4", "size": "5", "hash": "x"}]}}]
        states, _ = research.reconstruct(frames, {"123"})
        self.assertEqual(states, [])


if __name__ == "__main__":
    unittest.main()
