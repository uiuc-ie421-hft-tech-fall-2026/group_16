"""Tests for matching, clustered contrasts and rotation boundaries."""

import itertools
import unittest
import numpy as np

from tools.signal_lab.followup import neighbours, score, categorize
from tools.signal_lab.paired import paired, delete_bounds, block_intervals
from tools.signal_lab.rotation import partitions, rotate, POINTS, MINUTE, STEP
from tools.signal_lab.stress import HOUR


class ControlTests(unittest.TestCase):
    def test_closed_neighbour_windows_exclude_self_and_opposite_sign(self):
        t = np.array([20, 0, 18, 22, 24])
        sign = np.array([1, 1, 1, -1, 1])
        self.assertEqual(neighbours(t, sign, 20, 2).tolist(), [0, 2, 0, 0, 0])
        self.assertEqual(neighbours(t, sign, 0, 2).tolist(), [1, 0, 1, 0, 0])
        self.assertEqual(neighbours(t, sign, -20, 2).tolist(), [1, 0, 1, 0, 0])

    def test_unknown_labels_do_not_enter_rates_and_zero_controls_have_no_ratio(self):
        y = np.array([1, -1, 0, 0, -1])
        times = np.arange(5)
        r = score(y, times, times < 3, times >= 3)
        self.assertEqual(r["real"], [3, 1, 2])
        self.assertEqual(r["control"], [2, 0, 1])
        self.assertEqual(r["pp"], [50, 50, 50])
        self.assertIsNone(r["rr"])
        self.assertEqual(r["rr_valid"], 0)

    def test_last_observation_at_freshness_limit_and_no_lookahead(self):
        t = np.array([0, 750000, 850002])
        p = np.array([100.0, 100.0, 105.0])
        result = categorize(t, p, np.array([1100000, 1100001]), np.array([1, 1]))
        self.assertEqual(result.tolist(), [0, 3])

    def test_complete_sets_use_same_controls_and_equal_weights(self):
        # Three shocks, two complete sets. The third lacks a jointly scored control.
        t = np.array([50, 60, 70, 51, 52, 61, 62, 63, 71])
        origin = np.array([50, 60, 70, 50, 50, 60, 60, 60, 70])
        y = np.array([[1, 1], [0, 1], [1, 0], [0, 0], [1, -1], [0, 0], [1, 1], [1, 0], [-1, 0]])
        flat = np.ones(len(t), bool)
        flat[7] = False
        stamps, n, _, _, diff = paired(t, np.arange(len(t)) < 3, origin, flat, y)
        self.assertEqual(stamps.tolist(), [50, 60])
        self.assertEqual(n.tolist(), [1, 2])
        np.testing.assert_allclose(diff.mean(0), [25, 75, 50])

    def test_control_cannot_silently_cross_bootstrap_blocks(self):
        with self.assertRaisesRegex(ValueError, "hour"):
            paired(
                np.array([0, HOUR]),
                np.array([True, False]),
                np.zeros(2, int),
                np.ones(2, bool),
                np.zeros((2, 2)),
            )

    def test_leave_five_bounds_match_exhaustive_search(self):
        v = np.arange(24).reshape(8, 3) * np.array([1, -1, 0])
        exact = np.array([v[list(ix)].mean(0) for ix in itertools.combinations(range(8), 3)])
        np.testing.assert_allclose(delete_bounds(v), np.c_[exact.min(0), exact.max(0)])

    def test_four_hour_clusters_preserve_contrast_and_group_within_date(self):
        times = np.array([0, HOUR, 3 * HOUR + 10])
        v = np.array([[0, 100, 100], [10, 50, 40], [20, 30, 10]])
        long = block_intervals(times, v, 4)
        self.assertEqual(long["blocks"], 1)
        self.assertEqual(long["pp"][0], [10, 10, 10])
        self.assertEqual(block_intervals(times, v, 1)["blocks"], 3)

    def test_rotation_wraps_in_place_and_preserves_circular_spacing(self):
        indices = np.array([0, POINTS - 1, POINTS, 5 * POINTS - 1])
        self.assertEqual(rotate(indices, 1).tolist(), [1, 0, POINTS + 1, 4 * POINTS])
        np.testing.assert_array_equal(rotate(rotate(indices, 731), -731), indices)

    def test_stagger_clips_each_contract_and_keeps_identical_phases(self):
        times = np.array([0, MINUTE // 2 - STEP, MINUTE // 2, 5 * MINUTE - STEP, 5 * MINUTE])
        slot, left, lengths = partitions(times, True)
        self.assertEqual(slot.tolist(), [0, 0, 1, 2, 3])
        self.assertEqual(left.tolist(), [0, POINTS // 2, 9 * POINTS // 2, 0])
        self.assertEqual(lengths.tolist(), [POINTS // 2, POINTS, POINTS // 2, POINTS // 2])
        self.assertEqual(partitions(times, False)[0].tolist(), [0, 0, 0, 1, 2])


if __name__ == "__main__":
    unittest.main()
