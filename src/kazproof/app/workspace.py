"""Workspace lifecycle use cases."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from ..domain.errors import Conflict, IntegrityError, InvalidInput, NotPermitted
from ..project import Project, Source, load_project
from ..review import causes
from ..storage import database
from ..storage.recovery import backup, departures, restore
from ..storage.store import Clock, Store, system_clock
from .outcome import Outcome, count, table


def open_store(project: Project, *, readonly: bool = True, clock: Clock = system_clock) -> Store:
    if project.shown_to and not readonly:
        raise NotPermitted("a copy for others is only read. Record this in the workspace itself, without --as")
    store = Store.open(project.state, readonly=readonly, clock=clock, below=project.state.parent.parent if project.shown_to else None)
    if store.project != project.project:
        name = store.project
        store.close()
        raise Conflict(f"the state directory belongs to project {name}, the configuration names {project.project}")
    return store


def _overlap(one: Path, other: Path) -> bool:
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
    if source.kind != "git":
        real = path.resolve()
        for what, other in (("the state", project.state.resolve()), ("the reports", project.reports.resolve()), *((f"the source {name}", root) for name, root in _read_places(project) if name != source.id)):
            if _overlap(real, other):
                raise InvalidInput(f"the folder of {source.id} overlaps with {what}. Name a folder that holds only the documents")
    return replace(source, root=path)


def outside(project: Project, folder: Path) -> Path:
    """A folder for results, outside of everything that is read or that holds the state."""
    folder = folder.absolute().resolve()
    if folder.is_file():
        raise InvalidInput(f"{folder.name} is a file, name a folder")
    for name, root in [("the state", project.state.resolve()), *((f"the source {name}", root) for name, root in _read_places(project))]:
        if _overlap(folder, root):
            raise InvalidInput(f"nothing can be written there, the folder overlaps with {name}")
    return folder


def init(config: Path, *, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    created = not (project.state / database.FILE).is_file()
    if created:
        Store.create(project.state, project.project, actor=actor, clock=clock).close()
    with open_store(project, clock=clock) as store:
        events = store.last_event()[0]
    result = {"project": project.project, "created": created, "format": database.VERSION, "events": events}
    return Outcome("init", result, [f"{'Created' if created else 'Found'} workspace for {project.project}. "
                                    "No source was read. Continue with kazproof snapshot."])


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
    result = {"project": project.project, "format": database.VERSION, "problems": problems, "records": kinds,
              "events": events}
    lines = table([("Problems", len(problems)), ("Events", events), *kinds.items()]) + problems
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


def back_up(config: Path, target: Path, *, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    with open_store(project, clock=clock) as store:
        report = backup(store, target.absolute())
    return Outcome("workspace backup", report, [f"Saved {count(report['events'], 'event')} and {count(report['blobs'], 'content file')}."],
                   artifacts=[target.name])


def recover(config: Path, source: Path, *, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    with restore(source.absolute(), project.state, clock=clock) as store:
        if store.project != project.project:
            raise Conflict(f"the restored state belongs to project {store.project}")
        events = store.last_event()[0]
    return Outcome("workspace restore", {"project": project.project, "events": events},
                   [f"Restored and verified {count(events, 'event')}."])
