"""The paper's layout code must stop on text, charts or pages that do not fit."""

from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

HAS_REPORTLAB = find_spec("reportlab") is not None


@unittest.skipUnless(HAS_REPORTLAB, "ReportLab is not installed in this environment")
class LayoutTests(unittest.TestCase):
    def setUp(self):
        from tools.signal_lab import paperkit

        self.k = paperkit
        paperkit.fonts()
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.paper = paperkit.Paper(Path(folder.name) / "draft", 1, "Title", "Subject")
        self.paper.page("Section", "A page", "Its subtitle")

    def test_numbers_use_a_true_minus_sign_and_keep_their_unit(self):
        self.assertEqual((self.k.number(-1234.5, 1), self.k.signed(2, 0), self.k.pc(0.1234)), ("−1,234.5", "+2", "12.3%"))
        for width in range(60, 140, 5):
            for line in self.k.wrapped("the quote moved after 184 ms on the stamps", width, "Reg", 10):
                self.assertFalse(line.endswith("184"), line)

    def test_halves_round_as_they_do_on_the_site(self):
        for x, d, text in ((166.5, 0, "167"), (130.5, 0, "131"), (-2.5, 0, "−3"), (0.565, 2, "0.57"), (69.649, 1, "69.6")):
            self.assertEqual(self.k.number(x, d), text)

    def test_published_paper_rebuilds_from_the_verified_evidence(self):
        from tools.signal_lab import report

        evidence = report.inputs()
        self.assertEqual(len(report.PAGES), 19)
        draft = self.k.Paper(self.paper.base, len(report.PAGES), "Signal & Delay", "IE 421")
        for page in report.PAGES:
            page(draft, evidence)
        draft.save()
        manuscript = draft.base.with_suffix(".md").read_text()
        self.assertEqual(manuscript, report.OUT.with_suffix(".md").read_text())
        alarm_page = report.PAGES.index(report.monitor) + 1
        self.assertIn(f"| recorder_monitor.py | {alarm_page} |", manuscript)
        self.assertIn(report.AUTHORS, manuscript)

    def test_text_that_cannot_fit_is_refused(self):
        with self.assertRaisesRegex(ValueError, "Unbreakable"):
            self.k.wrapped("antidisestablishmentarianism", 30, "Reg", 10)
        with self.assertRaisesRegex(ValueError, "too wide"):
            self.paper.label(43, 100, "a long label", limit=20)

    def test_charts_refuse_an_axis_that_hides_a_value(self):
        curve = [("a", [0, 1, 2], [0, 5, 11], self.k.BLUE)]
        with self.assertRaisesRegex(ValueError, "Axis excludes"):
            self.paper.chart("Too small", curve, [0, 1, 2], [0, 5, 10], "Caption")
        with self.assertRaisesRegex(ValueError, "Axis excludes"):
            self.paper.steps("Too small", [0, 1, 2], [("a", [1, 9], self.k.BLUE)], [0, 1, 2], [0, 5], "Caption")

    def test_a_page_past_its_margin_or_a_missing_page_stops_the_build(self):
        self.paper.p("It fits.")
        self.paper.save()
        self.assertIn("It fits.", self.paper.base.with_suffix(".md").read_text())
        for pages, depth in ((2, 100), (1, self.k.BOTTOM + 1)):
            paper = self.k.Paper(self.paper.base.with_name("other"), pages, "Title", "Subject")
            paper.page("Section", "A page", "Its subtitle")
            paper.y = depth
            with self.assertRaisesRegex(ValueError, "page heights"):
                paper.save()
            self.assertFalse(paper.base.with_suffix(".pdf").exists())


if __name__ == "__main__":
    unittest.main()
