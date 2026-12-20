"""Offline microstructure and data-contract checks for the historical depth replay."""

from collections import Counter
from decimal import Decimal as D
import json
from pathlib import Path
import unittest

import numpy as np

from tools.signal_lab.depth import (
    BINS,
    COLUMNS,
    GAP,
    LEFT,
    MS,
    RIGHT,
    Sample,
    check_replay,
    depth_bins,
    frames,
    observed_moves,
    replay,
    spot_rows,
)
from tools.speed_bump.tape import Market, Trade, trades


T = 10_000_000
M = Market("test", T, T + 300_000_000, None)
BUNDLE = Path(__file__).resolve().parents[1] / "reports/btc-lead-lag/evidence/depth.json"


def book(ts, bid=0.49, ask=0.51, bid_size=3, ask_size=4):
    return {
        "event_type": "book",
        "timestamp": ts,
        "local_timestamp": ts + 5_000,
        "bid_prices": [bid] if bid is not None else [],
        "bid_sizes": [bid_size] if bid is not None else [],
        "ask_prices": [ask] if ask is not None else [],
        "ask_sizes": [ask_size] if ask is not None else [],
    }


def change(ts, price, qty, bid, ask, side="BUY", delta_us=5_000):
    return {
        "event_type": "price_change",
        "timestamp": ts,
        "local_timestamp": ts + delta_us,
        "pc_price": price,
        "pc_size": qty,
        "pc_side": side,
        "best_bid": bid,
        "best_ask": ask,
    }


class DepthReplayTests(unittest.TestCase):
    def test_exact_tick_and_fractional_bins(self):
        levels = {
            D(".499"): D("1.234567"),
            D(".490"): D("0.000001"),
            D(".489"): D("3.5"),
            D(".400"): D("4"),
            D(".399"): D("300"),
        }
        self.assertEqual(depth_bins(levels, D(".499"), 1), [1.234568, 3.5, *([0] * 7), 4])
        asks = {D("1") - p: q for p, q in levels.items()}
        self.assertEqual(depth_bins(asks, D(".501"), -1), [1.234568, 3.5, *([0] * 7), 4])
        self.assertIsNone(depth_bins({}, None, 1))
        with self.assertRaises(ValueError):
            depth_bins(levels, D(".490"), 1)

    def test_tied_rows_use_receipt_order_and_absolute_size(self):
        rows = [
            book(T),
            change(T + 5 * MS, 0.50, 11, 0.50, 0.51, delta_us=300),
            change(T + 5 * MS, 0.50, 7, 0.50, 0.51, delta_us=100),
        ]
        views, zoom, audit, _ = replay(M, rows, [T - 1, T + 4999, T + 5000], T + 5100)
        self.assertIsNone(views[0])
        self.assertEqual((views[1].bid, views[2].bid), (49, 50))
        self.assertEqual(views[2].bids[:2], [11, 3])
        self.assertEqual(zoom[-1][3], 200)
        self.assertEqual(audit["tied_groups"], 1)
        self.assertEqual(audit["checked_depth_groups"], 2)
        with self.assertRaises(ValueError):
            views[2].at(T + 4999)

    def test_boundary_empty_side_and_crossed_are_never_midpoints(self):
        rows = [book(T), change(T + MS, 0.51, 0, 0.49, 1, "SELL"), book(T + 2 * MS, 0.51, 0.51)]
        views, _, audit, _ = replay(M, rows, [T, T + MS, T + 2 * MS], T + 2 * MS)
        self.assertEqual([x.status for x in views], ["ok", "bid_only", "crossed"])
        self.assertIsNone(views[1].asks)
        self.assertIsNone(views[2].bids)
        self.assertEqual(audit["boundary_groups"], 1)
        self.assertEqual(audit["groups_mismatch"], 0)

    def test_stale_and_mismatch_suppress_depth_until_snapshot(self):
        moments = [
            T,
            T + GAP,
            T + GAP + MS,
            T + GAP + 2 * MS,
            T + GAP + 3 * MS,
            T + GAP + 4 * MS,
            T + GAP + 5 * MS,
        ]
        rows = [
            book(T),
            change(moments[2], 0.50, 3, 0.50, 0.51),
            book(moments[3]),
            change(moments[4], 0.50, 2, 0.49, 0.51),
            change(moments[5], 0.50, 1, 0.50, 0.51),
            book(moments[6]),
        ]
        views, _, counts, _ = replay(M, rows, moments, moments[3])
        self.assertEqual(
            [s.status for s in views], ["ok", "stale", "untrusted", "ok", "mismatch", "untrusted", "ok"]
        )
        self.assertTrue(all(views[i].bids is None for i in (1, 2, 4, 5)))
        self.assertEqual(counts["groups_mismatch"], 1)
        self.assertEqual(counts["gaps_over_2s"], 1)

    def test_independent_reconstruction_detects_corrupted_quantity(self):
        good = Sample(T, T + 5000, 49, 51, 1, [3] + [0] * 9, [4] + [0] * 9, "ok")
        rows = [book(T)]
        self.assertEqual(check_replay(M, rows, {T: good})["checked_depth_groups"], 1)
        wrong = Sample(T, T + 5000, 49, 51, 1, [3] + [0] * 9, [5] + [0] * 9, "ok")
        with self.assertRaisesRegex(ValueError, "Independent depth"):
            check_replay(M, rows, {T: wrong})

    def test_snapshot_updates_prior_levels_without_rewriting_history(self):
        rows = [book(T), book(T + MS, bid_size=6), book(T + 2 * MS, bid=0.48)]
        views, _, audit, _ = replay(M, rows, [T, T + MS, T + 2 * MS], T + MS)
        self.assertEqual([s.bids[0] for s in views], [3, 6, 3])
        self.assertEqual(
            [
                audit[k]
                for k in (
                    "snapshot_comparisons",
                    "snapshot_level_changes",
                    "snapshot_near_changes",
                    "snapshot_best_changes",
                )
            ],
            [2, 2, 2, 1],
        )

    def test_frame_print_totals_and_asof_spot_ties(self):
        p = trades(
            M,
            [
                {
                    "timestamp": T + ms * MS,
                    "local_timestamp": T + ms * MS + 5,
                    "price": 0.30,
                    "size": n,
                    "side": "BUY",
                    "outcome": "no",
                }
                for ms, n in [(-1, 1), (0, 2), (250, 3), (250, 4), (251, 5), (300000, 1)]
            ],
        )
        self.assertEqual(p[0], Trade(T, T + 5, D(".70"), D(2), -1))
        source = (
            np.array([T + MS, T + 250 * MS, T + 250 * MS]),
            np.array([20.0, 21.0, 22.0]),
            None,
            None,
        )
        result = frames(M, [T, T + 250 * MS, T + 500 * MS, T + 3_000_000], [None] * 4, source, p)
        self.assertEqual([f[3] for f in result], [None, 22, 22, None])
        self.assertEqual([f[7:9] for f in result], [[1, 2], [2, 7], [1, 5], [0, 0]])

    def test_zoom_predecessor_and_end_included(self):
        source = (
            np.array([T + i for i in (LEFT - 2, LEFT - 1, LEFT, RIGHT, RIGHT + 1)]),
            np.arange(5) + 30.0,
            np.arange(5),
            np.ones(5),
        )
        z = spot_rows(source, T)
        self.assertEqual([r[0] for r in z], [LEFT - 1, LEFT, RIGHT])

    def test_first_tick_uses_strict_baseline_and_stops_on_invalid(self):
        def q(t, bid, ask, status="ok"):
            return [t * MS, bid, ask, 0, 1, [], [], status]

        rows = [q(-5, 48, 50), q(0, 49, 51), q(11, 47, 49)]
        self.assertEqual(observed_moves(rows, -1), (49, 11, 0))
        rows.insert(2, q(10, None, 51, "ask_only"))
        self.assertEqual(observed_moves(rows, -1), (49, None, 0))


class PublishedDepthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = json.loads(BUNDLE.read_text())

    def test_schema_and_case_coverage(self):
        self.assertEqual(self.bundle["columns"], COLUMNS)
        markets = self.bundle["markets"]
        self.assertEqual([m["status_250ms"] for m in markets], ["hit", "hit", "miss", "unknown"])
        self.assertEqual([m["response_ms"] for m in markets], [72, 123, 266, None])
        self.assertEqual(markets[2]["first_contrary_ms"], 28)
        self.assertEqual(markets[0]["audit"]["last_quote_group_relative_us"], -1000)
        self.assertEqual(markets[0]["audit"]["last_top5_state_relative_us"], -6000)
        self.assertEqual(markets[0]["first_print_ms"], 200)
        self.assertEqual(markets[0]["first_any_print_ms"], 80)

    def test_frame_and_event_invariants(self):
        for m in self.bundle["markets"]:
            with self.subTest(market=m["slug"]):
                self.assertEqual([r[0] for r in m["frames"]], [*range(0, 300_000, 250), 299_999])
                self.assertEqual(sum(r[7] for r in m["frames"]), m["print_count"])
                self.assertAlmostEqual(sum(r[8] for r in m["frames"]), m["print_shares"], places=6)
                self.assertEqual(Counter(r[-1] for r in m["frames"]), m["audit"]["frame_status"])
                self.assertTrue(m["audit"]["event_table_match"])
                self.assertEqual(m["audit"]["groups_mismatch"], 0)
                for row in m["frames"]:
                    self.assertEqual(len(row), len(COLUMNS["frames"]))
                    if row[-1] == "ok":
                        self.assertLess(row[1], row[2])
                    for price, bins in ((row[1], row[4]), (row[2], row[5])):
                        self.assertEqual(price is None, bins is None)
                        if bins is not None:
                            self.assertEqual(len(bins), BINS)
                            self.assertGreater(bins[0], 0)
                            self.assertGreaterEqual(min(bins), 0)
                    self.assertEqual(row[3] is None, row[10] is None or row[10] > GAP)
                for key, rows in m["zoom"].items():
                    times = [r[0] for r in rows]
                    self.assertEqual(times, sorted(times))
                    if key != "prints":
                        self.assertLess(times[0], LEFT)
                        self.assertGreaterEqual(times[1], LEFT)
                    self.assertTrue(all(t <= RIGHT for t in times))
                    self.assertTrue(all(len(row) == len(COLUMNS[key]) for row in rows))
                self.assertEqual(
                    observed_moves(m["zoom"]["book"], 1 if m["shock_bps"] > 0 else -1),
                    (m["baseline_mid_cents"], m["response_ms"], m["first_contrary_ms"]),
                )


if __name__ == "__main__":
    unittest.main()
