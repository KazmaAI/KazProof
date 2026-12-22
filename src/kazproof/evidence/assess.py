"""Bring occurrences, evidence and decisions up to date with the newest snapshots. Reads the store, writes nothing."""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from ..compare import values
from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import digest, plain, utc_text
from ..extract import documents
from ..extract.text import text_digest
from ..storage.store import Store
from .authority import VERSION as AUTHORITY
from .authority import Authority, Candidate, Ruling, scope_key, statement_time, weigh
from .resolve import Prior, Resolution, quotes, resolve
from .view import Unreadable, View

ENGINE = f"assess-1.{AUTHORITY}.{values.VERSION}.{documents.VERSION}"
OBSERVED_LIMIT = 20_000
SEVERITIES = ("Critical", "High", "Medium", "Low")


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


def decision_id(occurrence: str, question: str) -> str:
    return r.make_id("decision", occurrence, question)


class Assessor:
    def __init__(self, store: Store, sources: Iterable[r.SourceRecord], rules: Iterable[Any], moment: str, *,
                 current: Callable[[str], View | None], older: Callable[[str], View], reuse: bool = False):
        self.store, self.moment, self.reuse = store, moment, reuse
        self.authority = Authority(tuple(rules))
        self.sources = {s.id: s for s in store.heads("source")} | {s.id: s for s in sources}
        self._current, self._older = current, older
        self._views: dict[str, View | None] = {}
        self._old: OrderedDict[str, View] = OrderedDict()
        self._evidence: dict[str, tuple[r.Selector, r.Evidence | None, str]] = {}
        self._revisions: dict[str, int] = {}
        self.now = utc_text(store.clock())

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

    def _next(self, record: r.Record, *, ignore: tuple[str, ...] = ()) -> tuple[Any, bool]:
        """Give the record its revision. Returns the stored one when only ignored fields differ."""
        prior = self.store.find(record.id)
        if prior is not None:
            same = replace(record, rev=prior.rev, **{k: getattr(prior, k) for k in ignore})
            if same == prior:
                return prior, False
        return replace(record, rev=prior.rev + 1 if prior else 1), True

    # Evidence -------------------------------------------------------------------------------

    @staticmethod
    def _unchanged(selector: r.Selector, prior: Prior, view: View) -> bool:
        path = prior.locator.path
        old, new = prior.view.entries.get(path), view.entries.get(path)
        return (selector.form not in ("inventory", "absence") and old is not None and new is not None and old.blob == new.blob
                and old.status == new.status and (selector.path in prior.view.entries) == (selector.path in view.entries))

    def evidence(self, ident: str) -> tuple[r.Selector, r.Evidence | None, str]:
        """The selector, its evidence now, and why there is none if a source was never captured."""
        if ident in self._evidence:
            return self._evidence[ident]
        selector = self.store.get(ident)
        view = self.view(selector.source)
        if view is None:
            result = selector, None, "the source has no snapshot"
        else:
            name = r.make_id("evidence", ident)
            prior_record = self.store.find(name)
            located = prior_record
            if prior_record is not None and prior_record.locator is None:
                located = next((e for e in reversed(self.store.history(name)) if e.locator is not None), None)
            prior = Prior.of(self.old_view(located.snapshot), located) if located else None
            if self.reuse and prior is not None and located is prior_record and self._unchanged(selector, prior, view):
                result = selector, prior_record, ""
            else:
                record, _ = self._next(self._record(name, selector, view, resolve(selector, view, prior)), ignore=("snapshot",))
                result = selector, record, ""
        self._evidence[ident] = result
        return result

    def _record(self, name: str, selector: r.Selector, view: View, found: Resolution) -> r.Evidence:
        observed, limits = found.observed, [found.detail] if found.detail else []
        try:
            if len(str(plain(observed))) > OBSERVED_LIMIT:
                observed, limits = None, [*limits, "the observed value is too large to keep, its digest is recorded"]
        except InvalidInput as error:
            observed, limits = None, [*limits, f"the observed value cannot be stored: {error}"]
        return r.Evidence(id=name, rev=1, project=self.store.project, selector=selector.id, snapshot=view.snapshot, status=found.status,
                          locator=found.locator, content_digest=found.content, dependencies=found.dependencies, observed=observed,
                          excerpt=found.excerpt, limitations=tuple(limits))

    # Occurrences ----------------------------------------------------------------------------

    def locate(self, occurrence: r.Occurrence, claim: r.Claim) -> tuple[r.Occurrence, str]:
        """Follow a statement to its newest place. A lost statement keeps its last known one."""
        view = self.view(occurrence.source)
        if view is None or occurrence.state == "removed":
            return occurrence, "the source has no snapshot" if view is None else ""
        located = occurrence.locator.start_byte is not None and occurrence.snapshot is not None
        if located and occurrence.snapshot == view.snapshot and occurrence.status in ("resolved", "unresolved"):
            return occurrence, ""
        prior = Prior(self.old_view(occurrence.snapshot), replace(occurrence.locator, path=occurrence.locator.path or occurrence.path),
                      occurrence.quote_digest) if located else None
        anchored = prior is not None and occurrence.status == "unresolved"  # by line only, the wording was a paraphrase
        common = dict(id="selector:occurrence", rev=1, project=self.store.project, source=occurrence.source, path=occurrence.path)
        if prior is not None:
            entry = prior.view.entries[prior.locator.path]
            now = view.entries.get(prior.locator.path)
            if now is not None and now.blob == entry.blob and occurrence.status in ("resolved", "unresolved"):
                return occurrence, ""  # Same bytes, same place. The older snapshot still proves it.
            lines = (occurrence.locator.start_line, occurrence.locator.end_line)
            data = prior.view.data(prior.locator.path)[occurrence.locator.start_byte:occurrence.locator.end_byte]
            quote = data.decode(prior.view.text(prior.locator.path).encoding, "replace")
            selector = r.Selector(form="lines", lines=lines, **common) if anchored else r.Selector(form="quote", quote=quote, **common)
            found = resolve(selector, view, prior)
        else:
            found = self._first(occurrence, claim, view, common)
            anchored = found.status == "moved" and found.detail == "line"
        if not found.found:
            status = found.status if prior is not None or found.status != "missing" else "missing"
            return self._next(replace(occurrence, status=status))[0], found.detail
        content = text_digest(found.excerpt) if anchored else found.content
        changed = replace(occurrence, locator=found.locator, status="unresolved" if anchored else "resolved", snapshot=view.snapshot,
                          quote_digest=content)
        if prior is not None and changed.quote_digest == occurrence.quote_digest and _place(changed) == _place(occurrence):
            return occurrence, ""
        note = "only its line is known, the wording differs from the recorded statement" if anchored else found.detail
        return self._next(changed)[0], note

    def _first(self, occurrence: r.Occurrence, claim: r.Claim, view: View, common: dict[str, Any]) -> Resolution:
        """First look at an imported or authored statement."""
        entry, line = view.entry(occurrence.path), occurrence.locator.start_line
        if entry is None or entry.blob is None:
            hidden = view.hidden(occurrence.path) or (entry.status if entry else "")
            return Resolution("inaccessible" if hidden else "missing", hidden or f"{occurrence.path} is not in the snapshot")
        try:
            text, hits = view.text(occurrence.path), quotes(view, occurrence.path, claim.text)
            if line is not None and len(hits) != 1:
                hits = [h for h in hits if text.line_of(h.start) <= line <= text.line_of(h.end - 1)]
            if len(hits) == 1:
                hit = hits[0]
                return Resolution("resolved", "", text.locate(hit.start, hit.end, path=occurrence.path, heading=hit.chain), hit.content)
            if hits:
                return Resolution("ambiguous", f"the statement appears {len(hits)} times")
            if line is None or line > text.line_count:
                return Resolution("missing", "the statement was not found")
            found = resolve(r.Selector(form="lines", lines=(line, line), **common), view)
            return replace(found, status="moved", detail="line")
        except Unreadable as error:
            return Resolution("inaccessible", str(error))

    # Decisions ------------------------------------------------------------------------------

    def candidates(self, claim: r.Claim, bindings: list[r.Binding]) -> tuple[list[Candidate], list[Any], list[r.Evidence]]:
        found, key, records = [], [], []
        for binding in sorted(bindings, key=lambda b: b.selector):
            selector, evidence, why = self.evidence(binding.selector)
            source = self.sources[selector.source]
            scope = selector.scope.inherit(source.scope)
            status = evidence.status if evidence else "unavailable"
            at = statement_time(claim.scope, self.moment)
            key.append([selector.id, binding.role, status, evidence.content_digest if evidence else None,
                        plain(evidence.dependencies) if evidence else None, source.name, source.role, source.approval, scope_key(scope, at)])
            if evidence is not None:
                records.append(evidence)
            if binding.role != "decisive":
                continue
            judgment = None
            if evidence is not None and evidence.status in ("resolved", "moved") and claim.predicate is not None:
                language = view.entries[evidence.locator.path].language if (view := self.view(selector.source)) and evidence.locator.path else None
                judgment = values.judge(claim.predicate, evidence.observed, form=selector.form, name=selector.key, language=language or claim.language)
            found.append(Candidate(evidence.ref if evidence else "", selector.origin.id if selector.origin else selector.id, source, scope,
                                   judgment, status if evidence else why))
        return found, key, records

    def assess(self, ident: str) -> list[Assessment]:
        stored = self.store.get(ident)
        claim = self.store.get(stored.claim)
        occurrence, note = self.locate(stored, claim)
        if occurrence.state == "removed":
            return []
        moved = [occurrence] if occurrence is not stored else []
        by_question: dict[str, list[r.Binding]] = {}
        for binding in self.store.referrers(claim.id, kind="binding"):
            by_question.setdefault(binding.question, []).append(binding)
        imported = {}
        for decision in self.store.referrers(ident, kind="decision", role="occurrence"):
            if decision.basis == "imported" and decision.id != decision_id(ident, decision.question):
                imported[decision.question] = decision
        results = []
        for question in sorted(by_question.keys() | imported.keys()):
            result = self._question(occurrence, claim, question, by_question.get(question, []), imported.get(question))
            if occurrence.status == "missing" and stored.locator.start_byte is not None:
                result.state, result.reasons = "gone", (f"the statement is no longer in {occurrence.path}. {note}".strip(),)
            result.records = [*moved, *result.records]
            moved = []
            results.append(result)
        if not results and moved:
            results.append(Assessment(occurrence, claim, "", None, "fresh", records=moved))
        return results

    def _question(self, occurrence: r.Occurrence, claim: r.Claim, question: str, bindings: list[r.Binding],
                  imported: r.Decision | None) -> Assessment:
        target = self.sources[occurrence.source]
        candidates, parts, records = self.candidates(claim, bindings)
        statement = [claim.text, *(plain(getattr(claim, n)) for n in r.MATERIAL), list(claim.context), occurrence.source, occurrence.edition,
                     occurrence.state]
        key = digest([ENGINE, statement, question, self.authority.key(claim, question), [target.name, target.role, plain(target.scope)],
                      parts, imported.ref if imported else None])
        name = decision_id(occurrence.id, question)
        prior = self.store.find(name)
        ruling = weigh(claim, occurrence, target, question, candidates, self.authority, self.moment)
        result = Assessment(occurrence, claim, question, prior, "fresh", records=list(records), ruling=ruling)
        if prior is not None and prior.dependency_key == key:
            return result
        common = dict(id=name, rev=1, project=self.store.project, occurrence=occurrence.ref, question=question, dependency_key=key,
                      expires_at=ruling.expires_at)
        proof = tuple(e.ref for e in records)
        if claim.predicate is not None:
            decision = r.Decision(verdict=ruling.verdict, reason=ruling.reason, method="structured", actor="kazproof", decided_at=self.now,
                                  evidence=tuple(c.ref for c in ruling.used if c.ref) or proof, policy=self._policy(claim, question, target),
                                  breakdown=ruling.breakdown, decision_owner=ruling.owner,
                                  supersedes=imported.ref if imported else None, **common)
        elif prior is not None and prior.basis in ("reviewed", "imported") and (imported is None or prior.supersedes == imported.ref):
            result.state, result.reasons = "stale", self._differences(prior, records)
            return result
        elif imported is not None:
            open_places = [c.name for c in candidates if c.status not in ("resolved", "moved")]
            decision = r.Decision(verdict=imported.verdict, reason=imported.reason, method="carried", actor=imported.actor, role=imported.role,
                                  decided_at=imported.decided_at, basis="imported", evidence=proof, citations=imported.citations,
                                  policy=imported.policy, supersedes=imported.ref,
                                  extra={"unlocated": open_places} if open_places else None, **common)
        else:
            decision = r.Decision(verdict="insufficient", reason="The statement has no value that can be checked by rule. A reviewer has to decide.",
                                  method="unjudged", actor="kazproof", decided_at=self.now, evidence=proof, **common)
        decision = replace(decision, rev=prior.rev + 1 if prior else 1)
        result.decision, result.state = decision, "revised" if prior else "new"
        result.reasons = self._differences(prior, records) if prior else ()
        result.records.append(decision)
        return result

    def _policy(self, claim: r.Claim, question: str, target: r.SourceRecord) -> str | None:
        return ", ".join(x.id for x in self.authority.applicable(claim, question, target.name)) or None

    def _differences(self, prior: r.Decision, records: list[r.Evidence]) -> tuple[str, ...]:
        """What changed since the decision, in terms a reviewer can inspect."""
        before = {}
        for ref in prior.evidence:
            old = self.store.get(ref)
            before[old.id] = old
        reasons = []
        for new in records:
            old = before.pop(new.id, None)
            label = new.locator.label() if new.locator else (old.locator.label() if old and old.locator else new.selector)
            if old is None:
                reasons.append(f"{label}: evidence was added")
            elif new.status not in ("resolved", "moved") and old.status in ("resolved", "moved"):
                reasons.append(f"{label}: its place is {new.status} now")
            elif old.content_digest != new.content_digest:
                known = [values.show(v) if not isinstance(v, (dict, list)) and v is not None else None for v in (old.observed, new.observed)]
                reasons.append(f"{label}: {known[0]} became {known[1]}" if all(known) and len("".join(known)) < 160 else f"{label}: the content changed")
            elif old.dependencies != new.dependencies:
                reasons.append(f"{label}: the surrounding text changed")
        reasons += [f"{old.selector}: evidence was removed" for old in before.values()]
        return tuple(reasons) or ("the scope, rules or effective dates changed",)


def _place(occurrence: r.Occurrence) -> tuple[Any, ...]:
    where = occurrence.locator
    return where.path, where.start_line, where.end_line, where.start_byte, where.end_byte, where.heading, occurrence.status
