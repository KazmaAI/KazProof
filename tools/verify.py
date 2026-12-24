"""Check everything that a computer can check about this checkout, and end with one result.

Nothing is installed outside of a temporary folder, nothing is downloaded, and no file of the checkout is changed.
It takes about ten minutes. A check that does not end with 0 is shown with the end of its output.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
CHECKS = (
    ("tests", "every test, modules in parallel", ("tools/run_tests.py",)),
    ("reproducible", "the same results with other hash seeds, and those that are recorded for this version", ("tools/reproduce.py",)),
    ("replay", "random histories, incremental against full evaluation", ("tools/replay.py", "1", "10")),
    ("commands", "the list of all commands is current", ("tools/commands.py", "--check")),
    ("register", "tasks, histories and links", ("tools/work.py", "check", "--refs")),
    ("release", "build twice, install without a network, play the first guide, restore, upgrade, go back, remove", ("tools/release.py",)),
)


def git(*arguments: str) -> str:
    done = subprocess.run(["git", "-C", str(ROOT), *arguments], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return done.stdout.strip() if done.returncode == 0 else ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", action="append", choices=[name for name, _, _ in CHECKS], help="one check, repeatable. Default is all of them")
    parser.add_argument("--lines", type=int, default=60, help="how much of the output of a failed check is shown")
    args = parser.parse_args(argv)
    print(f"revision {git('rev-parse', 'HEAD') or 'unknown'}, Python {sys.version.split()[0]}, {sys.platform}")
    if changed := git("status", "--porcelain"):
        print(f"{len(changed.splitlines())} files differ from this revision. The release is built from the revision, everything else uses the files as they are.")
    env, failed = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}, []
    for name, about, command in CHECKS:
        if args.only and name not in args.only:
            continue
        print(f"\n{name}: {about}", flush=True)
        began = time.monotonic()
        done = subprocess.run([sys.executable, "-B", *command], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        lines = done.stdout.rstrip().splitlines()
        print("\n".join(lines[-args.lines:] if done.returncode else lines[-1:]))
        print(f"{'FAILED with ' + str(done.returncode) if done.returncode else 'ok'} after {time.monotonic() - began:.0f} s", flush=True)
        failed += [name] if done.returncode else []
    print(f"\n{'FAILED: ' + ', '.join(failed) if failed else 'ALL OK'}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
