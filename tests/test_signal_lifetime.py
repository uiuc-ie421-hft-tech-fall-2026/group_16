"""C15: class boundaries, unknown outcomes and the time-to-expiry adjustment."""

import unittest

import numpy as np

from tools.signal_lab import lifetime as lt

S = 1_000_000
START = 1_786_924_800 * S  # A contract start, August 17, 2026 00:00 UTC.


class LifetimeTests(unittest.TestCase):
    def test_window_end_sets_the_class(self):
        trigger = START + np.array([239_750_000, 239_800_000])
        self.assertEqual(lt.left_after(trigger).tolist(), [60 * S, 60 * S - 50_000])
        # A pretest half a second before a last-minute trigger can still end before that minute.
        self.assertEqual(int(lt.left_after(START + 240 * S, -500_000)), 60 * S + 250_000)

    def test_a_contract_start_belongs_to_the_new_contract(self):
        self.assertEqual(int(lt.left_after(START)), 300 * S - 250_000)
        self.assertEqual(int(lt.left_after(START - 1)), 1 - 250_000)

    def test_unknown_outcomes_leave_both_counts(self):
        flag = np.array([1, 0, -1, 1, 0, 0, -1])
        real = np.array([1, 1, 1, 0, 0, 0, 0], dtype=bool)
        slot = np.zeros(7, dtype=int)
        row = lt.contrast(flag, real, slot, np.ones((100, 1)), np.ones(7, dtype=bool))
        self.assertEqual((row["real"], row["control"]), ([1, 2], [1, 3]))
        self.assertAlmostEqual(row["pp"][0], 100 * (1 / 2 - 1 / 3), places=4)
        self.assertAlmostEqual(row["rr"][0], 1.5, places=4)

    def test_a_different_mix_alone_creates_a_pooled_excess_but_no_adjusted_one(self):
        # Hit rates depend only on time to expiry: 50% with 10 s left, 10% with 200 s left.
        # Shocks sit mostly near expiry and controls mostly earlier.
        flag, real, left = [], [], []
        for seconds, rate, shocks, controls in ((10, 0.5, 80, 20), (200, 0.1, 20, 180)):
            for is_real, n in ((True, shocks), (False, controls)):
                hits = round(rate * n)
                flag += [1] * hits + [0] * (n - hits)
                real += [is_real] * n
                left += [seconds * S] * n
        flag, real, left = np.array(flag), np.array(real), np.array(left)
        slot, weights = np.zeros(len(flag), dtype=int), np.ones((100, 1))
        pooled = lt.contrast(flag, real, slot, weights, np.ones(len(flag), dtype=bool))
        self.assertAlmostEqual(pooled["pp"][0], 100 * (42 / 100 - 28 / 200), places=4)
        np.testing.assert_allclose(lt.standardized(flag, real, slot, weights, left), [0, 0, 0], atol=1e-9)

    def test_missing_controls_stop_the_adjustment(self):
        flag, real = np.array([1, 0]), np.array([True, False])
        left = np.array([10, 200]) * S
        with self.assertRaises(ValueError):
            lt.standardized(flag, real, np.zeros(2, dtype=int), np.ones((100, 1)), left)

    def test_thin_resamples_report_no_interval(self):
        x = np.r_[1.0, np.full(94, 1.0), np.full(6, np.nan)]
        self.assertIsNone(lt.summary(x))
        self.assertEqual(lt.summary(np.ones(101)), [1.0, 1.0, 1.0])


if __name__ == "__main__":
    unittest.main()
