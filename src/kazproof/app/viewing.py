"""Copies of the state for people who may not read everything. What rests on a closed source or document is hidden before anything is compared, counted or written.

A copy lies in the state folder of the operator, like the workspace itself. What is handed on are the results that are made from it.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any

from .. import __version__
from ..domain import records as r
from ..domain.errors import InvalidInput, NotPermitted
from ..domain.wire import canonical, digest, digest_bytes, utc_text
from ..project import SHOWN, Project, load_project
from ..sources.local import settled, there
from ..storage.blobs import write_atomic
from ..storage.feeds import Feed
from ..storage.store import Clock, Store, system_clock
from ..storage.withheld import WHOLE
from .auditing import ENGINE, reevaluate
from .following import last_evaluation
from .outcome import Outcome, count, table
from .workspace import open_store

FOLDER, PART = "views", ".part-"
KEPT = timedelta(days=30)  # after which a copy that nobody asked for again is removed


def may_read(readers: Collection[str], names: Collection[str]) -> bool:
    """Nobody named means everybody."""
    return not readers or not set(readers).isdisjoint(names)


def _sources(store: Store, project: Project) -> dict[str, tuple[str, ...]]:
    """Every source with its readers. The project file of today counts, and for a source that it does not name any more what it said last."""
    return {s.id: s.readers for s in store.heads("source")} | {r.named_id("source", s.id): s.readers for s in project.sources}


def closed_places(store: Store, project: Project, names: Collection[str]) -> dict[str, frozenset[str]]:
    """What these people or groups may not read, by source. A document has to be open in every scope that tells its readers, and its source has to be open as well."""
    places: dict[str, frozenset[str]] = {}
    for source, readers in _sources(store, project).items():
        if not may_read(readers, names):
            places[source] = frozenset({WHOLE})
            continue
        feed = Feed(store, source)
        if paths := feed.places({ident for ident, allowed in feed.limited() if not (allowed and may_read(allowed, names))}):
            places[source] = frozenset(paths)
    return places


def _key(store: Store, project: Project, names: Collection[str], config: str) -> str:
    """Everything that decides what a copy holds. A copy with another key is never used."""
    closed = {k: sorted(v) for k, v in sorted(closed_places(store, project, names).items())}
    return digest([sorted(names), closed, store.last_event(), last_evaluation(store), store.mark, config, ENGINE, __version__])


def _checked(names: Iterable[str]) -> tuple[str, ...]:
    chosen = tuple(sorted(set(names)))
    if not chosen or any(not x.strip() or not x.isprintable() or len(x) > 200 for x in chosen):
        raise InvalidInput("name the people or groups as the readers of the sources are named")
    return chosen


def _copies(folder: Path) -> Iterator[tuple[Path, Mapping[str, Any] | None]]:
    """What lies in the folder. Without a description it is one that was never finished."""
    for path in sorted(folder.iterdir()) if folder.is_dir() else ():
        try:
            yield path, json.loads(settled(path / SHOWN).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            yield path, None


def _remove(path: Path) -> bool:
    """Another process can still read from it. Then the next one removes it."""
    aside = path.with_name(f"{PART}{path.name.removeprefix(PART)}")
    try:
        os.replace(path, aside)
    except OSError:
        return False
    shutil.rmtree(aside, ignore_errors=True)
    return not aside.exists()


def _tidy(folder: Path, now: datetime, names: tuple[str, ...] = (), current: Path | None = None) -> int:
    """Remove former copies for the same people, old ones, and what an interrupted process left behind."""
    removed = 0
    for path, about in _copies(folder):
        if path == current:
            continue
        if about is None:  # Another process may be at work on it, or has just removed it.
            try:
                old = now.timestamp() - path.stat().st_mtime > 86400
            except FileNotFoundError:
                continue
        else:
            old = tuple(about.get("shown_to", ())) == names or now - datetime.fromisoformat(about["made_at"]) > KEPT
        removed += old and _remove(path)
    return removed


def remove_copies(folder: Path) -> int:
    return sum(_remove(path) for path, _ in _copies(folder))


def prepared(config: Path, names: Iterable[str], *, state_dir: Path | None = None, clock: Clock = system_clock) -> Path:
    """The state folder of a copy that holds what these people or groups may read now. It is made if there is none, and nothing else changes."""
    chosen, project = _checked(names), load_project(config, state_dir=state_dir)
    if project.shown_to:
        raise InvalidInput("this state is a copy for others already")
    folder, written = project.state / FOLDER, digest_bytes(config.read_bytes())
    with open_store(project, clock=clock) as store:
        known = folder / _key(store, project, chosen, written)[:32]
        if there(known / SHOWN):
            _tidy(folder, clock(), chosen, known)
            return known
        folder.mkdir(exist_ok=True)
        place = Path(tempfile.mkdtemp(dir=folder, prefix=PART))
        try:
            with store.fork(place / "state", clock) as copy:
                key = _key(copy, project, chosen, written)  # Somebody could have written to the workspace since.
                closed = closed_places(copy, project, chosen)
                moment = last_evaluation(copy)["moment"]
                copy.close_places(closed)
                reevaluate(copy, project.without({s.partition(":")[2] for s, paths in closed.items() if WHOLE in paths}), moment, actor="kazproof")
            about = {"schema": 1, "project": project.project, "shown_to": list(chosen), "made_at": utc_text(clock()), "closed": sorted(s.partition(":")[2] for s, paths in closed.items() if WHOLE in paths)}
            write_atomic(place / "state" / SHOWN, (canonical(about) + "\n").encode("utf-8"))
            ready = folder / key[:32]
            try:
                os.rename(place / "state", ready)
            except OSError:
                if not there(ready / SHOWN):  # Otherwise another process was faster, with the same result.
                    raise
        finally:
            shutil.rmtree(place, ignore_errors=True)
        _tidy(folder, clock(), chosen, ready)
        return ready


# For the operator -------------------------------------------------------------------------------------------------

def access(config: Path, names: Iterable[str] = (), *, clear: bool = False, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Who may read what, before anything is made for somebody. Only the operator sees this."""
    project = load_project(config, state_dir=state_dir)
    if project.shown_to:
        raise NotPermitted("only the operator of the whole workspace can see who may read what")
    with open_store(project, clock=clock) as store:
        rows, known = [], set()
        for source, readers in sorted(_sources(store, project).items()):
            own = list(Feed(store, source).limited())
            known |= {*readers, *(x for _, allowed in own for x in allowed)}
            rows.append({"source": source.partition(":")[2], "readers": list(readers), "documents_with_readers": len({i for i, _ in own})})
        chosen = _checked(names) if names else ()
        closed = closed_places(store, project, chosen) if chosen else {}
    folder = project.state / FOLDER
    gone = remove_copies(folder) if clear else 0
    copies = [{"shown_to": about["shown_to"], "made_at": about["made_at"]} for _, about in _copies(folder) if about]
    for row in rows if chosen else ():
        paths = closed.get(r.named_id("source", row["source"]), frozenset())
        row |= {"open": WHOLE not in paths, "closed_paths": sorted(paths - {WHOLE})}
    unknown = [x for x in chosen if x not in known]
    lines = table([(x["source"], (("closed" if not x["open"] else f"open, except {count(len(x['closed_paths']), 'path')}" if x["closed_paths"] else "open") if chosen else ", ".join(x["readers"]) or "everybody")
                    + (f", {count(x['documents_with_readers'], 'document')} with readers of their own" if x["documents_with_readers"] and not chosen else "")) for x in rows])
    lines += [f"No source or document names {x} as a reader, so {x} sees what everybody may read" for x in unknown]
    lines += [f"Removed {count(gone, 'copy', 'copies')} for others"] if clear else []
    lines += [f"Copy for {', '.join(x['shown_to'])}  made {x['made_at']}" for x in copies]
    return Outcome("access", {"names": list(chosen), "unknown": unknown, "sources": rows, "copies": copies, "removed": gone}, lines)
