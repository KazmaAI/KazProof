"""Run each test module in its own process, several at a time. Same tests as unittest discovery."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def run(path: Path, verbose: bool) -> tuple[str, int, int, int, float, str]:
    started = time.perf_counter()
    command = [sys.executable, "-B", "-X", "utf8", "-m", "unittest", "discover", "-s", "tests", "-p", path.name]
    result = subprocess.run(command + ["-v"] * verbose, cwd=ROOT, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    output = result.stdout + result.stderr
    ran = re.search(r"^Ran (\d+) test", output, re.M)
    skipped = re.search(r"skipped=(\d+)", output)
    return (path.stem, result.returncode, int(ran[1]) if ran else 0,
            int(skipped[1]) if skipped else 0, time.perf_counter() - started, output)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modules", nargs="*", help="module names such as test_wire, default all")
    parser.add_argument("--jobs", type=int, default=max(1, min(8, (os.cpu_count() or 2) // 2)))
    parser.add_argument("-v", "--verbose", action="store_true", help="show every test name")
    args = parser.parse_args()
    paths = sorted((ROOT / "tests").glob("test_*.py"))
    if args.modules:
        wanted = {name.removesuffix(".py") for name in args.modules}
        missing = wanted - {p.stem for p in paths}
        if missing:
            parser.error("unknown test module " + ", ".join(sorted(missing)))
        paths = [p for p in paths if p.stem in wanted]
    started = time.perf_counter()
    with ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(lambda p: run(p, args.verbose), paths))
    failed = [r for r in results if r[1] or not r[2]]
    for name, code, count, skipped, seconds, output in results:
        mark = "FAIL" if code or not count else "ok"
        print(f"{mark:4}  {name:28} {count:4} tests  {skipped} skipped  {seconds:6.2f} s")
        if args.verbose and not code:
            print(output)
    for name, *_, output in failed:
        print(f"\n===== {name}\n{output}")
    total, skips = sum(r[2] for r in results), sum(r[3] for r in results)
    print(f"{'FAILED' if failed else 'OK'}  {total} tests in {len(results)} modules, {skips} skipped, "
          f"{time.perf_counter() - started:.1f} s, Python {sys.version.split()[0]}")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
