"""Offline numerical checks for the August 17 source-clock comparisons."""

from fractions import Fraction
from unittest import TestCase

import numpy as np
import pandas as pd

from tools.signal_lab.regimes import (
    HOUR,
    categorize,
    design,
    interval,
    km_median,
    overlap_weights,
)


def rational_median(t, hit, w):
    """Independent exact arithmetic calculation for nonnegative integer multiplicities."""
    remaining = Fraction(1)
    for at in sorted(set(t)):
        risk = int(w[t >= at].sum())
        events = int(w[(t == at) & hit].sum())
        if risk:
            remaining *= Fraction(risk - events, risk)
            if remaining <= Fraction(1, 2):
                return (at + 999) // 1000
    return np.nan


class MedianTests(TestCase):
    def test_tied_event_precedes_withdrawal(self):
        # Counting the withdrawal before the first hit would yield 100 ms.
        t = [100_000, 100_000, 200_000]
        hit = [True, False, True]
        self.assertEqual(km_median(t, hit, np.ones((1, 3)))[0], 200.0)

    def test_half_mass_crossing_includes_ties(self):
        t = np.r_[np.arange(5, 84) * 1000, 84_000, np.arange(85, 165) * 1000]
        result = km_median(t, np.ones(160, dtype=bool), np.ones((1, 160)))
        self.assertEqual(result[0], 84.0)

    def test_no_crossing_or_no_weight_does_not_create_median(self):
        t = [0, 4000, 6000]
        hit = [False, False, False]
        self.assertTrue(np.isnan(km_median(t, hit, np.ones((1, 3)))[0]))
        self.assertTrue(np.isnan(km_median(t, [True] * 3, np.zeros((1, 3)))[0]))
        self.assertTrue(np.isnan(km_median([], [], np.zeros((1, 0)))[0]))

    def test_exact_reference_including_off_grid_withdrawals(self):
        rng = np.random.default_rng(421)
        for _ in range(30):
            times = rng.integers(0, 16, 30) * 350
            hit = rng.integers(0, 2, 30).astype(bool)
            mult = rng.integers(0, 6, (8, 30))
            correct = [rational_median(times, hit, row) for row in mult]
            np.testing.assert_allclose(km_median(times, hit, mult), correct, equal_nan=True)

    def test_sparse_bootstrap_interval_is_suppressed(self):
        self.assertIsNone(interval(np.array([2.0, 3.0, np.nan])))
        self.assertIsNone(interval(np.array([])))
        self.assertEqual(interval(np.r_[np.full(19, 50.0), np.nan]), [50.0, 50.0])


class SupportTests(TestCase):
    def test_stratum_cutpoints_and_time_bands(self):
        d = pd.DataFrame(
            {
                "time_left_s": [59.9, 60, 180],
                "abs_bp": [1.5, 2, 4],
                "up_cents": [19.9, 20, 80],
                "utc_hour": [5, 6, 23],
            }
        )
        self.assertEqual(categorize(d).tolist(), [0, 10, 17])
        self.assertEqual(categorize(d, time=True).tolist(), [0, 41, 71])

    def test_weights_balance_each_stratum_in_every_draw(self):
        a, b = np.array([0, 0, 1, 2]), np.array([0, 1, 1, 3])
        first = np.array([[1, 1, 1, 1], [1, 2, 0, 3]])
        second = np.array([[1, 1, 1, 1], [3, 1, 4, 2]])
        wa, wb = overlap_weights([a, b], [first, second])
        np.testing.assert_allclose(wa[0], [1 / 3, 1 / 3, 2 / 3, 0])
        np.testing.assert_allclose(wb[0], [2 / 3, 1 / 3, 1 / 3, 0])
        for key in range(4):
            np.testing.assert_allclose(wa[:, a == key].sum(1), wb[:, b == key].sum(1))
        np.testing.assert_allclose(wa[1], [0.5, 1, 0, 0])
        np.testing.assert_allclose(wb[1], [1.5, 0, 0, 0])

    def test_split_is_right_open_and_keeps_missing_baselines_out_of_risk_set(self):
        h = np.arange(0, 7)
        d = pd.DataFrame(
            {
                "shock_us": h * HOUR,
                "utc_hour": h,
                "time_left_s": 65,
                "abs_bp": 2,
                "up_cents": 50,
                "eligible": [True, False, True, True, True, True, True],
                "hit": True,
                "duration": [800_000, 1, 800_000, 200_000, 200_000, 200_000, 10_000],
            }
        )
        row = design(d, 0, 3 * HOUR, 6 * HOUR, 100)
        self.assertEqual(row["shocks"], [3, 3])
        self.assertEqual(row["eligible"], [2, 3])
        for mode in ("raw", "overlap", "tie_stable"):
            self.assertEqual(row[mode]["medians_ms"], [800.0, 200.0])
            self.assertEqual(row[mode]["drop_ms"], 600.0)
        # After the strata no longer overlap, the contrast must be unavailable.
        d.loc[d.utc_hour >= 3, "up_cents"] = 81
        disjoint = design(d, 0, 3 * HOUR, 6 * HOUR, 10)
        self.assertIsNone(disjoint["overlap"]["drop_ms"])
        self.assertEqual(disjoint["overlap"]["support"], [0, 0])
        self.assertEqual(disjoint["overlap"]["finite_draws"], 0)
