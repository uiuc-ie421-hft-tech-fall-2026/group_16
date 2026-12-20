"""The forecast and the timing monitor on the October-November recording, with known answers."""

import unittest

import numpy as np

from tools.signal_lab import recorder_forecast as f, recorder_monitor as m
from tools.signal_lab.recorder import Recording


class ForecastTests(unittest.TestCase):
    def test_prior_strict_and_final_tie(self):
        times = np.array([20, 20, 30])
        np.testing.assert_array_equal(f.history(times, np.array([20, 21, 30, 31]), np.array([0]))[:, 0], [-1, 1, 1, 2])

    def test_cutoff_excludes_future_btc_prints(self):
        t = np.arange(0, 2_100_000, 10_000)
        p = 100 + 0.0001 * np.arange(len(t))
        at = np.array([1_500_000])
        x = f.btc_features(t, p, at, 100, np.ones(1))[0]
        p[t >= 1_400_000] = 1e6
        np.testing.assert_array_equal(f.btc_features(t, p, at, 100, np.ones(1))[0], x)
        # An earlier feed sees prices from after the decision. Only that arm may use them.
        self.assertTrue(np.any(f.btc_features(t, p, at, -100, np.ones(1))[0] != x))

    def test_features_and_target_boundaries(self):
        t = np.arange(0, 3_000_001, 50_000)
        bid = np.where(t < 1_250_000, 4500, np.where(t < 1_500_000, 4600, 5000))
        q = np.array([t, t, bid, bid + 100])
        at, x, _, y, _, info = f.contract_grid(q, 0)
        self.assertEqual(at[0], 1_250_000)
        self.assertEqual(y[:2].tolist(), [1, 4])
        new = q.copy()
        new[2:, t >= 1_250_000] += 200
        np.testing.assert_array_equal(f.contract_grid(new, 0)[1][0], x[0])
        q[3, t == 1_350_000] = 0
        at2, *_, info2 = f.contract_grid(q, 0)
        self.assertNotIn(1_250_000, at2)
        self.assertGreater(info2["valid_at_decision"], info2["labels"])
        self.assertGreater(info["labels"], info2["labels"])

    def test_server_sees_the_last_quote_of_each_millisecond(self):
        arrays = {"start": np.array([5_000_000]), "q_n": np.array([4]), "p_n": np.array([0]), "q_v": np.array([1, 3, 2, 9]), "q_r": np.array([10, 20, 20, 300_000]),
                  "q_b": np.array([4000, 4100, 4200, 4300]), "q_a": np.array([4100, 4200, 4300, 4400])}
        got = f.received(Recording("made-up", arrays), 0)
        self.assertEqual(got.tolist(), [[5_010_000, 5_020_000], [5_001_000, 5_002_000], [4000, 4200], [4100, 4300]])

    def test_sums_of_products_give_the_direct_ridge_fit(self):
        rng = np.random.default_rng(421)
        x = rng.normal(size=(400, 4)) * [1, 5, 0.1, 1]
        x[:, 3] = 2.0  # never varies, so it cannot be used
        y = x[:, :3] @ [1, -0.5, 3] + rng.normal(size=400)
        total = f.moments(x[:150], y[:150]) + f.moments(x[150:], y[150:])
        np.testing.assert_allclose(total, f.moments(x, y))
        base, coef = f.ridge(total)
        z = (x[:, :3] - x[:, :3].mean(0)) / x[:, :3].std(0)
        direct = np.linalg.solve(z.T @ z + len(y) * f.RIDGE * np.eye(3), z.T @ (y - y.mean()))
        np.testing.assert_allclose(base + x @ coef, y.mean() + z @ direct)
        self.assertEqual(coef[3], 0)

    def test_resampled_losses_start_with_the_sample(self):
        loss, n = np.array([[4.0, 2.0], [6.0, 3.0], [2.0, 1.0]]), np.array([10, 20, 30])
        total, size = f.gains(loss, n, reps=50)
        self.assertEqual((total[0].tolist(), size[0], total.shape), ([12, 6], 60, (51, 2)))
        np.testing.assert_allclose(total[:, 1] / total[:, 0], 0.5)


def minutes(n=30):
    # Both streams start with a gap of 50 ms. All windows are supported.
    x = np.full((2, 3, n), 50 * m.NS, dtype=np.int64)
    x[:, 2] = 100
    return x


class MonitorTests(unittest.TestCase):
    def test_deduplicate_pairs_and_half_open_minutes(self):
        r = np.r_[np.full(102, 500), m.MINUTE]
        v = 500 - np.r_[np.arange(101), 0, 0]
        np.testing.assert_array_equal(m.summarize(r, v, 0, 2), [[0, 0], [1, 0], [101, 0]])
        with self.assertRaises(ValueError):
            m.summarize(r[::-1], v, 0)

    def test_three_minutes_prefix_missing_direction_and_strict_threshold(self):
        x = minutes()
        x[0, 0:2, 15:] += 6 * m.NS
        x[0, 0:2, 15] -= m.NS  # exactly 5 does not count
        x[0, 2, 18] = 19  # two prior high minutes are lost
        x[0, :2, 20] -= 12 * m.NS  # change of direction
        self.assertIsNone(m.warnings(x[:, :, :23])["first"])
        w = m.warnings(x[:, :, :24])
        self.assertEqual((w["first"], w["unsupported"], w["minutes"]), (24, 1, 1))
        self.assertEqual(m.warnings(x)["first"], 24)
        x[1, 2, 0] = 0
        self.assertEqual(m.warnings(x)["status"], "no baseline")

    def test_no_opportunity_is_not_a_negative(self):
        x = minutes()
        x[1, 2, 17:] = 0
        self.assertEqual(m.warnings(x)["status"], "no opportunity")

    def test_common_change_and_fixed_bias_are_invisible(self):
        x = minutes()
        x[:, :2, 16:] += 100 * m.NS
        x[0, :2] += 150 * m.NS
        self.assertIsNone(m.warnings(x)["first"])
        x[0, :2, 16:] -= 30 * m.NS
        self.assertEqual(m.warnings(x)["first"], 19)

    def test_a_planted_step_warns_and_a_constant_never_does(self):
        r = np.arange(0, m.SPAN * m.MINUTE, 500 * m.NS, dtype=np.int64)
        bitcoin, quotes = (r, r - 120 * m.NS), m.summarize(r, r - 10 * m.NS, 0)
        first = [m.planted(bitcoin, quotes, 0, step, m.ONSET)["first"] for step in (5, 6, 30)]
        self.assertEqual(first, [None, m.ONSET + 3, m.ONSET + 3])
        self.assertIsNone(m.planted(bitcoin, quotes, 0, 60, -1)["first"])

    def test_the_feed_that_moved_and_steps_at_contract_switches(self):
        x = minutes()
        x[1, 1, 20:] -= 9 * m.NS
        x[0, 1, 20:] += 2 * m.NS
        self.assertEqual(m.moved_feed(x, 23), (1, [2.0, -9.0]))
        floor, count = np.full(30, 50 * m.NS), np.full(30, 100)
        floor[10:] += 6 * m.NS  # at a switch
        floor[17:] += 6 * m.NS  # between switches
        floor[25:] += 5 * m.NS  # not over the threshold
        self.assertEqual(m.steps(floor, count), [2, 1, 29, 5])


if __name__ == "__main__":
    unittest.main()
