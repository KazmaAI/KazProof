"""Measure a whole project with an invented collection of any size, and hold its answers against what is known to be true.

    python tools/scale.py --internal 900 --published 100 --folder ../large

Every command runs as a process of its own, as for a person at the console, so its time includes the start of Python, and its memory is its own. The first run of a command writes,
the others find nothing to do. Afterwards the collection is edited, and the workspace that followed the edits is compared with a new one that never saw the former state. The folder must be
new. It is kept, so its content can be looked at, and nothing leaves the computer.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import json
import os
from pathlib import Path
import platform
import random
import statistics
import subprocess
import sys
from time import perf_counter, sleep
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

from measure import peak
from support.library import RULES, Library

READING = ("next", "inbox", "statements --disposition unclassified", "report --format json", "report --format html", "dashboard")


def child(arguments: list[str]) -> int:
    """Run one command in this process and tell its memory on the last line."""
    from kazproof.interfaces.cli import main
    try:
        code = main(arguments)
    except SystemExit as end:
        code = end.code
    print(json.dumps({"code": code, "megabytes": round(peak() / 2**20)}), file=sys.stderr)
    return 0


def size(folder: Path) -> int:
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())


class Trial:
    def __init__(self, project: Path):
        self.project, self.rows = project, []

    def start(self, command: str, *more: str) -> subprocess.Popen:
        name, *options = command.split()
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.Popen([sys.executable, "-B", __file__, "child", name, str(self.project), *options, *more], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)

    def run(self, command: str, *more: str, times: int = 1, note: str = "", show: str = "") -> str:
        took, memory, out = [], [], b""
        for _ in range(times):
            began = perf_counter()
            process = self.start(command, *more)
            out, errors = process.communicate()
            took.append(perf_counter() - began)
            told = json.loads(errors.splitlines()[-1]) if errors else {"code": process.returncode}
            if process.returncode or told["code"] not in (0, 1, 3):
                raise RuntimeError(f"{command} ended with {told['code']}\n{errors.decode('utf-8', 'replace')[-3000:]}")
            memory.append(told["megabytes"])
        self.rows.append({"command": command.split(" ")[0] if not show else show, "note": note, "trials": times, "median": statistics.median(took), "p95": sorted(took)[max(0, -(-times * 95 // 100) - 1)],
                          "megabytes": max(memory), "state": size(self.project.parent / (".kazproof" if self.project.name == "project.toml" else f".{self.project.stem}"))})
        row = self.rows[-1]
        print(f"| {row['command']} | {row['note']} | {times} | {row['median']:.1f} | {row['p95']:.1f} | {row['megabytes']:,} | {row['state'] / 2**20:,.0f} |", flush=True)
        return out.decode("utf-8")


def answers(project: Path) -> dict[str, Any]:
    """What a workspace says now, without names and times that differ between two workspaces."""
    from kazproof.app.auditing import standing
    from kazproof.domain.wire import plain
    from kazproof.evidence.links import decisions
    from kazproof.project import load_project
    from kazproof.storage.store import Store
    loaded = load_project(project)
    with Store.open(loaded.state, readonly=True) as store:
        places = {}
        for item in store.heads("occurrence"):
            text = store.get(item.claim).text
            places[item.id] = (item.source.partition(":")[2], item.locator.path or item.path, text)
        return {"comparisons": sorted((c.relation, places.get(c.governing, ()), places.get(c.other, ()), json.dumps(plain(c.differences))) for c in store.heads("comparison") if c.status != "closed"),
                "decisions": sorted((places[d.occurrence.partition("@")[0]], d.question, d.verdict) for d in decisions(store)),
                "open findings": sorted((places[store.get(d).occurrence.partition("@")[0]], f.severity) for f in store.heads("finding") if f.status not in ("closed", "withdrawn", "awaiting_verification") for d in f.decisions[:1]),
                "standing": {k: v for k, v in standing(store).items() if k in ("verdicts", "comparisons", "unlinked", "set_aside", "unclassified", "duties", "undocumented", "unread")},
                "problems": store.problems()}


def judge(library: Library, found: dict[str, Any]) -> dict[str, Any]:
    """The answers against the truth. A right answer names the right rule."""
    pairs = {(other[1], other[2]): (relation, governing) for relation, governing, other, _ in found["comparisons"] if governing and other and other[0] == "help" and relation != "disagreement"}
    counts: Counter[str] = Counter()
    for number in range(library.published):
        for rule, told, truth in library.pages[number]:
            relation, governing = pairs.get((library.place(number), library.sentence(rule, told, free=library.reworded(rule))), (None, None))
            right = governing is not None and governing[2] == library.sentence(rule, library.number(rule))
            counts[f"{truth} {'without a pair' if relation is None else relation if right else 'paired with another rule'}"] += 1
    planted = sum(n for k, n in counts.items() if k.startswith("conflict "))
    told_wrong = sum(r == "conflict" for r, *_ in found["comparisons"])
    disagreements = {(g[1], o[1]) for r, g, o, _ in found["comparisons"] if r == "disagreement" and g[0] == "internal"}
    echoes = {(f"{rule // RULES // 200:04}/rules-{rule // RULES:06}.md", f"{n // 200:04}/rules-{n:06}.md") for n, rule in library.echoes.items() if not {n, rule // RULES} & library.gone}
    wrong = {library.place(n) for n in range(library.published) if not library.loan(n)[2]}
    decided = {place[1] for place, _, verdict in found["decisions"] if verdict == "contradicted"}
    return {"sentences": dict(sorted(counts.items())), "planted conflicts": planted, "found conflicts": counts["conflict conflict"], "reported conflicts": told_wrong,
            "planted contradictions between documents": len(echoes), "found contradictions between documents": len(echoes & disagreements), "reported contradictions between documents": len(disagreements),
            "wrong recorded claims": len(wrong), "found wrong recorded claims": len(wrong & decided), "reported wrong recorded claims": len(decided)}


def edited(library: Library, chance: random.Random) -> Library:
    """One percent of the rules and a setting change, some documents disappear and some pages move."""
    share = lambda whole, part: max(1, whole // part)  # noqa: E731
    return replace(library, edits=frozenset(chance.sample(range(library.internal * RULES), share(library.internal * RULES, 100))), raised=frozenset({0}),
                   gone=frozenset(chance.sample(range(library.internal), share(library.internal, 200))), moved=frozenset(chance.sample(range(library.published), share(library.published, 50))))


def project_for(folder: Path, name: str, library: Library) -> Path:
    """A second workspace beside the first one, for the same files."""
    path = folder / f"{name}.toml"
    path.write_text((folder / "project.toml").read_text(encoding="utf-8").replace("schema = 1", f'schema = 1\nstate = ".{name}"', 1), encoding="utf-8")
    return path


def fill(trial: Trial, folder: Path) -> None:
    trial.run("init")
    trial.run("snapshot", note="first")
    trial.run("extract", note="first")
    trial.run("claims", str(folder / "claims.toml"), note="first")
    trial.run("compare", note="first")
    trial.run("audit", note="first")


def differences(one: dict[str, Any], other: dict[str, Any]) -> dict[str, int]:
    found = {}
    for name in one:
        if isinstance(one[name], list):
            left, right = Counter(map(repr, one[name])), Counter(map(repr, other[name]))
            found[name] = sum((left - right).values()) + sum((right - left).values())
        else:
            found[name] = int(one[name] != other[name])
    return found


def interrupted(trial: Trial, chance: random.Random, longest: float) -> bool:
    """End the command at a random moment, as a crash would. Returns whether it was still running."""
    process = trial.start("watch")
    sleep(chance.uniform(0.2, longest * 0.9))
    ended = process.poll() is None
    process.kill()
    process.communicate()
    return ended


def main() -> int:
    if sys.argv[1:2] == ["child"]:
        return child(sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--internal", type=int, default=900, help="governing documents")
    parser.add_argument("--published", type=int, default=100, help="help pages. Every fifth one also exists in Arabic")
    parser.add_argument("--folder", type=Path, required=True, help="a new folder for the collection and its workspaces")
    parser.add_argument("--repeat", type=int, default=5, help="runs of commands that find nothing to do or only read")
    parser.add_argument("--kills", type=int, default=5, help="how often the command that follows the edits is ended in the middle")
    parser.add_argument("--spread", action="store_true", help="subjects that resemble each other less")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    folder = args.folder.resolve()
    if folder.exists():
        parser.error(f"{folder} exists. Name a new folder")
    library, chance = Library(args.internal, args.published, seed=args.seed, spread=args.spread), random.Random(args.seed)
    folder.mkdir(parents=True)
    files = library.write(folder)
    print(f"{platform.system()} {platform.release()} {platform.machine()}, {os.cpu_count()} processors, Python {platform.python_version()}")
    print(f"{files:,} files with {size(folder) / 2**20:,.1f} MB, seed {args.seed}. They were written just before, so the system may still hold them in memory.\n")
    print("| Command | Run | Trials | Median s | p95 s | MB of memory | MB of state |\n| --- | --- | ---: | ---: | ---: | ---: | ---: |")
    trial = Trial(folder / "project.toml")
    fill(trial, folder)
    for command in ("snapshot", "extract", "compare", "watch"):
        trial.run(command, times=args.repeat, note="no change")
    waiting = json.loads(trial.run("next --json", times=args.repeat, note="reads"))["result"]
    for command in ("inbox", "report --format json", "report --format html", "dashboard"):
        more = ("--output", str(folder / "out" / command.split()[-1])) if command != "inbox" else ()
        trial.run(command, *more, times=args.repeat, note="reads", show=command)
    before = judge(library, answers(trial.project))
    replace(library, edits=frozenset({7})).write(folder)
    trial.run("watch", note="one sentence changed")
    trial.run("watch", note=f"{edited(library, chance).write(folder):,} files changed")
    after = edited(library, chance)
    changed, ended = after.write(folder), 0
    for _ in range(args.kills):
        ended += interrupted(trial, chance, trial.rows[-1]["median"])
    trial.run("watch", note=f"{changed:,} files changed, after {ended} runs that were ended in the middle")
    second = Trial(project_for(folder, "fresh", after))
    print("\nA new workspace with the edited files:\n")
    fill(second, folder)
    kept, fresh = answers(trial.project), answers(second.project)
    print(f"\nDifferences between both workspaces: {json.dumps(differences(kept, fresh))}")
    print(f"Pieces of work that wait: {waiting['waiting']:,} {json.dumps(waiting['kinds'])}")
    print(f"Before the edits: {json.dumps(before)}")
    print(f"After the edits: {json.dumps(judge(after, kept))}")
    return 0 if not kept["problems"] and not any(differences(kept, fresh).values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
