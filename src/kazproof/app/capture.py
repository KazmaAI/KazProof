"""Capture configured sources into immutable snapshots."""
from __future__ import annotations

from collections.abc import Iterable
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import Incomplete, InvalidInput
from ..domain.wire import plain, utc_text
from ..evidence.view import View
from ..project import Project, Source, load_project
from ..sources import files, git
from ..sources.manifest import Manifest
from ..storage.store import Clock, Store, system_clock
from .outcome import Outcome
from .workspace import open_store

ADAPTERS = {"files": files.capture, "html": files.capture, "git": git.capture}


def pick(project: Project, names: Iterable[str]) -> list[Source]:
    names = list(names)
    known = {s.id: s for s in project.sources}
    for name in names:
        if name not in known:
            raise InvalidInput(f"unknown source {name}, configured sources are {', '.join(known)}")
    return [s for s in project.sources if not names or s.id in names]


def source_record(project: Project, source: Source) -> r.SourceRecord:
    return r.SourceRecord(id=r.named_id("source", source.id), rev=1, project=project.project, name=source.id,
                          connector=source.kind, role=source.role, owner=source.owner,
                          languages=tuple(source.locales) or (source.language or project.languages[0],),
                          revision_policy="pinned" if source.revision and source.revision != "HEAD" else "latest",
                          approval=source.approval, scope=source.scope, readers=source.readers)


def latest_snapshot(store: Store, source_id: str) -> r.Snapshot | None:
    """Newest capture of a source."""
    found = store.recorded("snapshot", source=source_id)
    return store.get(found[-1]) if found else None


def manifest_of(store: Store, snapshot: r.Snapshot) -> Manifest:
    return Manifest.decode(store.blobs.get(snapshot.manifest))


def view_of(store: Store, snapshot: r.Snapshot) -> View:
    return View(snapshot.source, snapshot.id, manifest_of(store, snapshot), store.blobs.get)


def current_view(store: Store, source_id: str) -> View | None:
    snapshot = latest_snapshot(store, source_id)
    return view_of(store, snapshot) if snapshot else None


def _report(source: Source, snapshot: r.Snapshot | None, changed: bool, gaps: tuple[r.Gap, ...]) -> dict[str, Any]:
    return {"source": source.id, "snapshot": snapshot.id if snapshot else None, "changed": changed,
            "revision": snapshot.revision if snapshot else None, "artifacts": snapshot.artifacts if snapshot else 0,
            "completeness": snapshot.completeness if snapshot else "unknown", "gaps": plain(gaps)}


def take(store: Store, project: Project, sources: Iterable[Source], *, actor: str) -> list[dict[str, Any]]:
    """Capture each source on its own. One unavailable source never hides or deletes another.

    Originals come before their translations. If both changed, the translation is then not the older one.
    """
    reports, wanted = [], list(sources)
    order = TopologicalSorter({s.id: () for s in wanted})
    for item in project.translations:
        if item.source != item.versions:
            order.add(item.versions, item.source)
    try:
        ranks = {name: n for n, name in enumerate(order.static_order())}
    except CycleError:  # Each holds originals of the other, so no order is right for both.
        ranks = {}
    for source in sorted(wanted, key=lambda s: ranks.get(s.id, 0)):
        try:
            manifest = ADAPTERS[source.kind](source, project.languages[0], store.blobs.put)
        except Incomplete as error:
            reason = "missing_revision" if isinstance(error, git.MissingRevision) else "source_unavailable"
            gap = r.Gap(subject=source.id, reason=reason, detail=str(error))
            reports.append(_report(source, None, False, (gap,)))
            continue
        blob = store.blobs.put(manifest.encode())
        record = source_record(project, source)
        ident = r.make_id("snapshot", record.id, blob)
        previous = latest_snapshot(store, record.id)
        with store.change("snapshot", actor=actor, reason=f"Captured {source.id}") as change:
            change.save(record)
            if previous is not None and previous.id == ident:
                snapshot = previous
            else:
                # A source can return to an earlier state. That is a new observation of the same content.
                snapshot = change.save(r.Snapshot(
                    id=ident, rev=1, project=project.project, source=record.id, revision=manifest.revision,
                    manifest=blob, retrieved_at=utc_text(store.clock()), adapter=manifest.adapter,
                    adapter_version=manifest.adapter_version, completeness=manifest.completeness,
                    artifacts=len(manifest.entries), gaps=manifest.gaps, parent=previous.id if previous else None,
                    readers=source.readers), again=True)
        reports.append(_report(source, snapshot, previous is None or previous.id != ident, snapshot.gaps))
    places = {s.id: n for n, s in enumerate(wanted)}
    return sorted(reports, key=lambda x: places[x["source"]])


def completeness(reports: list[dict[str, Any]]) -> str:
    return "complete" if all(x["completeness"] == "complete" for x in reports) else "partial"


def snapshot(config: Path, names: Iterable[str] = (), *, state_dir: Path | None = None, actor: str = "operator",
             clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    chosen = pick(project, names)
    with open_store(project, readonly=False, clock=clock) as store:
        reports = take(store, project, chosen, actor=actor)
    lines = []
    for item in reports:
        state = "changed" if item["changed"] else "unchanged" if item["snapshot"] else "not captured"
        lines.append(f"{item['source']}  {state}  {item['artifacts']} files  {item['completeness']}  {item['revision'] or ''}".rstrip())
        lines += [f"  not inspected: {g['subject']} ({g['reason']}) {g['detail']}".rstrip() for g in item["gaps"][:20]]
        if len(item["gaps"]) > 20:
            lines.append(f"  {len(item['gaps']) - 20} more in --json")
    return Outcome("snapshot", {"sources": reports}, lines, completeness=completeness(reports),
                   revisions={x["source"]: x["revision"] for x in reports if x["revision"]},
                   suppressed=sum(max(0, len(x["gaps"]) - 20) for x in reports))


def list_sources(config: Path, names: Iterable[str] = (), *, entries: bool = False, state_dir: Path | None = None) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    rows, lines = [], []
    with open_store(project) as store:
        for source in pick(project, names):
            found = latest_snapshot(store, r.named_id("source", source.id))
            row = {"source": source.id, "kind": source.kind, "role": source.role, "approval": source.approval,
                   "snapshot": found.id if found else None, "revision": found.revision if found else None,
                   "completeness": found.completeness if found else "unknown"}
            if found:
                manifest = manifest_of(store, found)
                row["counts"] = {"files": len(manifest.entries), "ignored": len(manifest.ignored), "gaps": len(manifest.gaps)}
                if entries:
                    row.update(entries=plain(manifest.entries), ignored=plain(manifest.ignored), gaps=plain(manifest.gaps))
            rows.append(row)
            state = f"{found.artifacts} files  {found.completeness}  {found.revision}" if found else "not captured yet"
            lines.append(f"{source.id}  {source.kind}  {source.role}  {state}")
    known = all(row["snapshot"] for row in rows)
    return Outcome("sources", {"sources": rows}, lines, completeness=completeness(rows) if known else "unknown")
