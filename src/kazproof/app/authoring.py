"""Record hand-written claims and connect them to the newest capture."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..evidence.authored import LIMIT, Authored, Place, parse
from ..evidence.links import linked
from ..evidence.resolve import quotes
from ..evidence.view import Unreadable, View
from ..extract.text import text_digest
from ..project import Project, load_project
from ..storage.store import Clock, Store, system_clock
from .capture import current_view, source_record
from .outcome import Outcome, count
from .workspace import open_store


def locate(place: Place, view: View | None) -> tuple[r.Locator, str, str]:
    """Return a locator, a status and a reason. More than one match is never decided by position."""
    asked, path = place.record.locator, place.record.path
    if view is None:
        return asked, "unresolved", "the source has no snapshot yet"
    entry = view.entry(path)
    if entry is None:
        hidden = view.hidden(path)
        return asked, "inaccessible" if hidden else "missing", hidden or "the file is not in the snapshot"
    try:
        text, found = view.text(path), quotes(view, path, place.quote)
    except Unreadable as error:
        return asked, "inaccessible", str(error)
    if place.line is not None:
        if view.transcript(path) is not None:
            return asked, "unresolved", "this file has no lines, choose the place with page or heading"
        found = [h for h in found if text.line_of(h.start) <= place.line <= text.line_of(h.end - 1)]
    if place.page is not None:
        found = [h for h in found if view.locate(path, h.start, h.end).page == place.page]
    if place.heading:
        found = [h for h in found if h.chain[-len(place.heading):] == place.heading]
    if len(found) == 1:
        return view.locate(path, found[0].start, found[0].end, heading=found[0].chain), "resolved", ""
    if not found:
        return asked, "missing", "the quoted text was not found"
    if view.transcript(path) is not None:
        places = "; ".join(view.locate(path, h.start, h.end).inside for h in found[:10])
        return asked, "ambiguous", f"the quoted text appears {len(found)} times, at {places}. Add page or heading to choose one"
    lines = ", ".join(str(text.line_of(h.start)) for h in found[:10])
    return asked, "ambiguous", f"the quoted text appears {len(found)} times, on lines {lines}. Add line or heading to choose one"


def _place(store: Store, authored: Authored) -> tuple[list[r.Occurrence], list[dict[str, str]]]:
    views: dict[str, View | None] = {}
    records, problems = [], []
    for place in authored.places:
        source = place.record.source
        if source not in views:
            views[source] = current_view(store, source)
        view = views[source]
        locator, status, reason = locate(place, view)
        found, known = text_digest(place.quote), store.find(place.record.id)
        if status != "resolved" and known is not None and (known.path, known.quote_digest) == (place.record.path, found) and known.snapshot:
            # The observer followed the statement to another file or saw it disappear. The file of claims knows less.
            records.append(replace(place.record, **{k: getattr(known, k) for k in ("locator", "status", "quote_digest", "snapshot", "page")}))
            status, reason = known.status, "" if known.status == "resolved" else reason
        else:
            records.append(replace(place.record, locator=locator, status=status, quote_digest=found, snapshot=view.snapshot if view else None))
        if reason:
            problems.append({"occurrence": place.record.id, "path": place.record.path, "status": status, "reason": reason})
    return records, problems


def _dropped(store: Store, authored: Authored) -> list[r.Occurrence]:
    """Occurrences of this file that the author removed. History stays, the current state changes."""
    listed = {p.record.id for p in authored.places}
    namespace = f"authored:{authored.name}"
    return [replace(o, state="removed") for o in store.heads("occurrence")
            if o.origin and o.origin.namespace == namespace and o.id not in listed and o.state != "removed"]


def _unlinked(store: Store, authored: Authored) -> list[r.Binding]:
    """Evidence of this file that its claims no longer name. What a person linked elsewhere stays."""
    listed, namespace = {b.id for b in authored.bindings}, f"authored:{authored.name}"
    return [replace(b, role="none") for claim in authored.claims for b in linked(store, claim.id)
            if b.id not in listed and (origin := store.get(b.selector).origin) is not None and origin.namespace == namespace]


def record(store: Store, project: Project, raw: bytes, *, name: str, file: str, dry_run: bool = False, actor: str) -> tuple[Authored, list[r.Occurrence], list[dict[str, str]], list[r.Occurrence], int]:
    """Record a file of claims. Returns its content, places, problems, places that it no longer names and the number of revisions."""
    authored = parse(raw, project, name)
    places, problems = _place(store, authored)
    for claim in authored.claims:
        known = store.find(claim.id)
        if known is not None and (known.origin is None or known.origin.namespace != claim.origin.namespace):
            raise InvalidInput(f"{claim.id} already comes from {known.origin.namespace if known.origin else 'another origin'}")
    dropped, unlinked = _dropped(store, authored), _unlinked(store, authored)
    if dry_run:
        return authored, places, problems, dropped, 0
    with store.change("claims", actor=actor, reason=f"Recorded {file}") as change:
        needed = {x.source for x in (*authored.selectors, *places)}
        for item in project.sources:
            if r.named_id("source", item.id) in needed:
                change.save(source_record(project, item))
        revisions = {c.id: change.save(c).ref for c in authored.claims}
        for item in (*authored.selectors, *authored.bindings, *unlinked):
            change.save(item)
        for item in places:
            change.save(replace(item, claim=revisions[r.split_ref(item.claim)[0]]))
        for item in dropped:
            change.save(item)
        return authored, places, problems, dropped, len(change.written)


def record_claims(config: Path, source: Path, *, name: str | None = None, dry_run: bool = False, state_dir: Path | None = None,
                  actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    project: Project = load_project(config, state_dir=state_dir)
    with source.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    with open_store(project, readonly=dry_run, clock=clock) as store:
        authored, places, problems, dropped, written = record(store, project, raw, name=name or source.stem, file=source.name, dry_run=dry_run, actor=actor)
    result = {"claims": len(authored.claims), "occurrences": len(places), "selectors": len(authored.selectors),
              "written": written, "removed": [o.id for o in dropped], "unresolved": problems}
    lines = [f"{count(len(authored.claims), 'claim')}, {count(len(places), 'occurrence')}, {count(len(authored.selectors), 'selector')}, {count(written, 'revision')} written"]
    lines += [f"  {p['status']}  {p['path']}  {p['reason']}" for p in problems]
    return Outcome("claims", result, lines, completeness="partial" if problems else "complete", diagnostics=problems)
