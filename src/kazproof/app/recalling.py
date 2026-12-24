"""What happened in a workspace: every stored change with its person, and the runs."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput, KazProofError, NotFound
from ..domain.wire import utc_text
from ..project import load_project
from ..storage.store import Store
from .outcome import Outcome, count
from .tracing import title
from .workspace import open_store

SHOWN, MOST = 20, 200
WRITTEN = 50  # records of one change that are named


def _within(limit: int) -> int:
    if not 1 <= limit <= MOST:
        raise InvalidInput(f"--limit expects a number from 1 to {MOST}")
    return limit


def _row(event: r.Event) -> dict[str, Any]:
    return {"number": event.sequence, "time": event.time, "actor": event.actor, "operation": event.operation, "reason": event.reason, "records": event.subjects}


def _line(row: dict[str, Any]) -> str:
    return f"{row['number']:>5}  {row['time']}  {row['actor']}  {row['operation']}  {row['reason']}".rstrip()


def _named(store: Store, ident: str, rev: int, kind: str) -> dict[str, Any]:
    try:
        return {"ref": f"{ident}@{rev}", "kind": kind, "title": title(store, ident)}
    except KazProofError:  # It is damaged, or its newest revision may not be shown.
        return {"ref": f"{ident}@{rev}", "kind": kind, "title": ident}


def history(config: Path, number: int | None = None, *, before: int | None = None, limit: int = SHOWN, state_dir: Path | None = None) -> Outcome:
    """Changes, the newest first, or one of them with what it wrote."""
    project = load_project(config, state_dir=state_dir)
    if number is not None:
        with open_store(project) as store:
            if not 1 <= number <= store.last_event()[0]:
                raise NotFound(f"there is no change {number}")
            row = _row(store.newest_events(before=number + 1)[0])
            wrote = [_named(store, *x) for x in store.written_by(number, WRITTEN)]
        more = row["records"] - len(wrote)
        return Outcome("history", {"change": row, "records": wrote, "more": more}, [_line(row), *(f"  {x['kind']}  {x['ref']}  {x['title'][:160]}" for x in wrote), *([f"  {count(more, 'more record')}"] if more else [])], suppressed=more)
    with open_store(project) as store:
        total = store.last_event()[0]
        rows = [_row(x) for x in store.newest_events(before=None if before is None else max(1, min(before, total + 1)), limit=_within(limit))]
    left = rows[-1]["number"] - 1 if rows else 0
    return Outcome("history", {"changes": rows, "total": total, "next": rows[-1]["number"] if left else None}, [*map(_line, rows), *([f"{left} earlier, go on with --before {rows[-1]['number']}"] if left else [])] or ["Nothing earlier"], suppressed=left)


def runs(config: Path, ident: str | None = None, *, before: str | None = None, limit: int | None = None, state_dir: Path | None = None) -> Outcome:
    """Runs, the oldest first, or one of them with the changes that were stored while it was under way."""
    project = load_project(config, state_dir=state_dir)
    with open_store(project) as store:
        if ident is not None:
            found = [store.run(ident)]
            between = store.events_between(found[0].started_at, found[0].finished_at or utc_text(store.clock()))
            changes = [_row(store.newest_events(before=n + 1)[0]) for n in between[:WRITTEN]]
        else:
            if before is not None:
                store.run(before)
            found = store.runs(before=before, limit=-1 if limit is None else _within(limit) + 1)
            earlier = limit is not None and len(found) > limit
            found = found[1:] if earlier else found
    lines = [f"{x.id}  {x.operation}  {x.status}  attempt {x.attempt}  cursor {x.cursor}  {x.started_at}" for x in found]
    if ident is not None:
        more = len(between) - len(changes)
        return Outcome("runs", {"run": r.to_wire(found[0]), "changes": changes, "more": more},
                       [*lines, *(f"  Incomplete: {x.subject} ({x.reason}) {x.detail}".rstrip() for x in found[0].diagnostics), "Stored while it was under way:", *map(_line, changes), *([f"{more} more"] if more else [])], suppressed=more)
    return Outcome("runs", {"runs": [r.to_wire(x) for x in found], **({"next": found[0].id if earlier else None} if limit is not None else {})}, [*([f"More before them, go on with --before {found[0].id}"] if earlier else []), *lines] or ["No runs yet."])
