"""Replay random edit histories against the independent oracle in tests/test_observe.py.

python -B tools/replay.py FIRST LAST [--jobs N]     seeds FIRST to LAST-1, eight steps each
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import io
import os
from pathlib import Path
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


def one(seed: int) -> tuple[int, str]:
    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
    from test_observe import OracleTests

    class History(OracleTests):
        def runTest(self) -> None:
            self.replay(seed)
    out = io.StringIO()
    result = unittest.TextTestRunner(stream=out).run(History())
    return seed, "" if result.wasSuccessful() else out.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("first", type=int)
    parser.add_argument("last", type=int)
    parser.add_argument("--jobs", type=int, default=min(14, os.cpu_count() or 1))
    args = parser.parse_args()
    started = time.perf_counter()
    with ProcessPoolExecutor(args.jobs) as pool:
        failed = [(seed, text) for seed, text in pool.map(one, range(args.first, args.last)) if text]
    for seed, text in failed:
        print(f"seed {seed}\n{text}")
    print(f"{args.last - args.first} histories, {len(failed)} failed, {time.perf_counter() - started:.1f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
