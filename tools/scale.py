"""Measure a whole project with an invented collection of any size, and hold its answers against what is known to be true.

    python tools/scale.py --internal 900 --published 100 --folder ../large
    python tools/scale.py --claims 150000 --folder ../audit

The first form follows documents that change. The second one takes over an earlier audit, also after it was ended in the middle, and moves the workspace: a backup, its restoration and an export.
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

from measure import moved, peak
from support.archive import Large
from support.library import RULES, Library


def child(arguments: list[str]) -> int:
    """Run one command in this process and tell its memory on the last line."""
    from kazproof.interfaces.cli import main
    try:
        code = main(arguments)
    except SystemExit as end:
        code = end.code
    print(json.dumps({"code": code, "megabytes": round(peak() / 2**20), "moved": [round(x / 2**20) for x in moved() or ()]}), file=sys.stderr)
    return 0


def size(place: Path) -> int:
    return place.stat().st_size if place.is_file() else sum(f.stat().st_size for f in place.rglob("*") if f.is_file())


class Trial:
    def __init__(self, project: Path):
        self.project, self.rows = project, []

    def start(self, command: str, *more: str) -> subprocess.Popen:
        words = command.split()
        at = 2 if words[0] == "workspace" else 1
        env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"} | {"PYTHONUTF8": "1", "PYTHONPYCACHEPREFIX": str(self.project.parent / "bytecode")}  # As installed: the program is compiled once.
        return subprocess.Popen([sys.executable, __file__, "child", *words[:at], str(self.project), *words[at:], *more], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)

    def run(self, command: str, *more: str, times: int = 1, note: str = "", show: str = "") -> str:
        took, memory, exchanged, out = [], [], [], b""
        for _ in range(times):
            began = perf_counter()
            process = self.start(command, *more)
            out, errors = process.communicate()
            took.append(perf_counter() - began)
            told = json.loads(errors.splitlines()[-1]) if errors else {"code": process.returncode}
            if process.returncode or told["code"] not in (0, 1, 3):
                raise RuntimeError(f"{command} ended with {told['code']}\n{errors.decode('utf-8', 'replace')[-3000:]}")
            memory.append(told["megabytes"])
            exchanged.append(told["moved"])
        self.rows.append({"command": command.split(" ")[0] if not show else show, "note": note, "trials": times, "median": statistics.median(took), "p95": sorted(took)[max(0, -(-times * 95 // 100) - 1)],
                          "megabytes": max(memory), "moved": " / ".join(f"{x:,}" for x in max(exchanged)), "state": size(self.project.parent / (".kazproof" if self.project.name == "project.toml" else f".{self.project.stem}"))})
        row = self.rows[-1]
        print(f"| {row['command']} | {row['note']} | {times} | {row['median']:.1f} | {row['p95']:.1f} | {row['megabytes']:,} | {row['moved']} | {row['state'] / 2**20:,.0f} |", flush=True)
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
    arabic = Counter()
    for number in range(0, library.published, 5):
        for rule, told, truth in library.pages[number]:
            if truth != "none":
                relation, governing = pairs.get((library.place(number, 1), library.sentence(rule, told, 1)), (None, None))
                arabic["without a pair" if governing is None else "right pair" if governing[2] == library.sentence(rule, library.number(rule)) else "paired with another rule"] += 1
    told_wrong = sum(r == "conflict" for r, *_ in found["comparisons"])
    disagreements = {(g[1], o[1]) for r, g, o, _ in found["comparisons"] if r == "disagreement" and g[0] == "internal"}
    echoes = {(f"{rule // RULES // 200:04}/rules-{rule // RULES:06}.md", f"{n // 200:04}/rules-{n:06}.md") for n, rule in library.echoes.items() if not {n, rule // RULES} & library.gone}
    wrong = {library.place(n) for n in range(library.published) if not library.loan(n)[2]}
    decided = {place[1] for place, _, verdict in found["decisions"] if verdict == "contradicted"}
    return {"sentences": dict(sorted(counts.items())), "Arabic sentences with a rule": dict(sorted(arabic.items())), "planted conflicts": planted, "found conflicts": counts["conflict conflict"], "reported conflicts": told_wrong,
            "planted contradictions between documents": len(echoes), "found contradictions between documents": len(echoes & disagreements), "reported contradictions between documents": len(disagreements),
            "wrong recorded claims": len(wrong), "found wrong recorded claims": len(wrong & decided), "reported wrong recorded claims": len(decided)}


def edited(library: Library, chance: random.Random) -> Library:
    """One percent of the rules and a setting change, some documents disappear and some pages move."""
    share = lambda whole, part: max(1, whole // part)  # noqa: E731
    return replace(library, edits=frozenset(chance.sample(range(library.internal * RULES), share(library.internal * RULES, 100))), raised=frozenset({0}),
                   gone=frozenset(chance.sample(range(library.internal), share(library.internal, 200))), moved=frozenset(chance.sample(range(library.published), share(library.published, 50))))


def project_for(folder: Path, name: str) -> Path:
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
    for name in dict.fromkeys((*one, *other)):
        if isinstance(one.get(name, []), list):
            left, right = (Counter(map(repr, x.get(name, ()))) for x in (one, other))
            found[name] = sum((left - right).values()) + sum((right - left).values())
        else:
            found[name] = int(one[name] != other[name])
    return found


def sound(problems: list[str], *compared: dict[str, int]) -> bool:
    return not problems and not any(n for found in compared for n in found.values())


def interrupted(trial: Trial, chance: random.Random, longest: float, command: str = "watch", *more: str) -> bool:
    """End the command at a random moment, as a crash would. Returns whether it was still running."""
    process = trial.start(command, *more)
    sleep(chance.uniform(0.2, longest * 0.9))
    ended = process.poll() is None
    process.kill()
    process.communicate()
    return ended


def contents(project: Path) -> dict[str, Any]:
    """Every current record with its content, and what is wrong with the store."""
    from kazproof.project import load_project
    from kazproof.storage.store import Store
    with Store.open(load_project(project).state, readonly=True) as store:
        return {**{kind: store.digests(kind) for kind in store.kinds()}, "problems": store.problems()}


def take_over(folder: Path, claims: int, repeat: int, kills: int, chance: random.Random) -> int:
    """Import an earlier audit of any size, move the workspace, and compare every copy with the original."""
    large = Large(claims)
    audit = str(large.write(folder))
    heading(folder, f"An archive with {claims:,} claims in two passes and {len(list((folder / 'help').rglob('*.md'))):,} pages, {size(folder / 'audit') / 2**20:,.1f} MB")
    trial, plain = Trial(folder / "project.toml"), Trial(project_for(folder, "plain"))
    for one in (plain, trial):
        one.run("init")
    plain.run("import --dry-run", audit, show="import --dry-run")
    plain.run("import", audit, note="first")
    ended = sum([interrupted(trial, chance, plain.rows[-1]["median"], "import", audit) for _ in range(kills)])
    trial.run("import", audit, note=f"after {ended} runs that were ended in the middle" + (f" and {kills - ended} that came to an end before" if ended < kills else ""))
    resumed = differences(contents(plain.project), contents(trial.project))
    trial.run("import", audit, times=repeat, note="again")
    trial.run("snapshot", note="first")
    trial.run("audit", note="first")
    trial.run("watch", times=repeat, note="no change")
    for command in ("next", "next --as visitor", "inbox", "report --format json", "report --format html"):
        trial.run(command, *(("--output", str(folder / "out" / command.split()[-1])) if command.startswith("report") else ()), times=repeat, note="reads", show=command)
    said = json.loads(trial.run("watch --json", note="no change"))["result"]["standing"]
    trial.run("workspace check", show="workspace check")
    trial.run("workspace backup", str(folder / "backup"), show="workspace backup")
    trial.run("export", str(folder / "moved.zip"))
    restored, moved = Trial(project_for(folder, "restored")), Trial(project_for(folder, "moved"))
    restored.run("workspace restore", str(folder / "backup"), show="workspace restore")
    moved.run("init")
    moved.run("import", str(folder / "moved.zip"), note="the export")
    original = contents(trial.project)
    found = {"resumed import": resumed, "restored backup": differences(original, contents(restored.project)), "imported export": differences(original, contents(moved.project))}
    told = {"claims": len(original["claim"]), "verdicts": said["verdicts"], "findings": said["findings"]}
    for name, count in found.items():
        print(f"{name}: {sum(count.values())} differences in {sum(map(len, original.values())):,} records" + (f" {json.dumps(count)}" if any(count.values()) else ""))
    print(f"backup {size(folder / 'backup') / 2**20:,.0f} MB, export {size(folder / 'moved.zip') / 2**20:,.0f} MB, problems {len(original['problems'])}")
    print(f"Expected {json.dumps(large.truth)}\nFound    {json.dumps(told)}")
    return 0 if told == large.truth and sound(original["problems"], *found.values()) else 1


def heading(folder: Path, what: str) -> None:
    print(f"{platform.system()} {platform.release()} {platform.machine()}, {os.cpu_count()} processors, Python {platform.python_version()}")
    print(f"{what}. The files were written just before, so the system may still hold them in memory.\n")
    print("| Command | Run | Trials | Median s | p95 s | MB of memory | MB read / written | MB of state |\n| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")


def main() -> int:
    if sys.argv[1:2] == ["child"]:
        return child(sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--internal", type=int, default=900, help="governing documents")
    parser.add_argument("--published", type=int, default=100, help="help pages. Every fifth one also exists in Arabic")
    parser.add_argument("--claims", type=int, default=0, help="import an earlier audit with this many claims instead")
    parser.add_argument("--folder", type=Path, required=True, help="a new folder for the collection and its workspaces")
    parser.add_argument("--repeat", type=int, default=5, help="runs of commands that find nothing to do or only read")
    parser.add_argument("--kills", type=int, default=5, help="how often the import or the command that follows the edits is ended in the middle")
    parser.add_argument("--spread", action="store_true", help="subjects that resemble each other less")
    parser.add_argument("--terms", action="store_true", help="a project that lists its own words in both languages")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    folder = args.folder.resolve()
    if folder.exists():
        parser.error(f"{folder} exists. Name a new folder")
    chance = random.Random(args.seed)
    folder.mkdir(parents=True)
    if args.claims:
        return take_over(folder, args.claims, args.repeat, args.kills, chance)
    library = Library(args.internal, args.published, seed=args.seed, spread=args.spread, terms=args.terms)
    files = library.write(folder)
    heading(folder, f"{files:,} files with {size(folder) / 2**20:,.1f} MB, seed {args.seed}")
    trial = Trial(folder / "project.toml")
    fill(trial, folder)
    for command in ("snapshot", "extract", "compare", "watch"):
        trial.run(command, times=args.repeat, note="no change")
    waiting = json.loads(trial.run("next --json", times=args.repeat, note="reads"))["result"]
    for command in ("next --as writers", "inbox", "report --format json", "report --format html", "dashboard"):
        more = ("--output", str(folder / "out" / command.split()[-1])) if command.startswith(("report", "dashboard")) else ()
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
    second = Trial(project_for(folder, "fresh"))
    print("\nA new workspace with the edited files:\n")
    fill(second, folder)
    kept, fresh = answers(trial.project), answers(second.project)
    print(f"\nDifferences between both workspaces: {json.dumps(differences(kept, fresh))}")
    print(f"Pieces of work that wait: {waiting['waiting']:,} {json.dumps(waiting['kinds'])}")
    print(f"Before the edits: {json.dumps(before)}")
    print(f"After the edits: {json.dumps(judge(after, kept))}")
    return 0 if sound(kept["problems"], differences(kept, fresh)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
