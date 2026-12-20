"""The distance check in tools/signal_lab/travel.py, on made-up quotes whose answers are known."""

import unittest

import numpy as np

from tools.signal_lab import travel
from tools.signal_lab.archive import AGREED, INVALID, Tape
from tools.speed_bump.tape import Market

MS = 1000
SECOND = 1_000_000
EVENT = 60 * SECOND
NONE = np.zeros(0, int)
MARKET = Market("made-up", 0, 300 * SECOND, None)


def tape(jump_ms, size=100, code=None):
    """A bid and ask one cent apart that rise by size (in 0.0001 dollars) jump_ms after the event."""
    t = EVENT + np.arange(-3000, 2000) * MS
    bid = np.where(t >= EVENT + jump_ms * MS, 5000 + size, 5000)
    return Tape(t, bid, bid + 100, np.full(len(t), AGREED) if code is None else code(t), NONE, NONE)


def sooner(quotes, start=EVENT, side=1, limit=46.89, steps=(0,), event=EVENT):
    return travel.sooner(quotes, MARKET, np.array([event]), np.array([side]), np.array([start]), limit, np.array(steps))[0].tolist()


class LimitTests(unittest.TestCase):
    def test_the_trip_takes_the_known_time(self):
        self.assertAlmostEqual(travel.KM, 9562.4, places=1)
        self.assertEqual((travel.FLOOR, travel.VACUUM), (46.89, 31.9))

    def test_a_quote_counts_only_if_it_beats_the_limit(self):
        self.assertEqual([sooner(tape(ms))[0] for ms in (30, 46, 47, 200)], [1, 1, 0, 0])
        self.assertEqual([sooner(tape(ms), limit=travel.VACUUM)[0] for ms in (31, 32)], [1, 0])

    def test_direction_and_a_full_tick_are_needed(self):
        self.assertEqual(sooner(tape(30), side=-1), [0])
        self.assertEqual(sooner(tape(30, size=50)), [0])
        self.assertEqual(sooner(tape(30, size=-100), side=-1), [1])

    def test_an_earlier_start_leaves_more_time(self):
        self.assertEqual(sooner(tape(10), start=EVENT - 30 * MS), [1])
        self.assertEqual(sooner(tape(10), start=EVENT - 40 * MS), [0])

    def test_moving_the_stamps_later_looks_at_earlier_quotes(self):
        # A quote stamped 100 ms before the trade really came 0 to 46 ms after it if the clock is 100 to 146 ms behind.
        self.assertEqual(sooner(tape(-100), steps=(0, 90, 100, 140, 150)), [0, 0, 1, 1, 0])

    def test_a_quote_that_vanishes_first_is_unknown(self):
        gone = lambda t: np.where(t == EVENT + 20 * MS, INVALID, AGREED)
        self.assertEqual(sooner(tape(30, code=gone)), [-1])
        self.assertEqual(sooner(tape(10, code=gone)), [1])

    def test_the_starting_price_must_be_within_the_stored_window(self):
        self.assertEqual(sooner(tape(200), start=EVENT - 1299 * MS), [0])
        self.assertEqual(sooner(tape(200), start=EVENT - 1301 * MS), [-1])


class StartTests(unittest.TestCase):
    def test_first_and_last_trade_of_the_move(self):
        sent = EVENT + np.array([-500, -100, -60, -5, 0, 40]) * MS
        ts = np.array([EVENT, EVENT + 30 * MS, EVENT - 200 * MS])
        # The trade exactly 100 ms before belongs to the old price. With none in the window, the event itself is used.
        np.testing.assert_array_equal((travel.starts(sent, ts) - ts[:, None]) / MS, [[-60, 0], [-90, -30], [0, -300]])


class ScoreTests(unittest.TestCase):
    def events(self, hit):
        n = len(hit)
        hit = np.broadcast_to(np.asarray(hit, dtype=np.int8)[:, None, None], (n, 2, len(travel.STEPS))).copy()
        return {
            "ts": np.arange(n) * travel.HOUR // 4,
            "real": np.arange(n) % 4 == 0,
            "hit": hit,
            "strict": hit[:, 0, 0],
            "against": np.zeros((n, len(travel.STEPS)), dtype=np.int8),
        }

    def test_excess_and_the_step_that_removes_it(self):
        e = self.events(np.tile([1, 0, 0, 0], 24))
        e["hit"][:, 0, 5:] = 0  # moved by 50 ms or more, no quote is too quick
        e["hit"][0, 0, 0] = -1  # one unknown shock is left out
        found = travel.score(e)
        self.assertEqual((found["first"]["shocks"], found["first"]["controls"], found["first"]["pp"]), ([23, 23], [0, 72], [100, 100, 100]))
        self.assertEqual((found["first"]["zero_at_ms"], found["last"]["zero_at_ms"]), (50, None))
        self.assertEqual((found["vacuum"]["pp"][0], found["against"]["moved_pp"][0][0]), (100, 0))

    def test_august_must_match_the_december_paper(self):
        good = {start: {"shocks": real, "controls": control} for start, (real, control) in travel.DECEMBER["main"].items()}
        travel.published("main", good)
        with self.assertRaisesRegex(ValueError, "differ from the December 10 paper"):
            travel.published("main", good | {"last": {"shocks": [974, 4905], "controls": [598, 13714]}})


if __name__ == "__main__":
    unittest.main()
