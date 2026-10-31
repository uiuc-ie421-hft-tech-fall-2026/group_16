import contextlib
import csv
import importlib
import io
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

import requests

app = importlib.import_module("try")


def raw_book(asset="123", bids=None, asks=None):
    return {
        "asset_id": asset, "timestamp": "1793304000000", "tick_size": "0.01",
        "bids": bids if bids is not None else [
            {"price": "0.10", "size": "100"}, {"price": "0.40", "size": "0.1"},
            {"price": "0.40", "size": "0.2"}],
        "asks": asks if asks is not None else [
            {"price": "0.90", "size": "25"}, {"price": "0.50", "size": "2"}],
    }


def market(asset="123"):
    return {"question": "Example?", "version": "v1", "enableOrderBook": True,
            "acceptingOrders": True, "clobTokenIds": f'["{asset}", "456"]',
            "outcomes": '["Yes", "No"]'}


class OrderBookTests(unittest.TestCase):
    def test_best_quotes_and_exact_aggregation(self):
        book = app.parse_book(raw_book(), "Yes", "123")
        self.assertEqual(book.bids[0], app.Level(Decimal("0.40"), Decimal("0.3")))
        self.assertEqual(book.asks[0].price, Decimal("0.50"))
        self.assertEqual(book.spread, Decimal("0.10"))

    def test_v2_prefers_position_ids_even_when_legacy_ids_present(self):
        data = market()
        data.update(version="v2", positionIds=["789", "987"])
        self.assertEqual(app.outcome_ids(data), [("Yes", "789"), ("No", "987")])

    def test_rejects_unknown_version_mismatched_and_invalid_ids(self):
        for fields in ({"version": "v3"}, {"version": None},
                       {"outcomes": '["Yes"]'}, {"clobTokenIds": '["bad", "456"]'}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                app.outcome_ids(dict(market(), **fields))
        with self.assertRaises(ValueError):
            app.parse_book(raw_book("456"), "Yes", "123")

    def test_invalid_sizes_and_prices_do_not_produce_misleading_charts(self):
        for price, size in (("NaN", "1"), ("0.5", "Infinity"), ("1.1", "1"), ("0.5", "-1")):
            with self.subTest(price=price, size=size), self.assertRaises(ValueError):
                app.parse_levels([{"price": price, "size": size}])
        self.assertEqual(app.parse_levels([{"price": "0.5", "size": "0"}]), [])

    def test_discovery_skips_missing_books_and_fetches_both_outcomes(self):
        response = requests.Response()
        response.status_code = 404
        missing = requests.HTTPError(response=response)
        with patch.object(app, "market_candidates", return_value=iter([market("999"), market()])), \
             patch.object(app, "get_json", side_effect=[missing, raw_book(), raw_book("456")]) as get:
            question, books = app.fetch_books(Mock())
        self.assertEqual(question, "Example?")
        self.assertEqual([book.outcome for book in books], ["Yes", "No"])
        self.assertEqual([call.kwargs["token_id"] for call in get.call_args_list], ["999", "123", "456"])

    def test_server_errors_are_not_hidden_as_missing_books(self):
        response = requests.Response()
        response.status_code = 500
        with patch.object(app, "market_candidates", return_value=iter([market()])), \
             patch.object(app, "get_json", side_effect=requests.HTTPError(response=response)), \
             self.assertRaises(requests.HTTPError):
            app.fetch_books(Mock())

    def test_slug_and_outcome_selection(self):
        with patch.object(app, "get_json", side_effect=[market(), raw_book("456")]) as get:
            _, books = app.fetch_books(Mock(), slug="example", outcome="no")
        self.assertEqual([book.outcome for book in books], ["No"])
        self.assertEqual(get.call_args_list[0].args[1], f"{app.GAMMA}/markets/slug/example")

    def test_terminal_display_limit_does_not_truncate_csv(self):
        bids = [{"price": str(Decimal(i) / 1000), "size": "0.1"} for i in range(1, 201)]
        book = app.parse_book(raw_book(bids=bids, asks=[]), "Yes", "123")
        with contextlib.redirect_stdout(io.StringIO()):
            app.print_book(book, 3)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "book.csv"
            app.save_csv([book], path)
            with path.open(newline="") as handle:
                rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 200)
        self.assertEqual(rows[0]["price"], "0.2")
        self.assertEqual(Decimal(rows[-1]["cumulative_shares"]), Decimal("20"))
        self.assertEqual(Decimal(rows[-1]["cumulative_notional_pusd"]), Decimal("2.01"))

    def test_render_keeps_full_depth_and_handles_empty_and_one_sided_books(self):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        book = app.parse_book(raw_book(), "Yes", "123")
        empty = app.parse_book(raw_book(bids=[], asks=[]), "Empty", "123")
        one_sided = app.parse_book(raw_book(asks=[]), "Bids only", "123")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "book.png"
            with patch.object(plt, "close"):
                app.plot_books("Example?", [book, empty, one_sided], path, levels=1)
                figure = plt.gcf()
            self.assertGreater(path.stat().st_size, 1000)
            full_depth = figure.axes[0].lines[0]
            self.assertEqual(list(full_depth.get_xdata()), [40.0, 40.0, 10.0])
            self.assertEqual(list(full_depth.get_ydata()), [0, 0.3, 100.3])
            self.assertEqual(len(figure.axes[1].patches), 3)  # Two bars and spread shading.
            plt.close(figure)


if __name__ == "__main__":
    unittest.main()
