import asyncio
import io
import json
from pathlib import Path
import tempfile
import unittest

import httpx

import batch_sweep as sweep
import benchmark_orderbook as bench
from test_benchmark import payload


class SweepTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_book_replaced_with_valid_distinct_candidate(self):
        class Args:
            pass
        args = Args()
        args.resume = False
        with tempfile.TemporaryDirectory() as directory:
            args.output = Path(directory)
            records = [{"asset_id": str(i), "question": str(i)} for i in [123, 456, 789]]
            runner = sweep.Sweep(args, records)
            runner.used.add("123")
            selected = [records[0]]

            def reply(request):
                asset = json.loads(request.content)[0]["token_id"]
                return httpx.Response(200, json=[] if asset == "456" else [payload(asset)])

            async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
                await runner.repair(client, selected, {"123"})
            self.assertEqual(selected[0]["asset_id"], "789")
            self.assertEqual(runner.retired, {"123", "456"})
            self.assertEqual(runner.audit[-1]["old"]["asset_id"], "123")

    async def test_full_ready_latency_and_metrics_recorded(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=[payload("123")]))) as client:
            summary, rows = await bench.run_stage(client, ["123"], 20, .12,
                bench.RequestBudget(), io.StringIO(), {}, batch=True)
        sweep.stage_metrics(summary, rows, .01, [1, 2, 3])
        self.assertTrue(sweep.achieved(summary))
        self.assertGreaterEqual(summary["ready_p95_ms"], summary["p95_ms"])
        self.assertEqual(summary["complete_fraction"], 1)
        self.assertEqual(summary["changed_content_observations"], 0)
        self.assertEqual(summary["mean_levels_per_book"], 201)
        self.assertGreater(summary["arrival_gap_p95_ms"], 0)

    async def test_incomplete_json_is_repairable_but_not_rate_error(self):
        self.assertEqual(sweep.missing_assets([
            {"missing_asset_ids": '["123"]'}, {"missing_asset_ids": '["456","123"]'}]), {"123", "456"})
        self.assertFalse(sweep.achieved({"stop_reason": "HTTP 429", "issued": 1, "valid_responses": 0}))
        self.assertFalse(sweep.achieved({"stop_reason": None, "issued": 10,
            "valid_responses": 10, "actual_issue_rps": 6, "target_rps": 10}))


if __name__ == "__main__":
    unittest.main()
