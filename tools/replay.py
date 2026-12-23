"""Replay random edit histories against the independent oracles in tests/test_observe.py, tests/test_publishing.py and
tests/test_multilingual.py.

python -B tools/replay.py FIRST LAST [--sites | --live | --translations | --locked] [--jobs N] [--hash-seed N]     seeds FIRST to LAST-1, eight steps each

Every run uses another order of sets, as separate processes do. The output names it, so that a failure can be repeated.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import io
import multiprocessing
import os
from pathlib import Path
import random
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


def one(seed: int, kind: str) -> tuple[int, str]:
    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
    from test_multilingual import LockedOracleTests
    from test_multilingual import OracleTests as Translations
    from test_observe import OracleTests
    from test_publishing import LiveOracleTests, SiteOracleTests

    class History({"sites": SiteOracleTests, "live": LiveOracleTests, "translations": Translations, "locked": LockedOracleTests}.get(kind, OracleTests)):
        def runTest(self) -> None:
            self.replay(seed)
    out = io.StringIO()
    result = unittest.TextTestRunner(stream=out).run(History())
    return seed, "" if result.wasSuccessful() else out.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("first", type=int)
    parser.add_argument("last", type=int)
    chosen = parser.add_mutually_exclusive_group()
    chosen.add_argument("--sites", dest="kind", action="store_const", const="sites", default="", help="edit a written help and its built site")
    chosen.add_argument("--live", dest="kind", action="store_const", const="live", help="the same on a server that does not always answer")
    chosen.add_argument("--translations", dest="kind", action="store_const", const="translations", help="edit a help and its version in another language")
    chosen.add_argument("--locked", dest="kind", action="store_const", const="locked", help="the same while some files cannot be read")
    parser.add_argument("--jobs", type=int, default=min(14, os.cpu_count() or 1))
    parser.add_argument("--hash-seed", type=int, default=random.randrange(1, 2**32))
    args = parser.parse_args()
    os.environ["PYTHONHASHSEED"] = str(args.hash_seed)  # Workers inherit it.
    started = time.perf_counter()
    with ProcessPoolExecutor(args.jobs, mp_context=multiprocessing.get_context("spawn")) as pool:
        failed = [(seed, text) for seed, text in pool.map(one, range(args.first, args.last), [args.kind] * (args.last - args.first)) if text]
    for seed, text in failed:
        print(f"seed {seed}\n{text}")
    print(f"{args.last - args.first} histories, {len(failed)} failed, {time.perf_counter() - started:.1f} s, hash seed {args.hash_seed}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
