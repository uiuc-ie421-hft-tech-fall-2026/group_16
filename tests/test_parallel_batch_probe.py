import gzip
import json
from pathlib import Path
import tempfile
import time
import unittest

from test_benchmark import payload
import parallel_batch_probe as probe


class WorkerTests(unittest.TestCase):
    def test_every_level_validated_and_original_body_archived(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "raw.json.gz"
            body = json.dumps([payload()]).encode()
            result = probe.process_body(body, ["123"], path, time.monotonic())
            self.assertTrue(result["valid"])
            self.assertEqual(result["levels"], 201)
            self.assertEqual(gzip.open(path, "rb").read(), body)
            bad = payload()
            bad["bids"][-1]["size"] = "-1"
            with self.assertRaises(ValueError):
                probe.process_body(json.dumps([bad]).encode(), ["123"], path, time.monotonic())

    def test_missing_is_auditable_and_does_not_write_success_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "raw.json.gz"
            result = probe.process_body(b"[]", ["123"], path, time.monotonic())
            self.assertFalse(result["valid"])
            self.assertEqual(result["missing"], ["123"])
            self.assertFalse(path.exists())

    def test_malformed_response_is_not_misclassified_as_missing_assets(self):
        for body in [b'{}', b'[null]']:
            with tempfile.TemporaryDirectory() as directory, self.assertRaisesRegex(ValueError, "Malformed"):
                probe.process_body(body, ["123"], Path(directory) / "raw.gz", time.monotonic())


if __name__ == "__main__":
    unittest.main()
