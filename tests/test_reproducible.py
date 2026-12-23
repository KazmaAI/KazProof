"""The same input gives the same result, in the same order, in every process."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools")]

import reproduce


class ReproducibleTests(unittest.TestCase):
    def test_the_order_of_sets_decides_nothing(self):
        with ThreadPoolExecutor() as pool:
            first, second = pool.map(reproduce.digests, (1, 2))
        self.assertGreater(len(first), 50)
        self.assertEqual({k: v for k, v in first.items() if second[k] != v}, {})
        self.check(reproduce.record(first), json.loads(reproduce.RECORD.read_text(encoding="utf-8")))

    def check(self, now: dict, kept: dict) -> None:
        changed = [k for k, (text, result) in now["results"].items() if k in kept["results"] and kept["results"][k][0] == text and kept["results"][k][1] != result]
        if now["rules"] == kept["rules"]:
            self.assertEqual(changed, [], "the rules give other results, raise the VERSION of the changed module")
        self.assertEqual(now, kept, "run python tools/reproduce.py --record")

    def test_other_results_need_another_version(self):
        kept = {"rules": "1", "results": {"a": ["text", "result"], "b": ["text", "result"]}}
        other = {**kept["results"], "a": ["text", "changed"]}
        with self.assertRaisesRegex(AssertionError, "raise the VERSION"):
            self.check({"rules": "1", "results": other}, kept)
        for now in ({"rules": "2", "results": other}, {"rules": "1", "results": {**kept["results"], "a": ["new text", "changed"]}}):
            with self.assertRaisesRegex(AssertionError, "--record"):
                self.check(now, kept)
        self.check(kept, kept)


if __name__ == "__main__":
    unittest.main()
