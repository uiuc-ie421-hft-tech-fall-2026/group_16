"""X17 exclusion tests using fitted window IDs, receipt timestamps and separate scoring truth."""

import unittest
import numpy as np
import pandas as pd

from tools.signal_lab.step_guard import guards, score, stats_ms


class StepExclusionTests(unittest.TestCase):
    epoch = 1_800_000_000_000_000_000

    def select(self, times, flagged, available=None):
        populated = np.ones(len(flagged), bool) if available is None else np.array(available, bool)
        return guards(
            self.epoch + np.array(times, dtype=np.int64),
            self.epoch,
            100,
            np.array(flagged, bool),
            populated,
        )

    def test_clips_edges_without_wrapping(self):
        for flags in ([True, False, False], [False, False, True]):
            raw, before, after, support = self.select([0, 100, 200, 299], flags)
            np.testing.assert_array_equal(before | after, [False, True, False, False])
            self.assertFalse(np.any(raw & support))

    def test_interpolation_requires_positive_weight(self):
        raw, before, after, overlap = self.select(
            [49, 50, 51, 100, 299, 349, 350, 351], [False, True, True, False]
        )
        np.testing.assert_array_equal(raw, [0, 0, 0, 1, 1, 0, 0, 0])
        np.testing.assert_array_equal(before, [1, 1, 1, 0, 0, 0, 0, 0])
        np.testing.assert_array_equal(after, [0, 0, 0, 0, 0, 1, 1, 1])
        np.testing.assert_array_equal(overlap, [0, 0, 1, 0, 0, 1, 0, 0])

    def test_missing_center_changes_interpolation_support(self):
        _, before, _, overlap = self.select([50, 51, 100], [False, False, True], [True, False, True])
        np.testing.assert_array_equal(before, [0, 0, 1])
        np.testing.assert_array_equal(overlap, [0, 1, 1])

    def test_no_step_and_no_observed_center(self):
        masks = self.select([0, 50, 99], [False], [False])
        self.assertTrue(all(not m.any() for m in masks))
        with self.assertRaises(ValueError):
            self.select([100], [False])

    def test_distinguish_unscored_misses_and_lost_good_messages(self):
        n = 6
        truth = pd.DataFrame(
            {
                "bad_stamp": [False, True, False, False, False, False],
                "event_receiver_ns": np.full(n, self.epoch, dtype=np.int64),
            }
        )
        shift = np.array([1001, 0, 0, 0, 1000, 1900])
        frame = pd.DataFrame(
            {
                "row": [2, 1, 0, 3, 4, 5],
                "drift_ms": np.ones(n),
                "event_lo_ns": self.epoch - 1000000 + shift,
                "event_hi_ns": self.epoch - 1000000 + shift + 100,
                "inconsistent": [False, True, False, False, False, False],
            }
        )
        masks = self.select([75, 88, 99, 150, 301, 399], [False, True, True, False])
        counts, gap, width = score(frame, truth, masks)
        self.assertEqual(counts["eligible"], 4)
        self.assertEqual(counts["added"], 4)
        self.assertEqual(counts["missed"], 2)
        self.assertEqual(counts["remaining"], 0)
        self.assertEqual(counts["overlap_remaining"], 1)
        self.assertEqual(counts["all_added"], 5)
        self.assertEqual(counts["raw_withheld"], 1)
        self.assertEqual(counts["empty"], 0)
        np.testing.assert_array_equal(gap, [1001, 1900])
        np.testing.assert_array_equal(width, [100] * 4)

    def test_pool_quantiles_and_leave_undefined_when_no_misses(self):
        self.assertIsNone(stats_ms([np.empty(0)])["max"])
        self.assertEqual(stats_ms([np.array([1000000]), np.array([2000000, 3000000])])["p50"], 2.0)


if __name__ == "__main__":
    unittest.main()
