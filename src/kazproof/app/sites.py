"""Compare each written page with what a captured site shows for it. Every page is one statement: readers get it as it was written."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import digest, plain
from ..evidence.links import SITE_PAGE, proofs
from ..evidence.past import Past, past_of
from ..evidence.site import LISTS, SHOWN, STANDS, VERSION, Examined, Publication, judge
from ..project import Project, load_project
from ..sources import routes
from ..sources.routes import Site
from ..storage.store import Clock, Store, system_clock
from .capture import completeness, current_view, latest_snapshot, source_record, take
from .outcome import Outcome, count
from .workspace import open_store

QUESTION = "publication"
OPERATION = "pair"
BATCH = 1000
LISTED = 60
SEVERITY = ("High", "Medium", "Low")


@dataclass
class Paired:
    pages: int = 0
    notes: list[dict[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class Pair:
    """`path` is the page that the statement is about, `place` where the site answers."""

    site: Site
    kind: str
    source: str
    path: str
    place: str
    language: str

    @property
    def text(self) -> str:
        rendered = f"{self.site.rendered}/{self.place}"
        return {SHOWN: f"Readers get {self.site.source}/{self.path} as written at {rendered}", STANDS: f"{rendered} stands for a written page",
                LISTS: f"{rendered} names the pages of the site"}[self.kind]


def _last(store: Store) -> r.Run | None:
    return next((x for x in reversed(store.runs()) if x.operation == OPERATION and x.status == "completed"), None)


def past(store: Store, source: str) -> Past:
    """What the files of a source said in every capture. The last pairing stored a summary, so that only newer ones are read."""
    last = _last(store)
    return past_of(store, source, plain(last.stats.get("past")) if last else None)


def publication(store: Store, project: Project, site: Site) -> Publication | None:
    """The site as captured last, with all that its written pages said before."""
    names = [r.named_id("source", x) for x in (site.source, site.rendered)]
    views = [current_view(store, n) for n in names]
    if None in views:
        return None
    known = source_record(project, next(s for s in project.sources if s.id == site.source))
    return Publication(site, *views, known.languages, lambda: past(store, names[0]))


def _pairs(project: Project, found: Publication) -> Iterator[Pair]:
    site = found.site
    for path, place in found.pages.items():
        yield Pair(site, SHOWN, site.source, path, place.path, place.language)
    for kind, paths in ((STANDS, found.strays()), (LISTS, found.indexes())):
        for path in paths:
            yield Pair(site, kind, site.rendered, path, path, found.rendered.entries[path].language or project.languages[0])


def _notes(found: Publication) -> list[dict[str, str]]:
    site, notes = found.site, []
    lost = [p for p in found.source.entries if found.source.is_document(p) and p not in found.pages]
    if lost:
        notes.append({"source": site.source, "subject": f"site {site.id}", "reason": "no_address", "detail": f"{count(len(lost), 'written page')} without a route, such as {lost[0]}"})
    if not found.pages:
        notes.append({"source": site.source, "subject": f"site {site.id}", "reason": "no_page", "detail": "no route fits any written page"})
    return notes


def _records(store: Store, pair: Pair) -> tuple[r.Claim, r.Occurrence, r.Selector, r.Binding]:
    base = dict(rev=1, project=store.project)
    source = r.named_id("source", pair.source)
    claim = r.Claim(id=r.make_id("claim", SITE_PAGE, pair.site.id, pair.kind, pair.path), text=pair.text, language="en", extra={"site": pair.site.id, "about": pair.kind}, **base)
    occurrence = r.Occurrence(id=r.make_id("occurrence", SITE_PAGE, pair.site.id, pair.kind, pair.path), claim=f"{claim.id}@1", source=source, path=pair.path, locator=r.Locator(path=pair.path),
                              language=pair.language, method=SITE_PAGE, status="resolved", **base)
    selector = r.Selector(id=r.make_id("selector", SITE_PAGE, pair.site.id, pair.kind, pair.path, pair.place), source=r.named_id("source", pair.site.rendered), form="counterpart", path=pair.place,
                          key=f"site:{pair.site.id}:{pair.kind}", context=(pair.path,), **base)
    return claim, occurrence, selector, r.Binding(id=r.make_id("binding", claim.id, selector.id, QUESTION), claim=claim.id, selector=selector.id, question=QUESTION, method=SITE_PAGE, **base)


def examined(store: Store) -> set[tuple[str, str]]:
    """Files of built sites that the current comparisons read, by source and path."""
    found = set()
    for evidence in proofs(store):
        if isinstance(evidence.observed, Mapping) and "points" in evidence.observed:
            start = f"file:{store.get(evidence.selector).source} "
            found |= {(start[5:-1], k.removeprefix(start)) for k in evidence.dependencies if k.startswith(start)}
    return found


def captured(store: Store, project: Project) -> dict[str, str]:
    """All captures of the written pages. An old text of a site can come from any of them."""
    return {s.source: digest(store.recorded("snapshot", source=r.named_id("source", s.source))) for s in project.sites}


def refresh(store: Store, project: Project, *, actor: str) -> Paired:
    """Keep one statement for each page of a site. Without a change of the pages or the project nothing is written."""
    result = Paired()
    last = _last(store)
    if not project.sites and (last is None or not last.stats.get("pages")):
        return result
    names = dict.fromkeys(x for s in project.sites for x in (s.source, s.rendered))
    basis = {"version": VERSION, "snapshots": {n: v.id if (v := latest_snapshot(store, r.named_id("source", n))) else None for n in names},
             "captured": captured(store, project), "sites": digest([plain(s) for s in project.sites]), "languages": {n: list(source_record(project, s).languages) for s in project.sources if (n := s.id) in names}}
    if last is not None and all(plain(last.stats.get(k)) == v for k, v in basis.items()):
        return Paired(last.stats["pages"], [dict(x) for x in last.stats["notes"]])
    run = store.start_run(OPERATION, digest(basis), owner=actor)
    wanted: list[Pair] = []
    kept: set[str] = set()  # sites that were not captured completely keep what is known
    for site in project.sites:
        found = publication(store, project, site)
        if found is None:
            kept.add(site.id)
            result.notes.append({"source": site.rendered, "subject": f"site {site.id}", "reason": "no_snapshot", "detail": "its pages were not captured"})
            continue
        wanted += _pairs(project, found)
        result.notes += _notes(found)
    known = {o.id: o for o in store.heads("occurrence") if o.method == SITE_PAGE}
    seen: set[str] = set()
    for start in range(0, len(wanted), BATCH):
        with store.change(OPERATION, actor=actor, reason=f"Pages of {', '.join(s.id for s in project.sites)}") as change:
            for pair in wanted[start:start + BATCH]:
                claim, occurrence, selector, binding = _records(store, pair)
                saved = change.save(claim)
                change.save(replace(occurrence, claim=saved.ref))
                if store.find(selector.id) is None:
                    change.save(selector)
                change.save(binding)
                for other in store.referrers(claim.id, kind="binding"):
                    if other.id != binding.id and other.method == SITE_PAGE and other.role != "none":
                        change.save(replace(other, role="none"))
                seen.add(occurrence.id)
    gone = [o for i, o in known.items() if i not in seen and o.state != "removed" and (store.get(o.claim).extra or {}).get("site") not in kept]
    if gone:
        with store.change(OPERATION, actor=actor, reason="Pages that are no longer compared") as change:
            for item in gone:
                change.save(replace(item, state="removed"))
                for binding in store.referrers(r.split_ref(item.claim)[0], kind="binding"):
                    change.save(replace(binding, role="none"))
    result.pages = len(wanted)
    kept_past = {n: store.blobs.put(past(store, n).encode()) for n in dict.fromkeys(r.named_id("source", s.source) for s in project.sites)}
    run.finish("completed", {**basis, "pages": result.pages, "notes": result.notes, "past": kept_past})
    return result


# Report -----------------------------------------------------------------------------------------------------

def _row(pair: Pair, found: Examined) -> dict[str, Any]:
    judgment = judge(found.wire())
    status = {"agrees": "as written", "disagrees": "different", "unknown": "not proven"}[judgment.state]
    return {"site": pair.site.id, "about": pair.kind, "page": f"{pair.source}/{pair.path}", "address": pair.place, "language": pair.language, "status": status, **found.wire()}


def _grouped(rows: Iterable[dict[str, Any]]) -> list[tuple[dict[str, Any], list[str], str]]:
    """Equal defects of several pages stand together, the gravest first. Each comes with the pages and the place on the site where it is seen first."""
    groups: dict[tuple[str, ...], tuple[dict[str, Any], list[str], str]] = {}
    for row in rows:
        for point in row["points"]:
            name = (row["site"], point["cause"]) if point.get("cause") else (row["site"], row["page"], point["kind"], point.get("view", ""), point["text"], point.get("shown", ""))
            entry = groups.setdefault(name, (point, [], row["address"]))
            if row["page"] not in entry[1]:
                entry[1].append(row["page"])
            if SEVERITY.index(point["severity"]) < SEVERITY.index(entry[0]["severity"]):
                groups[name] = (point, entry[1], row["address"])
    return sorted(groups.values(), key=lambda g: (g[0].get("open", False), SEVERITY.index(g[0]["severity"]), -len(g[1]), g[1][0]))


def site(config: Path, names: Iterable[str] = (), *, capture: bool = True, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    """Compare the pages now. Decisions and findings come from `audit` and `watch`."""
    project = load_project(config, state_dir=state_dir)
    names = list(names)
    known = {s.id: s for s in project.sites}
    if not known:
        raise InvalidInput("the project describes no site, add one with [[sites]]")
    if unknown := [n for n in names if n not in known]:
        raise InvalidInput(f"unknown site {unknown[0]}, configured sites are {', '.join(known)}")
    chosen = [s for s in project.sites if not names or s.id in names]
    with open_store(project, readonly=False, clock=clock) as store:
        sources = [s for s in project.sources if any(s.id in (x.source, x.rendered) for x in chosen)]
        reports = take(store, project, sources, actor=actor) if capture else []
        rows, notes = [], []
        for item in chosen:
            found = publication(store, project, item)
            if found is None:
                notes.append({"source": item.rendered, "subject": f"site {item.id}", "reason": "no_snapshot", "detail": "its pages were not captured, run kazproof snapshot"})
                continue
            notes += _notes(found)
            rows += [_row(p, {SHOWN: found.examine, STANDS: found.stray, LISTS: found.index}[p.kind](p.path)) for p in _pairs(project, found)]
            used = {o["omission"] for row in rows for o in row["omitted"]}
            notes += [{"source": item.source, "subject": f"omission {o.id}", "reason": "covers_nothing", "detail": "everything it names is shown or no longer written"} for o in item.omissions if o.id not in used]
    notes = [{"source": x["source"], **g} for x in reports for g in x["gaps"]] + notes
    totals = Counter(x["status"] for x in rows)
    groups = _grouped(rows)
    lines = [", ".join(f"{count(totals[k], 'page')} {k}" for k in ("as written", "different", "not proven") if totals[k]) or "No page was compared."]
    for point, pages, address in groups[:LISTED]:
        more = f" and {count(len(pages) - 1, 'other page')}" if len(pages) > 1 else ""
        lines.append(f"{'open' if point.get('open') else point['severity']}  {pages[0]}{':' + str(point['line']) if point.get('line') else ''}{more}")
        lines.append(f"    {point['told']}{f' ({address}:{line})' if (line := point.get('shown_line')) and not point.get('view') else ''}")
    left_out = Counter(o["omission"] for row in rows for o in row["omitted"])
    reasons = {o.id: o.reason for s in chosen for o in s.omissions}
    lines += [f"left out on purpose: {count(n, 'passage')}, {name}. {reasons[name]}" for name, n in sorted(left_out.items())]
    lines += [f"Incomplete: {g['source']} {g['subject']} ({g['reason']}) {g['detail']}".rstrip() for g in notes[:10]]
    hidden = max(0, len(groups) - LISTED)
    if hidden:
        lines.append(f"{hidden} more differences in --json")
    partial = completeness(reports) != "complete" or bool(totals["not proven"]) or any(n["reason"] in ("no_snapshot", "no_address", "no_page") for n in notes)
    return Outcome("site", {"totals": dict(totals), "pages": rows, "differences": len(groups)}, lines, "findings" if totals["different"] else "ok", completeness="partial" if partial else "complete",
                   revisions={x["source"]: x["revision"] for x in reports if x["revision"]}, diagnostics=notes, suppressed=hidden)
