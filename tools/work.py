"""Repository work log. This module has no dependency on the planned product."""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ID = r"S\d{2}-\d{2}"
TRANSITIONS = {
    "start": ({"pending"}, "active"),
    "checkpoint": ({"active"}, "active"),
    "pause": ({"active"}, "paused"),
    "fail": ({"active"}, "failed"),
    "block": ({"active"}, "blocked"),
    "resume": ({"paused", "failed", "blocked"}, "active"),
    "handoff": ({"active"}, "paused"),
    "done": ({"active"}, "done"),
}
FIELDS = set("seq task action state actor time branch commit summary evidence next".split())


@dataclass(frozen=True)
class Task:
    name: str
    needs: tuple[str, ...]
    title: str
    first: str
    accept: str


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(root, *args):
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", check=False)
    require(result.returncode == 0, result.stderr.strip() or "Git command failed")
    return result.stdout.strip()


def register(root):
    tasks = {}
    stage = None
    stages = []
    for line in (root / "work/ROADMAP.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            stage = line.split()[1]
            require(re.fullmatch(r"S\d{2}", stage) and stage not in stages, line)
            stages.append(stage)
        if not line.strip().startswith("|"):
            continue
        if line.startswith(("| ---", "| ID ")):
            continue
        parts = [col.strip() for col in line.strip().strip("|").split("|")]
        require(len(parts) == 5 and all(parts), f"Bad task row {line}")
        name, dep, title, first, accept = parts
        require(re.fullmatch(ID, name) and stage == name[:3] and name not in tasks,
                f"Invalid, duplicated or misplaced ID {name}")
        needs = tuple(dep.split()) if dep != "-" else ()
        require((bool(needs) or not tasks) and len(set(needs)) == len(needs)
                and all(n in tasks for n in needs), f"Dependency order error on {name}")
        tasks[name] = Task(name, needs, title, first, accept)
    require(tasks and all(any(k.startswith(s) for k in tasks) for s in stages),
            "Missing tasks or empty stage")
    return tasks


def validate(event, task, prior):
    require(isinstance(event, dict) and set(event) == FIELDS, f"{task} event schema")
    require(all(isinstance(event[k], str) for k in FIELDS - {"seq"}), f"{task} bad field type")
    require(type(event["seq"]) is int and event["seq"] == len(prior) + 1
            and event["task"] == task, f"{task} sequence or identity error")
    for k in FIELDS - {"seq", "next"}:
        require(event[k].strip() and "\n" not in event[k] and "\r" not in event[k],
                f"{task} missing or multiline {k}")
    require(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", event["commit"]), f"{task} bad commit")
    dt = datetime.fromisoformat(event["time"])
    require(dt.tzinfo == timezone.utc, f"{task} time must be UTC")
    action = event["action"]
    previous = prior[-1]["state"] if prior else "pending"
    require(action in TRANSITIONS and previous in TRANSITIONS[action][0]
            and event["state"] == TRANSITIONS[action][1],
            f"{task} cannot {action} from {previous}")
    if previous == "active" and action != "handoff":
        require(event["actor"] == prior[-1]["actor"], f"{task} active under another actor")
    if action == "done":
        require(event["next"] == "" and event["evidence"].casefold() not in
                {"none", "pending", "n/a", "untested", "not run"}, f"{task} needs completion evidence")
    else:
        require(event["next"].strip() and len(event["next"].splitlines()) == 1,
                f"{task} needs a concrete --next")


def load(root, tasks):
    history = {k: [] for k in tasks}
    for path in sorted((root / "work/events").glob("*.jsonl")):
        key = path.stem
        require(key in tasks, f"History for unknown task {key}")
        data = path.read_bytes()
        require(data.endswith(b"\n"), f"Empty or truncated history for {key}")
        for line in data.decode("utf-8").split("\n")[:-1]:
            event = json.loads(line)
            validate(event, key, history[key])
            history[key].append(event)
    for key, events in history.items():
        if events:
            require(ready(tasks[key], history), f"{key} has unfinished dependencies")
    return history


def state(events):
    return events[-1]["state"] if events else "pending"


def ready(task, history):
    return all(state(history[k]) == "done" for k in task.needs)


def describe(task, events):
    lines = [f"{task.name} [{state(events)}] {task.title}",
             f"Requires  {' '.join(task.needs) or '-'}", f"Accept    {task.accept}"]
    if events:
        last = events[-1]
        lines += [f"By        {last['actor']} at {last['time']}",
                  f"Git       {last['branch']} @ {last['commit']}",
                  f"Result    {last['summary']}", f"Evidence  {last['evidence']}"]
    if state(events) != "done":
        lines.append(f"Next      {events[-1]['next'] if events else task.first}")
    return "\n".join(lines)


def upcoming(tasks, history):
    messages = []
    for status in ("active", "failed", "paused", "blocked"):
        for name, events in history.items():
            if state(events) == status:
                messages.append(describe(tasks[name], events))
    free = [t for t in tasks.values() if not history[t.name] and ready(t, history)]
    if free:
        messages.append("First unclaimed task\n" + describe(free[0], []))
        if len(free) > 1:
            messages.append("Also ready  " + " ".join(t.name for t in free[1:]))
    return "\n\n".join(messages) or "All registered tasks completed. Check release decisions."


@contextmanager
def lock(root):
    path = root / "work/events/.writing"
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise ValueError("Work log locked. Check for another writer before recovery.") from exc
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        yield
    finally:
        path.unlink()


def record(root, tasks, args):
    with lock(root):
        history = load(root, tasks)
        task = tasks[args.task]
        require(ready(task, history), f"{task.name} waiting on dependencies")
        events = history[task.name]
        branch = git(root, "branch", "--show-current")
        require(branch, "Check out a branch before writing")
        event = dict(seq=len(events) + 1, task=task.name, action=args.command,
                     state=TRANSITIONS[args.command][1], actor=args.actor,
                     time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     branch=branch, commit=git(root, "rev-parse", "--verify", "HEAD"),
                     summary=args.summary, evidence=args.evidence, next=args.next or "")
        validate(event, task.name, events)
        path = root / "work/events" / (task.name + ".jsonl")
        before = path.read_bytes() if path.exists() else b""
        encoded = (json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n").encode()
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, prefix=".write-") as f:
            tmp = Path(f.name)
            try:
                f.write(before + encoded)
                f.flush()
                os.fsync(f.fileno())
            except BaseException:
                f.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
        print(describe(task, events + [event]))
        print(f"Commit work/events/{task.name}.jsonl and share the branch.")


def branches(root):
    """List unpublished-to-HEAD work on fetched remote and local branches."""
    refs = git(root, "for-each-ref", "--no-merged=HEAD", "--format=%(refname)",
               "refs/heads", "refs/remotes")
    for ref in refs.splitlines():
        if ref.endswith("/HEAD"):
            continue
        print(f"{ref}  {git(root, 'rev-parse', ref)}")
        names = git(root, "diff", "--name-only", f"HEAD...{ref}", "--", "work/events")
        paths = [p for p in names.splitlines() if p.endswith(".jsonl")]
        if not paths:
            print("  No new task events. Inspect commits before starting overlapping work.")
        for path in paths:
            content = git(root, "show", f"{ref}:{path}")
            events = []
            for line in content.splitlines():
                event = json.loads(line)
                validate(event, Path(path).stem, events)
                events.append(event)
            require(events, f"Empty history on {ref}")
            last = events[-1]
            print(f"  {last['task']} {last['state']} by {last['actor']} | {last['summary']}")
            print(f"  Next  {last['next'] or 'Review branch integration'}")
    if not refs:
        print("No unmerged branches in local refs. Fetch first to include remote updates.")


def check(root, tasks, history, base=None, refs=False):
    if refs:
        for rev in {e["commit"] for events in history.values() for e in events}:
            require(git(root, "rev-parse", "--verify", rev + "^{commit}") == rev,
                    f"Missing checkpoint {rev}")
    if base:
        revision = git(root, "rev-parse", "--verify", "--end-of-options", base + "^{commit}")
        paths = git(root, "ls-tree", "-r", "--name-only", revision, "--", "work/events")
        for rel in paths.splitlines():
            if rel.endswith(".jsonl"):
                old = git(root, "show", f"{revision}:{rel}") + "\n"
                require((root / rel).read_text(encoding="utf-8").startswith(old),
                        f"Historical events rewritten in {rel}")
    for path in [*root.glob("*.md"), *(p for name in ("docs", "work", "evidence", "handoff") for p in (root / name).rglob("*.md"))]:
        for dest in re.findall(r"\]\(([^)\s]+)\)", path.read_text(encoding="utf-8")):
            if ":" in dest or dest.startswith("#"):
                continue
            target = (path.parent / dest.split("#")[0]).resolve()
            require(target.is_relative_to(root.resolve()) and target.exists(),
                    f"{path.name} missing local target {dest}")
    count = sum(map(len, history.values()))
    print(f"OK  {len(tasks)} tasks, {count} events, dependency order and Markdown file targets")


def main(root=ROOT, argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    commands.add_parser("next")
    commands.add_parser("branches")
    check_parser = commands.add_parser("check")
    check_parser.add_argument("--base", help="protect event history at a Git revision")
    check_parser.add_argument("--refs", action="store_true", help="verify recorded commit objects locally")
    for name in ("show", "history", *TRANSITIONS):
        p = commands.add_parser(name)
        p.add_argument("task")
        if name in TRANSITIONS:
            for key in ("actor", "summary", "evidence", "next"):
                p.add_argument("--" + key, required=key != "next" or name != "done")
    args = parser.parse_args(argv)
    tasks = register(root)
    if hasattr(args, "task"):
        require(args.task in tasks, f"Unknown task {args.task}")
    if args.command in TRANSITIONS:
        record(root, tasks, args)
        return
    history = load(root, tasks)
    if args.command == "check":
        check(root, tasks, history, args.base, args.refs)
    elif args.command == "branches":
        branches(root)
    elif args.command == "next":
        print(upcoming(tasks, history))
    elif args.command == "status":
        print(f"{len(tasks)} tasks  {dict(Counter(map(state, history.values())))}")
        for stage in dict.fromkeys(k[:3] for k in tasks):
            print(stage, " ".join(f"{k}={state(v)}" for k, v in history.items() if k[:3] == stage))
    elif args.command == "show":
        print(describe(tasks[args.task], history[args.task]))
    else:
        for event in history[args.task]:
            print(json.dumps(event, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        print(f"ERROR  {exc}", file=sys.stderr)
        sys.exit(2)
