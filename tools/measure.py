"""Measure time, memory and size with invented data of any size. Nothing leaves the computer, and nothing is written outside a temporary folder.

    python tools/measure.py reports --findings 1000 5000

Every measurement runs in a process of its own, so the memory is that of one task. Times depend on the computer and on what else it does.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]


def peak() -> int:
    """The most memory that this process has used, in bytes."""
    if sys.platform != "win32":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD), *((name, ctypes.c_size_t) for name in ("peak", "now", "paged_peak", "paged", "other_peak", "other", "file", "file_peak"))]
    counters = Counters(cb=ctypes.sizeof(Counters))
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.GetCurrentProcess.restype = wintypes.HANDLE
    api.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    if not api.K32GetProcessMemoryInfo(api.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return counters.peak


def moved() -> tuple[int, int] | None:
    """Bytes that this process has read and written with calls of the system, also those that the system holds in memory. `None` where it does not tell."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [(name, ctypes.c_ulonglong) for name in ("reads", "writes", "others", "read", "written", "other")]
        counters = Counters()
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.GetCurrentProcess.restype = wintypes.HANDLE
        api.GetProcessIoCounters.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters)]
        if not api.GetProcessIoCounters(api.GetCurrentProcess(), ctypes.byref(counters)):
            raise ctypes.WinError(ctypes.get_last_error())
        return counters.read, counters.written
    try:
        told = dict(line.split(": ") for line in Path("/proc/self/io").read_text(encoding="ascii").splitlines())
    except OSError:
        return None
    return int(told["rchar"]), int(told["wchar"])


def one_report(task: dict) -> dict:
    """Write one format in one language. What it needs before that is measured on its own."""
    from kazproof.app.reporting import WRITERS
    from support import invented, typeface
    started = perf_counter()
    report = invented.report(task["findings"], sources=8)
    ready = perf_counter()
    with tempfile.TemporaryDirectory() as folder:
        given = typeface.save(Path(folder))
        began = perf_counter()
        files = WRITERS[task["format"]](report, (task["language"],), given)
        took, memory = perf_counter() - began, peak()
    data = {name: x if isinstance(x, bytes) else x.encode("utf-8") for name, x in files.items()}
    return {**task, "seconds": round(took, 2), "invented in": round(ready - started, 2), "megabytes": round(memory / 2**20), "bytes": sum(map(len, data.values()))}


def reports(sizes: list[int]) -> list[dict]:
    from kazproof.app.reporting import FORMATS
    both = ("html", "markdown", "xlsx", "pdf")
    return [{"what": "report", "findings": n, "format": form, "language": tag} for n in sizes for form in FORMATS for tag in (("en", "ar") if form in both else ("en",))]


def measure(task: dict) -> dict:
    done = subprocess.run([sys.executable, "-B", __file__, "one", json.dumps(task)], capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise RuntimeError(f"{task}\n{done.stderr}")
    return json.loads(done.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    of_reports = commands.add_parser("reports", help="write every format of a report")
    of_reports.add_argument("--findings", type=int, nargs="+", default=[1000, 5000])
    of_reports.add_argument("--jobs", type=int, default=4, help="measurements at the same time")
    commands.add_parser("one", help="run one measurement and print it").add_argument("task", type=json.loads)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.command == "one":
        json.dump(one_report(args.task), sys.stdout)
        return 0
    print(f"{platform.system()} {platform.machine()}, Python {platform.python_version()}, {args.jobs} at the same time\n")
    print("| Findings | Format | Seconds | MB of memory | Size in KB |\n| ---: | --- | ---: | ---: | ---: |")
    with ThreadPoolExecutor(args.jobs) as pool:
        for row in pool.map(measure, reports(args.findings)):
            print(f"| {row['findings']:,} | {row['format']} {row['language']} | {row['seconds']} | {row['megabytes']:,} | {row['bytes'] // 1024:,} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
