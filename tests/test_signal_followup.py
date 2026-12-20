"""X1 and X10: classify the prior BTC move from the last reference print at each endpoint."""

import unittest

import numpy as np

from tools.signal_lab.followup import categorize, joint

MS = 1000


class PriorMoveTests(unittest.TestCase):
    def setUp(self):
        # Prints at 0, 900 and 2,000 ms; the 900 ms print is 2 bp above the first.
        self.t = np.array([0, 900, 2000]) * MS
        self.p = np.array([100.0, 100.02, 100.02])
        # Windows end at −1,000 and −250 ms from each event.
        self.when = np.array([1200, 3000, 500, 5000]) * MS
        self.side = np.array([1, -1, 1, 1])

    def test_x1_requires_both_prints_within_100_ms(self):
        self.assertEqual(categorize(self.t, self.p, self.when, self.side).tolist(), [3, 3, 3, 3])

    def test_one_second_limit(self):
        self.assertEqual(
            categorize(self.t, self.p, self.when, self.side, 1000 * MS).tolist(), [1, 0, 3, 3]
        )

    def test_any_age_counts_a_window_without_prints_as_flat(self):
        self.assertEqual(categorize(self.t, self.p, self.when, self.side, None).tolist(), [1, 0, 3, 0])
        self.assertEqual(categorize(self.t, self.p, self.when, -self.side, None).tolist(), [2, 0, 3, 0])

    def test_joint_class_needs_both_flat_and_drops_disagreement(self):
        spot = np.array([0, 0, 1, 1, 2, 3, 1])
        perp = np.array([0, 1, 0, 1, 0, 0, 2])
        self.assertEqual(joint(spot, perp).tolist(), [0, 1, 1, 1, 2, 3, 3])


if __name__ == "__main__":
    unittest.main()
