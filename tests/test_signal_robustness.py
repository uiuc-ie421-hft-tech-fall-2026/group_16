from pathlib import Path
import tempfile
import unittest

import numpy as np

from tools.signal_lab import bounds as b
from tools.signal_lab.provenance import check_manifest, digest
from tools.speed_bump.lead_lag_rigor import label, remeasure


class CompletionTest(unittest.TestCase):
    def test_every_grid_point_against_reference(self):
        rng = np.random.default_rng(926)
        for i in range(16):
            times = np.flatnonzero(rng.random(1200) < 0.21) * 1000 - 520000
            mid = np.cumsum(rng.choice([-0.5, 0, 0.5], size=len(times))) + 50
            mid[rng.random(len(mid)) < 0.04] = np.nan
            direction = 1 if i % 2 else -1
            tick = 0.1 if i % 3 else 1.0
            end = 630000 if i % 2 else 275000
            window = times, mid, -999999, end
            v = b.hit_grid(*window, direction, tick)
            expected = [
                label(remeasure(window, 0, tick, direction, int(s * 1000)), 250000) for s in b.SHIFTS
            ]
            np.testing.assert_allclose(v, expected, equal_nan=True)
            # Every real shift, not only multiples of 5 ms: whole milliseconds, then points between them.
            every = b.hit_grid(*window, direction, tick, b.ANY)
            np.testing.assert_array_equal(every[:: b.STEP], v)
            for d in (-300, -299, -1, 1, 187, 300, *rng.uniform(-300, 300, 25)):
                whole = round(d * 1000)  # in microseconds, as the reference takes it
                at = whole / 1000 if whole % 1000 == 0 else whole // 1000 + 0.5
                want = label(remeasure(window, 0, tick, direction, whole), 250000)
                np.testing.assert_allclose(every[np.flatnonzero(b.ANY == at)[0]], want, equal_nan=True)

    def test_censoring_after_known_hit_does_not_change_it(self):
        t = np.array([-1000, 0, 10000, 20000])
        price = np.array([40.0, 40.0, 41.0, np.nan])
        v = b.hit_grid(t, price, -1_000_000, 1_000_000, 1, 1.0)
        self.assertEqual(v[b.CENTER], 1)
        price[2] = 40.0
        self.assertTrue(np.isnan(b.hit_grid(t, price, -1_000_000, 1_000_000, 1, 1.0)[b.CENTER]))

    def test_undrawn_and_unobserved_controls_are_free(self):
        shocks = np.array([[1.0], [np.nan], [0.0]])
        refs = np.array([[1.0], [0.0], [np.nan], [0.0]])
        lo, hi = b.complete(shocks, refs, np.array([0, 0, 1, 1]))
        np.testing.assert_allclose(lo[:, 0], [100 / 3, -200 / 3, -100])
        np.testing.assert_allclose(hi[:, 0], [200 / 3, 100, 0])
        with self.assertRaises(ValueError):
            b.complete(shocks, refs, np.zeros(4, dtype=int))


class ManifestTest(unittest.TestCase):
    def test_hash_and_path_checks(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            f = root / "test"
            f.write_text("BTC")
            record = {"name": "test", "sha256": digest(f)}
            self.assertEqual(check_manifest(root, [record])["test"]["bytes"], 3)
            f.write_text("USD")
            with self.assertRaises(ValueError):
                check_manifest(root, [record])
            with self.assertRaises(ValueError):
                check_manifest(root, [{"name": "../unknown", "sha256": ""}])
