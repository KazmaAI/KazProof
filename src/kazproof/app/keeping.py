"""In which form a state is, how large, and what beside it can be removed."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from pathlib import Path
import shutil
from typing import Any

from ..domain.errors import Conflict, InvalidInput
from ..domain.wire import utc_text
from ..project import Project, load_project
from ..storage import database
from ..storage.recovery import condition, size
from ..storage.store import Clock, Store, system_clock
from .outcome import Outcome, count, table
from .viewing import FOLDER, remove_copies
from .workspace import former

OLD = 86400  # seconds after which nobody is at work on a half finished folder any more
UNFINISHED = (".kazproof-restore-*", ".kazproof-init-*", ".kazproof-backup-*")  # beside the state, left by a computer that stopped
LOST, PAST = ("missing", "damaged"), ("former", "database")  # Without a present state nobody removes what holds an earlier one.
CONDITIONS = {"ready": "The state can be used", "missing": "There is no state yet, or it is not where the project file says", "older": "The state has an older format. kazproof workspace upgrade converts it and keeps the old database",
              "newer": "A newer release of KazProof wrote this state. Install that one", "damaged": "The state cannot be read. kazproof workspace restore --aside puts a backup in its place",
              "another": "The state belongs to another project or program"}


def _when(path: Path) -> str:
    return utc_text(datetime.fromtimestamp(int(path.stat().st_mtime), timezone.utc))


def _needless(project: Project, now: datetime) -> Iterator[dict[str, Any]]:
    """What the state would work without. Everything else is left alone, whoever put it there."""
    state = project.state
    if (state / FOLDER).is_dir() and any((state / FOLDER).iterdir()):
        yield {"name": FOLDER, "kind": "copies", "bytes": size(state / FOLDER), "made_at": _when(state / FOLDER)}
    for path in sorted((state / "backups").glob("before-format-*.sqlite3")):
        yield {"name": f"backups/{path.name}", "kind": "database", "bytes": size(path), "made_at": _when(path)}
    for path in former(state):
        yield {"name": path.name, "kind": "former", "bytes": size(path), "made_at": _when(path)}
    for path in sorted(p for x in UNFINISHED for p in state.parent.glob(x)):
        if path.is_dir() and not path.is_symlink() and now.timestamp() - path.stat().st_mtime > OLD:
            yield {"name": path.name, "kind": "unfinished", "bytes": size(path), "made_at": _when(path)}


def _evaluated(store: Store) -> str | None:
    """The time that the last evaluation speaks about. Runs are read one by one, because their results can be large."""
    before = None
    while found := store.runs(before=before, limit=1):
        if found[0].status == "completed" and found[0].operation in ("audit", "watch"):
            return found[0].stats["moment"]
        before = found[0].id
    return None


def status(config: Path, *, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """A quick look. It answers for every state, also for one that no other command can open."""
    project = load_project(config, state_dir=state_dir)
    state = project.state
    form, number = condition(state)
    last, moment, detail = None, None, ""
    if form == "ready":
        try:
            with database.explaining(), Store.open(state, readonly=True, clock=clock) as store:
                if store.project != project.project:
                    form, detail = "another", f"It belongs to {store.project}"
                else:
                    event, = store.newest_events()
                    last = {"number": event.sequence, "time": event.time, "actor": event.actor, "operation": event.operation, "reason": event.reason}
                    moment = _evaluated(store)
        except Conflict:  # Somebody else holds it. That says nothing about its form.
            raise
        except (ValueError, TypeError, KeyError) as error:
            form, detail = "damaged", str(error)
    held = {"database": size(state / database.FILE), "content": size(state / "blobs")}
    rest = list(_needless(project, clock()))
    result = {"project": project.project, "folder": state.relative_to(config.resolve().parent).as_posix() if state.is_relative_to(config.resolve().parent) else state.name, "condition": form, "detail": detail, "format": number, "current": database.VERSION,
              "last": last, "evaluated": moment, "bytes": held, "needless": rest}
    lines = [CONDITIONS[form], *([detail] if detail else []), *table([("Format", number or "unknown"), ("Database", f"{held['database']} bytes"), ("Content", f"{held['content']} bytes"), *([("Last change", f"{last['time']}  {last['actor']}  {last['operation']}")] if last else []),
                                                                     *([("Last evaluation", moment)] if moment else [])])]
    offers = {"former": "Can be put back with kazproof workspace swap", "database": "Is kept until the state can be read again"} if form in LOST else {}
    lines += [f"{offers.get(x['kind'], 'Can be removed')}: {x['name']}  {x['bytes']} bytes, from {x['made_at'][:10]}" for x in rest]
    return Outcome("workspace status", result, lines, "ok" if form == "ready" else "findings")


def tidy(config: Path, names: Iterable[str], *, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Remove what somebody names out of the list of `status`. Nothing else has a name here."""
    project, wanted = load_project(config, state_dir=state_dir), list(dict.fromkeys(names))
    known = {x["name"]: x for x in _needless(project, clock())}
    if not wanted or (wrong := [x for x in wanted if x not in known]):
        raise InvalidInput(f"{wrong[0]!r} is nothing that can be removed. kazproof workspace status names what can" if wanted else "name what to remove. kazproof workspace status names what can be")
    if (needed := [x for x in wanted if known[x]["kind"] in PAST]) and condition(project.state)[0] in LOST:
        raise Conflict(f"the present state cannot be opened, so what is left of its history stays: {needed[0]}. Put a former state back with kazproof workspace swap, or restore a backup")
    left = []
    for name in wanted:
        kind, path = known[name]["kind"], (project.state if "/" in name or name == FOLDER else project.state.parent) / name
        if kind == "copies":
            remove_copies(path)
        elif kind == "database":
            path.unlink(missing_ok=True)
        else:
            shutil.rmtree(path, ignore_errors=True)
        if path.exists() and (kind != "copies" or any(path.iterdir())):
            left.append(name)
    gone = [x for x in wanted if x not in left]
    freed = sum(known[x]["bytes"] for x in gone)
    return Outcome("workspace tidy", {"removed": gone, "left": left, "bytes": freed}, [f"Removed {count(len(gone), 'thing')}, {freed} bytes", *(f"{x} is in use, try again later" for x in left)], "findings" if left else "ok")
