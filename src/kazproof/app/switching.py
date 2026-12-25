"""Bring what the judge said into line with its switch. Decisions follow by themselves, because every evaluation looks at the switch. Evidence that the judge named, its answers about two documents and about two languages follow here.

Nothing is taken out of the history. With the switch on again, everything counts that rests on the same words as before.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

from ..domain import records as r
from ..domain.wire import plain
from ..evidence import judged
from ..evidence.assess import decision_id
from ..project import Project
from ..storage.store import Store
from .findings import unmarked

OPERATION = "judge"


def _links(store: Store, on: bool) -> Iterator[r.Record]:
    """With the judge on, a place has the evidence that its last verdict rests on."""
    for item in store.heads("binding", method=judged.METHOD):
        head = store.find(decision_id(item.place, item.question))
        if head is not None and head.basis == "reviewed":
            continue  # A person decided with this evidence in view, and that answer stays as it is.
        said = judged.last(store, head) if on else None
        wanted = said is not None and any(r.split_ref(store.get(e).selector)[0] == item.selector for e in said.evidence) or on and _marked(store, item)
        role = "context" if wanted else "none"
        if item.role != role:
            yield replace(item, role=role)


def _marked(store: Store, item: r.Binding) -> bool:
    """Whether a verdict about one difference of two whole pages rests on it."""
    if store.get(item.place).method not in judged.WHOLE:
        return False
    evidence = r.make_id("evidence", item.selector)
    return any(evidence in x.extra[judged.MARKED]["evidence"] for f in store.referrers(decision_id(item.place, item.question), kind="finding", role="decisions") for x in store.history(f.id) if judged.MARKED in (x.extra or {}))


def _pairs(store: Store, on: bool) -> Iterator[r.Record]:
    for item in store.heads("comparison"):
        if not on and item.role == judged.ROLE and item.status != "closed":
            yield replace(item, status="open", role=None, actor=None, reason="")
        elif on and item.status == "open" and item.role is None and item.rev > 1:
            before = next((x for x in reversed(store.history(item.id)[:-1]) if x.role is not None or x.status in ("accepted", "dismissed")), None)
            if before is not None and before.role == judged.ROLE and before.key == item.key:
                yield replace(item, status=before.status, role=before.role, actor=before.actor, reason=before.reason)


def _differences(store: Store, on: bool) -> Iterator[r.Record]:
    for item in store.heads("finding"):
        extra = item.extra or {}
        if "members" not in extra:
            continue
        if not on and (mark := extra.get(judged.MARKED)):
            yield replace(item, **unmarked(item, plain(mark)))
        elif on and judged.MARKED not in extra and item.status == "open" and item.rev > 1 and not judged.by_person(item, map(store.get, item.decisions)):
            before = next((x for x in reversed(store.history(item.id)) if judged.MARKED in (x.extra or {})), None)
            if before is not None and plain(extra["members"]) == plain(before.extra[judged.MARKED]["members"]):
                yield replace(item, status=before.status, reason=before.reason, severity=before.severity, owner=before.owner, suggested_fix=before.suggested_fix, extra={**plain(extra), judged.MARKED: plain(before.extra[judged.MARKED])})


def follow(store: Store, project: Project, *, actor: str) -> None:
    """A repeated call writes nothing. The newest evaluation tells which position the switch had."""
    from .following import evaluated
    basis = evaluated(store)
    if basis is None or basis["judge"] == project.judge:
        return
    found = [*_links(store, project.judge), *_pairs(store, project.judge), *_differences(store, project.judge)]
    if found:
        with store.change(OPERATION, actor=actor, reason="The judge was switched on" if project.judge else "The judge was switched off") as change:
            for item in found:
                change.save(item)
