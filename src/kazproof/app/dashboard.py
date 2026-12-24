"""Write the dashboard: one page about the whole audit, and the detailed report that it leads to."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import utc_text
from ..project import Project, load_project
from ..report import board
from ..report.texts import LANGUAGES
from ..storage.folder import replace_all
from ..storage.store import Clock, Store, system_clock
from . import inbox
from .auditing import assessor
from .baselines import APPROVED, AUDIT, approvals, describe, frozen_states, state_of
from .following import last_evaluation
from .outcome import Outcome, count, shown_at, table
from .reporting import project_view
from .workspace import open_store, outside

FILES = "kazproof.dashboard-files"
FOLDER = "dashboard"  # in the folder of the reports


def trend(store: Store) -> tuple[board.Day, ...]:
    """How the number of outstanding findings changed, from the history of every finding. Only days on which something happened."""
    new: Counter[str] = Counter()
    settled: Counter[str] = Counter()
    for item in store.heads("finding"):
        waiting = False
        for old in store.history(item.id):
            if (now := old.status not in r.CLOSED) != waiting:
                (new if now else settled)[store.written(old.ref)[1][:10]] += 1
                waiting = now
    left, found = 0, []
    for date in sorted({*new, *settled}):
        left += new[date] - settled[date]
        found.append(board.Day(date, new[date], settled[date], left))
    return tuple(found)


def kept(store: Store) -> tuple[board.Kept, ...]:
    """Frozen states and approvals, newest first."""
    rows = [describe(store, b) for b in (*frozen_states(store), *(b for b in map(store.get, store.recorded("baseline")) if b.label != AUDIT))]
    found = [board.Kept(x["label"], x["created_at"], state_of(store, store.get(x["id"])).created_at, (x["frozen_by"] if x["label"] == AUDIT else x["approved_by"]) or "", x["expires_at"], x["standing"], x.get("open_findings")) for x in rows]
    return tuple(sorted(found, key=lambda x: (x.at, x.label != AUDIT, x.standing == "current"), reverse=True))


def compose(store: Store, project: Project, config: Path, clock: Clock) -> board.Board:
    basis = last_evaluation(store)
    return board.Board(project_view(store, project, folder=config.absolute().parent.name, since=APPROVED if approvals(store) else None), tuple(inbox.tasks(store, assessor(store, project, basis["moment"]), config.name)), trend(store), kept(store), utc_text(clock()),
                       " ".join(("kazproof dashboard", config.name, *(x for name in project.shown_to for x in ("--as", name)))))


def dashboard(config: Path, *, output: Path | None = None, languages: Iterable[str] = (), show: bool = False, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Reads the state and changes nothing in it. `show` opens the page in the browser of the person who asked."""
    project = load_project(config, state_dir=state_dir)
    if output is None and project.shown_to:
        raise InvalidInput("name the folder for a dashboard for others with --output, so that it never mixes with your own")
    folder = outside(project, output or project.reports / FOLDER)
    chosen = tuple(dict.fromkeys(languages)) or LANGUAGES[:1]
    with open_store(project, clock=clock) as store:
        shown = compose(store, project, config, clock)
    files = {name: text.encode("utf-8") for name, text in board.pages(shown, chosen).items()}
    manifest = replace_all(folder, FILES, files, {"project": shown.report.project, "moment": shown.report.moment, "made_at": shown.made_at, "release": shown.report.release, **({"shown_to": list(project.shown_to)} if project.shown_to else {})})
    first = folder / f"dashboard.{chosen[0]}.html"
    owners = {name: len(items) for name, items in board.queues(shown.tasks).items()}
    lines = [*table([("outstanding findings", shown.report.count("outstanding")), ("waiting for somebody", f"{len(shown.tasks)}" + (f"  ({', '.join(f'{k} {n}' for k, n in owners.items())})" if owners else ""))]),
             *([] if shown.report.complete else ["The audit is incomplete."]), "", f"Wrote {count(len(files), 'file')} to {shown_at(folder)}", *(f"  {name}" for name in manifest["files"])]
    return Outcome("dashboard", {"folder": folder.name, "first": first.name, "manifest": manifest, "outstanding": shown.report.count("outstanding"), "waiting": len(shown.tasks), "owners": owners}, lines, artifacts=[*manifest["files"]], opens=first if show else None)
