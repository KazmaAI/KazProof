"""Run each test class in its own process, several at a time. Same tests as unittest discovery."""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def units(path: Path) -> list[tuple[Path, str]]:
    """Every class that defines tests. A module without one still runs, so that an import error is visible."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        return [(path, "")]
    names = [node.name for node in tree.body if isinstance(node, ast.ClassDef)
             and any(isinstance(item, ast.FunctionDef) and item.name.startswith("test") for item in node.body)]
    return [(path, name) for name in names] or [(path, "")]


def run(unit: tuple[Path, str], verbose: bool, durations: int) -> tuple[str, int, int, int, float, str]:
    path, name = unit
    started = time.perf_counter()
    command = [sys.executable, "-B", "-X", "utf8", "-m", "unittest", "discover", "-s", "tests", "-p", path.name]
    command += ["-k", f"{path.stem}.{name}."] if name else []
    command += ["--durations", str(durations)] if durations else []
    result = subprocess.run(command + ["-v"] * verbose, cwd=ROOT, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    output = result.stdout + result.stderr
    ran = re.search(r"^Ran (\d+) test", output, re.M)
    skipped = re.search(r"skipped=(\d+)", output)
    return (f"{path.stem}.{name}".rstrip("."), result.returncode, int(ran[1]) if ran else 0,
            int(skipped[1]) if skipped else 0, time.perf_counter() - started, output)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modules", nargs="*", help="module names such as test_wire, default all")
    parser.add_argument("--jobs", type=int, default=max(1, min(12, (os.cpu_count() or 2) // 2)))
    parser.add_argument("-v", "--verbose", action="store_true", help="show every test name")
    parser.add_argument("--durations", type=int, default=0, help="show the slowest tests of each class, Python 3.12 or later")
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
        results = list(pool.map(lambda u: run(u, args.verbose, args.durations), [u for p in paths for u in units(p)]))
    failed = [r for r in results if r[1] or not r[2]]
    for name, code, count, skipped, seconds, output in results:
        mark = "FAIL" if code or not count else "ok"
        print(f"{mark:4}  {name:44} {count:4} tests  {skipped} skipped  {seconds:6.2f} s")
        if (args.verbose or args.durations) and not code:
            print(output)
    for name, *_, output in failed:
        print(f"\n===== {name}\n{output}")
    total, skips = sum(r[2] for r in results), sum(r[3] for r in results)
    print(f"{'FAILED' if failed else 'OK'}  {total} tests in {len(paths)} modules, {skips} skipped, "
          f"{time.perf_counter() - started:.1f} s, Python {sys.version.split()[0]}")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
