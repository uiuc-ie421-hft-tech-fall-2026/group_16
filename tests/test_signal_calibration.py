"""Check alignment and false reassurance in the synthetic route stress test."""

import unittest
import numpy as np
import pandas as pd
from tools.signal_lab.calibration import coverage, scenario


class CoverageTests(unittest.TestCase):
    def test_net_timing_perturbation_does_not_move_other_feeds(self):
        a, b = scenario(2, 0), scenario(2, 30)
        self.assertEqual(a.venues[1:], b.venues[1:])
        self.assertEqual(b.venues[0].processing_ms - a.venues[0].processing_ms, 30)
        self.assertEqual(a.seed, b.seed)

    def test_preserve_nanoseconds_and_distinguish_a_miss_from_an_empty_set(self):
        epoch = 1800000000000000000
        targets = epoch + np.arange(6, dtype=np.int64) * 500000
        truth = pd.DataFrame(
            dict(event_receiver_ns=targets, bad_stamp=[False, False, False, False, False, True])
        )
        perm = np.array([5, 2, 1, 0, 4, 3])
        frame = pd.DataFrame(
            dict(
                row=perm,
                step_window=perm == 4,
                drift_ms=np.ones(6),
                inconsistent=(perm == 5) | (perm == 3),
            )
        )
        frame["event_lo_ns"] = pd.array(
            targets[perm] - 1000000 + np.array([0, 1001, 1000, 0, 3000, 0]), dtype="Int64"
        )
        frame["event_hi_ns"] = pd.array(targets[perm] - 900000, dtype="Int64")
        frame.loc[frame.inconsistent, "event_lo_ns"] = pd.NA
        out = coverage(frame, truth)
        self.assertEqual((out["eligible"], out["missed"], out["empty"]), (4, 2, 1))
        self.assertEqual((out["step_missed"], out["bad"], out["flagged_bad"]), (1, 1, 1))


if __name__ == "__main__":
    unittest.main()
