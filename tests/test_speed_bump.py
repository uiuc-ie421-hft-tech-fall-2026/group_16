"""Offline fixtures for data provenance and the maker's pending-cancel state."""

from decimal import Decimal as D
import unittest

from tools.speed_bump.replay import Decision, Order, quantity_for_fill, run_replay
from tools.speed_bump.study import move_observation
from tools.speed_bump.tape import Market, SECOND, State, Trade, book_states, trades


def state(ts, ask="0.51", is_trusted=True):
    return State(ts, ts + 1000, ((D(".49"), D("10")),),
                 ((D(ask), D("10")),) if ask else (), D(".01"), is_trusted)


def snapshot(ts, asks, sizes):
    return {"timestamp": ts, "local_timestamp": ts + 1000, "event_type": "book",
            "bid_prices": [.49], "bid_sizes": [10], "ask_prices": asks, "ask_sizes": sizes}


class SpeedBumpTests(unittest.TestCase):
    def setUp(self):
        self.market = Market("fixture", 0, 60 * SECOND, 1)

    def test_normalizes_down_execution_in_up_coordinates(self):
        rows = [{"timestamp": SECOND, "local_timestamp": SECOND + 990, "side": "BUY", "outcome": "no",
                 "price": .4, "size": 12.125}]
        [trade] = trades(self.market, rows)
        self.assertEqual((trade.price, trade.size, trade.direction), (D(".6"), D("12.125"), -1))
        self.assertEqual(trade.received, SECOND + 990)

    def test_one_sided_snapshot_is_distinct_from_a_capture_gap(self):
        states, audit = book_states(self.market, [
            snapshot(0, [.51], [10]), snapshot(SECOND, [], []),
            snapshot(4 * SECOND, [.55], [4]),
        ])
        self.assertTrue(states[1].trusted)
        self.assertIsNone(states[1].mid)
        self.assertFalse(states[2].trusted)
        self.assertEqual(audit["silence_intervals"], 1)
        self.assertTrue(states[3].trusted)

    def test_hidden_queue_never_gets_credit_for_book_shrinkage(self):
        order = Order(D(".49"), D("12"), D("100"))
        first = Trade(1, 1, D(".49"), D("60"), -1)
        second = Trade(2, 2, D(".49"), D("48"), -1)
        self.assertEqual(quantity_for_fill(order, first, 1, "queue"), 0)
        self.assertEqual(order.ahead, D("40"))
        self.assertEqual(quantity_for_fill(order, second, 1, "queue"), D("8"))

    def test_pending_cancel_can_fill_until_effective(self):
        states = [state(0), state(3 * SECOND)]
        # The ask is posted before a +shock and sees a buy 60 ms after the shock.
        frames = [Decision(5 * SECOND, .50, 0, True), Decision(6 * SECOND, .60, 1, False)]
        prints = [Trade(6 * SECOND + 60000, 6 * SECOND + 70000, D(".51"), D(3), 1)]
        slow = run_replay(self.market, states, prints, frames, "jump", 100, "touch", trace=True)
        fast = run_replay(self.market, states, prints, frames, "jump", 25, "touch", trace=True)
        self.assertEqual(slow.inventory, -3)
        self.assertEqual(slow.pnl, D("-1.47"))
        self.assertEqual(fast.traded, 0)
        self.assertTrue(any(e["kind"] == "cancel_sent" for e in slow.trace))

    def test_observation_counts_nonresponse_and_equal_time_ties(self):
        from tools.speed_bump.tape import Jump
        shock = Jump(12 * SECOND, 1.6)
        tape = [state(11 * SECOND)]
        self.assertEqual(move_observation(self.market, tape, [], shock)["first"], "neither")
        tie = Trade(shock.ts + 1000, shock.ts + 2000, D(".51"), D(5), 1)
        tape.append(state(tie.ts, ".53"))
        record = move_observation(self.market, tape, [tie], shock)
        self.assertEqual(record["first"], "tie")
        self.assertEqual(record["quote_ms"], 1)


if __name__ == "__main__":
    unittest.main()
