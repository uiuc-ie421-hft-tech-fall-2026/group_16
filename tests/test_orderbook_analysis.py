from decimal import Decimal
import importlib.util
from pathlib import Path
import unittest


MODULE = Path(__file__).parents[1] / "tools" / "orderbook-analysis" / "reconstruction.py"
SPEC = importlib.util.spec_from_file_location("orderbook_reconstruction", MODULE)
reconstruction = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
import sys
sys.modules[SPEC.name] = reconstruction
SPEC.loader.exec_module(reconstruction)


def row(event_type, **fields):
    return {
        "token_id": "token-a", "event_type": event_type, "is_snapshot": 0,
        "side": "none", "price": Decimal("0"), "size": Decimal("0"),
        "bids": "", "asks": "", "seq": 0, "status": "", **fields,
    }


class ReconstructionTests(unittest.TestCase):
    def test_snapshot_update_delete_and_gap_recovery(self):
        book = reconstruction.L2Book("token-a")
        book.apply(row("book", is_snapshot=1, seq=1,
                       bids='[["0.40","10"],["0.39","5"]]',
                       asks='[["0.60","8"]]'))
        self.assertTrue(book.trusted)
        result = book.apply(row("price_change", side="buy", price=Decimal("0.40"),
                                size=Decimal("12"), seq=2))
        self.assertEqual(result.action, "modification")
        result = book.apply(row("price_change", side="buy", price=Decimal("0.39"),
                                size=Decimal("0"), seq=3))
        self.assertEqual(result.action, "deletion")
        self.assertNotIn(Decimal("0.39"), book.bids)
        book.apply(row("status", status="gap_start"))
        self.assertFalse(book.trusted)
        book.apply(row("price_change", side="sell", price=Decimal("0.61"), size=Decimal("4")))
        self.assertFalse(book.trusted)
        result = book.apply(row("book", is_snapshot=1, seq=5,
                                bids='[["0.40","12"]]', asks='[["0.60","8"]]'))
        self.assertFalse(result.comparison.trusted_before)
        self.assertTrue(book.trusted)

    def test_snapshot_replaces_both_sides_and_compares_exactly(self):
        book = reconstruction.L2Book("token-a")
        first = row("book", is_snapshot=1, bids='[[0.4,10]]', asks='[[0.6,8]]')
        book.apply(first)
        comparison = book.apply(first).comparison
        self.assertTrue(comparison.exact)
        book.apply(row("book", is_snapshot=1, bids='[[0.41,1]]', asks='[]'))
        self.assertEqual(book.bids, {Decimal("0.41"): Decimal("1")})
        self.assertEqual(book.asks, {})

    def test_absolute_sizes_are_not_deltas(self):
        book = reconstruction.L2Book("token-a")
        book.apply(row("book", is_snapshot=1, bids='[[0.4,10]]', asks='[]'))
        book.apply(row("price_change", side="buy", price=Decimal("0.4"), size=Decimal("3")))
        self.assertEqual(book.bids[Decimal("0.4")], Decimal("3"))

    def test_out_of_order_rows_are_applied_in_supplied_order(self):
        book = reconstruction.L2Book("token-a")
        book.apply(row("book", is_snapshot=1, seq=10, bids='[]', asks='[]'))
        book.apply(row("price_change", side="buy", price=Decimal("0.4"),
                       size=Decimal("1"), seq=9))
        self.assertEqual(book.last_seq, 9)

    def test_json_float_noise_is_normalized_to_tick_and_size_grids(self):
        book = reconstruction.L2Book("token-a")
        book.apply(row("book", is_snapshot=1, tick_size=Decimal("0.01"),
                       bids='[[0.47000000000000003,10.000000000000002]]', asks='[]'))
        self.assertEqual(book.bids, {Decimal("0.47"): Decimal("10.000000")})
        result = book.apply(row("price_change", side="buy", tick_size=Decimal("0.01"),
                                price=Decimal("0.4700"), size=Decimal("10.000000")))
        self.assertEqual(result.action, "noop")


if __name__ == "__main__":
    unittest.main()
