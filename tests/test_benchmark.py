import asyncio
import importlib
import io
from decimal import Decimal
import time
import unittest

import httpx

benchmark = importlib.import_module("benchmark_orderbook")


def payload(asset="123", levels=200):
    return {"asset_id": asset, "hash": "example", "timestamp": "1793322252678",
            "bids": [{"price": str(Decimal(i) / 1000), "size": "10"} for i in range(1, levels + 1)],
            "asks": [{"price": "0.7", "size": "20"}]}


class ValidationTests(unittest.TestCase):
    def test_published_budget_requires_explicit_probe(self):
        self.assertEqual(benchmark.batch_budget().limit, 50)
        self.assertEqual(benchmark.batch_budget(probe_published=True).limit, 500)

    def test_extracts_actual_server_limit_from_429_body(self):
        self.assertEqual(benchmark.reported_request_limit(
            '{"error":"rate limit set at 50 requests every 10 seconds, use the market channel"}'),
            {"requests": 50, "window_seconds": 10})
        self.assertIsNone(benchmark.reported_request_limit("unrelated failure"))

    def test_batch_response_can_be_reordered(self):
        books = benchmark.validate_batch([payload("456"), payload("123")], ["123", "456"])
        self.assertEqual([book.raw["asset_id"] for book, _ in books], ["123", "456"])

    def test_batch_rejects_missing_duplicate_unexpected_or_malformed_books(self):
        for response in ([payload("123")], [payload("123"), payload("123")],
                         [payload("123"), payload("789")], [payload("123"), None]):
            with self.subTest(response=response), self.assertRaises(ValueError):
                benchmark.validate_batch(response, ["123", "456"])

    def test_validates_levels_beyond_first_hundred(self):
        raw = payload()
        book, _ = benchmark.validate_payload(raw, "123")
        self.assertEqual(len(book.bids), 200)
        raw["bids"][-1]["size"] = "-1"
        with self.assertRaises(ValueError):
            benchmark.validate_payload(raw, "123")


class AsyncBenchmarkTests(unittest.IsolatedAsyncioTestCase):
    async def test_configured_backlog_limit_stops_before_queuing_more_requests(self):
        calls = []

        async def handle(request):
            calls.append(request)
            await asyncio.sleep(.08)
            return httpx.Response(200, json=payload("123"))

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            summary, _ = await benchmark.run_stage(
                client, ["123"], 100, .12, benchmark.RequestBudget(), io.StringIO(), {}, max_in_flight=1)
        self.assertEqual(len(calls), 1)
        self.assertIn("Reached 1 outstanding", summary["stop_reason"])
        self.assertEqual(summary["http_statuses"], {"200": 1})

    async def test_batch_fetches_and_archives_all_ten_full_books(self):
        import json
        assets = [str(index) for index in range(10)]

        def handle(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.url.path, "/books")
            self.assertEqual(json.loads(request.content), [{"token_id": asset} for asset in assets])
            return httpx.Response(200, json=[payload(asset) for asset in reversed(assets)])

        archive = io.StringIO()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            summary, rows = await benchmark.run_stage(
                client, assets, 10, 0.12, benchmark.RequestBudget(limit=500), archive, {}, batch=True)
        self.assertIsNone(summary["stop_reason"])
        self.assertEqual(summary["valid_full_books"], summary["issued"] * 10)
        self.assertEqual(len(summary["per_asset"]), 10)
        self.assertTrue(all(len(row["book_measurements"]) == 10 for row in rows))
        self.assertTrue(all(len(json.loads(line)["books"]) == 10 for line in archive.getvalue().splitlines()))

    async def test_partial_batch_is_not_counted_as_success(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=[payload("123")]))) as client:
            summary, _ = await benchmark.run_stage(
                client, ["123", "456"], 10, 0.12, benchmark.RequestBudget(limit=500), io.StringIO(), {}, batch=True)
        self.assertEqual(summary["valid_full_books"], 0)
        self.assertEqual(summary["valid_responses"], 0)
        self.assertIn("exactly one book", summary["stop_reason"])

    async def test_budget_holds_requests_until_rolling_window_expires(self):
        budget = benchmark.RequestBudget(limit=2, window=0.03)
        await budget.acquire()
        await budget.acquire()
        started = time.monotonic()
        await budget.acquire()
        self.assertGreaterEqual(time.monotonic() - started, 0.025)
        self.assertLessEqual(len(budget.starts), 2)

    async def test_http_429_stops_stage_without_retry(self):
        calls = []

        def handle(request):
            calls.append(request)
            return httpx.Response(429, headers={"Retry-After": "10", "Server": "test-edge"}, text="rate limited")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            summary, rows = await benchmark.run_stage(
                client, ["123"], 10, 0.3, benchmark.RequestBudget(), io.StringIO(), {})
        self.assertEqual(len(calls), 1)
        self.assertEqual(summary["http_statuses"], {"429": 1})
        self.assertEqual(summary["valid_full_books"], 0)
        self.assertIsNotNone(summary["stop_reason"])
        self.assertEqual(rows[0]["retry_after"], "10")
        self.assertEqual(rows[0]["server"], "test-edge")
        self.assertEqual(rows[0]["error_body_excerpt"], "rate limited")

    async def test_retains_full_books_and_alternates_assets(self):
        async def handle(request):
            await asyncio.sleep(0.001)
            return httpx.Response(200, json=payload(request.url.params["token_id"]))

        archive = io.StringIO()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            summary, rows = await benchmark.run_stage(
                client, ["123", "456"], 20, 0.16, benchmark.RequestBudget(), archive, {})
        self.assertGreaterEqual(len(rows), 2)
        self.assertEqual(summary["valid_full_books"], summary["issued"])
        self.assertIsNone(summary["stop_reason"])
        self.assertTrue(all(row["bids"] == 200 and row["asks"] == 1 for row in rows))
        self.assertEqual({row["asset_id"] for row in rows}, {"123", "456"})
        self.assertEqual(len(archive.getvalue().splitlines()), len(rows))

    async def test_identical_hash_with_changed_contents_is_rejected(self):
        raw = payload()
        _, signature = benchmark.validate_payload(raw, "123")
        raw["bids"][0]["size"] = "999"
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=raw))) as client:
            summary, _ = await benchmark.run_stage(
                client, ["123"], 10, 0.2, benchmark.RequestBudget(), io.StringIO(),
                {("123", "example"): signature})
        self.assertEqual(summary["valid_full_books"], 0)
        self.assertIn("different price-level contents", summary["stop_reason"])


if __name__ == "__main__":
    unittest.main()
