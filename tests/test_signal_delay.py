"""Delay levels, pair order on two clocks, settlement and the autumn study's bookkeeping."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from tools.signal_lab import delay_levels as d, recorder_study as study, settlement, stamp_order as order
from tools.signal_lab.archive import AGREED, INVALID, SILENT, Tape
from tools.signal_lab.challenge import INF, Z
from tools.speed_bump.tape import Market

MS = 1000
SECOND = 1_000_000
NONE = np.zeros(0, int)


def flat_tape(t, bid, spread=100, code=None):
    bid = np.asarray(bid)
    return Tape(np.asarray(t), bid, bid + spread, np.zeros(len(bid), int) if code is None else np.asarray(code), NONE, NONE)


class ResponseTests(unittest.TestCase):
    def test_first_aligned_print(self):
        lag = d.first_print(np.array([10, 20, 30, 40]), np.array([1, -1, 1, -1]), np.array([15, 20, 35, 41]), np.array([1, -1, 1, -1]))
        self.assertEqual(lag.tolist(), [15, 0, INF, INF])

    def test_path_is_signed_and_blank_when_incomplete(self):
        event = 10 * SECOND
        t = np.arange(0, 60_000, 100) * MS
        tape = flat_tape(t, np.where(t >= event + 200 * MS, 5100, 5000))
        up, down, early, late = d.path(tape, 0, 60 * SECOND, np.array([event, event, 300 * MS, 58 * SECOND]), np.array([1, -1, 1, 1]))
        expected = (d.GRID >= 200 * MS).astype(float)
        np.testing.assert_array_equal(up, expected)
        np.testing.assert_array_equal(down, -expected)
        self.assertTrue(np.isnan(early).all() and np.isnan(late).all())
        broken = flat_tape(t, np.full(len(t), 5000), code=np.where(t == event + SECOND, INVALID, AGREED))
        self.assertTrue(np.isnan(d.path(broken, 0, 60 * SECOND, np.array([event]), np.array([1]))).all())

    def test_crossing_interpolates_and_half_peak_ignores_the_fall(self):
        grid = np.array([0, 25, 50, 75, 100]) * MS
        curve = np.array([[0, 1, 2, 3, 4], [0, 0, 0, 0, -1]], float)
        got = d.crossing(grid, curve, 0.6)
        self.assertAlmostEqual(got[0], 60)
        self.assertTrue(np.isnan(got[1]))
        np.testing.assert_allclose(d.half_peak(grid, np.array([[0, 2, 8, 1, 1]], float)), [25 + 25 / 3])

    def test_resampled_hours_weight_their_rows(self):
        value = np.array([[1.0], [3.0], [8.0], [100.0]])
        ts = np.array([0, 1, d.HOUR, d.HOUR])
        mask = np.array([True, True, True, False])
        got = d.block_means(value, ts, mask, np.array([0, 1]), np.array([[1, 1], [2, 0], [0, 2]]))
        np.testing.assert_allclose(got[:, 0], [4, 2, 8])

    def test_a_pure_change_of_lag_is_recovered_exactly(self):
        rng = np.random.default_rng(421)
        n = 600
        base = pd.DataFrame({"shock_us": np.sort(rng.integers(0, 40 * d.HOUR, n)), "eligible": True, "time_left_s": rng.uniform(5, 295, n),
                             "abs_bp": rng.uniform(1.5, 4, n), "up_cents": rng.uniform(5, 95, n), "hit": True, "duration": 80 * MS})
        base["utc_hour"] = base.shock_us // d.HOUR
        got = d.compare(base.assign(duration=200 * MS), base, reps=50)
        for mode in ("raw", "matched"):
            self.assertEqual((got[mode]["medians_ms"], got[mode]["drop_ms"], got[mode]["ci_ms"]), ([200, 80], 120, [120, 120]))


class OrderTests(unittest.TestCase):
    def test_print_is_tied_to_the_quote_that_gave_up_its_price(self):
        tape = flat_tape(np.array([0, 1000, 1500]) * MS, [5000, 5100, 5000])  # ask 51, then 52, then 51
        moves = order.leaving(tape)
        at = np.array([1107, 1107, 1507, 1107, 9000]) * MS
        price, side = np.array([5100, 5200, 5100, 5100, 5100.0]), np.array([1, 1, -1, -1, 1])
        got = order.nearest(at, price, side, moves, 0)
        np.testing.assert_array_equal(got, [-107, np.nan, -7, 393, np.nan])
        self.assertTrue(np.isnan(order.nearest(at[:1], price[:1], side[:1], moves, order.SHIFTED)).all())

    def test_both_histories_reproduce_every_stamp(self):
        # Quote stamped 13 ms after the trade but received 128 ms before it.
        out = order.histories([0, 0, 13 * MS, 250 * MS, 122 * MS])
        self.assertEqual((out["quote_stamp_gap_ms"], out["arrival_gap_ms"]), (13, -128))
        for h in out["histories"]:
            self.assertEqual(h["true_gap_ms"] + h["quote_delay_ms"] - h["trade_delay_ms"], out["arrival_gap_ms"])
            self.assertEqual(h["true_gap_ms"] - h["binance_ahead_ms"], out["quote_stamp_gap_ms"])
        self.assertEqual([h["first"] for h in out["histories"]], ["trade", "quote"])

    def test_share_resamples_whole_hours(self):
        ts = np.array([0, 1, 2, order.HOUR])
        point, low, high = order.share(np.array([True, True, True, False]), ts, reps=400)
        self.assertEqual((point, low, high), (75, 0, 100))


class SettlementTests(unittest.TestCase):
    t = np.array([0, 10, 20, 30]) * SECOND
    p = np.array([100.0, 110, 120, 130])

    def test_average_weights_by_time_and_stops_before_the_boundary(self):
        at = 30 * SECOND
        self.assertEqual(settlement.average(self.t, self.p, at, 0), 120)
        self.assertEqual(settlement.average(self.t, self.p, at, 10), 120)
        self.assertAlmostEqual(settlement.average(self.t, self.p, at, 15), (5 * 110 + 10 * 120) / 15)

    def test_last_price_and_average_can_pick_different_winners(self):
        t = np.arange(0, 400, 1) * SECOND
        p = np.where(t < 61 * SECOND, 100.0, np.where(t < 359 * SECOND, 90.0, 101.0))  # a jump in the last second
        market = [Market("a", 60 * SECOND, 360 * SECOND, 0)]
        self.assertEqual(settlement.tally(market, t, p), {0: 1, 30: 0, 60: 0})
        self.assertEqual(settlement.tally([Market("a", 60 * SECOND, 360 * SECOND, 1)], t, p), {0: 0, 30: 1, 60: 1})


class StudyTests(unittest.TestCase):
    def test_windows_rates_and_equal_day_interval(self):
        bank = {"path_n": np.array([[2], [0], [1]]), "path_t": np.array([1, 2, 3]), "path_mid": np.array([5.0, 6, 7])}
        self.assertEqual([x.tolist() for x, _ in study.paths(bank)], [[1, 2], [], [3]])
        self.assertEqual(study.rate(np.array([1, 0, -1, 1])), [2, 3])
        self.assertAlmostEqual(study.excess([2, 3], [1, 4]), 100 * (2 / 3 - 1 / 4))
        self.assertEqual(study.equal_days([1, 2, 3]), [2, round(2 - 4.30265 / 3**0.5, 4), round(2 + 4.30265 / 3**0.5, 4)])
        self.assertEqual(study.day_of(1_786_964_400 * SECOND), "2026-08-17")

    def test_reasons_for_unknown_outcomes(self):
        # One contract: a two-sided book until 150 s, one-sided until 200 s, then silence until quotes return at 280 s.
        t = np.array([10, 150, 200, 280]) * SECOND
        tape = Tape(t, np.array([5000, 0, -1, 5000]), np.array([5100, 100, -1, 5100]), np.array([AGREED, INVALID, SILENT, AGREED]), NONE, NONE)
        rec = SimpleNamespace(markets=[Market("a", 0, 300 * SECOND, None)], tape=lambda i, clock: tape)
        empty = SimpleNamespace(markets=[], tape=None)
        ts = np.array([5, 100, 160, 170, 210, 290]) * SECOND
        y = np.full((6, 2 * Z + 1, 1, 3), -1)
        y[1] = 1  # known, so never counted
        bank = {"meta": np.c_[ts, np.ones(6, int), np.zeros(6, int), ts, np.ones(6, int)], "y": y, "contract": np.zeros(6, int)}
        with patch.object(study, "DAYS", ["one", "two"]), patch.object(study.Recording, "load", side_effect=[rec, empty]):
            out = study.reasons(bank)
        self.assertEqual(out, {"one_sided_at_shock": 2, "silent_at_shock": 2, "later": 1, "last_two_minutes": 2, "median_s_left": 130.0})


if __name__ == "__main__":
    unittest.main()
