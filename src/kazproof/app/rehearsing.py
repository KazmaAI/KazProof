"""Try a correction on a copy of the state. Files, statements and decisions change there as they would after it, and nothing of it stays."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from typing import Any

from ..compare.values import as_number
from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import utc_text
from ..evidence.assess import answer
from ..evidence.links import linked
from ..evidence.resolve import Prior, carried, quotes
from ..evidence.stated import METHOD, Glossary, read_page
from ..evidence.view import View
from ..extract.quantities import convert, facts
from ..extract.text import text_digest
from ..project import Project
from ..review.causes import unpublished
from ..review.edits import Place, whole
from ..review.rewrite import Unwritable, sentence
from ..sources.files import language_of
from ..sources.manifest import content_entry
from ..storage.store import Change, Store
from . import comparing
from .capture import current_view, latest_snapshot, manifest_of, view_of
from .findings import WRONG
from .observing import follow
from .tracing import title

Files = Mapping[tuple[str, str], bytes | None]
ALIKE = 0.4  # share of a sentence that has to remain, so that another one counts as its new wording


@dataclass
class Rehearsal:
    """`states` tells what became of each place, `opened` lists what the correction makes wrong elsewhere."""

    places: list[Place]
    states: dict[str, str]
    opened: list[dict[str, Any]]


def overlay(store: Store, project: Project, files: Files, *, actor: str) -> None:
    """Captures in which these files have other content. Nothing means that the file is deleted."""
    changed: dict[str, dict[str, bytes | None]] = defaultdict(dict)
    for (source, path), data in files.items():
        changed[source][path] = data
    configured = {r.named_id("source", s.id): s for s in project.sources}
    with store.change("snapshot", actor=actor, reason="Tried a correction") as change:
        for source, contents in sorted(changed.items()):
            before = latest_snapshot(store, source)
            manifest = manifest_of(store, before)
            entries = manifest.by_path()
            for path, data in contents.items():
                old = entries.pop(path, None)
                if data is not None:
                    entries[path] = content_entry(path, data, old.language if old and old.language else language_of(configured[source], path, project.languages[0]), store.blobs.put, old.media_type if old else None)
            blob = store.blobs.put(replace(manifest, entries=tuple(entries[p] for p in sorted(entries))).encode())
            change.save(replace(before, id=r.make_id("snapshot", source, blob), rev=1, manifest=blob, retrieved_at=utc_text(store.clock()), artifacts=len(entries), parent=before.id), again=True)


def reworded(store: Store, project: Project, place: Place, old: View, new: View) -> Place:
    """What a person wrote at a place, as far as a sentence of it is left."""
    item = place.occurrence
    path = item.locator.path
    if path is None or item.locator.start_line is None or item.status != "resolved" or path not in new.entries:
        return place  # A finding about a whole page has no sentence. The comparison of the pages tells what became of it.
    try:
        moved = carried(Prior(old, item.locator, item.quote_digest), new, path, item.locator.start_line, item.locator.end_line)
        if moved is None or not new.is_document(path):
            return place
        page = read_page(new.document(path), item.language, Glossary(project.terms), store.project)
    except InvalidInput:
        return place
    first, last = moved[:2]
    text = new.text(path)
    near = [s.statement.text for s in page.items if text.line_of(s.statement.start) <= last and first <= text.line_of(max(s.statement.start, s.statement.end - 1))]
    if not near or (best := max(near, key=lambda t: SequenceMatcher(None, place.edit.before, t).ratio())) == place.edit.before or SequenceMatcher(None, place.edit.before, best).ratio() < ALIKE:
        return place
    unit = p.unit if (p := store.get(item.claim).predicate) else None
    values = {v for f in facts(best, item.language) if f.kind == "number" and (v := convert(f.value, f.unit, unit) if unit else f.value) is not None}
    return replace(place, edit=replace(place.edit, after=best, value=whole(values.pop()) if len(values) == 1 else None, note=""))


def successor(store: Store, claim: r.Claim, edit: r.Edit) -> r.Claim:
    """The statement in its new wording. It asks for the same evidence, and its history names the former one."""
    text, stated = edit.after, claim.predicate
    old = as_number(stated.value) if stated is not None else None
    if claim.text != edit.before and old is not None and edit.value is not None:
        try:
            start, end, new = sentence(claim.text, claim.language, old, edit.value)
            text = f"{claim.text[:start]}{new}{claim.text[end:]}"
        except Unwritable:
            pass  # The words of the page are as good as those of the record.
    predicate = replace(stated, value=edit.value) if old is not None and edit.value is not None else stated if old is None else None
    return replace(claim, id=r.make_id("claim", "restated", claim.id, text), rev=1, text=text, predicate=predicate, origin=None, lineage=(*claim.lineage, r.Lineage("revised", claim.ref))[-20:])


def restate(store: Store, change: Change, place: Place, view: View) -> r.Occurrence | None:
    """Record the new wording of a statement that a person or an import recorded. Read statements follow their page on their own."""
    item, edit = place.occurrence, place.edit
    path = item.locator.path or item.path
    if path not in view.entries:
        return None
    text = view.text(path)
    hits = quotes(view, path, edit.after)
    if len(hits) > 1:  # A number is replaced within its line.
        hits = [h for h in hits if text.line_of(h.start) == item.locator.start_line]
    if len(hits) != 1:
        return None
    claim = store.get(item.claim)
    new = change.save(successor(store, claim, edit))
    for binding in linked(store, claim.id):
        change.save(replace(binding, id=r.make_id("binding", new.id, binding.selector, binding.question), rev=1, claim=new.id))
    return change.save(replace(item, claim=new.ref, snapshot=view.snapshot, status="resolved", quote_digest=text_digest(edit.after), page=None,
                               locator=view.locate(path, hits[0].start, hits[0].end, heading=hits[0].chain)))


def _state(store: Store, place: Place) -> str:
    """settled, wrong or review for a place with new words. Another place still waits for what it needs."""
    decision, item = answer(store, r.split_ref(place.edit.decision)[0]), store.get(place.occurrence.id)
    if decision.verdict == "supported" and item.status == "resolved" and item.state != "removed":
        return "settled"
    if not place.edit.after:
        return "unwritten" if place.edit.way == "text" else place.edit.way
    # A sentence that is not there any more took its answer with it. What stands there now is another one, which nobody has judged.
    return "wrong" if decision.verdict in WRONG and store.get(decision.occurrence).claim == item.claim and item.status != "missing" else "review"


def _rests(store: Store, finding: r.Finding) -> list[str]:
    """Every document that a finding rests on. The words of the list show them, so whoever may not see one of them may not see its line either."""
    found = set()
    for decision in map(store.get, finding.decisions):
        for item in (store.get(decision.occurrence), *(store.get(store.get(e).selector) for e in decision.evidence)):
            found.add(f"{item.source} {item.path}")
            if isinstance(item, r.Occurrence):
                found.add(f"{item.source} {item.locator.path or item.path}")
            elif item.statement:
                other = store.get(item.statement)
                found.add(f"{other.source} {other.locator.path or other.path}")
    return sorted(found)


def rehearse(store: Store, project: Project, moment: str, places: Iterable[Place], files: Files, *, by_hand: Iterable[tuple[str, str]] = (), actor: str) -> Rehearsal:
    """`by_hand` names the files that a person changed. What stands at their places is read from the new content."""
    known = {f.id for f in store.heads("finding") if f.status not in (*r.CLOSED, "awaiting_verification")}
    hands, former = set(by_hand), {s: view_of(store, latest_snapshot(store, s)) for s, _ in files}
    with store.preview():
        if files:
            overlay(store, project, files, actor=actor)
        views = {s: current_view(store, s) for s in former}
        tried = [reworded(store, project, p, former[p.file[0]], views[p.file[0]]) if p.file in hands and p.edit.way == "text" else p for p in places]
        with store.change("claims", actor=actor, reason="Tried a correction") as change:
            for place in tried:
                if place.edit.after and place.occurrence.method != METHOD:
                    restate(store, change, place, views[place.file[0]])
        done = follow(store, project, moment, actor=actor)
        states = {p.occurrence.id: _state(store, p) for p in tried}
        opened = [{"kind": "unpublished" if unpublished(store, f) else "finding", "id": f.id, "title": f.title, "reason": f.actual or f.reason, "owner": f.owner, "severity": f.severity,
                   "places": [title(store, r.split_ref(store.get(d).occurrence)[0]) for d in f.decisions], "rests": _rests(store, f)} for f in store.heads("finding") if f.status == "open" and f.id not in known]
        for row in done.opened:
            side = row["other"] or row["governing"]
            opened.append({"kind": "comparison", "id": row["comparison"], "title": side["text"], "reason": row["reason"], "owner": None, "severity": None, "places": [comparing.at(side)],
                           "rests": sorted({f"source:{x['source']} {x['path']}" for x in (row["governing"], row["other"], row["also"]) if x})})
    return Rehearsal(tried, states, opened)
