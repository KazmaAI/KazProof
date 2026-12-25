"""Workspace lifecycle use cases."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime
import glob
from pathlib import Path
import re

from ..domain.errors import Conflict, IntegrityError, InvalidInput, KazProofError, NotFound, NotPermitted
from ..project import Project, Source, load_project
from ..review import causes
from ..sources import local
from ..storage import database
from ..storage.recovery import ASIDE, backup, begin_anew, departures, exchange, looked_at, mend, restore, restore_aside
from ..storage.store import Clock, Store, system_clock
from .outcome import Outcome, count, table
from .waiting import stopped


def made(project: Project) -> bool:
    """Whether there is a state. If a computer stopped while one took the place of another, the former one is all that is left, and that is no beginning."""
    if (project.state / database.FILE).is_file():
        return True
    if left := former(project.state):
        raise InvalidInput(f"no workspace found, but a former state is kept as {', '.join(p.name for p in left)}. kazproof workspace swap puts it back, and kazproof init --aside begins anew")
    return False


def open_store(project: Project, *, readonly: bool = True, clock: Clock = system_clock) -> Store:
    if project.shown_to and not readonly:
        raise NotPermitted("a copy for others is only read. Record this in the workspace itself, without --as")
    made(project)
    store = Store.open(project.state, readonly=readonly, clock=clock, below=project.state.parent.parent if project.shown_to else None)
    if store.project != project.project:
        name = store.project
        store.close()
        raise Conflict(f"the state directory belongs to project {name}, the configuration names {project.project}")
    return store


def overlap(one: Path, other: Path) -> bool:
    return one == other or one.is_relative_to(other) or other.is_relative_to(one)


def _read_places(project: Project) -> Iterator[tuple[str, Path]]:
    """Folders whose files are read as they are. A Git repository is read from its objects, so it may contain other folders."""
    folders = {x.source: x.path for x in project.permissions.folders} if project.permissions else {}
    for source in project.sources:
        if source.kind in ("files", "html") or source.kind == "feed" and not source.by_program:
            if (root := folders.get(source.id) if source.elsewhere else source.root) is not None:
                yield source.id, root.resolve()


def located(project: Project, source: Source, now: datetime) -> Source:
    """A source with its folder. One that lies outside of the project is only opened if the operator names it."""
    if not source.elsewhere:
        return source
    if project.permissions is None:
        raise NotPermitted("reading a folder outside of the project needs a permission file, name it with --permissions")
    path = project.permissions.to_open(source.id, now)
    local.settled(path)
    if source.kind != "git":
        real = path.resolve()
        for what, other in (("the state", project.state.resolve()), ("the reports", project.reports.resolve()), *((f"the source {name}", root) for name, root in _read_places(project) if name != source.id)):
            if overlap(real, other):
                raise InvalidInput(f"the folder of {source.id} overlaps with {what}. Name a folder that holds only the documents")
    return replace(source, root=path)


def outside(project: Project, folder: Path) -> Path:
    """A folder for results, outside of everything that is read or that holds the state."""
    if folder.is_file():
        raise InvalidInput(f"{folder.name} is a file, name a folder")
    return apart(project, folder)


def apart(project: Project, folder: Path) -> Path:
    """The same for a file that is written there. The folder around it can hold the documents."""
    folder = folder.absolute().resolve()
    for name, root in [("the state", project.state.resolve()), *((f"the source {name}", root) for name, root in _read_places(project))]:
        if overlap(folder, root):
            raise InvalidInput(f"nothing can be written there, the folder overlaps with {name}")
    return folder


def init(config: Path, *, aside: bool = False, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    """`aside` begins anew, for a state that nothing can be done with any more. It is kept beside the new one."""
    project, kept = load_project(config, state_dir=state_dir), None
    created = aside or not made(project)
    if aside:
        kept = begin_anew(project.state, project.project, actor=actor, clock=clock)
    elif created:
        Store.create(project.state, project.project, actor=actor, clock=clock).close()
    with open_store(project, clock=clock) as store:
        events = store.last_event()[0]
    result = {"project": project.project, "created": created, "format": database.VERSION, "events": events, **({"aside": kept.name if kept else None} if aside else {})}
    return Outcome("init", result, [f"{'Created' if created else 'Found'} workspace for {project.project}. "
                                    "No source was read. Continue with kazproof snapshot.", *_kept(kept)])


def _kept(kept: Path | None) -> list[str]:
    return [f"The former state is kept as {kept.name}. kazproof workspace swap puts it back."] if kept else []


def helps(problem: str) -> str:
    """The smallest step that can mend what a check found, or nothing if another line says it."""
    if "index differs from history" in problem:
        return "rebuild"
    if re.fullmatch(r"missing content [0-9a-f]{64}|content [0-9a-f]{64} was altered on disk", problem):
        return "repair"
    return "" if problem.startswith(("the indexes were not checked", "more content can be missing")) else "restore"


ADVICE = {"rebuild": "kazproof workspace rebuild writes the indexes again", "repair": "kazproof workspace repair brings missing or altered content back from a saved copy, and later decisions stay",
          "restore": "The history is damaged. kazproof workspace restore --aside puts the last saved copy in its place"}


def check(config: Path, *, saved: Path | None = None, state_dir: Path | None = None) -> Outcome:
    """`saved` is an earlier copy that has to be the beginning of this history."""
    project = load_project(config, state_dir=state_dir)
    with open_store(project) as store:
        problems, kinds, events = store.problems(), {}, 0
        for look in (lambda: causes.problems(store), lambda: departures(store, saved.absolute()) if saved is not None else []):
            try:
                with database.explaining():
                    problems += look()
            except IntegrityError:
                if not problems:  # A damaged record is in the list already.
                    raise
        try:
            with database.explaining():
                kinds = {k: store.count(k) for k in store.kinds()}
                events = store.last_event()[0]
        except IntegrityError:
            if not problems:
                raise
    advice = [x for x in ADVICE if x in set(map(helps, problems))]
    result = {"project": project.project, "format": database.VERSION, "problems": problems, "records": kinds,
              "events": events, "advice": advice}
    lines = table([("Problems", len(problems)), ("Events", events), *kinds.items()]) + problems + [ADVICE[x] for x in advice]
    return Outcome("workspace check", result, lines, "findings" if problems else "ok")


def rebuild(config: Path, *, state_dir: Path | None = None) -> Outcome:
    """The indexes follow from the history. Nothing else is touched."""
    project = load_project(config, state_dir=state_dir)
    with open_store(project, readonly=False) as store:
        store.rebuild()
        records = sum(store.count(k) for k in store.kinds())
    return Outcome("workspace rebuild", {"project": project.project, "records": records}, [f"Wrote the indexes of {count(records, 'record')} again."])


def upgrade(config: Path, *, state_dir: Path | None = None) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    report = Store.upgrade(project.state)
    changed = report["from"] != report["to"]
    text = (f"Upgraded format {report['from']} to {report['to']}. Previous database: {report['backup']}" if changed
            else f"Format {report['to']} is current.")
    return Outcome("workspace upgrade", report, [text])


def back_up(config: Path, target: Path, *, state_dir: Path | None = None, permissions: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """A permission file that cannot be read hinders no backup. Only nobody knows then where the folders outside of the project lie."""
    project, unknown = load_project(config, state_dir=state_dir), ""
    if permissions is not None:
        try:
            project = load_project(config, state_dir=state_dir, permissions=permissions)
        except KazProofError as problem:
            unknown = f"Nobody looked whether the copy lies among documents outside of the project: {problem}"
    target = outside(project, target)
    with open_store(project, clock=clock) as store:
        report = backup(store, target, stopped=stopped)
    return Outcome("workspace backup", {**report, "unlooked": unknown}, [f"Saved {count(report['events'], 'event')} and {count(report['blobs'], 'content file')}.", *([unknown] if unknown else [])],
                   artifacts=[target.name])


def saved(config: Path, source: Path, *, state_dir: Path | None = None) -> Outcome:
    """What a backup holds, whether all of it is there, and what this workspace has stored since. It works without a state that can be read."""
    project = load_project(config, state_dir=state_dir)
    found = looked_at(source.absolute(), stopped=stopped)
    problems, own, since = list(found["problems"]), found["project"] == project.project, None
    if not own:
        problems.append(f"this backup belongs to project {found['project']}")
    else:
        try:
            with open_store(project) as store:
                apart, events = departures(store, source.absolute()), store.last_event()[0]
            since = None if apart else events - found["events"]
        except KazProofError:
            pass  # The present state is damaged, older or not there. The backup is looked at because of that.
    lines = [*table([("Project", found["project"]), ("Saved", found["created_at"]), ("Events", found["events"]), ("Content files", found["blobs"]), ("Bytes", found["bytes"]), ("Problems", len(problems))]),
             *([f"{count(since, 'event')} came later here"] if since is not None else []), *problems]
    return Outcome("workspace saved", {**found, "problems": problems, "own": own, "since": since}, lines, "findings" if problems else "ok")


def recover(config: Path, source: Path, *, aside: bool = False, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """With `aside` the backup takes the place of a state that is there already. That one is kept."""
    project, kept = load_project(config, state_dir=state_dir), None
    how = {"clock": clock, "project": project.project, "stopped": stopped}
    if aside:
        kept = restore_aside(source.absolute(), project.state, **how)
    else:
        restore(source.absolute(), project.state, **how).close()
    with open_store(project, clock=clock) as store:
        events = store.last_event()[0]
    return Outcome("workspace restore", {"project": project.project, "events": events, **({"aside": kept.name if kept else None} if aside else {})},
                   [f"Restored and verified {count(events, 'event')}.", *_kept(kept)])


def former(state: Path) -> list[Path]:
    """States that made room for another one, by their number."""
    found = [(int(m[1]), p) for p in state.parent.glob(f"{glob.escape(state.name)}{ASIDE}*") if (m := re.fullmatch(re.escape(state.name + ASIDE) + r"([1-9][0-9]{0,8})", p.name)) and p.is_dir() and not p.is_symlink()]
    return [p for _, p in sorted(found)]


def swap(config: Path, name: str, *, state_dir: Path | None = None) -> Outcome:
    """Put a former state back. The present one takes its place among the former ones, so this can be undone in the same way."""
    project = load_project(config, state_dir=state_dir)
    chosen = next((p for p in former(project.state) if p.name == name), None)
    if chosen is None:
        raise NotFound(f"there is no former state {name}. kazproof workspace status names them")
    kept = exchange(chosen, project.state)
    return Outcome("workspace swap", {"project": project.project, "back": name, "aside": kept.name if kept else None}, [f"{name} is in use again.", *_kept(kept)])


def repair(config: Path, source: Path, *, state_dir: Path | None = None) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    with open_store(project, readonly=False) as store:
        done, left = mend(store, source.absolute(), stopped=stopped)
    return Outcome("workspace repair", {"project": project.project, "repaired": done, "left": left},
                   [f"Brought back {count(done, 'content file')}. The history was not touched.", *(f"still missing or altered, and not in this backup: {x}" for x in left)], "findings" if left else "ok")
