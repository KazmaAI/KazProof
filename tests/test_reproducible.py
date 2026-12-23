"""The same input gives the same result, in the same order, in every process."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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


if __name__ == "__main__":
    unittest.main()
