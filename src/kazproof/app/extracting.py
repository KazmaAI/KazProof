"""Read whole pages into statements and keep them current. What a person recorded or decided is never overwritten."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ..compare.documents import Page, endings
from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import digest, plain
from ..evidence.links import DERIVED, PAIRED, linked
from ..evidence.stated import METHOD, NEEDS_EVIDENCE, VERSION, Glossary, Stated, align, coverage, merged, other_script, read_page
from ..evidence.view import Unreadable, View
from ..extract.text import text_digest
from ..project import Project, Source, load_project
from ..sources.files import language_of
from ..sources.manifest import UNKNOWN
from ..storage.store import Change, Clock, Store, system_clock
from .capture import current_view, pick, source_record
from .following import by_page, followed
from .outcome import Outcome, count
from .workspace import open_store

PAGES = 100  # pages in one event, so an interrupted run repeats little
NAMES = {"checkable": "to check", "procedure": "steps", "narrative": "without a claim", "example": "examples", "unclassified": "not classified"}
METHOD_COVERAGE = "extraction"
ROLES = ("publication", "translation", "obligation")  # of sources that consist of pages


@dataclass
class Refresh:
    """What reading the changed pages of the sources did."""

    pages: Counter[str] = field(default_factory=Counter)
    work: Counter[str] = field(default_factory=Counter)
    gaps: list[dict[str, str]] = field(default_factory=list)
    touched: set[str] = field(default_factory=set)  # occurrences


def standing_of(state: str, ends: str | None) -> dict[str, Any]:
    """State of the statements on a page that a later edition replaces at a time, or already has if `ends` is empty."""
    return {"state": "archived" if ends == "" and state == "current" else state, "ended": ends or None}


def _editions(store: Store, source: str, actor: str, report: Refresh) -> None:
    """A new edition ends the one before, although that page did not change."""
    pages = [c for c in store.referrers(source, kind="coverage") if c.method == METHOD_COVERAGE and c.status in ("checked", "partial")]
    scope = lambda c: c.extra.get("scope") or {}  # noqa: E731
    ends = endings(Page(c.path, c.extra.get("document"), scope(c).get("effective_from"), c.extra.get("edition", ""), c.extra.get("supersedes"),
                        c.extra.get("state") == "draft") for c in pages)
    changed = [c for c in pages if c.extra.get("ends") != ends.get(c.path)]
    if not changed:
        return
    with store.change("extract", actor=actor, reason=f"Editions of {source.partition(':')[2]}") as change:
        for page in changed:
            new = ends.get(page.path)
            change.save(replace(page, extra={**{k: v for k, v in page.extra.items() if k != "ends"}, **({"ends": new} if new is not None else {})}))
            for ident in store.lookup("path", f"{source} {page.path}", kind="occurrence"):
                item = store.get(ident)
                if item.method == METHOD and item.state != "removed":
                    change.save(replace(item, **standing_of(page.extra.get("state", "current"), new)))
                    report.touched.add(ident)
            report.work["replaced by a later edition" if new is not None else "current again"] += 1


def extracted(store: Store) -> list[str]:
    """Sources whose pages were read before. They stay current from then on."""
    return store.distinct("coverage", "source", method=METHOD_COVERAGE)


def _needed(store: Store, item: r.Occurrence) -> bool:
    """Whether a person has to see that the statement is gone. A rule links evidence again, so only its open finding counts."""
    links = linked(store, r.split_ref(item.claim)[0])
    return any(b.method != DERIVED for b in links) or bool(links) and any(
        f.status not in ("closed", "withdrawn", "accepted", "awaiting_verification")
        for d in store.referrers(item.id, kind="decision", role="occurrence") for f in store.referrers(d.id, kind="finding"))


class PageWriter:
    def __init__(self, store: Store, change: Change, view: View, path: str, report: Refresh, recorded: Iterable[r.Occurrence] = ()):
        """`recorded` are statements that a person or an import recorded, where they stand on this page now."""
        self.store, self.change, self.view, self.path, self.report, self.recorded = store, change, view, path, report, list(recorded)

    def extracted(self, former: str) -> list[r.Occurrence]:
        """Statements that were read from this page before. `former` is its path before it was renamed."""
        found: dict[str, r.Occurrence] = {}
        for path in dict.fromkeys((self.path, former)):
            for name, value in (("path", f"{self.view.source} {path}"), ("place", path)):
                for ident in self.store.lookup(name, value, kind="occurrence"):
                    item = self.store.get(ident)
                    if item.source == self.view.source and item.method == METHOD and item.state != "removed" and (item.locator.path or item.path) in (self.path, former):
                        found[ident] = item
        return list(found.values())

    def _same_place(self, item: Stated, wholes: dict[str, tuple[int, int, str]]) -> bool:
        """A person or an import already recorded this statement at this place."""
        text = self.view.document(self.path).text
        spans = [(text.byte_of(item.statement.start), text.byte_of(item.statement.end), text_digest(item.statement.text))]
        if item.claim.parent in wholes:
            spans.append(wholes[item.claim.parent])
        def same(known: r.Occurrence, start: int, end: int, said: str) -> bool:
            low, high = known.locator.start_byte, known.locator.end_byte
            common = min(high, end) - max(low, start)
            return common > 0 and (known.quote_digest == said or common >= 0.9 * (max(high, end) - min(low, start)))  # A quote can include the markup.
        return any(same(o, *span) for o in self.recorded if _found(o) for span in spans)

    def remove(self, items: Iterable[r.Occurrence]) -> None:
        for item in items:
            if _needed(self.store, item):
                continue  # The observer reports its loss and asks a person.
            self.change.save(replace(item, state="removed"))
            self.report.work["removed"] += 1

    def _inherit(self, old: r.Claim, new: r.Claim, same_text: bool) -> r.Claim:
        """A revised statement keeps its evidence. Whether that still supports it is decided again."""
        for binding in linked(self.store, old.id):
            rule = binding.method == DERIVED  # A rule links the new wording on its own.
            self.change.save(replace(binding, role="none" if rule else binding.role, id=r.make_id("binding", new.id, binding.selector, binding.question), rev=1, claim=new.id))
        known = {x.source for x in new.lineage}
        extra = dict(new.extra or {})
        if same_text and old.extra:
            extra |= {k: old.extra[k] for k in ("classified_by", "classified_as") if k in old.extra}
        if old.extra:
            extra |= {k: old.extra[k] for k in ("severity", "impact") if k in old.extra}
        lineage = new.lineage if any(x.partition("@")[0] == old.id for x in known) else (*new.lineage, r.Lineage("revised", old.ref))
        return replace(new, lineage=lineage[-20:], extra=extra or None, disposition=old.disposition if "classified_by" in extra else new.disposition)

    def write(self, glossary: Glossary, language: str, key: str, former: str, *, assumed: bool = False) -> None:
        """`assumed` is a language that the page only has because it is the first one of the project."""
        cover = self.store.find(r.make_id("coverage", METHOD_COVERAGE, self.view.source, former))
        ends = cover.extra.get("ends") if cover else None
        store, change, path = self.store, self.change, self.path
        document = self.view.document(path)
        page = read_page(document, language, glossary, store.project)
        mine = self.extracted(former)
        claims = {o.id: store.get(o.claim) for o in mine}
        matched = align([(o, claims[o.id]) for o in mine], page.items, text_digest)
        spans = {}
        by_start = {id(s): s for s in page.reading.statements}
        for whole in page.wholes:
            change.save(merged(store.find(whole.id), whole))
        for statement in by_start.values():
            if statement.parts:
                spans[(statement.start, statement.end)] = text_digest(statement.text)
        wholes = {}
        for item in page.items:
            if item.claim.parent and item.claim.parent not in wholes:
                start, end = next((a, b) for a, b in spans if a <= item.statement.start and item.statement.end <= b)
                wholes[item.claim.parent] = (document.text.byte_of(start), document.text.byte_of(end), spans[start, end])
        used, numbers = {o.id for o in matched.values()}, Counter()
        kept = set(used)
        for index, item in enumerate(page.items):
            old = matched.get(index)
            if (old is None or not _needed(store, old)) and self._same_place(item, wholes):
                self.report.work["recorded"] += 1
                kept.discard(old.id if old else "")
                continue
            claim, said = merged(store.find(item.claim.id), item.claim), text_digest(item.statement.text)
            if old is not None and claims[old.id].id != claim.id:
                claim = self._inherit(claims[old.id], claim, old.quote_digest == said)
                self.report.work["revised" if old.quote_digest != said else "context"] += 1
            claim = change.save(claim)
            place = dict(claim=claim.ref, path=path, language=item.statement.language, status="resolved", quote_digest=said, page=None, **standing_of(page.info.state, ends), edition=page.info.edition,
                         locator=self.view.locate(path, item.statement.start, item.statement.end, heading=claim.context[:item.statement.headings]))
            if old is not None:
                moved = replace(old, **place)
                if moved != old:
                    change.save(replace(moved, snapshot=self.view.snapshot))
                    self.report.touched.add(old.id)
                continue
            while True:
                numbers[claim.id] += 1
                ident = r.make_id("occurrence", METHOD, self.view.source, path, claim.id, numbers[claim.id])
                known = store.find(ident)
                if ident not in used and (known is None or known.state == "removed"):
                    break
            used.add(ident)
            change.save(r.Occurrence(id=ident, rev=1, project=store.project, source=self.view.source, method=METHOD,
                                     snapshot=self.view.snapshot, **place))
            self.report.work["new"] += 1
            self.report.touched.add(ident)
        self.remove(o for o in mine if o.id not in kept)
        counts, left_out, unread = coverage(page.reading, document)
        if assumed and (reason := other_script(page.reading, language)):
            unread = (r.Gap(subject="page", reason="language", detail=reason), *unread)
        self.cover(language, key, "partial" if unread else "checked", counts, left_out, unread, document=page.info.document, supersedes=page.info.supersedes,
                   edition=page.info.edition, state=page.info.state, scope=plain(page.info.scope), ends=ends)

    def cover(self, language: str | None, key: str, status: str, counts: Any = None, left_out: Any = (), unread: Any = (), **extra: Any) -> None:
        entry = self.view.entries[self.path]
        self.change.save(r.Coverage(
            id=r.make_id("coverage", METHOD_COVERAGE, self.view.source, self.path), rev=1, project=self.store.project, source=self.view.source, path=self.path,
            method=METHOD_COVERAGE, status=status, language=language, completed=("statements",) if status == "checked" else (), excluded=left_out, inaccessible=unread,
            snapshot=self.view.snapshot, extra={"key": key, "blob": entry.content, "counts": counts or {}, **{k: v for k, v in extra.items() if v or k == "ends" and v is not None}}))
        self.report.gaps += _told(self.view.source, self.path, unread)


def _told(source: str, path: str, unread: Iterable[r.Gap]) -> list[dict[str, Any]]:
    return [{"source": source.partition(":")[2], "subject": f"{path} {g.subject}", "reason": g.reason, "detail": g.detail} for g in unread]


def unread(store: Store, done: Refresh, sources: Iterable[str]) -> list[dict[str, Any]]:
    """Everything on the pages of these sources that is not read now. `done` tells only what is new, and whoever asks again must not hear less."""
    pages = [p for s in sources for p in sorted(store.referrers(s, kind="coverage"), key=lambda p: p.path) if p.method == METHOD_COVERAGE]
    return [*(g for g in done.gaps if g["subject"] == "*"), *(g for p in pages for g in _told(p.source, p.path, p.inaccessible))]


def bare(store: Store, sources: Iterable[str]) -> list[dict[str, str]]:
    """Captured sources without a single page, as gaps."""
    return [{"source": s.partition(":")[2], "subject": "*", "reason": "no_page", "detail": "it holds no page"} for s in sources
            if (view := current_view(store, s)) is not None and not any(view.is_document(p) or view.is_foreign(p) for p in view.entries)]


def unknown_files(store: Store, sources: Iterable[str]) -> list[dict[str, str]]:
    """Files that may be documents. Their names do not tell, so nobody looked at them."""
    views = ((s, current_view(store, s)) for s in sources)
    return [{"source": s.partition(":")[2], "path": p} for s, view in views if view is not None for p in view.entries if view.media_type(p) == UNKNOWN]


def _found(item: r.Occurrence) -> bool:
    return item.status == "resolved" and item.locator.start_byte is not None


def _assumed(source: Source | None, path: str) -> bool:
    return source is not None and not language_of(source, path, "")


def _pages(store: Store, view: View, version: list[Any], recorded: Mapping[str, list[r.Occurrence]], source: Source | None = None) -> tuple[list[tuple[str, str, str]], list[r.Coverage], int]:
    """Pages to read as path, former path and key, records of pages that are gone, and the number of unchanged pages.

    A page is also read again if a person recorded a statement on it or took one back.
    """
    known = {c.path: c for c in store.referrers(view.source, kind="coverage") if c.method == METHOD_COVERAGE and c.status != "not_inspected"}
    pages = {p: e for p, e in view.entries.items() if view.is_document(p) or view.is_foreign(p)}
    gone = {p: c for p, c in known.items() if p not in pages and not view.hidden(p) and not (p in view.entries and view.entries[p].blob is None)}
    fresh = [p for p in pages if p not in known]
    by_blob = Counter(c.extra["blob"] for c in gone.values())
    renamed = {}
    for path in fresh:
        blob = pages[path].content
        if by_blob[blob] == 1 and sum(pages[p].content == blob for p in fresh) == 1:
            renamed[path] = next(p for p, c in gone.items() if c.extra["blob"] == blob)
    work, same = [], 0
    for path, entry in pages.items():
        places = sorted({(o.locator.start_byte, o.locator.end_byte, o.quote_digest or "") for o in recorded.get(path, ()) if _found(o)})
        key = digest([entry.content, entry.language, entry.status, *version, *([[list(p) for p in places]] if places else []), *(["assumed"] if _assumed(source, path) else [])])
        if path in known and known[path].extra["key"] == key:
            same += 1
        else:
            work.append((path, renamed.get(path, path), key))
    return work, [c for p, c in gone.items() if p not in renamed.values()] + [gone[p] for p in renamed.values()], same


def refresh(store: Store, project: Project, sources: Iterable[str], *, actor: str) -> Refresh:
    """Read new and changed pages of these sources, given as record IDs. A repeated call without a change writes nothing."""
    glossary, report = Glossary(project.terms), Refresh()
    version = [VERSION, glossary.wire]
    for source in sources:
        view = current_view(store, source)
        if view is None:
            report.gaps.append({"source": source.partition(":")[2], "subject": "*", "reason": "no_snapshot", "detail": "run kazproof snapshot first"})
            continue
        configured = next((s for s in project.sources if s.id == source.partition(":")[2]), None)
        others = store.placed(source, METHOD, *PAIRED)
        recorded = by_page(others)
        work, gone, same = _pages(store, view, version, recorded, configured)
        if others and (work or gone):
            recorded = by_page(followed(store, others))
            work, gone, same = _pages(store, view, version, recorded, configured)
        if same:
            report.pages["unchanged"] += same
        for start in range(0, max(len(work), 1), PAGES):
            batch = work[start:start + PAGES]
            last = start + PAGES >= len(work)
            if not batch and not gone:
                break
            with store.change("extract", actor=actor, reason=f"Read {len(batch)} pages of {source.partition(':')[2]}") as change:
                for path, former, key in batch:
                    writer = PageWriter(store, change, view, path, report, recorded.get(path, ()))
                    language = view.entries[path].language or project.languages[0]
                    try:
                        view.document(path)
                    except Unreadable as error:
                        writer.cover(language, key, "inaccessible", unread=(r.Gap(subject="page", reason="unreadable", detail=str(error)),))
                        report.pages["unreadable"] += 1
                        continue
                    writer.write(glossary, language, key, former, assumed=_assumed(configured, path))
                    report.pages["read"] += 1
                if last:
                    for page in gone:
                        writer = PageWriter(store, change, view, page.path, report)
                        writer.remove(writer.extracted(page.path))
                        change.save(replace(page, status="not_inspected", completed=(), excluded=(), inaccessible=(), extra={**page.extra, "key": "gone", "counts": {}}))
                        report.pages["gone"] += 1
        _editions(store, source, actor, report)
    return report


def totals(store: Store, sources: Iterable[str]) -> dict[str, Any]:
    """Statements by disposition on the pages as they are now."""
    result: dict[str, Any] = {}
    exempt = {k: set(store.lookup("disposition", k, kind="claim")) for k in NAMES}
    for source in sources:
        counts: Counter[str] = Counter()
        for item in store.referrers(source, kind="occurrence", role="source"):
            if item.state != "removed" and item.method not in PAIRED:
                ident = r.split_ref(item.claim)[0]
                counts[next(k for k, members in exempt.items() if ident in members)] += 1
        result[source.partition(":")[2]] = dict(sorted(counts.items()))
    return result


def extract(config: Path, names: Iterable[str] = (), *, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    names = list(names)
    chosen = pick(project, names)
    if not names:
        chosen = [s for s in chosen if s.role in ROLES]
        if not chosen:
            raise InvalidInput("no source has the role publication, translation or obligation, name one with --source")
    with open_store(project, readonly=False, clock=clock) as store:
        with store.change("sources", actor=actor, reason="Configured sources") as change:
            for source in chosen:
                change.save(source_record(project, source))
        idents = [r.named_id("source", s.id) for s in chosen]
        done = refresh(store, project, idents, actor=actor)
        state, gaps, unknown, empty = totals(store, idents), unread(store, done, idents), unknown_files(store, idents), bare(store, idents)
    if len(empty) == len(idents):  # Nothing was looked at, which must not seem to be all right.
        gaps += empty
    told = {g["source"]: g["detail"] for g in (*gaps, *empty) if g["subject"] == "*"}
    work = dict(sorted(done.work.items()))
    lines = [", ".join(f"{count(n, 'page')} {k}" for k, n in sorted(done.pages.items())) or ("No page was found." if len(told) < len(chosen) or empty else "Nothing was captured yet, run kazproof snapshot first.")]
    for name, counts in state.items():
        lines.append(f"{name}  " + (told[name] if name in told else count(sum(counts.values()), "statement") + (": " if counts else "") + ", ".join(f"{counts[k]} {NAMES[k]}" for k in NAMES if counts.get(k))))
    if work:
        lines.append("Since the last reading: " + ", ".join(f"{n} {'with a changed context' if k == 'context' else 'recorded by hand' if k == 'recorded' else k}" for k, n in work.items()))
    lines += [f"  not read: {g['source']} {g['subject']} ({g['reason']}) {g['detail']}".rstrip() for g in gaps[:20] if g["subject"] != "*"]
    if unknown:
        more = f" and {len(unknown) - 5} more" if len(unknown) > 5 else ""
        lines.append("Not looked at, because nobody knows their format: " + ", ".join(f"{x['source']} {x['path']}" for x in unknown[:5]) + more)
    return Outcome("extract", {"pages": dict(done.pages), "changes": work, "statements": state, "gaps": gaps, "unknown": unknown}, lines,
                   completeness="partial" if gaps else "complete", diagnostics=gaps, suppressed=max(0, len(gaps) - 20))


def statements(config: Path, *, source: str | None = None, path: str | None = None, disposition: str | None = None, state_dir: Path | None = None) -> Outcome:
    """Everything recorded on the pages, in reading order."""
    project = load_project(config, state_dir=state_dir)
    rows = []
    with open_store(project) as store:
        for item in pick(project, [source] if source else []):
            for occurrence in store.referrers(r.named_id("source", item.id), kind="occurrence", role="source"):
                place = occurrence.locator.path or occurrence.path
                if occurrence.state == "removed" or occurrence.method in PAIRED or path not in (None, place):
                    continue
                claim = store.get(occurrence.claim)
                if disposition not in (None, claim.disposition):
                    continue
                rows.append({"source": item.id, "path": place, "line": occurrence.locator.line, "at": occurrence.locator.inside, "byte": occurrence.locator.start_byte, "occurrence": occurrence.id,
                             "claim": claim.id, "text": claim.text, "disposition": claim.disposition, "why": (claim.extra or {}).get("why", ""),
                             "context": list(claim.context), "scope": plain(claim.scope), "predicate": plain(claim.predicate), "modality": claim.modality,
                             "polarity": claim.polarity, "quantifier": claim.quantifier, "conditions": list(claim.conditions), "exceptions": list(claim.exceptions),
                             "parent": claim.parent, "order": claim.order, "status": occurrence.status, "state": occurrence.state, "method": occurrence.method,
                             "evidence": len(linked(store, claim.id))})
    rows.sort(key=lambda x: (x["source"], x["path"], x["byte"] if x["byte"] is not None else -1, x["occurrence"]))
    lines, page = [count(len(rows), "statement")], None
    for row in rows:
        if page != (row["source"], row["path"]):
            page = (row["source"], row["path"])
            lines += ["", f"{row['source']}/{row['path']}"]
        lines.append(f"  {row['line'] or row['at'] or '-'}  {row['disposition']}  {row['text'][:160]}")
        lines.append(f"      {row['claim']}  {count(row['evidence'], 'piece') + ' of evidence' if row['evidence'] else 'no evidence' if row['disposition'] in NEEDS_EVIDENCE else row['why']}")
    return Outcome("statements", {"statements": rows}, lines)
