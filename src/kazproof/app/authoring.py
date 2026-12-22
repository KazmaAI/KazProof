"""Record hand-written claims and connect them to the newest capture."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..evidence.authored import LIMIT, Authored, Place, parse
from ..extract.text import Text, Undecodable, text_digest
from ..project import Project, load_project
from ..sources.manifest import Manifest
from ..storage.store import Clock, Store, system_clock
from .capture import latest_snapshot, manifest_of, source_record
from .outcome import Outcome
from .workspace import open_store


def locate(place: Place, manifest: Manifest | None, content: Any) -> tuple[r.Locator, str, str]:
    """Return a locator, a status and a reason. More than one match is never decided by position."""
    asked = place.record.locator
    if manifest is None:
        return asked, "unresolved", "the source has no snapshot yet"
    entry = manifest.by_path().get(place.record.path)
    if entry is None:
        hidden = any(g.subject == "*" or g.subject.endswith("/") and place.record.path.startswith(g.subject) for g in manifest.gaps)
        return asked, "inaccessible" if hidden else "missing", "the file is not in the snapshot"
    if entry.status != "captured":
        return asked, "inaccessible", f"the file was not read as text ({entry.status})"
    try:
        text = Text(content(entry.blob))
    except Undecodable as error:
        return asked, "inaccessible", str(error)
    found = list(text.find(place.quote))
    if place.line is not None:
        found = [span for span in found if text.line_of(span[0]) <= place.line <= text.line_of(span[1] - 1)]
    if len(found) == 1:
        return text.locate(*found[0], path=place.record.path, heading=place.heading), "resolved", ""
    if not found:
        return asked, "missing", "the quoted text was not found"
    lines = ", ".join(str(text.line_of(start)) for start, _ in found[:10])
    return asked, "ambiguous", f"the quoted text appears {len(found)} times, on lines {lines}. Add line to choose one"


def _place(store: Store, authored: Authored) -> tuple[list[r.Occurrence], list[dict[str, str]]]:
    manifests: dict[str, tuple[r.Snapshot | None, Manifest | None]] = {}
    records, problems = [], []
    for place in authored.places:
        source = place.record.source
        if source not in manifests:
            snapshot = latest_snapshot(store, source)
            manifests[source] = snapshot, manifest_of(store, snapshot) if snapshot else None
        snapshot, manifest = manifests[source]
        locator, status, reason = locate(place, manifest, store.blobs.get)
        records.append(replace(place.record, locator=locator, status=status, quote_digest=text_digest(place.quote),
                               snapshot=snapshot.id if snapshot else None))
        if reason:
            problems.append({"occurrence": place.record.id, "path": place.record.path, "status": status, "reason": reason})
    return records, problems


def _dropped(store: Store, authored: Authored) -> list[r.Occurrence]:
    """Occurrences of this file that the author removed. History stays, the current state changes."""
    listed = {p.record.id for p in authored.places}
    namespace = f"authored:{authored.name}"
    return [replace(o, state="removed") for o in store.heads("occurrence")
            if o.origin and o.origin.namespace == namespace and o.id not in listed and o.state != "removed"]


def record_claims(config: Path, source: Path, *, name: str | None = None, dry_run: bool = False, state_dir: Path | None = None,
                  actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    project: Project = load_project(config, state_dir=state_dir)
    with source.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    authored = parse(raw, project, name or source.stem)
    with open_store(project, readonly=dry_run, clock=clock) as store:
        places, problems = _place(store, authored)
        for claim in authored.claims:
            known = store.find(claim.id)
            if known is not None and (known.origin is None or known.origin.namespace != claim.origin.namespace):
                raise InvalidInput(f"{claim.id} already comes from {known.origin.namespace if known.origin else 'another origin'}")
        dropped = _dropped(store, authored)
        written = 0
        if not dry_run:
            with store.change("claims", actor=actor, reason=f"Recorded {source.name}") as change:
                needed = {x.source for x in (*authored.selectors, *places)}
                for item in project.sources:
                    if r.named_id("source", item.id) in needed:
                        change.save(source_record(project, item))
                revisions = {c.id: change.save(c).ref for c in authored.claims}
                for record in (*authored.selectors, *authored.bindings):
                    change.save(record)
                for record in places:
                    change.save(replace(record, claim=revisions[r.split_ref(record.claim)[0]]))
                for record in dropped:
                    change.save(record)
                written = len(change.written)
    result = {"claims": len(authored.claims), "occurrences": len(places), "selectors": len(authored.selectors),
              "written": written, "removed": [o.id for o in dropped], "unresolved": problems}
    lines = [f"{len(authored.claims)} claims, {len(places)} occurrences, {len(authored.selectors)} selectors, {written} revisions written"]
    lines += [f"  {p['status']}  {p['path']}  {p['reason']}" for p in problems]
    return Outcome("claims", result, lines, completeness="partial" if problems else "complete", diagnostics=problems)
