"""The December 20 checks in tools/signal_lab/review.py, on made-up events whose answers are known."""

import unittest

import numpy as np

from tools.signal_lab import review
from tools.signal_lab.archive import AGREED, INVALID, Tape
from tools.speed_bump.tape import Market

MS = 1000
SECOND = 1_000_000
NONE = np.zeros(0, int)


def tape(t, bid, code=None):
    bid = np.asarray(bid)
    return Tape(np.asarray(t), bid, bid + 100, np.zeros(len(bid), int) if code is None else np.asarray(code), NONE, NONE)


class LookTests(unittest.TestCase):
    def setUp(self):
        self.event = 60 * SECOND
        self.market = Market("made-up", 0, 300 * SECOND, None)
        self.t = np.arange(0, 120_000, 50) * MS
        self.bid = np.where(self.t >= self.event + 200 * MS, 5200, 5000)

    def look(self, code=None, ts=None, side=(1,)):
        ts = np.array([self.event] if ts is None else ts)
        return review.look(tape(self.t, self.bid, code), self.market, ts, np.array(side))

    def test_a_two_cent_response_is_signed(self):
        quoted, move, whole, level, prior = self.look(ts=[self.event] * 2, side=(1, -1))
        np.testing.assert_array_equal(move, [2, -2])
        self.assertTrue(quoted.all() and whole.all())
        np.testing.assert_array_equal(level[0] - prior[0, len(review.OFFSETS) // 2], 2.0 * (review.GRID >= 200))
        # Moving the quote clock 300 ms earlier puts the starting price after the response.
        self.assertEqual(prior[0, 0] - prior[0, -1], 2)

    def test_the_quote_condition_looks_only_at_the_past(self):
        after = np.where((self.t >= self.event) & (self.t < self.event + 100 * MS), INVALID, AGREED)
        quoted, move, whole, *_ = self.look(after)
        self.assertEqual(quoted.tolist(), [[True, True]])  # a gap that starts at the event does not count
        self.assertTrue(np.isnan(move[0]) and not whole[0])
        before = np.where(self.t == self.event - 50 * MS, INVALID, AGREED)
        self.assertEqual(self.look(before)[0].tolist(), [[False, True]])
        early = np.where(self.t == self.event - 5050 * MS, INVALID, AGREED)
        self.assertEqual(self.look(early)[0].tolist(), [[True, False]])

    def test_no_quote_yet_is_not_a_two_sided_quote(self):
        quoted, move, whole, *_ = self.look(ts=[0])
        self.assertEqual((quoted.tolist(), bool(np.isnan(move[0])), bool(whole[0])), ([[False, False]], True, False))


class CountTests(unittest.TestCase):
    def events(self):
        hour = review.HOUR
        yes, no = [True, True], [False, False]
        return {
            "ts": np.array([0, 1, 2, 3, hour, hour + 1, hour + 2]),
            "kind": np.array([0, 0, 1, 2, 0, 0, 1]),
            "hit": np.array([1, -1, -1, 0, 1, -1, 0]),
            "quoted": np.array([[True, False], yes, yes, yes, yes, no, yes]),
        }

    def test_lost_outcomes_count_against_the_association(self):
        out = review.quoted(self.events())
        self.assertEqual((out["shocks"], out["unknown"], out["no_quote_before"]), (4, 2, 1))
        at = out["at_0_ms"]
        self.assertEqual((at["shocks"], at["controls"], at["lost_shocks"], at["lost_controls"]), (3, 3, 1, 1))
        # The lost shock counts as a miss and the lost control as a hit: two of three against one of three.
        self.assertAlmostEqual(at["worst_pp"][0], 100 / 3, places=4)
        self.assertEqual(out["at_5000_ms"]["shocks"], 2)

    def test_quoted_shocks_are_counted_by_time_left(self):
        e = self.events() | {"ts": np.array([0, 180, 5, 6, 240, 299, 7]) * SECOND}
        rows = review.quoted(e)["by_time_left"]
        # 300, 120, 60 and 1 seconds are left for the four shocks. The last one had no quote.
        self.assertEqual([(r["to_s"], r["shocks"], r["quoted"]) for r in rows], [(60, 2, 1), (120, 1, 1), (300, 1, 1)])

    def test_every_complete_shock_gets_one_vote(self):
        e = {
            "ts": np.array([300, 100, 10, 11, 12, 13, 14]),
            "kind": np.array([0, 0, 1, 2, 2, 1, 1]),
            "origin": np.array([300, 100, 100, 100, 300, 300, 999]),
            "move": np.array([8.0, 5.0, 1.0, 3.0, 2.0, np.nan, 50.0]),
        }
        ts, y = review.sets(e, e["kind"] > 0)
        self.assertEqual((ts.tolist(), y.tolist()), ([100, 300], [3, 6]))
        ts, y = review.sets(e, e["kind"] == 2)
        self.assertEqual((ts.tolist(), y.tolist()), ([100, 300], [2, 6]))

    def test_days_are_averaged_apart(self):
        day = 24 * review.HOUR
        e = {
            "ts": np.array([5, 6, day, day + 1, day + 2]),
            "kind": np.array([0, 2, 0, 1, 2]),
            "origin": np.array([5, 5, day, day, day]),
            "move": np.array([4.0, 1.0, 1.0, 0.0, 3.0]),
        }
        out = review.days(e)
        self.assertEqual((out["any"]["days"], out["any"]["positive"], out["any"]["lowest"]), (2, 1, -0.5))
        self.assertEqual((out["quiet"]["sets"], out["quiet"]["cents"], out["quiet"]["lowest"]), (2, 0.5, -2))


class TradeTests(unittest.TestCase):
    def test_the_first_trade_that_completes_the_move(self):
        sent = np.array([0, 890, 930, 960, 1000, 1010]) * MS
        price = 100 * np.exp(np.array([9, 0, 1.0, 1.6, 2.0, 9]) / 1e4)
        self.assertEqual(review.completing(sent, price, np.array([1000 * MS]), np.array([1])).tolist(), [3])
        self.assertEqual(review.completing(sent, 1 / price, np.array([1000 * MS]), np.array([-1])).tolist(), [3])


class ClockTests(unittest.TestCase):
    """The response climbs one cent evenly from 100 to 1,100 ms, so half of it takes 500 ms."""

    def setUp(self):
        self.level = np.clip((review.GRID - 100) / 1000, 0, 1)[None]
        self.prior = np.clip((-review.OFFSETS - 100) / 1000, 0, 1)[None]
        self.at = {int(d): k for k, d in enumerate(review.OFFSETS)}

    def test_moving_the_clock_can_change_the_length(self):
        x = review.lengths(self.level, self.prior, 0)[0]
        self.assertAlmostEqual(x[self.at[0]], 500)
        self.assertAlmostEqual(x[self.at[300]], 500)
        # 200 ms the other way, the first tenth is already over at the start: 0.9 cents remain.
        self.assertAlmostEqual(x[self.at[-200]], 450)

    def test_an_earlier_start_keeps_the_whole_response(self):
        np.testing.assert_allclose(review.lengths(self.level, self.prior, 500)[0], 500)

    def test_smallest_difference_over_separate_offsets(self):
        n = len(review.OFFSETS)
        a, b = np.full((3, n), 500.0), np.full((3, n), 200.0)
        a[0, self.at[-100]], b[0, self.at[300]] = 450, 230
        a[1], b[2] = 490, np.nan
        low, at, miss = review.gap(a, b, 300)
        self.assertEqual((low, at), (220, [-100, 300]))
        self.assertEqual(miss[0], 70)  # at the worst pair the resample is 490 - 200, not 450 - 230
        self.assertTrue(np.isinf(miss[1]))
        low, at, _ = review.gap(a, b, 100)
        self.assertEqual((low, at[0]), (250, -100))


if __name__ == "__main__":
    unittest.main()
