"""Link statements about a command line to the code that defines it. What a person linked is left alone."""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from ..domain import records as r
from ..domain.wire import digest, plain
from ..evidence.interface import VERSION, Link
from ..evidence.links import DERIVED, MADE
from ..evidence.stated import METHOD
from ..evidence.view import Unreadable
from ..extract.regions import Document
from ..observe import affected
from ..project import Project
from ..storage.store import Change, Store
from . import extracting
from .capture import current_view, latest_snapshot

QUESTION = "behavior"
PAGES = 100  # pages in one event


@dataclass
class Linked:
    new: int = 0  # statements that had no link before
    programs: dict[str, list[str]] = field(default_factory=dict)  # by source
    notes: list[dict[str, str]] = field(default_factory=list)


def newest(store: Store) -> r.Run | None:
    return next((x for x in reversed(store.runs()) if x.operation == "link" and x.status == "completed"), None)


def _pages(store: Store, names: Iterable[str]) -> dict[tuple[str, str], list[r.Occurrence]]:
    """Statements that kazproof read and that readers see now, by page."""
    pages: dict[tuple[str, str], list[r.Occurrence]] = defaultdict(list)
    for name in names:
        for item in store.referrers(name, kind="occurrence", role="source"):
            if item.method == METHOD and item.state == "current" and item.status == "resolved":
                pages[name, item.locator.path or item.path].append(item)
    return pages


def _items(store: Store, document: Document, items: list[r.Occurrence]) -> list[tuple[r.Claim, int]]:
    """Statements in reading order, each with the number of its block."""
    starts = [document.text.byte_of(b.start) for b in document.blocks]
    return [(store.get(o.claim), bisect_right(starts, o.locator.start_byte) - 1) for o in sorted(items, key=lambda o: o.locator.start_byte)]


def _strongest(found: dict[str, list[Link]]) -> dict[str, list[Link]]:
    """Several sources can define a program of that name. A guess counts only if there is just one."""
    sure = {s: links for s, links in found.items() if any(x.sure for x in links)}
    return sure or (found if len(found) == 1 else {})


def _save(store: Store, change: Change, claim: r.Claim, found: dict[str, list[Link]]) -> bool:
    """Returns whether the statement had no evidence for the question before."""
    known = [b for b in store.referrers(claim.id, kind="binding") if b.question == QUESTION]
    own = {b.id: b for b in known if b.method == DERIVED}
    if any(b.method not in MADE and b.role != "none" for b in known):  # A person chose the evidence.
        for binding in own.values():
            change.save(replace(binding, role="none"))
        return False
    refused = {b.id for b in known if b.method not in MADE}  # A person said that it does not answer the question.
    wanted = {}
    for source, links in _strongest(found).items():
        for link in links:
            selector = r.Selector(id=r.make_id("selector", DERIVED, source, link.form, link.path, link.key), rev=1, project=store.project, source=source,
                                  form=link.form, path=link.path, key=link.key)
            ident = r.make_id("binding", claim.id, selector.id, QUESTION)
            if ident not in refused:
                wanted[ident] = selector, r.Binding(id=ident, rev=1, project=store.project, claim=claim.id, selector=selector.id, question=QUESTION, method=DERIVED)
    active = {i for i, b in own.items() if b.role != "none"}
    if not wanted or active == wanted.keys():
        return False  # A link whose target disappeared stays, so that its loss is noticed.
    for selector, binding in wanted.values():
        if store.find(selector.id) is None:
            change.save(selector)
        change.save(binding)
    for ident in sorted(active - wanted.keys()):
        change.save(replace(own[ident], role="none"))
    return not active


def refresh(store: Store, project: Project, *, actor: str) -> Linked:
    """Link again what a change of the pages or of the code can touch. A repeated call without a change writes nothing."""
    result = Linked()
    read = set(extracting.extracted(store))
    pages = [i for s in project.sources if s.role in extracting.ROLES and (i := r.named_id("source", s.id)) in read]
    code = [i for s in project.sources if s.role == QUESTION and latest_snapshot(store, i := r.named_id("source", s.id)) is not None]
    if not pages or not code:
        return result
    changes = lambda: store.last_change(("claim", "occurrence", "binding"), ignoring=(*affected.EVALUATION, "link"))  # noqa: E731
    basis = {"version": VERSION, "snapshots": {s: latest_snapshot(store, s).id for s in code}, "pages": pages, "statements": changes(), "withheld": store.mark}
    last = newest(store)
    before: dict[str, Any] = dict(last.stats) if last is not None and plain(last.stats.get("withheld", {})) == store.mark else {}
    if all(before.get(k) == v or isinstance(v, list) and list(before.get(k, ())) == v for k, v in basis.items()):
        result.programs = {k: list(v) for k, v in before["programs"].items()}
        return result
    run = store.start_run("link", digest(basis), owner=actor)
    faces = {s: view.interface() for s in code if (view := current_view(store, s)) is not None}
    names = {s: f.names for s, f in faces.items()}
    result.programs = {s.partition(":")[2]: sorted(p.root.name for p in f.programs) for s, f in faces.items() if f.programs}
    work = _pages(store, pages)
    if before.get("names") == names and before.get("version") == VERSION and list(before.get("pages", ())) == pages:
        changed = set(store.changed_since(before["statements"], ("claim", "occurrence", "binding"), ignoring=(*affected.EVALUATION, "link")))
        touched = {b.claim for i in changed if i.startswith("binding:") and (b := store.get(i))}
        work = {k: v for k, v in work.items() if any(o.id in changed or (c := r.split_ref(o.claim)[0]) in changed or c in touched for o in v)}
    if result.programs or before.get("programs"):
        order = sorted(work)
        for start in range(0, len(order), PAGES):
            with store.change("link", actor=actor, reason=f"Statements about {', '.join(sorted({p for x in result.programs.values() for p in x})[:10]) or 'removed programs'}") as change:
                for source, path in order[start:start + PAGES]:
                    found: dict[str, dict[str, list[Link]]] = defaultdict(dict)
                    claims = {}
                    try:
                        document = current_view(store, source).document(path)
                    except Unreadable as error:
                        result.notes.append({"source": source.partition(":")[2], "subject": path, "reason": "unreadable", "detail": str(error)})
                        continue
                    items = _items(store, document, work[source, path])
                    for origin, face in faces.items():
                        for claim, links in face.page(document, items):
                            claims[claim.id] = claim
                            if links:
                                found[claim.id].setdefault(origin, links)
                    result.new += sum(_save(store, change, claims[i], found.get(i, {})) for i in claims)
    run.finish("completed", {**basis, "names": names, "programs": result.programs})
    return result
