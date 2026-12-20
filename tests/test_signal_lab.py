"""Small, deterministic tests. No network, vendor files or historical recordings required."""

import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
import pandas as pd

from tools.signal_lab import recovery as r, stress as s
from tools.speed_bump.hy_lead_lag import hy_by_hour
from tools.speed_bump.live_analysis import Run


class StressTests(unittest.TestCase):
    def test_complete_window_respects_contract_and_embedded_gap(self):
        times = np.array([-801000, -1000, 0, 1050000])
        x = np.array([40, 45, 50, 52], dtype=float)
        path, status = s.complete_path(times, x, -801000, 1050001)
        self.assertEqual(status, "complete")
        self.assertEqual(path[s.INDEX - 1], 45)
        self.assertEqual(path[s.INDEX], 50)
        self.assertEqual(s.complete_path(times, x, -801000, 1050000)[1], "contract_edge")
        x[2] = np.nan
        self.assertEqual(s.complete_path(times, x, -801000, 1050001)[1], "invalid_quote_or_gap")
        self.assertEqual(s.complete_path(times[1:], x[1:], -900000, 1050001)[1], "no_prior_quote")
        with self.assertRaises(ValueError):
            s.complete_path(times + np.array([0, 0, 1, 0]), x, -900000, 1050001)

    def test_endpoint_differs_from_intrawindow_extreme(self):
        x = np.where(s.TIME == 250, 51.0, 50.0)
        v, _, _ = s.path_scores(x, 1, 1, "shock")
        np.testing.assert_array_equal(v[:, s.ZERO], [1, 100])
        np.testing.assert_array_equal(v[:, s.ZERO + 1], [0, 0])
        np.testing.assert_array_equal(v[:, s.ZERO - 1], [0, 100])
        inverse = s.path_scores(100 - x, -1, 1, "shock")[0]
        np.testing.assert_array_equal(v, inverse)

    def test_all_continuous_bounds_include_fractional_kinks(self):
        path = np.random.default_rng(123).integers(0, 101, len(s.TIME))
        for kind, fun in [("shock", np.min), ("placebo", np.max)]:
            _, curve, _ = s.path_scores(path, -1, 1, kind)
            for radius in (0, 5, 250, 800):
                start = np.arange(-radius * 2, radius * 2 + 1) / 2
                prior = np.ceil(start).astype(int) - 1 + s.INDEX
                end = np.floor(start + s.H).astype(int) + s.INDEX
                self.assertEqual(curve[radius // 5], fun(path[prior] - path[end]))

    def test_a_matched_move_is_known_at_every_real_shift(self):
        rng = np.random.default_rng(421)
        path = rng.integers(0, 101, len(s.TIME)).astype(float)

        def at(t):  # the last quote at or before t
            return path[int(np.floor(t)) + s.INDEX]

        def before(t):  # the last quote strictly before t
            return path[int(np.ceil(t)) - 1 + s.INDEX]

        curve = s.any_shift(path, -1)
        for d in (0, 1, -1, 300, -300, 0.5, *rng.uniform(-300, 300, 400)):
            t = -d
            move = (at(t + 250) - before(t)) - (at(t - 250) - before(t - 500))
            k = d if d == int(d) else np.floor(d) + 0.5  # nothing changes between two whole milliseconds
            self.assertEqual(curve[int(np.flatnonzero(s.ANY == k)[0])], -move)
        grid = np.arange(s.ZERO - 60, s.ZERO + 61)
        v, _, _ = s.path_scores(path, -1, 1, "shock")
        np.testing.assert_array_equal(curve[::10], v[0, grid] - v[0, grid + 100])

    def test_matched_sets_weight_one_each_even_with_missing_sources(self):
        def cohort(t, v, parents):
            rows = pd.DataFrame(
                {"market_slug": "x", "shock_direction": 1, "source_shock_us": parents}, index=t
            )
            scores = np.zeros((len(t), 2, len(s.GRID)))
            scores[:, 0, s.ZERO] = v
            return s.Cohort(rows, scores, None, None, None, {}, 0)

        a = cohort([100, 200, 300], [11, 22, 99], [100, 200, 300])
        b = cohort([1, 2, 3, 4], [2, 4, 8, 99], [100, 100, 200, 400])
        y, keep, controls = s.paired_differences(a, b)
        self.assertEqual(controls, 3)
        np.testing.assert_array_equal(keep, [0, 1])
        np.testing.assert_array_equal(y[:, len(s.PRE_GRID) // 2], [8, 14])

    def test_budget_nesting_and_uniform_mean(self):
        x = np.array([[3, 5, 8], [5, 8, 1]], float)
        np.testing.assert_array_equal(s.budget_lower(x), [13, 4])
        np.testing.assert_array_equal(s.budget_lower(x.sum(0, keepdims=True)), [13, 8])
        np.testing.assert_allclose(s.stress_paths(x, "shock")[:, 3:5], np.c_[x[:, 1], x.mean(1)])
        np.testing.assert_array_equal(s.stress_paths(x, "placebo")[:, -1], x.max(1))

    def test_hour_bootstrap_reweights_rows(self):
        v = np.array([[4], [6], [8]], float)
        a = s.estimates(v, np.array([2, 2, 8]), np.array([2, 8]), np.array([[2, 0], [1, 1], [0, 2]]))
        np.testing.assert_allclose(a[:, 0], [6, 5, 6, 8])
        np.testing.assert_array_equal(s.draws(7, 15), s.draws(7, 15))


class ReceiptTests(unittest.TestCase):
    def test_sleep_cutoff_is_permanent_even_if_wall_clock_recovers(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            filename = "capture-fixture.jsonl.gz"
            with gzip.open(folder / filename, "wt") as stream:
                for i, drift in enumerate([0, 2_000_000, 0]):
                    row = {
                        "source": "binance",
                        "receive_utc_us": i * 1000000 + drift,
                        "receive_monotonic_ns": i * 1000000000,
                        "message": {"e": "aggTrade", "T": i, "E": i, "p": 42},
                    }
                    stream.write(json.dumps(row) + "\n")
            (folder / "meta.json").write_text(
                json.dumps({"files": [filename], "contracts": [{"up_token": "a"}]})
            )
            run = Run(folder)
            self.assertEqual(run.counts["records_after_first_sleep"], 2)
            self.assertEqual(len(run.price), 1)


class RecoveryTests(unittest.TestCase):
    def test_fft_overlap_matches_original_estimator_at_every_lag(self):
        (tx, x), tapes = r.make_tapes(297)
        ty, y = r.observe(tapes, r.World("ordered"))
        prepared = r.prepare(tx, x)
        actual = r.score(prepared, ty, y)[2]
        a, b, dy = ty[:-1], ty[1:], np.diff(y)
        mask = (a >= r.SAFE) & (b < r.N - r.SAFE)
        _, direct = hy_by_hour(tx, x, a[mask], b[mask], dy[mask], r.LAGS)
        expected = direct[0] / np.sqrt(prepared[1][2] * (dy[mask] ** 2).sum())
        np.testing.assert_allclose(actual, expected, atol=1e-11)
        self.assertLessEqual(abs(r.LAGS[actual.argmax()] * r.STEP - 100), 25)

    def test_discrete_grid_matches_direct_products(self):
        (tx, x), tapes = r.make_tapes(211)
        ty, y = r.observe(tapes, r.World("lead", -100))
        curves = r.score(r.prepare(tx, x), ty, y)
        for j, k in enumerate((1, 20)):
            dx = r.changes(r.previous(tx, x), k)
            dy = r.changes(r.previous(ty, y), k)
            for lag in (-100, -20, 0, 25, 100):
                v = dx[r.TIME[r.INTERIOR] - lag] @ dy[r.INTERIOR]
                v /= np.linalg.norm(dx[r.INTERIOR]) * np.linalg.norm(dy[r.INTERIOR])
                self.assertAlmostEqual(v, curves[j, lag + r.M], places=12)

    def test_offset_is_observationally_equivalent(self):
        _, data = r.make_tapes(0)
        a = r.observe(data, r.World("real", 100))
        b = r.observe(data, r.World("offset", 0, "offset", 100))
        for i in range(2):
            np.testing.assert_array_equal(a[i], b[i])
        for world in r.WORLDS:
            stamps, _ = r.observe(data, world)
            self.assertTrue((np.diff(stamps) > 0).all(), world.name)

    def test_missing_observations_do_not_generate_signal(self):
        x, _ = r.make_tapes(0)
        curves = r.score(r.prepare(*x), np.array([]), np.array([]))
        np.testing.assert_array_equal(r.estimate(curves), np.zeros((3, 2)))
