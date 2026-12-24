"""Capture configured sources into immutable snapshots."""
from __future__ import annotations

from collections.abc import Callable, Collection, Iterable
from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import Cancelled, Incomplete, InvalidInput, NotPermitted
from ..domain.wire import plain, utc_text
from ..evidence.view import View
from ..permissions import origin_of
from ..project import Project, Source, load_project
from ..sources import files, git, routes, transcripts, translations
from ..sources.manifest import Manifest, Sink
from ..storage.store import Change, Clock, Store, system_clock
from . import connecting, recognizing
from .outcome import Outcome, count
from .waiting import go_on
from .workspace import located, open_store

UNREAD = "capture"  # the method of a mark for a source that could not be read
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
                          languages=tuple(dict.fromkeys((source.language or project.languages[0], *source.locales))),  # A page outside of every pattern has the first one.
                          revision_policy="pinned" if source.revision and source.revision != "HEAD" else "latest",
                          approval=source.approval, scope=source.scope, readers=source.readers)


def latest_snapshot(store: Store, source_id: str) -> r.Snapshot | None:
    """Newest capture of a source."""
    found = store.recorded("snapshot", source=source_id)
    return store.get(found[-1]) if found else None


def manifest_of(store: Store, snapshot: r.Snapshot) -> Manifest:
    return store.manifest(snapshot)


def view_of(store: Store, snapshot: r.Snapshot) -> View:
    return View(snapshot.source, snapshot.id, manifest_of(store, snapshot), store.blobs.get)


def current_view(store: Store, source_id: str) -> View | None:
    snapshot = latest_snapshot(store, source_id)
    return view_of(store, snapshot) if snapshot else None


def _report(source: Source, snapshot: r.Snapshot | None, changed: bool, gaps: tuple[r.Gap, ...], kept: str = "", captured: str = "") -> dict[str, Any]:
    """`kept` tells why an earlier capture stands for the source, `captured` when a site was read that is not read now."""
    return {"source": source.id, "snapshot": snapshot.id if snapshot else None, "changed": changed,
            "revision": snapshot.revision if snapshot else None, "artifacts": snapshot.artifacts if snapshot else 0,
            "completeness": "partial" if snapshot and gaps else snapshot.completeness if snapshot else "unknown", "gaps": plain(gaps), **({"kept": kept} if kept else {}), **({"captured": captured} if captured else {})}


def unread(store: Store, source_id: str) -> r.Gap | None:
    """Why a source could not be read when somebody last tried. Its last capture then says nothing about today."""
    mark = store.find(r.make_id("coverage", UNREAD, source_id))
    return mark.inaccessible[0] if mark is not None and mark.status == "inaccessible" else None


def _mark(change: Change, project: Project, record: r.SourceRecord, reason: str | None) -> None:
    """The details of a failure can hold paths of this computer, so they are only told and not kept."""
    ident = r.make_id("coverage", UNREAD, record.id)
    if reason is None and change.store.find(ident) is None:
        return
    gap = (r.Gap(subject=record.name, reason=reason, detail="the source could not be read when it was last asked for"),) if reason else ()
    change.save(r.Coverage(id=ident, rev=1, project=project.project, source=record.id, path=".", method=UNREAD, status="inaccessible" if gap else "checked", inaccessible=gap))


def _expected(store: Store, project: Project, source: Source) -> Callable[[Collection[str]], dict[str, bool]]:
    """Pages that a published site should have, given those that it has. One that nobody links to is then noticed.

    The value tells whether no other page can stand in its place, as one in the language that the project declares as a fallback.
    """
    def written(name: str) -> Iterable[tuple[str, str]]:
        view = current_view(store, r.named_id("source", name))
        return [(p, e.language or project.languages[0]) for p, e in view.entries.items() if view.is_page(p)] if view else []

    def pages(found: Collection[str]) -> dict[str, bool]:
        result: dict[str, bool] = {}
        for site in project.sites:
            if site.rendered == source.id:
                for path, language in written(site.source):
                    if (place := routes.address(site, path, language, project.languages)) is not None:
                        result |= dict.fromkeys((place.path, *(place.view(p) for p in site.views.values())), True)
        for spec in project.translations:
            if spec.versions == source.id:
                originals = found if spec.source == source.id else [p for p, _ in written(spec.source)]
                for place in (x for ways in (spec.pages, spec.catalogs) for x in translations.places(spec, ways, originals)):
                    result.setdefault(place.path, place.language not in spec.fallback)
        return result
    return pages


def _ask(store: Store, project: Project, source: Source, sink: Sink, retry: bool) -> Manifest:
    """Read a published site, if the operator allows it. `retry` completes the last capture instead of beginning again."""
    if project.permissions is None:
        raise NotPermitted("reading a published site needs a permission file, name it with --permissions")
    origin = origin_of(source.address or "")
    allowed = project.permissions.to_reach(source.id, origin, store.clock())
    from ..sources import fetch, live  # Nothing that can open a connection is loaded without a permission.
    snapshot = latest_snapshot(store, r.named_id("source", source.id))
    last, since = manifest_of(store, snapshot) if snapshot else None, ""
    if retry:
        same = lambda policy: {k: v for k, v in plain(policy).items() if k not in ("since", "robots", transcripts.POLICY)}  # noqa: E731
        if last is None or same(last.policy) != same(live.policy(source)) or too_old(store, snapshot, source.max_age_days, store.clock()):
            raise InvalidInput(f"{source.id} has no recent capture with the same settings that could be completed, capture it without --retry")
        since = read_at(store, snapshot)
    with fetch.Client(origin, private=allowed.private, before=go_on) as client:
        return live.capture(source, project.languages[0], sink, client, wanted=_expected(store, project, source), last=last, since=since, others=project.languages, ignore_robots=allowed.ignore_robots)


def read_at(store: Store, snapshot: r.Snapshot) -> str:
    """When the oldest page of a capture was read. One that was completed later has pages of several days."""
    return str(manifest_of(store, snapshot).policy.get("since") or snapshot.retrieved_at)


def too_old(store: Store, snapshot: r.Snapshot, days: int, now: datetime) -> bool:
    return now - datetime.fromisoformat(read_at(store, snapshot)) > timedelta(days=days)


def _aged(store: Store, source: Source, snapshot: r.Snapshot) -> tuple[r.Gap, ...]:
    if not too_old(store, snapshot, source.max_age_days, store.clock()):
        return ()
    return (r.Gap(subject=source.id, reason="too_old", detail=f"{'the last capture is' if source.kind != 'feed' else 'what is known of it is'} of {read_at(store, snapshot)[:10]}, and max_age_days is {source.max_age_days}"),)


def _last(store: Store, project: Project, source: Source, why: str = "", asked: bool = False) -> dict[str, Any]:
    """The last capture stands for a source that is not read now. Its gaps count, and so does the age of a site, which can change at any time.

    `why` tells what kept the source from being read. A permission file that does not allow it is a gap. No permission file is none as long as the capture is recent, unless somebody `asked` to read the source.
    """
    snapshot = latest_snapshot(store, r.named_id("source", source.id))
    if snapshot is None:
        gap = unread(store, r.named_id("source", source.id)) or r.Gap(subject=source.id, reason="not_permitted" if why else "no_snapshot", detail=why or "nothing was captured from it yet")
        return _report(source, None, False, (gap,), why)
    gaps, captured = snapshot.gaps, read_at(store, snapshot) if source.ages else ""
    if captured:
        gaps = (*gaps, *_aged(store, source, snapshot))
    if gap := unread(store, r.named_id("source", source.id)):
        gaps = (*gaps, gap)
    if why and (asked or project.permissions is not None):
        gaps = (*gaps, r.Gap(subject=source.id, reason="not_permitted", detail=why))
    return _report(source, snapshot, False, gaps, why, captured)


def take(store: Store, project: Project, sources: Iterable[Source], *, actor: str, capture: bool = True, retry: bool = False, full: bool = False, asked: bool = False,
         read: Callable[[Source, Sink], Manifest | None] | None = None) -> list[dict[str, Any]]:
    """Capture each source on its own. One unavailable source never hides or deletes another.

    Originals come before their translations. If both changed, the translation is then not the older one. Published pages come after the pages that they were made from.
    Without `capture` the reports tell the state of the last captures, so that a gap in one of them stays visible. With `asked`, reading the sources is the purpose and not a preparation.
    `read` replaces the usual way to read a source that lies in the project. If it returns nothing, the last capture stands for the source.
    With `full`, other systems list everything again.
    """
    reports, wanted = [], list(sources)

    def keep(data: bytes) -> str:
        go_on()  # Content without a snapshot is only kept until the next clearing.
        return store.blobs.put(data)
    if not capture:
        return [_last(store, project, s) for s in wanted]
    order = TopologicalSorter({s.id: () for s in wanted})
    for before, after in [(x.source, x.versions) for x in project.translations] + [(x.source, x.rendered) for x in project.sites]:
        if before != after:
            order.add(after, before)
    try:
        ranks = {name: n for n, name in enumerate(order.static_order())}
    except CycleError:  # Each holds originals of the other, so no order is right for both.
        ranks = {}
    for source in sorted(wanted, key=lambda s: ranks.get(s.id, 0)):
        now, handed = store.clock(), None
        try:
            if source.kind == "live":
                manifest = _ask(store, project, source, keep, retry)
            elif source.kind == "feed":
                if read is not None:
                    reports.append(_last(store, project, source))
                    continue
                try:
                    manifest = (handed := connecting.gather(store, project, source, now, full=full)).manifest
                finally:
                    store.look_again()  # What may not be read any more is hidden before anything else is done.
            elif read is None or source.elsewhere:
                manifest = ADAPTERS[source.kind](located(project, source, now), project.languages[0], keep)
            elif (manifest := read(source, keep)) is None:
                reports.append(_last(store, project, source))
                continue
        except Cancelled:  # It says nothing about the source.
            raise
        except NotPermitted as error:
            reports.append(_last(store, project, source, str(error), asked))
            continue
        except Incomplete as error:
            reason = "missing_revision" if isinstance(error, git.MissingRevision) else "source_unavailable"
            gap = r.Gap(subject=source.id, reason=reason, detail=str(error))
            reports.append(_report(source, None, False, (gap,)))
            if source.elsewhere or not source.ages:  # The last capture of a site counts until it is too old, however often somebody tried since.
                record = source_record(project, source)
                with store.change("snapshot", actor=actor, reason=f"{source.id} could not be read") as change:
                    change.save(record)
                    _mark(change, project, record, reason)
            continue
        record = source_record(project, source)
        previous = latest_snapshot(store, record.id)
        recognizer, refused = recognizing.for_source(project, source, store.clock())
        manifest = transcripts.attach(manifest, store.blobs.get, store.blobs.put, manifest_of(store, previous) if previous and store.blobs.has(previous.manifest) else None, partial(recognizing.is_scan, source), recognizer)
        told = [refused] if refused and any(g.reason == transcripts.UNRECOGNIZED for g in manifest.gaps) else recognizer.told if recognizer else []
        notes = [r.Gap(subject=source.id, reason="recognition", detail=x) for x in told] + [r.Gap(subject=source.id, reason="connector", detail=x) for x in (handed.told if handed else ())]
        blob, at = store.blobs.put(manifest.encode()), handed.at if handed else None
        ident = r.make_id("snapshot", record.id, blob)
        permitted = project.permissions is not None and (source.kind == "live" or source.by_program or source.elsewhere or recognizer is not None and recognizer.left < recognizer.rule.pictures)
        reason = f"Captured {source.id}" + (f" with the permissions {project.permissions.digest[:16]}" if permitted else "")
        with store.change("snapshot", actor=actor, reason=reason) as change:
            change.save(record)
            _mark(change, project, record, None)
            if previous is not None and previous.id == ident:
                # A site was seen once more, and what is known about it is as new as that. Files can be read again at any time.
                snapshot = change.save(replace(previous, retrieved_at=at or utc_text(store.clock()), completeness=manifest.completeness, artifacts=len(manifest.entries), gaps=manifest.gaps)) if source.ages else previous
            else:
                # A source can return to an earlier state. That is a new observation of the same content.
                snapshot = change.save(r.Snapshot(
                    id=ident, rev=1, project=project.project, source=record.id, revision=manifest.revision,
                    manifest=blob, retrieved_at=at or utc_text(store.clock()), adapter=manifest.adapter,
                    adapter_version=manifest.adapter_version, completeness=manifest.completeness,
                    artifacts=len(manifest.entries), gaps=manifest.gaps, parent=previous.id if previous else None,
                    readers=source.readers), again=True)
        reports.append(_report(source, snapshot, previous is None or previous.id != ident, (*snapshot.gaps, *(_aged(store, source, snapshot) if handed else ()), *notes)))
    places = {s.id: n for n, s in enumerate(wanted)}
    return sorted(reports, key=lambda x: places[x["source"]])


def dated(outcome: Outcome, reports: list[dict[str, Any]]) -> Outcome:
    """Files are always as they are now. A site that was not read is as it was, and the result tells since when."""
    if rows := [{"source": x["source"], "captured": x["captured"]} for x in reports if x.get("captured")]:
        outcome.result = {**outcome.result, "not_read": rows}
        outcome.lines += [f"{x['source']} was not read now, this is the capture of {x['captured'][:10]}" for x in rows]
    return outcome


def completeness(reports: list[dict[str, Any]]) -> str:
    return "complete" if all(x["completeness"] == "complete" for x in reports) else "partial"


def snapshot(config: Path, names: Iterable[str] = (), *, state_dir: Path | None = None, actor: str = "operator",
             clock: Clock = system_clock, permissions: Path | None = None, retry: bool = False, full: bool = False) -> Outcome:
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    chosen = pick(project, names)
    if full and not (chosen := [s for s in chosen if s.kind == "feed"]):
        raise InvalidInput("--full only applies to sources of the kind feed")
    if retry and not (chosen := [s for s in chosen if s.kind == "live"]):
        raise InvalidInput("--retry only applies to sources of the kind live")
    with open_store(project, readonly=False, clock=clock) as store:
        reports = take(store, project, chosen, actor=actor, retry=retry, full=full, asked=True)
    lines = []
    for item in reports:
        state = "changed" if item["changed"] else "not captured" if not item["snapshot"] else "not read, the last capture stands" if "kept" in item else "unchanged"
        lines.append(f"{item['source']}  {state}  {count(item['artifacts'], 'file')}  {item['completeness']}  {item['revision'] or ''}".rstrip())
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
            state = f"{count(found.artifacts, 'file')}  {found.completeness}  {found.revision}" if found else "not captured yet"
            lines.append(f"{source.id}  {source.kind}  {source.role}  {state}")
    known = all(row["snapshot"] for row in rows)
    return Outcome("sources", {"sources": rows}, lines, completeness=completeness(rows) if known else "unknown")
