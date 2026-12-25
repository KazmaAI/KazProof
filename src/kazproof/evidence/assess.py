"""Bring occurrences, evidence and decisions up to date with the newest snapshots. Reads the store, writes nothing."""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import cached_property
from typing import Any

from ..compare import figures, usage, values
from ..compare.documents import VERSION as COMPARISON
from ..compare.documents import relate
from ..compare.matching import SURE
from ..domain import records as r
from ..domain.errors import IntegrityError, InvalidInput, NotFound
from ..domain.scope import Scope
from ..domain.wire import digest, plain, utc_text
from ..extract import documents
from ..extract.text import text_digest
from ..extract.transcript import CERTAIN
from ..storage.store import Store
from . import comparisons, interface, judged
from .authority import VERSION as AUTHORITY
from .authority import Authority, Candidate, Ruling, scope_key, statement_time, weigh
from .held import OTHER, PROGRAM, UPDATED, Held, Row, Seen, surroundings, words
from .links import PAIRED, WITHDRAWN
from .past import Past, past_of
from .points import ANSWERS, Comparison, judge, news, points_of, said_of
from .points import key as mark
from .resolve import Prior, Resolution, cut, quotes, resolve, wording
from .stated import VERSION as STATED
from .stated import Glossary, passage_of
from .unchanged import Unchanged
from .view import Unreadable, View

ENGINE = f"assess-4.{AUTHORITY}.{STATED}.{values.VERSION}.{COMPARISON}.{documents.VERSION}.{figures.VERSION}.{usage.VERSION}.{interface.VERSION}.{comparisons.VERSION}"
OBSERVED_LIMIT = 20_000
PLACE = ("source", "form", "path", "key", "lines", "quote", "at", "context", "statement")  # what a selector says about where its evidence is
SEVERITIES = r.SEVERITIES


@dataclass
class Assessment:
    """The state of one question about one occurrence. `state` tells what this pass learned."""

    occurrence: r.Occurrence
    claim: r.Claim
    question: str
    decision: r.Decision | None
    state: str  # fresh, new, revised, stale or gone
    reasons: tuple[str, ...] = ()
    records: list[r.Record] = field(default_factory=list)
    ruling: Ruling | None = None
    key: str = ""  # for a decision by rules
    read: str = ""  # for an answer by somebody who read the statement and its evidence. The version of kazproof is no part of it
    unchanged: Callable[[str | None], bool] = lambda key: False  # whether the decision with this key rested on the same words, rules and dates
    says: Callable[[str, str], bool] = lambda ident, content: False  # whether a piece of evidence that had this content still says the same
    reread: Callable[[int], bool] = lambda event: False  # whether another version of kazproof looked at the event with this number, and nobody changed a file of the evidence since


def doubtful(occurrence: r.Occurrence, records: Iterable[r.Evidence], decisive: Collection[str]) -> list[str]:
    """What was recognized in a picture so badly that no rule may decide with it."""
    bad = lambda at: at is not None and at.confidence is not None and at.confidence < CERTAIN  # noqa: E731
    return [*(["the statement"] if bad(occurrence.locator) else []), *(["the evidence"] if any(bad(e.locator) and e.ref in decisive for e in records) else [])]


def decision_id(occurrence: str, question: str) -> str:
    return r.make_id("decision", occurrence, question)


def spoken(records: Iterable[r.Evidence], people: Mapping[str, Any]) -> tuple[dict[str, Any], tuple[Any, ...]]:
    """What people said about single differences of two pages, for the decision, and what of it stands in its key. A difference that is gone needs no answer, and another one has none."""
    there = {mark(p)[:16] for e in records if isinstance(e.observed, Mapping) and "points" in e.observed for p in points_of(e.observed)} if people else set()
    held = {k: plain(v) for k, v in people.items() if k in there}
    return ({ANSWERS: held}, (["said", *sorted((k, v["verdict"]) for k, v in held.items())],)) if held else ({}, ())


def answer(store: Store, ident: str) -> r.Decision:
    """The decision that counts now. A verdict of an earlier audit is replaced as soon as its statement was evaluated here."""
    decision = store.get(ident)
    newer = store.find(decision_id(r.split_ref(decision.occurrence)[0], decision.question))
    return newer if newer is not None and newer.supersedes and r.split_ref(newer.supersedes)[0] == decision.id else decision


APART = "apart"  # in `extra` of a withdrawn decision, that the page is still there and only its comparison is gone


class Assessor:
    def __init__(self, store: Store, sources: Iterable[r.SourceRecord], rules: Iterable[Any], moment: str, *,
                 current: Callable[[str], View | None], older: Callable[[str], View], reuse: bool = False, looked: Mapping[str, str] | None = None, since: int = 0, max_age: int | None = None,
                 pairs: Iterable[comparisons.Spec] = (), past: Callable[[str], Past] | None = None, judge: bool = True, compared: Callable[[], Mapping[str, Any]] | None = None, runs: Iterable[Mapping[str, Any]] | None = None):
        """`max_age` ends recorded runs after that many days. `looked` names the snapshot of each source that the last evaluation of the whole workspace used,
        and `since` the event with the newest statement that it knew. Without `judge`, what an AI decided stays in the history and does not count. `compared` tells for each comparison of whole pages which record holds its answer, and what stood in the files then.
        `runs` are the evaluations that earlier answers rest on, if the store does not know them."""
        self.judge = judge
        self.store, self.moment, self.reuse, self.max_age = store, moment, reuse, max_age
        self.authority = Authority(tuple(rules))
        self.sources = {s.id: s for s in store.heads("source")} | {s.id: s for s in sources}
        self._current, self._older = current, older
        self._views: dict[str, View | None] = {}
        self._old: OrderedDict[str, View] = OrderedDict()
        self._evidence: dict[str, tuple[r.Selector, r.Evidence | None, str]] = {}
        self._stated: dict[str, tuple[r.Occurrence, r.Claim]] = {}
        self.pairs = {(comparisons.method(x), x.id): x for x in pairs}
        self._comparisons: dict[tuple[str, str], Comparison] = {}
        self._read_past, self._pasts = past or (lambda source: past_of(store, source)), {}
        self._last_compared, self._marks = compared, {}
        self.compared: dict[str, list[str]] = {}  # what `compared` can tell the next evaluation
        self._looked, self._order, self._since = dict(looked or {}), {}, since
        self.said: dict[str, Mapping[str, Any]] = {}  # by decision, what a person is about to say about single differences of two pages
        self.lost: set[str] = set()  # earlier snapshots that cannot be read any more
        self.now = utc_text(store.clock())
        self.held = Held(store, ENGINE, moment, self.view, self.old_view, self._then, self._differences, runs)
        self._sources: OrderedDict[int, dict[str, r.SourceRecord]] = OrderedDict()
        self.confirmed: frozenset[tuple[str, str]] = frozenset()  # source and revision name that the current view was taken at

    # Inputs ---------------------------------------------------------------------------------

    def view(self, source: str) -> View | None:
        if source not in self._views:
            self._views[source] = self._current(source)
        return self._views[source]

    def old_view(self, snapshot: str) -> View:
        for view in self._views.values():
            if view is not None and view.snapshot == snapshot:
                return view
        if snapshot not in self._old:
            self._old[snapshot] = self._older(snapshot)
            if len(self._old) > 16:
                self._old.popitem(last=False)
        self._old.move_to_end(snapshot)
        return self._old[snapshot]

    def follow(self, selector: r.Selector, record: r.Evidence | r.Occurrence, content: str | None, page: str | None = None, *, lost: bool = False) -> Prior | None:
        """The last known place, brought forward to the newest snapshot before the current one.

        A place keeps the snapshot in which it was found, although its file changes elsewhere. A later rename or move
        can only be recognized against the newest bytes. Captures that no evaluation has used yet are followed one by one.
        A place that was `lost` was not confirmed in the last evaluated one, so equal words at its old position are no sign there.
        """
        if record.locator is None or record.snapshot is None:
            return None
        try:
            prior = Prior(self.old_view(record.snapshot), record.locator, content, page=page)
            prior.view.data(prior.locator.path)
        except (NotFound, IntegrityError):
            self.lost.add(record.snapshot)
            return None
        if selector.source not in self._order:
            self._order[selector.source] = {s: n for n, s in enumerate(self.store.recorded("snapshot", source=selector.source))}
        order, base = self._order[selector.source], self._looked.get(selector.source)
        found, now = order[record.snapshot], order[self.view(selector.source).snapshot]
        looked = order.get(base, -1)
        for snapshot in [s for s, n in order.items() if n > found and n >= looked and (n < now or n == looked == now)]:
            try:
                prior = self._step(selector, prior, self.old_view(snapshot), kept=snapshot == base and not lost)
            except (NotFound, IntegrityError):
                self.lost.add(snapshot)
        return prior

    @staticmethod
    def _step(selector: r.Selector, prior: Prior, view: View, *, kept: bool) -> Prior:
        """`kept` says that the record was confirmed unchanged in this snapshot, so equal bytes at its place are that place."""
        path, start, end = prior.locator.path, prior.locator.start_byte, prior.locator.end_byte
        before, after = prior.view.entries.get(path), view.entries.get(path)
        if before and after and after.blob:
            if before.content == after.content or kept and start is not None and prior.view.body(path)[start:end] == view.body(path)[start:end]:
                return Prior(view, prior.locator, prior.content)
        found = resolve(selector, view, prior)
        if found.found and found.locator and found.locator.path:
            return Prior(view, found.locator, found.content)
        return replace(prior, latest=view, page=found.page)

    def _next(self, record: r.Record, *, ignore: tuple[str, ...] = ()) -> tuple[Any, bool]:
        """Give the record its revision. Returns the stored one when only ignored fields differ."""
        prior = self.store.find(record.id)
        if prior is not None:
            same = replace(record, rev=prior.rev, **{k: getattr(prior, k) for k in ignore})
            if same == prior:
                return prior, False
        return replace(record, rev=prior.rev + 1 if prior else 1), True

    # Evidence -------------------------------------------------------------------------------

    def _redefined(self, selector: r.Selector, prior: r.Evidence) -> bool:
        """Whether somebody named another place since the evidence was read. The former place is no hint then."""
        known = max(self._since, self.store.order(prior.ref))
        if self.store.order(selector.ref) <= known:
            return False
        before = next((s for s in reversed(self.store.history(selector.id)) if self.store.order(s.ref) <= known), None)
        return before is not None and any(getattr(before, n) != getattr(selector, n) for n in PLACE)

    def _named(self, name: str, selector: r.Selector, now: View) -> r.Evidence | None:
        """What a person meant who named a place by its position, before any evaluation looked at it. The document can have changed since, and other words can stand there now."""
        if selector.origin is not None or selector.form != "lines" and selector.at is None:
            return None  # A file with evidence tells where it stands now.
        moment = self.store.order(selector.ref)
        then = next((s for s, n in reversed(self.store.captures(selector.source)) if n <= moment), None)
        if then is None or then == now.snapshot:
            return None
        try:
            view = self.old_view(then)
            found = resolve(selector, view)
        except (NotFound, IntegrityError):
            self.lost.add(then)
            return None
        return self._record(name, selector, view, found) if found.locator is not None else None

    @staticmethod
    def _unchanged(selector: r.Selector, prior: Prior, view: View) -> bool:
        path = prior.locator.path
        old, new = prior.view.entries.get(path), view.entries.get(path)
        return (selector.form not in ("inventory", "absence", *PROGRAM) and old is not None and new is not None and old.content == new.content
                and old.status == new.status and (selector.path in prior.view.entries) == (selector.path in view.entries))

    def evidence(self, ident: str) -> tuple[r.Selector, r.Evidence | None, str]:
        """The selector, its evidence now, and why there is none if a source was never captured."""
        if ident in self._evidence:
            return self._evidence[ident]
        selector = self.store.get(ident)
        view = self.view(selector.source)
        if view is None:
            result = selector, None, "the source has no snapshot"
        elif selector.form == "statement":
            result = selector, self._next(self._statement(ident, selector, view), ignore=("snapshot",))[0], ""
        elif selector.form == "counterpart":
            result = selector, *self._counterpart(ident, selector, view)
        else:
            name = r.make_id("evidence", ident)
            prior_record = self.store.find(name)
            if prior_record is not None and self._redefined(selector, prior_record):
                self._evidence[ident] = selector, self._next(self._record(name, selector, view, resolve(selector, view)), ignore=("snapshot",))[0], ""
                return self._evidence[ident]
            located = prior_record
            if prior_record is not None and prior_record.locator is None:
                located = next((e for e in reversed(self.store.history(name)) if e.locator is not None), None)
            located = located or self._named(name, selector, view)
            follows = located and located.locator.path and selector.form not in PROGRAM
            prior = self.follow(selector, located, located.content_digest, prior_record.page if prior_record else None, lost=located is not prior_record) if follows else None
            if self.reuse and prior is not None and located is prior_record and prior.locator is located.locator and self._unchanged(selector, prior, view):
                result = selector, prior_record, ""
            else:
                record = self._record(name, selector, view, resolve(selector, view, prior))
                same_files = prior_record is not None and record.dependencies.keys() == prior_record.dependencies.keys() and selector.form in PROGRAM
                record, _ = self._next(record, ignore=("snapshot", "dependencies") if same_files else ("snapshot",))
                result = selector, record, ""
        self._evidence[ident] = result
        return result

    def _past(self, source: str) -> Past:
        if source not in self._pasts:
            self._pasts[source] = self._read_past(source)
        return self._pasts[source]

    @cached_property
    def _known(self) -> Mapping[str, Any]:
        return self._last_compared() if self._last_compared else {}

    def _mark(self, method: str, name: str, selector: r.Selector, reads: Iterable[str]) -> str:
        """Everything that decides how these two pages differ, in one word."""
        if (method, name) not in self._marks:
            self._marks[method, name] = Unchanged(self.pairs[method, name], ENGINE, self.view, lambda source: self.sources[source].languages, self._past)
        return self._marks[method, name].mark(selector.key.split(":")[2], selector.context[0], selector.path, reads)

    def comparison(self, method: str, name: str) -> Comparison | None:
        """A configured site or translation with the newest captures of both sides."""
        if (method, name) not in self._comparisons:
            spec = self.pairs.get((method, name))
            found = comparisons.build(spec, self.view, lambda source: self.sources[source].languages, self._past) if spec else None
            if found is None:
                return None
            self._comparisons[method, name] = found
        return self._comparisons[method, name]

    def _counterpart(self, ident: str, selector: r.Selector, view: View) -> tuple[r.Evidence | None, str]:
        """What readers get instead of a written page. Every file that decides it is a dependency."""
        method, name, kind = selector.key.split(":")
        comparison = self.comparison(method, name)
        if comparison is None:
            return None, f"the pages of the {method} {name} have no snapshot" if (method, name) in self.pairs else f"the project no longer describes the {method} {name}"
        absent, prior = digest(None), self.store.find(r.make_id("evidence", ident))
        if prior is not None and self._known.get(ident) == [prior.ref, self._mark(method, name, selector, prior.dependencies)]:
            self.compared[ident] = self._known[ident]
            return prior, ""  # The same files under the same rules can only give the same answer.
        found = comparison.check(kind, selector.context[0])
        if prior is not None and isinstance(prior.observed, Mapping):
            found.recall(points_of(prior.observed))
        record = r.Evidence(id=r.make_id("evidence", ident), rev=1, project=self.store.project, selector=selector.id, snapshot=view.snapshot, status="resolved",
                            locator=r.Locator(path=selector.path), content_digest=found.content(), dependencies={k: v or absent for k, v in sorted(found.reads.items())}, observed=found.wire(),
                            excerpt=f"{found.found} of {found.written} passages have a counterpart" if found.written else "", limitations=tuple(found.notes))
        same = prior is not None and prior.dependencies.keys() == record.dependencies.keys()
        record = self._next(record, ignore=("snapshot", "dependencies") if same else ("snapshot",))[0]
        self.compared[ident] = [record.ref, self._mark(method, name, selector, found.reads)]
        return record, ""

    def _governing(self, selector: r.Selector) -> tuple[r.Occurrence, r.Claim]:
        """The statement that a selector names, at its newest place."""
        if selector.statement not in self._stated:
            stored = self.store.get(selector.statement)
            claim = self.store.get(stored.claim)
            self._stated[selector.statement] = self.locate(stored, claim)[0], claim
        return self._stated[selector.statement]

    def _statement(self, ident: str, selector: r.Selector, view: View) -> r.Evidence:
        occurrence, claim = self._governing(selector)
        status = "missing" if occurrence.state in ("removed", "draft", "archived") else occurrence.status
        found = status == "resolved"
        meaning = [claim.text, *(plain(getattr(claim, n)) for n in r.MATERIAL), claim.disposition]
        limits = {"draft": "the governing page is a draft", "archived": "a later edition replaced it", "removed": "the statement was removed"}.get(occurrence.state)
        return r.Evidence(id=r.make_id("evidence", ident), rev=1, project=self.store.project, selector=selector.id, snapshot=view.snapshot,
                          status=status if status in ("resolved", "missing", "ambiguous", "inaccessible") else "missing",
                          locator=occurrence.locator if occurrence.locator.path else None, content_digest=digest(meaning) if found else None,
                          dependencies={"scope": digest(scope_key(self._reach(occurrence, claim), self.moment))}, observed=claim.text if found else None,
                          excerpt=claim.text, limitations=(limits,) if limits else ())

    @staticmethod
    def _reach(occurrence: r.Occurrence, claim: r.Claim) -> Scope:
        """Where a governing statement holds. A later edition of its document ends it."""
        ends = [t for t in (claim.scope.effective_to, occurrence.ended) if t]
        since = claim.scope.effective_from
        until = min(ends, default=None)
        return replace(claim.scope, effective_to=until if not (since and until and since >= until) else since) if until else claim.scope

    def _measured(self, run: Mapping[str, Any]) -> Scope:
        """Where a recorded run holds, and until when it counts."""
        until = None
        if self.max_age is not None and run.get("performed_at"):
            until = utc_text(datetime.fromisoformat(run["performed_at"]) + timedelta(days=self.max_age))
        return replace(Scope.of(run.get("scope") or {}), effective_to=until)

    def _compared(self, claim: r.Claim, selector: r.Selector, binding: r.Binding, scopes: tuple[Scope, Scope]) -> values.Judgment:
        """A person said that both statements are about the same subject. The rules say whether they agree. `scopes` say what each of them holds for, and when is decided elsewhere."""
        _, governing = self._governing(selector)
        plain_ = Glossary(())
        left, right = (passage_of(c.id, c, plain_, source="", path="") for c in (governing, claim))
        shown = governing.text[:200].rstrip(".")
        relation = relate(*(replace(p, scope=Scope(dims=s.dims)) for p, s in zip((left, right), scopes)), SURE + 0.1)
        told = "; ".join(f"{d.aspect}: {d.other or 'not stated'} instead of {d.governing or 'nothing'}" for d in relation.differences)
        if relation.kind in ("same", "agrees"):
            return values.Judgment("agrees", f"the governing statement says the same: “{shown}”", complete=True)
        if relation.kind != "conflict" and binding.agreed and self._agreed(binding, selector, governing, claim):
            return values.Judgment("agrees", f"a person confirmed that “{shown}” says the same", complete=True)
        return values.Judgment("disagrees" if relation.kind == "conflict" else "unknown", f"“{shown}” differs in {told}")

    def _agreed(self, binding: r.Binding, selector: r.Selector, governing: r.Claim, claim: r.Claim) -> bool:
        """Whether a person confirmed these two sentences, also if another version of kazproof reads more or less in them."""
        if binding.agreed == r.pair_digest(governing, claim):
            return True
        for past in (b for b in self.store.history(binding.id) if b.agreed == binding.agreed):
            event = self.store.order(past.ref)
            place, own = self.store.until(r.split_ref(selector.statement)[0], event), self.store.until(claim.id, event)
            if place is None or own is None:
                continue
            before = self.store.get(place.claim)
            if r.pair_digest(before, own) == binding.agreed:
                return all(a.text == b.text and plain(a.scope) == plain(b.scope) for a, b in ((before, governing), (own, claim)))
        return False

    def _record(self, name: str, selector: r.Selector, view: View, found: Resolution) -> r.Evidence:
        observed, limits = found.observed, [found.detail] if found.detail else []
        if found.locator is not None and found.locator.confidence is not None:
            limits.append(f"a program recognized these characters in a picture, with a confidence of {found.locator.confidence} percent")
        try:
            if len(str(plain(observed))) > OBSERVED_LIMIT:
                observed, limits = None, [*limits, "the observed value is too large to keep, its digest is recorded"]
        except InvalidInput as error:
            observed, limits = None, [*limits, f"the observed value cannot be stored: {error}"]
        return r.Evidence(id=name, rev=1, project=self.store.project, selector=selector.id, snapshot=view.snapshot, status=found.status,
                          locator=found.locator, content_digest=found.content, dependencies=found.dependencies, observed=observed,
                          excerpt=found.excerpt, limitations=tuple(limits), page=found.page)

    # Occurrences ----------------------------------------------------------------------------

    def locate(self, occurrence: r.Occurrence, claim: r.Claim) -> tuple[r.Occurrence, str]:
        """Follow a statement to its newest place. A lost statement keeps its last known one."""
        view = self.view(occurrence.source)
        if occurrence.method in PAIRED:
            return occurrence, ""  # It is about the whole page. Whether that page exists is known before.
        if view is None or occurrence.state == "removed":
            return occurrence, "the source has no snapshot" if view is None else ""
        located = occurrence.locator.start_byte is not None and occurrence.snapshot is not None
        if located and occurrence.snapshot == view.snapshot and occurrence.status in ("resolved", "unresolved"):
            return occurrence, ""
        anchored = located and occurrence.status == "unresolved"  # by line only, the wording was a paraphrase
        common = dict(id="selector:occurrence", rev=1, project=self.store.project, source=occurrence.source, path=occurrence.path)
        place = occurrence if occurrence.locator.path else replace(occurrence, locator=replace(occurrence.locator, path=occurrence.path))
        prior = selector = None
        if located and (quote := self._quoted(place)) is not None:
            lines = (place.locator.start_line, place.locator.end_line)
            selector = r.Selector(form="lines", lines=lines, **common) if anchored else r.Selector(form="quote", quote=quote, **common)
            prior = self.follow(selector, place, occurrence.quote_digest, occurrence.page)
        if prior is not None:
            entry, now = prior.view.entries[prior.locator.path], view.entries.get(prior.locator.path)
            if now is not None and now.content == entry.content and prior.locator is place.locator and occurrence.status in ("resolved", "unresolved"):
                return occurrence, ""  # Same bytes, same place. The older snapshot still proves it.
            found = resolve(selector, view, prior)
        else:
            found = self._first(occurrence, claim, view, common)
            anchored = found.status == "moved" and found.detail == "line"
        if not found.found:
            status = found.status if prior is not None or found.status != "missing" else "missing"
            return self._next(replace(occurrence, status=status, page=found.page))[0], found.detail
        content = text_digest(found.excerpt) if anchored else found.content
        changed = replace(occurrence, locator=found.locator, status="unresolved" if anchored else "resolved", snapshot=view.snapshot,
                          quote_digest=content, page=None)
        if prior is not None and changed.quote_digest == occurrence.quote_digest and _place(changed) == _place(occurrence):
            return occurrence, ""
        note = "only its line is known, the wording differs from the recorded statement" if anchored else found.detail
        return self._next(changed)[0], note

    def _quoted(self, occurrence: r.Occurrence) -> str | None:
        """The statement exactly as it was found, or nothing if that snapshot is lost."""
        try:
            view, where = self.old_view(occurrence.snapshot), occurrence.locator
            return wording(view, where, occurrence.quote_digest)
        except (NotFound, IntegrityError):
            self.lost.add(occurrence.snapshot)
            return None

    def _first(self, occurrence: r.Occurrence, claim: r.Claim, view: View, common: dict[str, Any]) -> Resolution:
        """First look at an imported or authored statement."""
        entry, line = view.entry(occurrence.path), occurrence.locator.start_line
        if entry is None or entry.blob is None:
            hidden = view.hidden(occurrence.path) or (entry.status if entry else "")
            return Resolution("inaccessible" if hidden else "missing", hidden or f"{occurrence.path} is not in the snapshot")
        try:
            text, hits = view.text(occurrence.path), quotes(view, occurrence.path, claim.text)
            hits = [h for h in hits if not cut(text.text, h.start, h.end)]
            if line is not None and len(hits) != 1:
                hits = [h for h in hits if text.line_of(h.start) <= line <= text.line_of(h.end - 1)]
            if len(hits) == 1:
                hit = hits[0]
                return Resolution("resolved", "", view.locate(occurrence.path, hit.start, hit.end, heading=hit.chain), hit.content)
            if hits:
                return Resolution("ambiguous", f"the statement appears {len(hits)} times")
            if line is None or line > text.line_count or view.transcript(occurrence.path) is not None:
                return Resolution("missing", "the statement was not found")
            found = resolve(r.Selector(form="lines", lines=(line, line), **common), view)
            return replace(found, status="moved", detail="line")
        except Unreadable as error:
            return Resolution("inaccessible", str(error))

    # Decisions ------------------------------------------------------------------------------

    def _tested(self, run: Mapping[str, Any]) -> bool:
        """Whether a run tested the product as it was captured. Files without a history do not tell."""
        revisions = [view.manifest.revision for s in self.sources.values() if s.role == "behavior" and s.connector == "git" and (view := self.view(s.id)) is not None]
        tested = str(run.get("revision") or "")
        return not revisions or len(tested) >= 7 and any(x.startswith(tested) or tested.startswith(x) for x in revisions)

    def _run(self, claim: r.Claim, run: Mapping[str, Any], old: bool) -> values.Judgment:
        if other := figures.unlike(passage_of(claim.id, claim, Glossary(()), source="", path=""), run):
            return values.Judgment("unknown", other)
        judgment = values.judge_run(claim.predicate, run)
        if old and judgment.state == "agrees":
            return values.Judgment("unknown", f"the recorded run {run['name']} tested another revision than the captured product")
        return judgment

    def _row(self, claim: r.Claim, target: r.SourceRecord, selector: r.Selector, binding: r.Binding, evidence: r.Evidence | None, source: r.SourceRecord,
             governing: tuple[r.Occurrence, r.Claim] | None, moment: str, view: Callable[[], View | None]) -> Row:
        scope = selector.scope.inherit(source.scope)
        if governing is not None:
            scope = selector.scope.inherit(self._reach(*governing)).inherit(source.scope)
        elif selector.form == "receipt" and evidence is not None and evidence.observed:
            scope = selector.scope.inherit(self._measured(evidence.observed)).inherit(source.scope)
        # What a policy demands holds for the product as it is now. An old success does not show that.
        old = target.role == "obligation" and selector.form == "receipt" and evidence is not None and bool(evidence.observed) and not self._tested(evidence.observed)
        text = words(view(), evidence.locator.path) if selector.form == "file" and evidence is not None and evidence.content_digest and evidence.locator else None
        return Row(selector, binding, evidence, source, scope, statement_time(claim.scope, moment), old, governing, text)

    def _then(self, decision: r.Decision, event: int, moment: str, authority: Authority | None) -> Seen:
        """What a question rested on when it was decided. `authority` has the rules of that time, if they are known."""
        store, question = self.store, decision.question
        occurrence = store.get(decision.occurrence)
        claim = store.get(occurrence.claim)
        if event not in self._sources:
            self._sources[event] = {i: found for i in self.sources if (found := store.until(i, event)) is not None}
            if len(self._sources) > 16:
                self._sources.popitem(last=False)
        sources = self._sources[event]
        target = sources[occurrence.source]
        known = [b for x in store.referrers(claim.id, kind="binding") if x.question == question and (b := store.until(x.id, event)) is not None and b.role != "none"]
        rows = [self._row_then(claim, target, binding, store.until(r.make_id("evidence", r.split_ref(binding.selector)[0]), event), event, moment)
                for binding in sorted(judged.here(known, occurrence.id), key=lambda b: b.selector)]
        earlier = [d for x in store.referrers(occurrence.id, kind="decision", role="occurrence") if x.basis == "imported" and x.question == question and x.id != decision_id(occurrence.id, question) and (d := store.until(x.id, event)) is not None]
        unsure = doubtful(occurrence, [x.evidence for x in rows if x.evidence], {x.evidence.ref for x in rows if x.evidence and x.binding.role == "decisive"})
        return Seen(occurrence, claim, question, (authority or self.authority).key(claim, question), target, _products(target, sources), earlier[-1].ref if earlier else None, unsure, rows, spoken([x.evidence for x in rows if x.evidence], said_of(decision))[1] if occurrence.method in PAIRED else ())

    def _row_then(self, claim: r.Claim, target: r.SourceRecord, binding: r.Binding, evidence: r.Evidence | None, event: int, moment: str) -> Row:
        store = self.store
        selector = store.until(r.split_ref(binding.selector)[0], event)
        governing = None
        if selector.form == "statement":
            place = store.until(r.split_ref(selector.statement)[0], event)
            governing = place, store.get(place.claim)
        source = self._sources.get(event, {}).get(selector.source) or store.until(selector.source, event)
        return self._row(claim, target, selector, binding, evidence, source, governing, moment, lambda: self.old_view(evidence.snapshot))

    def _says(self, claim: r.Claim, target: r.SourceRecord, rows: list[Row], ident: str, content: str) -> bool:
        """Whether evidence that somebody named still says what it said then."""
        now = next((x for x in rows if x.evidence is not None and x.evidence.id == ident), None)
        try:
            return now is not None and self.held.same_words(now, content, lambda evidence, event: self._row_then(claim, target, now.binding, evidence, event, self.moment))
        except (NotFound, IntegrityError, AttributeError):
            return False

    def candidates(self, claim: r.Claim, bindings: list[r.Binding], target: r.SourceRecord, said: Mapping[str, Any] = {}) -> tuple[list[Candidate], list[Row], list[r.Evidence]]:
        found, rows, records = [], [], []
        for binding in sorted(bindings, key=lambda b: b.selector):
            selector, evidence, why = self.evidence(binding.selector)
            source = self.sources[selector.source]
            row = self._row(claim, target, selector, binding, evidence, source, self._governing(selector) if selector.form == "statement" else None, self.moment, lambda: self.view(selector.source))
            scope, old, status = row.scope, row.old, evidence.status if evidence else "unavailable"
            rows.append(row)
            if evidence is not None:
                records.append(evidence)
            if binding.role != "decisive":
                continue
            judgment = None
            if evidence is not None and evidence.status == "resolved" and selector.form == "statement":
                judgment = self._compared(claim, selector, binding, (scope, claim.scope.inherit(target.scope)))
            elif evidence is not None and selector.form == "counterpart":
                judgment = judge(evidence.observed, said)
            elif evidence is not None and evidence.status == "resolved" and selector.form in PROGRAM:
                judgment = usage.judge(passage_of(claim.id, claim, Glossary(()), source="", path=""), evidence.observed) if evidence.observed is not None else \
                    values.Judgment("unknown", f"{selector.key} is too large to compare")
            elif evidence is not None and evidence.status in ("resolved", "moved") and selector.form == "receipt":
                judgment = self._run(claim, evidence.observed, old) if evidence.observed else values.Judgment("unknown", f"the recorded run {selector.key} is too large to compare")
            elif evidence is not None and evidence.status in ("resolved", "moved") and claim.predicate is not None:
                language = view.entries[evidence.locator.path].language if (view := self.view(selector.source)) and evidence.locator.path else None
                judgment = values.judge(claim.predicate, evidence.observed, form=selector.form, name=selector.key, limit=selector.limit, language=language or claim.language)
            if judgment is not None and judgment.state in ("agrees", "disagrees") and selector.form not in ("statement", "counterpart", *PROGRAM) and (why_not := values.denied_by_words(claim.predicate, claim.text, claim.language)):
                judgment = values.Judgment("unknown", why_not)
            name = selector.origin.id if selector.origin else f"{source.name}: {selector.key}" if selector.form in PROGRAM else f"{source.name}/{selector.path}" if selector.form == "counterpart" else \
                f"{source.name}/{selector.path}" + (f" {selector.at or selector.key or selector.quote or ''}".rstrip()[:80] if selector.form != "lines" else f":{selector.lines[0]}")
            if evidence is not None and evidence.locator is not None and evidence.locator.path and not selector.origin and (selector.at or selector.form == "lines"):  # Where it stands now.
                name = f"{source.name}/{evidence.locator.label()}"
            if selector.form == "statement":
                place = self._governing(selector)[0]
                name = f"{source.name}/{place.locator.label() if place.locator.path else place.path}"
            if evidence is not None and (selector.form == "statement" or status not in ("resolved", "moved")):
                status = ", ".join([status, *evidence.limitations])
            found.append(Candidate(evidence.ref if evidence else "", name, source, scope, judgment, status if evidence else why, selector.form))
        return found, rows, records

    def assess(self, ident: str) -> list[Assessment]:
        stored = self.store.get(ident)
        claim = self.store.get(stored.claim)
        occurrence, note = self.locate(stored, claim)
        if occurrence.state == "removed":
            known = [d for d in self.store.referrers(ident, kind="decision", role="occurrence")] if occurrence.method in PAIRED else []
            return [self._withdrawn(occurrence, claim, d.question, "Kazproof no longer compares this page. It was removed, or the project describes its counterpart differently.", self._there(occurrence)) for d in known]
        moved = [occurrence] if occurrence is not stored else []
        by_question: dict[str, list[r.Binding]] = {}
        for binding in judged.here(self.store.referrers(claim.id, kind="binding"), ident):
            by_question.setdefault(binding.question, []).append(binding)
        imported, answers = {}, self.store.referrers(ident, kind="decision", role="occurrence")
        for decision in answers:
            if decision.basis == "imported" and decision.id != decision_id(ident, decision.question):
                imported[decision.question] = decision
        said = {d.question for d in judged.among(self.store, (d for d in answers if d.question not in by_question and d.question not in imported))}  # A judge can also say something about a sentence without any evidence.
        results = []
        for question in sorted(by_question.keys() | imported.keys() | said):
            result = self._question(occurrence, claim, question, by_question.get(question, []), imported.get(question))
            if occurrence.status == "missing" and stored.locator.start_byte is not None:
                place = occurrence.page or occurrence.locator.path or occurrence.path
                exists = (view := self.view(occurrence.source)) is not None and place in view.entries
                result.state, result.reasons = "gone", (f"the statement is no longer in {place}" + ("" if exists else ", the file is gone"),)
            result.records = [*moved, *result.records]
            moved = []
            results.append(result)
        if not results and moved:
            results.append(Assessment(occurrence, claim, "", None, "fresh", records=moved))
        return results

    def about(self, ident: str, question: str) -> Assessment:
        """One question about a place, also if nothing is linked to it. What it says is for somebody who answers it now."""
        stored = self.store.get(ident)
        claim = self.store.get(stored.claim)
        occurrence, _ = self.locate(stored, claim)
        bindings = [b for b in judged.here(self.store.referrers(claim.id, kind="binding"), ident) if b.question == question]
        older = [d for d in self.store.referrers(ident, kind="decision", role="occurrence") if d.basis == "imported" and d.question == question and d.id != decision_id(ident, question)]
        result = self._question(occurrence, claim, question, bindings, older[-1] if older else None, asked=True)
        result.records = [*([occurrence] if occurrence is not stored else []), *result.records]
        return result

    def _question(self, occurrence: r.Occurrence, claim: r.Claim, question: str, bindings: list[r.Binding],
                  imported: r.Decision | None, *, asked: bool = False) -> Assessment:
        target = self.sources[occurrence.source]
        products = _products(target, self.sources)
        name = decision_id(occurrence.id, question)
        prior = self.store.find(name)
        said = judged.last(self.store, prior)
        bare = imported is None and all(b.role == "none" for b in bindings)
        if bare and (said is None or not self.judge) and not asked:
            return self._withdrawn(occurrence, claim, question)
        people = self.said.get(name, said_of(prior)) if occurrence.method in PAIRED else {}
        candidates, rows, records = self.candidates(claim, [b for b in bindings if b.role != "none"], target, people)
        kept, more = spoken(records, people)
        unsure = doubtful(occurrence, records, {c.ref for c in candidates})
        seen = Seen(occurrence, claim, question, self.authority.key(claim, question), target, products, imported.ref if imported else None, unsure, rows, more)
        key, read = seen.ruled(ENGINE), seen.read()
        ruling = weigh(claim, occurrence, target, question, candidates, self.authority, self.moment, products)
        result = Assessment(occurrence, claim, question, prior, "fresh", records=list(records), ruling=ruling, key=key, read=read,
                            unchanged=lambda known: self._unchanged_since(name, known, seen), says=lambda ident, content: self._says(claim, target, rows, ident, content), reread=lambda event: self.held.reread(event, rows))
        if asked:
            return result
        off = prior is not None and prior.basis == judged.BASIS and not self.judge
        told = {}

        def holds(decision: r.Decision) -> bool:
            if decision.dependency_key == (read if decision.method in judged.SPOKEN else key):
                return True
            if decision.basis not in ("reviewed", "imported", judged.BASIS):
                return False
            told[decision.id] = verdict = self.held.judge(decision, seen)
            return verdict.holds

        if said is not None and self.judge and prior.basis != judged.BASIS and holds(said):
            result.decision, result.state = judged.restored(said, prior, occurrence.ref, read), "revised"
            result.records.append(result.decision)
            return result
        told.clear()
        if prior is not None and not off and (prior.dependency_key == key and prior.method not in judged.SPOKEN or prior.method in judged.SPOKEN and holds(prior)):
            return result
        if bare:
            return self._withdrawn(occurrence, claim, question, told[prior.id].reasons[0] + "." if told.get(prior.id) and told[prior.id].reasons == (UPDATED,) else "The sentence changed after the judge had looked at it.") if prior.basis == judged.BASIS else self._withdrawn(occurrence, claim, question)
        common = dict(id=name, rev=1, project=self.store.project, occurrence=occurrence.ref, question=question, dependency_key=key,
                      expires_at=ruling.expires_at)
        silent = {judged.SILENT: prior.ref} if off else {}
        proof = tuple(e.ref for e in records)
        compared = any(c.form in ("statement", *PROGRAM) or c.form == "receipt" and claim.predicate is None for c in candidates)
        settled = any(c.judgment.state != "unknown" for c in ruling.used if c.judgment is not None) or occurrence.method in PAIRED
        waits = not off and prior is not None and prior.basis == judged.BASIS  # The judge looks again, unless a rule can tell.
        if not unsure and (settled or claim.predicate is not None and not compared and not waits):
            decision = r.Decision(verdict=ruling.verdict, reason=ruling.reason, method="structured", actor="kazproof", decided_at=self.now,
                                  evidence=tuple(c.ref for c in ruling.used if c.ref) or proof, policy=self._policy(claim, question, target),
                                  breakdown=ruling.breakdown, decision_owner=ruling.owner,
                                  supersedes=imported.ref if imported else None,
                                  extra={**({"replaces_review": prior.ref} if prior and prior.basis == "reviewed" else silent), **kept} or None, **common)
        elif prior is not None and not off and prior.basis in ("reviewed", "imported", judged.BASIS) and (imported is None or prior.supersedes == imported.ref):
            if prior.basis == "imported" and holds(prior):
                return result
            found = told.get(prior.id)
            result.state, result.reasons = "stale", found.reasons if found and found.reasons else self._differences(prior, claim, records)
            return result
        elif imported is not None and r.split_ref(self.store.get(imported.occurrence).claim)[0] == claim.id:
            doubt, unread = self._confirm(imported, candidates)
            verdict = "insufficient" if doubt else imported.verdict
            reason = f"The earlier audit recorded {imported.verdict}. {'. '.join(doubt[:5])}." if doubt else imported.reason
            decision = r.Decision(verdict=verdict, reason=reason, method="carried", actor=imported.actor, role=imported.role,
                                  decided_at=imported.decided_at, basis="imported", evidence=proof, citations=imported.citations,
                                  policy=imported.policy, supersedes=imported.ref, extra={**({"unconfirmed_revision": unread} if unread else {}), **silent} or None, **common)
        else:
            if unsure:
                why = f"{ruling.reason} But a program recognized {' and '.join(unsure)} in a picture and was not sure of every word. A person has to compare it with the picture."
            else:
                why = ruling.reason + (" A reviewer has to decide." if ruling.used else "") if compared else "The statement has no value that can be checked by rule. A reviewer has to decide."
            decision = r.Decision(verdict="insufficient", reason=why if imported is None else f"The statement was reworded after the earlier audit. {why}",
                                  method="unjudged", actor="kazproof", decided_at=self.now, evidence=proof, supersedes=imported.ref if imported else None, extra={**silent, **kept} or None, **common)
        decision = replace(decision, rev=prior.rev + 1 if prior else 1)
        result.decision, result.state = decision, "revised" if prior else "new"
        result.reasons = self._differences(prior, claim, records) if prior else ()
        result.records.append(decision)
        return result

    def _there(self, occurrence: r.Occurrence) -> bool:
        """Whether a page that is no longer compared still exists, also if the project leaves it out now."""
        view = self.view(occurrence.source)
        return view is None or occurrence.path in view.entries or any(occurrence.path == x.path or occurrence.path.startswith(f"{x.path.rstrip('/')}/") for x in view.manifest.ignored)

    def _withdrawn(self, occurrence: r.Occurrence, claim: r.Claim, question: str, why: str = "The statement no longer says anything about the evidence it was linked to.", there: bool = False) -> Assessment:
        """The statement was reworded and says nothing about this question any more."""
        prior = self.store.find(decision_id(occurrence.id, question))
        result = Assessment(occurrence, claim, question, prior, "fresh")
        if prior is not None and prior.method != WITHDRAWN:
            result.decision = r.Decision(id=prior.id, rev=prior.rev + 1, project=self.store.project, occurrence=occurrence.ref, question=question, verdict="insufficient",
                                         reason=why, method=WITHDRAWN, actor="kazproof",
                                         decided_at=self.now, dependency_key=digest([ENGINE, WITHDRAWN, claim.id]), extra={**({judged.SILENT: prior.ref} if prior.basis == judged.BASIS and not self.judge else {}), **({APART: True} if there else {})} or None)
            result.state, result.reasons = "revised", ("the statement changed",)
            result.records = [result.decision]
        return result

    def _confirm(self, imported: r.Decision, candidates: list[Candidate]) -> tuple[list[str], list[str]]:
        """Why an earlier verdict cannot be carried, and sources whose revision cannot be compared with that audit."""
        doubt = [f"{c.name} cannot be read here ({c.status})" for c in candidates if c.status not in ("resolved", "moved")]
        unread, revisions = [], (imported.extra or {}).get("revisions") or {}
        for source in sorted({c.source.id: c.source for c in candidates}.values(), key=lambda s: s.id):
            wanted, view = revisions.get(source.id), self.view(source.id)
            if view is None:
                continue
            if wanted is None or source.connector != "git":
                unread.append(source.name)
            elif (source.id, wanted) not in self.confirmed and not view.manifest.revision.startswith(wanted):
                doubt.append(f"It read {source.name} at {wanted}, here only {view.manifest.revision} was captured")
        return doubt, unread

    def _policy(self, claim: r.Claim, question: str, target: r.SourceRecord) -> str | None:
        return ", ".join(x.id for x in self.authority.applicable(claim, question, target.name)) or None

    def _unchanged_since(self, name: str, key: str | None, seen: Seen) -> bool:
        """Whether an earlier revision of a decision, known by its key, rested on what is there now."""
        if key in (seen.ruled(ENGINE), seen.read()):  # A rule and a person write different keys about the same thing.
            return True
        decision = next((d for d in reversed(self.store.history(name)) if d.dependency_key == key), None) if key else None
        return decision is not None and self.held.judge(decision, seen).holds

    def _differences(self, prior: r.Decision, claim: r.Claim, records: list[r.Evidence], same: Collection[str] | None = None) -> tuple[str, ...]:
        """What changed since the decision, in terms a reviewer can inspect. `same` names evidence of which it is known that nothing changed, and then nothing is said if everything else is the same as well."""
        before = {}
        for ref in prior.evidence:
            old = self.store.get(ref)
            before[old.id] = old
        reasons = ["the statement changed"] if self.store.get(self.store.get(prior.occurrence).claim).text != claim.text else []
        for ident in same or ():
            before.pop(ident, None)
        for new in records:
            if new.id in (same or ()):
                continue
            old = before.pop(new.id, None)
            label = new.locator.label() if new.locator else (old.locator.label() if old and old.locator else new.selector)
            if old is None and same is not None:
                reasons.append(f"{label}: the content changed")  # What was there then is known, although the answer does not name it.
            elif old is None:
                reasons += [] if prior.basis == judged.BASIS else [f"{label}: evidence was added"]  # A judge names what shows its verdict, and not everything that was there.
            elif new.status not in ("resolved", "moved") and old.status in ("resolved", "moved"):
                reasons.append(f"{label}: its place is {new.status} now")
            elif isinstance(new.observed, Mapping) and "points" in new.observed and isinstance(old.observed, Mapping) and "points" in old.observed:
                reasons += news(old.observed, new.observed)
            elif old.content_digest != new.content_digest:
                known = [values.show(v) if not isinstance(v, (dict, list)) and v is not None else None for v in (old.observed, new.observed)]
                reasons.append(f"{label}: {known[0]} became {known[1]}" if all(known) and len("".join(known)) < 160 else f"{label}: the content changed")
            elif surroundings(old) != surroundings(new):
                reasons.append(f"{label}: the surrounding text changed")
        reasons += [f"{old.selector}: evidence was removed" for old in before.values()]
        return tuple(reasons) or (() if same is not None else (OTHER,))


def _products(target: r.SourceRecord, sources: Mapping[str, r.SourceRecord]) -> list[Scope]:
    """The captured versions of the product, which a duty has to be met by."""
    return [s.scope for _, s in sorted(sources.items()) if s.role == "behavior" and "version" in s.scope.dims] if target.role == "obligation" else []


def _place(occurrence: r.Occurrence) -> tuple[Any, ...]:
    where = occurrence.locator
    return where.path, where.start_line, where.end_line, where.start_byte, where.end_byte, where.heading, occurrence.status
