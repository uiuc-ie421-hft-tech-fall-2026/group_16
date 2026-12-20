"""X26. Independent per-offset replay and synthetic edge cases."""

import unittest

import numpy as np

from tools.signal_lab import delay_levels
from tools.signal_lab.archive import AGREED, INVALID, Tape
from tools.timing_review import width as w
from tools.timing_review import width_days as wd


def tape(t_ms, bid, invalid=None):
    t = np.asarray(t_ms) * w.MS
    prices = np.broadcast_to(bid, t.shape)
    code = np.where(t == invalid * w.MS, INVALID, AGREED) if invalid is not None else np.zeros_like(t)
    return Tape(t, prices, prices + 100, code, np.zeros(0, int), np.zeros(0, int))


class Paths(unittest.TestCase):
    def test_signed_levels_against_original_replay_at_every_offset(self):
        rng = np.random.default_rng(12)
        t = np.arange(0, 300_000, 25)
        source = tape(t, 5000 + rng.integers(-25, 25, len(t)), invalid=12_525)
        ts = np.array([500, 1000, 9200, 11500, 14000, 50_200, 296_700, 297_000]) * w.MS
        s = np.array([1, 1, -1, 1, 1, -1, 1, -1])
        ev = w.extract(source, 0, ts, s, s == 1)
        for j, d in enumerate(w.OFFSETS):
            expected = delay_levels.path(source, 0, w.SLOT, ts - d * w.MS, s)[:, delay_levels.ZERO:]
            ok = np.isfinite(expected[:, 0])
            np.testing.assert_array_equal(ev.valid[:, j], ok)
            actual = ev.level[:, w.LEFT[j]:w.LEFT[j] + len(w.GRID)] - ev.prior[:, [j]]
            np.testing.assert_array_equal((actual[ok] / 200).astype(np.float32), expected[ok])

    def test_boundary_clipping_and_between_grid_missingness(self):
        ts = np.array([500, 800, 2600, 296699, 296700, 297000]) * w.MS
        ones = np.ones(len(ts), int)
        t = tape([0, 3701, 3702, 8000], 5000, invalid=3701)
        rows = w.extract(t, 0, ts, ones, ones == 1)
        np.testing.assert_array_equal(rows.valid.all(axis=1), [False, False, False, True, False, False])
        np.testing.assert_array_equal(rows.valid[:, w.ZERO], [True, False, False, True, True, False])

    def test_ties_and_direction_of_timestamp_shift(self):
        t = tape([0, 975, 1000, 1025], [4000, 4050, 4150, 4160])
        e = w.extract(t, 0, np.array([1_000_000]), np.array([-1]), np.array([True]))
        # +25 ms delays the updates. At 1000 the old 975 row becomes observable,
        # while the baseline still sees the pre-975 quote.
        j = w.ZERO + 1
        self.assertEqual(e.prior[0, j], -8100)
        self.assertEqual(e.level[0, w.LEFT[j]], -8200)
        self.assertEqual(e.prior[0, w.ZERO], -8200)
        self.assertEqual(e.level[0, w.LEFT[w.ZERO]], -8400)

    def test_reanchoring_differs_from_translation(self):
        source = tape([0, 1025, 1050, 1125, 1150], [4000, 4100, 4200, 4300, 4400])
        times = np.array([1_000_000, 8_000_000])
        events = w.extract(source, 0, times, np.ones(2, int), np.array([True, False]))
        fixed, rows, matrix = w.sweep(events, np.random.default_rng(421), 8)
        self.assertEqual(fixed["translated_width_ms"][0], 100)
        self.assertEqual(rows[w.ZERO]["q25_ms"], 25)
        self.assertEqual(rows[w.ZERO]["q75_ms"], 125)
        self.assertEqual(rows[w.ZERO - 2]["q25_ms"], 0)
        self.assertEqual(rows[w.ZERO - 2]["translated_q25_ms"], -25)
        self.assertNotEqual(rows[w.ZERO - 2]["width_ms"][0], 100)
        self.assertTrue(np.isnan(matrix[:, 0]).all())
        self.assertEqual(rows[0]["invalid_draws"], 8)
        self.assertEqual(rows[0]["width_ms"], [None, None, None])

    def test_nonpositive_response_is_undefined(self):
        curves = np.array([[3, 4, 4], [1, 0, -1], [0, 1, 0]], float)
        a, b, result = w.widths(curves)
        self.assertEqual(a[0], 0)
        self.assertEqual(b[0], 0)
        np.testing.assert_allclose(result, [0, np.nan, np.nan])


class JointBand(unittest.TestCase):
    def setUp(self):
        x = np.tile(w.OFFSETS.astype(float), (101, 1))
        self.width = {"150": 1000 + x, "250_all": 550 + x, "50_all": 500 + x}

    def test_different_offsets_reach_opposite_extrema(self):
        self.width["50_all"][1:, 2] += 10
        meta, rows = w.family(self.width, 300)
        self.assertEqual(meta["critical_ms"], 10)
        self.assertEqual(rows["250_all"]["same"]["min_gap_ms"], 450)
        self.assertEqual(rows["250_all"]["same"]["simultaneous_lower_ms"], 440)
        independent = rows["250_all"]["independent"]
        self.assertEqual(independent["min_gap_ms"], -150)
        self.assertFalse(independent["positive_throughout"])
        self.assertEqual(independent["autumn_offset_ms"], -300)
        self.assertEqual(independent["august_offset_ms"], 300)
        meta, rows = w.family(self.width, 100)
        self.assertEqual(meta["critical_ms"], 0)
        self.assertEqual(rows["250_all"]["independent"]["min_gap_ms"], 250)

    def test_invalid_draws_count_against_the_band(self):
        self.width["150"][1:10, 1] = np.nan
        meta, rows = w.family(self.width, 300)
        self.assertTrue(meta["logical_bound_only"])
        self.assertEqual(meta["invalid_draws"], 9)
        self.assertEqual(rows["50_all"]["same"]["simultaneous_lower_ms"], -3000)
        self.assertFalse(rows["250_all"]["independent"]["positive_throughout"])
        self.assertFalse(w.family(self.width, 100)[0]["logical_bound_only"])

    def test_invalid_point_does_not_disappear(self):
        self.width["250_all"][0, 1] = np.nan
        meta, rows = w.family(self.width, 300)
        self.assertTrue(meta["logical_bound_only"])
        self.assertEqual(rows["250_all"]["independent"]["invalid_points"], len(w.OFFSETS))
        self.assertIsNone(rows["250_all"]["same"]["min_gap_ms"])


class DayWeights(unittest.TestCase):
    def test_two_sides_of_the_cut_share_the_day_weight(self):
        time = np.array([0, wd.DAY + 10 * w.HOUR, wd.DAY + 11 * w.HOUR, 2 * wd.DAY])
        dates, index, weights = wd.resample(time, np.random.default_rng(421), 100)
        self.assertEqual(dates.tolist(), [0, 1, 2])
        self.assertEqual(index.tolist(), [0, 1, 1, 2])
        self.assertTrue((weights.sum(axis=1) == 3).all())
        self.assertTrue((weights[:, index[1]] == weights[:, index[2]]).all())

    def test_multiplicity_weights_rows_and_keeps_empty_draws_invalid(self):
        events = w.Events(np.arange(5), np.array([True, True, False, True, False]),
                          np.ones((5, 1), bool), np.array([[200], [400], [0], [1800], [200]]),
                          np.zeros((5, 1)))
        # Last draw gives all its weight to a day outside this period.
        weights = np.array([[1, 1, 1], [2, 1, 0], [0, 0, 3]])
        got = wd.changed_levels(events, np.array([0, 0, 0, 1, 1]), weights)
        np.testing.assert_allclose(got[:, 0], [4 - 1/2, 3 - 1/3, np.nan])
        np.testing.assert_allclose(got[:, 1], [0, 0, np.nan])


if __name__ == "__main__":
    unittest.main()
