"""Everything that waits for somebody, by the people who own it. Looking changes nothing."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.wire import plain, utc_text
from ..evidence.assess import Assessor
from ..project import load_project
from ..storage.store import Clock, Store, system_clock
from . import upcoming
from .auditing import assessor
from .following import last_evaluation
from .outcome import Outcome, count
from .workspace import open_store

SHOWN = 10  # of one owner
REVIEW = "review"  # the side of a question that only needs a decision
ACTS_ON = {"product": "behavior", "policy": "obligation"}  # Whoever keeps or changes a promise owns what the evidence was read from. All others own the place itself.


@dataclass(frozen=True)
class Task:
    """One thing that waits, and for whom."""

    id: str
    kind: str
    side: str  # who can act
    owners: tuple[str, ...]  # the owners of the sources that they act on, as the project names them, or the side
    severity: str | None
    text: str
    language: str
    place: str
    places: int
    question: str | None
    person: str | None  # who has to do it
    without: str | None  # who must not do it
    since: str
    commands: tuple[str, ...]

    def is_for(self, name: str) -> bool:
        return name.casefold() in {x.casefold() for x in (*self.owners, self.side, self.person or "")}


def _since(store: Store, ident: str, waits: Callable[[Any], bool]) -> str:
    """When the newest state began that waits. A record can be written again without a change of that."""
    at = ""
    for old in reversed(store.history(ident)):
        if at and not waits(old):
            break
        at = store.written(old.ref)[1]
    return at


def _owners(store: Store, sources: Iterable[str], side: str) -> tuple[str, ...]:
    found = {store.get(s).owner for s in sources}
    return tuple(sorted(x for x in found if x)) or (side,)


def _acts_on(store: Store, side: str, decisions: list[r.Decision], places: list[r.Occurrence]) -> set[str]:
    if (role := ACTS_ON.get(side)) is None:
        return {o.source for o in places}
    read = {store.get(store.get(ref).selector).source for d in decisions for ref in d.evidence}
    return {s for s in read if store.get(s).role == role}


def _causes(store: Store, config: str) -> Iterator[Task]:
    for row, kind, fix in upcoming.cause_rows(store):
        found = [f for f in map(store.get, row["findings"]) if upcoming.waits(f)]
        decisions = [store.get(d) for f in found for d in f.decisions]
        places = [store.get(i) for i in dict.fromkeys(r.split_ref(d.occurrence)[0] for d in decisions)]
        first, language = (places[0], places[0].language) if places else (None, "")
        since = _since(store, fix.id, lambda old, now=fix.status: old.status == now) if fix else min(_since(store, f.id, upcoming.waits) for f in found)
        yield Task(row["id"], kind, row["owner"], _owners(store, _acts_on(store, row["owner"], decisions, places), row["owner"]), row["severity"], store.get(first.claim).text if first else row["title"], language,
                   upcoming.title(store, first.id) if first else "", len(places), decisions[0].question if decisions else None, fix.editor if fix and kind == "apply" else None, fix.editor if fix and kind in ("approve", "verify") else None,
                   since, tuple(upcoming.cause_commands(row, kind, fix, config)))


def _began(store: Store, ident: str, row: dict[str, Any]) -> str:
    if row["kind"] in ("recheck", "comparison"):
        return _since(store, ident, lambda old: old.status in ("open", "claimed"))
    if row["kind"] in ("undecided", "uncertain"):
        return _since(store, ident, lambda old: old.method == "unjudged" or old.verdict == "insufficient")
    return max(_since(store, row["claim"], lambda old: old.disposition == "unclassified"), store.written(f"{row['occurrence']}@1")[1])


def _questions(store: Store, worker: Assessor, config: str) -> Iterator[Task]:
    for ident, row in upcoming.queue_rows(store, worker):
        occurrence = store.get(row["occurrence"])
        yield Task(ident, row["kind"], REVIEW, _owners(store, (occurrence.source,), REVIEW), None, row["text"], occurrence.language, row["place"], 1, row["question"], None, None, _began(store, ident, row), tuple(upcoming.row_commands(row, ident, config)))


def tasks(store: Store, worker: Assessor, config: str) -> list[Task]:
    """In the order in which `next` hands them out."""
    return [*_causes(store, config), *_questions(store, worker, config)]


def queues(items: Iterable[Task]) -> dict[str, list[Task]]:
    """The work of every owner. What several own together stands in each of their queues."""
    found: dict[str, list[Task]] = {}
    for item in items:
        for name in item.owners:
            found.setdefault(name, []).append(item)
    return dict(sorted(found.items(), key=lambda x: (-len(x[1]), x[0].casefold(), x[0])))


def days(since: str, now: datetime) -> int:
    return max(0, (now - datetime.fromisoformat(since)).days)


def _summary(name: str, items: list[Task], now: datetime) -> dict[str, Any]:
    oldest = min(x.since for x in items)
    return {"owner": name, "waiting": len(items), "kinds": {k: n for k in upcoming.KINDS if (n := sum(x.kind == k for x in items))}, "severity": {s: n for s in r.SEVERITIES if (n := sum(x.severity == s for x in items))},
            "oldest": oldest, "days": days(oldest, now), "items": [x.id for x in items]}


def _told(item: Task, now: datetime) -> list[str]:
    who = f", by {item.person}" if item.person else f", not by {item.without}" if item.without else ""
    return [f"  {item.kind}{who}  {item.severity + '  ' if item.severity else ''}since {item.since[:10]}, {count(days(item.since, now), 'day')}  {item.id}",
            f"    {' '.join(item.text.split())[:160]}", *([f"    {item.place}" + (f" and {count(item.places - 1, 'more place')}" if item.places > 1 else "")] if item.place else []), f"    {item.commands[0]}"]


def inbox(config: Path, *, owner: str | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """`owner` is an owner of sources, a side or a person who has to do something."""
    project, now = load_project(config, state_dir=state_dir), clock()
    with open_store(project, clock=clock) as store:
        basis = last_evaluation(store)
        every = tasks(store, assessor(store, project, basis["moment"]), config.name)
        diagnostics = upcoming.outdated(store, project, basis)
    chosen = [x for x in every if owner is None or x.is_for(owner)]
    found = {owner: chosen} if owner is not None and chosen else queues(chosen)
    rows = [_summary(name, items, now) for name, items in found.items()]
    lines = [f"{count(len(chosen), 'piece')} of work" + (f" for {owner}" if owner is not None else f" for {count(len(rows), 'owner')}" if rows else "")]
    hidden = 0
    for (name, items), row in zip(found.items(), rows):
        lines += ["", f"{name}  {row['waiting']} waiting, the oldest since {row['oldest'][:10]}, {count(row['days'], 'day')}  ({', '.join(f'{k} {n}' for k, n in row['kinds'].items())})", *(y for x in items[:SHOWN] for y in _told(x, now))]
        if len(items) > SHOWN:
            lines.append(f"  {len(items) - SHOWN} more in --json")
            hidden += len(items) - SHOWN
    if owner is not None and not chosen and every:
        lines.append(f"Nothing waits for {owner}. Work waits for {', '.join(queues(every))}")
    lines += [f"Incomplete: {x['detail']}" for x in diagnostics]
    result: Mapping[str, Any] = {"moment": basis["moment"], "seen_at": utc_text(now), "owner": owner, "waiting": len(chosen), "queues": rows, "items": [{**plain(x), "days": days(x.since, now)} for x in chosen]}
    return Outcome("inbox", dict(result), lines, completeness="partial" if diagnostics else "complete", diagnostics=diagnostics, suppressed=hidden)
