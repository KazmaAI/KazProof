"""The measuring tool runs every task and counts what was written."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

from kazproof.app.reporting import FORMATS, WRITERS
import measure
from support import invented


class MeasureTests(unittest.TestCase):
    def test_a_measurement(self):
        task = {"what": "report", "findings": 6, "format": "json", "language": "en"}
        found = measure.measure(task)
        self.assertEqual({k: found[k] for k in task}, task)
        self.assertEqual(found["bytes"], sum(len(x.encode()) for x in WRITERS["json"](invented.report(6, sources=8), ("en",), ()).values()))
        self.assertTrue(0 <= found["seconds"] < 60 and 5 < found["megabytes"] < 1000, found)

    def test_every_format_is_measured(self):
        tasks = measure.reports([1, 2])
        self.assertEqual({(t["findings"], t["format"]) for t in tasks}, {(n, form) for n in (1, 2) for form in FORMATS})
        self.assertEqual(sum(t["format"] == "pdf" for t in tasks), 4)

    def test_what_a_process_reads_and_writes(self):
        before = measure.moved()
        if before is None:
            self.skipTest("this system does not tell it")
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "data").write_bytes(bytes(5_000_000))
            (Path(folder) / "data").read_bytes()
        after = measure.moved()
        for one, other in zip(before, after):
            self.assertTrue(5_000_000 <= other - one < 6_000_000, (before, after))

    def test_a_failure_is_not_a_measurement(self):
        with self.assertRaisesRegex(RuntimeError, "KeyError"):
            measure.measure({"findings": 1, "format": "none", "language": "en"})


if __name__ == "__main__":
    unittest.main()
