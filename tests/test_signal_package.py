"""Local reader packaging must not leak unrelated data, serve an older experiment or mix results that disagree."""

from copy import deepcopy
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from unittest.mock import patch

from tools.signal_lab import build


class ReaderTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.base = Path(root.name)
        self.site = self.base / "site"
        self.site.mkdir()
        for name in build.ASSETS:
            (self.site / name).write_text("example")
        self.page = self.site / "index.html"
        self.page.write_text((build.SITE / "index.html").read_text())
        (self.base / "signal-and-delay.pdf").write_text("example")

    def test_script_hash_is_stable_until_evidence_changes(self):
        build.version_assets(self.site)
        first = self.page.read_text()
        build.version_assets(self.site)
        self.assertEqual(first, self.page.read_text())
        js = self.site / "evidence.js"
        js.write_text("refreshed")
        build.version_assets(self.site)
        last = self.page.read_text()
        self.assertNotEqual(first, last)
        self.assertIn("evidence.js?v=" + build.digest(js)[:12], last)
        self.assertEqual(last.count("evidence.js"), 1)

    def test_missing_chart_script_is_detected(self):
        self.page.write_text(self.page.read_text().replace("delay.js", "broken.js"))
        with self.assertRaisesRegex(ValueError, "delay.js"):
            build.version_assets(self.site)

    def test_zip_uses_only_portable_assets(self):
        (self.site / "ignored.csv").write_text("raw")
        dest = self.base / "bundle.zip"
        with patch.object(build, "ROOT", self.base):
            build.package_site(self.site, dest)
            with ZipFile(dest) as reader:
                self.assertEqual(
                    sorted(reader.namelist()), sorted("Signal and Delay/" + k for k in build.ASSETS)
                )
                for name in build.ASSETS:
                    self.assertEqual(
                        reader.read("Signal and Delay/" + name), (self.site / name).read_bytes()
                    )
            (self.site / "signal-and-delay.pdf").write_text("stale")
            with self.assertRaisesRegex(ValueError, "Rebuild"):
                build.package_site(self.site, dest)


class AgreementTests(unittest.TestCase):
    """The site build stops when two result files tell different stories about the same data."""

    @classmethod
    def setUpClass(cls):
        names = ("recorder", "delay", "regimes", "order", "recorder-monitor", "recorder-forecast")
        cls.data = {k: build.load(build.EVIDENCE / f"{k}.json") for k in names}
        cls.baseline = {}
        for name, sub in (("main", ""), ("replication", "replication-aug08-13")):
            x = build.load(build.ROOT / sub / "analysis" / "rigor-summary.json")
            cls.baseline[name] = {"n": x["counts"]["shocks"]}

    def test_published_files_agree(self):
        build.check_autumn(self.data, self.baseline)

    def test_each_disagreement_stops_the_build(self):
        def broken(path, value, message):
            data = deepcopy(self.data)
            at = data
            for key in path[:-1]:
                at = at[key]
            at[path[-1]] = value(at[path[-1]])
            with self.subTest(path), self.assertRaisesRegex(ValueError, message):
                build.check_autumn(data, self.baseline)

        more = lambda x: x + 1
        broken(("recorder", "venue", "shocks"), more, "Autumn shock counts")
        broken(("recorder", "venue", "missing", "unknown_shocks"), more, "unknown outcomes")
        broken(("recorder", "venue", "timing", "n"), more, "lost matched sets")
        broken(("delay", "first_quote", "250-50", "raw", "medians_ms"), lambda x: [x[0] + 1, x[1]], "medians differ")
        broken(("order", "pairs", "points_ms"), lambda x: x[:-1], "plotted pairs")
        broken(("recorder-monitor", "warned"), more, "do not add up")
        broken(("recorder-monitor", "planted_constant", "changed_verdicts"), lambda x: [0, 1], "constant delay")
        broken(("recorder-forecast", "squared", "by_day"), lambda x: x[:-1], "days or shifts")

    def test_missing_map_must_match_the_autumn_result(self):
        tables = [build.load(build.REVIEW / name) for name in ("missing.json", "missing-days.json")]
        venue = self.data["recorder"]["venue"]
        packed = build.missing_map(*tables, venue)
        now = packed["offsets_ms"].index(0)
        self.assertEqual(packed["severity_pct"][-1], 100)
        self.assertAlmostEqual(packed["pp"][now][-1], venue["missing"]["lower"][0], 2)
        for limits in (packed["hours"], packed["days"]):
            for points, bands in zip(packed["pp"], limits):
                for point, (low, high) in zip(points, bands):
                    self.assertTrue(low < point < high)
        for i, change in ((0, lambda t: t["observed_pp"].__setitem__(now, 0.0)), (1, lambda t: t["grid"][now][0].__setitem__(0, 0.0))):
            altered = deepcopy(tables)
            change(altered[i])
            with self.subTest(i), self.assertRaisesRegex(ValueError, "differs from the autumn result"):
                build.missing_map(*altered, venue)


if __name__ == "__main__":
    unittest.main()
