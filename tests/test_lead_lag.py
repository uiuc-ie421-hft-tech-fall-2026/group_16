"""Regression checks for censoring and clock-shift event reconstruction."""

from decimal import Decimal as D
import unittest

from tools.speed_bump.lead_lag import (PLACEBO_GAP, PLACEBO_PER_SHOCK, Quote, evaluate_shock, measure,
                                       placebo_draws, window_quotes)
from tools.speed_bump.tape import Jump, Market

T = 10_000_000
TICK = D(".01")


def quote(relative_us, bid, ask, quality="agree"):
    return Quote(T + relative_us, T + relative_us + 2000, D(bid), D(ask), quality)


def snapshot(relative_us, bid, ask):
    return {
        "timestamp": T + relative_us, "local_timestamp": T + relative_us + 3000, "event_type": "book",
        "bid_prices": [bid], "bid_sizes": [10], "ask_prices": [ask], "ask_sizes": [10],
    }


def delta(relative_us, receipt_delay, bid, ask, side, price, size):
    return {
        "timestamp": T + relative_us, "local_timestamp": T + relative_us + receipt_delay,
        "event_type": "price_change", "best_bid": bid, "best_ask": ask,
        "pc_side": side, "pc_price": price, "pc_size": size,
    }


class LeadLagTests(unittest.TestCase):
    def setUp(self):
        self.market = Market("btc", 0, 30_000_000, None)

    def test_group_uses_final_source_top_and_marks_disagreement(self):
        quotes = window_quotes(self.market, [
            snapshot(-10_000, .48, .52),
            delta(25_000, 1000, .49, .52, "BUY", .49, 10),
            delta(25_000, 2000, .49, .51, "BUY", .48, 1),
        ], TICK)
        self.assertEqual(len(quotes), 3)
        self.assertEqual(quotes[1].quality, "mismatch")
        self.assertEqual(quotes[1].mid, D(".50"))
        self.assertEqual(quotes[1].receipt, T + 27_000)
        self.assertEqual(quotes[2].quality, "silence")

    def test_strict_mode_censors_at_mismatch_while_primary_uses_raw_quotes(self):
        quotes = [quote(-10_000, ".48", ".50"), quote(60_000, ".50", ".52", "mismatch")]
        times = [q.ts for q in quotes]
        primary = measure(quotes, times, self.market.end, T, TICK, 1)
        strict = measure(quotes, times, self.market.end, T, TICK, 1, agreement_only=True)
        self.assertEqual((primary["first_response_lag_us"], primary["response_250ms"]), (60_000, 1))
        self.assertEqual((strict["censor_reason"], strict["response_250ms"]), ("mismatch", None))

    def test_early_response_survives_later_censoring(self):
        quotes = [quote(-10_000, ".48", ".50"), quote(100_000, ".49", ".51"),
                  Quote(T + 200_000, None, None, None, "silence")]
        out = measure(quotes, [q.ts for q in quotes], self.market.end, T, TICK, 1)
        self.assertEqual(out["response_100ms"], 1)
        self.assertEqual(out["response_1000ms"], 1)
        self.assertEqual(out["censor_reason"], "silence")

    def test_expiry_before_deadline_leaves_the_label_unknown(self):
        quotes = [quote(-10_000, ".48", ".50"), quote(30_000, ".48", ".50")]
        out = measure(quotes, [q.ts for q in quotes], T + 200_000, T, TICK, 1)
        self.assertEqual(out["response_100ms"], 0)
        self.assertIsNone(out["response_250ms"])
        self.assertEqual(out["censor_reason"], "expiry")

    def test_contrary_move_is_recorded_separately(self):
        quotes = [quote(-10_000, ".48", ".50"), quote(30_000, ".47", ".49"), quote(60_000, ".50", ".52")]
        out = measure(quotes, [q.ts for q in quotes], self.market.end, T, TICK, 1)
        self.assertEqual(out["first_contrary_lag_us"], 30_000)
        self.assertEqual(out["first_response_lag_us"], 60_000)
        self.assertEqual((out["contrary_100ms"], out["response_100ms"]), (1, 1))

    def test_no_contrary_move_needs_full_observation(self):
        quotes = [quote(-10_000, ".48", ".50"), quote(120_000, ".49", ".51"),
                  Quote(T + 300_000, None, None, None, "silence")]
        out = measure(quotes, [q.ts for q in quotes], self.market.end, T, TICK, 1)
        self.assertIsNone(out["first_contrary_lag_us"])
        self.assertEqual(out["contrary_250ms"], 0)
        self.assertIsNone(out["contrary_500ms"])

    def test_placebo_draws_avoid_shocks_and_repeat_exactly(self):
        market = Market("btc", 0, 300_000_000, None)
        jumps = [Jump(100_000_000, 1.7), Jump(200_000_000, -2.1)]
        markets = {"btc": (market, [(j, {}) for j in jumps])}
        first = placebo_draws("2026-08-20", markets, [(j, None) for j in jumps])
        second = placebo_draws("2026-08-20", markets, [(j, None) for j in jumps])
        self.assertEqual([(ts, src.ts) for _, ts, src in first], [(ts, src.ts) for _, ts, src in second])
        self.assertEqual(len(first), PLACEBO_PER_SHOCK * len(jumps))
        self.assertEqual(sorted(src.ts for _, _, src in first),
                         sorted([j.ts for j in jumps] * PLACEBO_PER_SHOCK))
        for _, ts, _ in first:
            self.assertGreaterEqual(ts, market.start + 1_000_000)
            self.assertLess(ts, market.end)
            self.assertTrue(all(abs(ts - j.ts) >= PLACEBO_GAP for j in jumps))
            self.assertEqual(ts % 50_000, 0)

    def test_placebo_draws_skip_contracts_without_room(self):
        market = Market("btc", 0, 8_000_000, None)
        jumps = [Jump(4_000_000, 1.7)]
        markets = {"btc": (market, [(j, {}) for j in jumps])}
        self.assertEqual(placebo_draws("2026-08-20", markets, [(j, None) for j in jumps]), [])

    def test_negative_shift_recomputes_the_baseline(self):
        quotes = [quote(-200_000, ".48", ".50"), quote(25_000, ".49", ".51")]
        rows = evaluate_shock({}, self.market, Jump(T, 1.8), quotes, [], [])
        negative, zero = rows[0], rows[2]
        self.assertEqual(zero["first_response_lag_us"], 25_000)
        self.assertEqual(negative["baseline_source_us"], T + 25_000)
        self.assertEqual(negative["response_250ms"], 0)


if __name__ == "__main__":
    unittest.main()
