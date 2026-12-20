"""Check the files that a reader will actually open after extraction."""
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import json
import unittest
from urllib.parse import urlsplit

from tools.signal_lab import build


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.assets = []
        self.sections = []
        self.in_nav = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "nav":
            self.in_nav = True
        if tag == "a" and self.in_nav:
            self.sections.append(a["href"])
        if tag in ("a", "script", "link", "img"):
            url = a.get("src", a.get("href"))
            if url:
                self.assets.append((tag, urlsplit(url)))

    def handle_endtag(self, tag):
        if tag == "nav":
            self.in_nav = False


class SubmissionTests(unittest.TestCase):
    def test_dashboard_entry_points_and_assets(self):
        for filename in ("index.html", "sensitivity.html", "orderbook-3d.html"):
            doc = Links()
            doc.feed((build.SITE / filename).read_text())
            if filename == "index.html":
                self.assertEqual(doc.sections, ["#replay", "#delay", "#clocks", "#stress", "#checks", "#research"])
            for tag, url in doc.assets:
                if url.scheme:
                    self.assertEqual(tag, "a", "Remote dependencies break offline viewing")
                    continue
                if not url.path:
                    continue
                self.assertIn(url.path, build.ASSETS)
                if url.query:
                    self.assertEqual(url.query, "v=" + build.digest(build.SITE / url.path)[:12])

    def test_packaged_data_matches_analysis(self):
        raw = (build.SITE / "evidence.js").read_text()
        displayed = json.loads(raw.removeprefix("window.EVIDENCE = ").rstrip(";\n"))
        self.assertEqual(displayed, build.gather())
        data = (build.SITE / "sensitivity.html").read_text().split("const [M,D,W]=", 1)[1].split(";\n", 1)[0]
        self.assertEqual(json.loads(data), [
            build.load(build.REVIEW / name) for name in ("missing.json", "missing-days.json", "width.json")
        ])

    def test_final_documents_and_checksums(self):
        for name, directory in (("signal-and-delay.pdf", build.ROOT), ("timing-review.pdf", build.REVIEW)):
            self.assertEqual(build.digest(directory / name), build.digest(build.SITE / name))
        inventory = (build.SITE / "SHA256SUMS.txt").read_text().splitlines()
        self.assertEqual(inventory, [sha256((build.SITE / n).read_bytes()).hexdigest() + "  " + n for n in build.ASSETS])
        manifest = build.load(build.EVIDENCE / "provenance.json")
        for name, checksum in manifest["analysis_code"].items():
            self.assertEqual(build.digest(Path(name)), checksum, name)
