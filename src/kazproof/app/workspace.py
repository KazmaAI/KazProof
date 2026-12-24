"""Workspace lifecycle use cases."""
from __future__ import annotations

from pathlib import Path

from ..domain.errors import Conflict, InvalidInput
from ..project import Project, load_project
from ..review import causes
from ..storage import database
from ..storage.recovery import backup, restore
from ..storage.store import Clock, Store, system_clock
from .outcome import Outcome, table


def open_store(project: Project, *, readonly: bool = True, clock: Clock = system_clock) -> Store:
    store = Store.open(project.state, readonly=readonly, clock=clock)
    if store.project != project.project:
        name = store.project
        store.close()
        raise Conflict(f"the state directory belongs to project {name}, the configuration names {project.project}")
    return store


def outside(project: Project, folder: Path) -> Path:
    """A folder for results, outside of everything that is read or that holds the state."""
    folder = folder.absolute().resolve()
    if folder.is_file():
        raise InvalidInput(f"{folder.name} is a file, name a folder")
    for name, root in [("the state", project.state), *((f"the source {s.id}", s.root) for s in project.sources if s.kind in ("files", "html") or s.kind == "feed" and not s.by_program)]:
        root = root.resolve()
        if folder == root or folder.is_relative_to(root) or root.is_relative_to(folder):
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


def check(config: Path, *, state_dir: Path | None = None) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    with open_store(project) as store:
        problems = [*store.problems(), *causes.problems(store)]
        kinds = {k: store.count(k) for k in store.kinds()}
        events = store.last_event()[0]
    result = {"project": project.project, "format": database.VERSION, "problems": problems, "records": kinds,
              "events": events}
    lines = table([("Problems", len(problems)), ("Events", events), *kinds.items()]) + problems
    return Outcome("workspace check", result, lines, "findings" if problems else "ok")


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
    return Outcome("workspace backup", report, [f"Saved {report['events']} events and {report['blobs']} content files."],
                   artifacts=[target.name])


def recover(config: Path, source: Path, *, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    with restore(source.absolute(), project.state, clock=clock) as store:
        if store.project != project.project:
            raise Conflict(f"the restored state belongs to project {store.project}")
        events = store.last_event()[0]
    return Outcome("workspace restore", {"project": project.project, "events": events},
                   [f"Restored and verified {events} events."])
