"""Fill the report view from the newest evaluation or from a frozen state."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from functools import cached_property
from typing import Any

from .. import __version__
from ..compare.values import key_unit
from ..domain import records as r
from ..domain.wire import utc_text
from ..evidence import comparisons, judged
from ..evidence.links import PAIRED, SITE_PAGE, apart_from_itself, decisions, proofs
from ..evidence.points import key, points_of, written
from ..evidence.view import View
from ..report import view as v
from ..review import causes
from ..storage.store import Store
from . import comparing, extracting, findings, listing, present, surface
from .auditing import examined, exemption, never_read, reach, standing, stands, unfound
from .capture import UNREAD, manifest_of, read_at, too_old, unread, view_of
from .reader import quick
from .waiting import each, go_on


@dataclass(frozen=True)
class Frame:
    """A state of the workspace: the newest evaluation, or the one that a baseline keeps."""

    store: Store
    basis: Mapping[str, Any]
    engine: str
    baseline: r.Baseline | None = None
    frozen_at: str | None = None  # an approval of the baseline is younger than its state
    approval: v.Approval | None = None

    @property
    def state(self) -> v.State | None:
        b = self.baseline
        return v.State(id=b.id, label=b.label, created_at=self.now, moment=self.basis["moment"], approval=self.approval) if b else None

    @property
    def now(self) -> str:
        """A frozen state is judged at the time when it was frozen."""
        return self.frozen_at or self.baseline.created_at if self.baseline else utc_text(self.store.clock())


def value_of(value: Any, unit: str | None = None) -> v.Value | None:
    if isinstance(value, Mapping):  # A recorded run or a comparison of pages.
        return value_of(value["value"], value.get("unit")) if value.get("value") is not None else v.Value("text", str(value["outcome"])) if "outcome" in value else None
    if value is None:
        return v.Value("nothing", "")
    if isinstance(value, bool):
        return v.Value("truth", "true" if value else "false")
    if isinstance(value, (int, Decimal)):
        return v.Value("number", str(value), unit or None)
    if isinstance(value, (list, tuple)):
        return v.Value("list", ", ".join(str(x) for x in value))
    return v.Value("text", str(value), unit or None)


def _spot(source: str, path: str, where: r.Locator | None = None) -> v.Spot:
    if where is None:
        return v.Spot(source=source, path=path)
    return v.Spot(source=source, path=where.path or path, start_line=where.line, end_line=where.end_line if where.line else None, pointer=where.pointer, page=where.page, heading=where.heading)


MAKING = "Putting the report together"
LOST = {present.CHANGED: "The page does not have this sentence now.", present.GONE: "The page is not in the source now.", present.UNREAD: "Nobody can tell whether this sentence still stands on its page."}


def _now(found: present.Now) -> v.Today:
    return v.Today(became=found.became, text=found.text, near=found.near, line=found.line, corrected=found.corrected, valued=found.valued)


def _name(source: str) -> str:
    return source.partition(":")[2]


class Projection:
    def __init__(self, frame: Frame, since: Frame | None = None):
        self.frame, self.since, self.store = frame, since, quick(frame.store)
        self.sources = {s.id: s for s in self.store.heads("source")}
        self.claims = {c.id: c for c in self.store.heads("claim")}
        self.occurrences = {o.id: o for o in self.store.heads("occurrence")}
        self.selectors = {s.id: s for s in self.store.heads("selector")}
        self.decisions = {d.id: d for d in self.store.heads("decision")}
        self.current = {d.id for d in decisions(self.store)}
        self.links: dict[str, set[str]] = defaultdict(set)  # also those that were removed, because earlier reasons quote them
        for binding in self.store.heads("binding"):
            self.links[binding.claim] |= {_name(s.source) for s in self.store.history(binding.selector)}
        self.specs = {(comparisons.method(spec), spec.id): spec for spec in map(comparisons.spec_from, frame.basis.get("pairs", ()))}
        self.evidence: dict[str, r.Evidence] = {}
        self.rests: dict[str, tuple[str, ...]] = {}
        self.captured: dict[str, str] = {}
        self.views: dict[str, View | None] = {}
        self.today = present.Today(self.store, self._view)

    def _view(self, source: str) -> View | None:
        """The capture that the shown state was evaluated with."""
        if source not in self.views:
            ident = self.frame.basis["snapshots"].get(_name(source))
            found = self.store.find(ident) if ident else None
            self.views[source] = view_of(self.store, found) if found is not None else None
        return self.views[source]

    # What a text can quote -------------------------------------------------------------------------------------

    def _pair(self, item: r.Occurrence) -> tuple[str, ...]:
        """All sources that the comparison of this page reads."""
        claim = self.claims[r.split_ref(item.claim)[0]]
        spec = self.specs.get((item.method, (claim.extra or {}).get(item.method, "")))
        return comparisons.sources(spec) if spec else tuple(s.name for s in self.sources.values())  # Nobody knows any more, so it could be each of them.

    def place_rests(self, item: r.Occurrence) -> tuple[str, ...]:
        return tuple(sorted({_name(item.source), *(self._pair(item) if item.method in PAIRED else ())}))

    def proof(self, ref: str) -> r.Evidence:
        if ref not in self.evidence:
            self.evidence[ref] = self.store.get(ref)
        return self.evidence[ref]

    def proof_source(self, item: r.Evidence) -> str:
        """Where it was read, even if the selector names another source by now."""
        if item.snapshot not in self.captured:
            self.captured[item.snapshot] = _name(self.store.get(item.snapshot).source)
        return self.captured[item.snapshot]

    def proof_rests(self, item: r.Evidence) -> set[str]:
        """Where it was read, and every file that decided what it says."""
        return {self.proof_source(item), *(_name(k.removeprefix("file:").partition(" ")[0]) for k in item.dependencies if k.startswith("file:"))}

    def answer_rests(self, item: r.Decision) -> tuple[str, ...]:
        """The page itself, all linked evidence, also that which was set aside, and every file behind it. This holds for all revisions, because the history shows their reasons."""
        if item.id not in self.rests:
            place = self.occurrences[r.split_ref(item.occurrence)[0]]
            found = {*self.place_rests(place), *self.links[r.split_ref(place.claim)[0]]}
            for ref in dict.fromkeys(ref for old in self.store.history(item.id) for ref in old.evidence):
                found |= self.proof_rests(self.proof(ref))
            self.rests[item.id] = tuple(sorted(found))
        return self.rests[item.id]

    # Rows ------------------------------------------------------------------------------------------------------

    def source_rows(self, used: Iterable[str], unread: Collection[str] = ()) -> Iterator[v.Source]:
        """`unread` are sources with a document that nobody could read, or not all of it. Every file of them was captured, and that is not the same."""
        chosen: Mapping[str, str | None] = self.frame.basis["snapshots"]
        for name in sorted({*chosen, *used}):
            source = self.sources[r.named_id("source", name)]
            snapshot = self.store.get(ident) if (ident := chosen.get(name)) else None
            yield v.Source(name=name, role=source.role, kind=source.connector, owner=source.owner, approval=source.approval, languages=source.languages, scope=source.scope, readers=source.readers,
                           revision=snapshot.revision if snapshot else None, snapshot=snapshot.id if snapshot else None, captured_at=read_at(self.store, snapshot) if snapshot else None,
                           completeness="missing" if snapshot is None else "partial" if snapshot.completeness == "complete" and name in unread else snapshot.completeness, files=len(manifest_of(self.store, snapshot).entries) if snapshot else 0)

    @cached_property
    def state(self) -> dict[str, Any]:
        return standing(self.store, self.frame.basis, self.unfound)

    @cached_property
    def unfound(self) -> set[str]:
        return unfound(self.store, self.today)

    @cached_property
    def standings(self) -> dict[str, str]:
        needless, beside = exemption(self.store, self.frame.basis["moment"]), comparing.beside(self.store)
        decided = {r.split_ref(self.decisions[i].occurrence)[0] for i in self.current}
        found = {}
        for item in self.occurrences.values():
            claim = self.claims[r.split_ref(item.claim)[0]]
            found[item.id] = ("removed" if item.state == "removed" else "decided" if item.id in decided or item.method in PAIRED else
                              needless(item) or (stands(beside, item.id) if item.id in beside else "unclassified" if claim.disposition == "unclassified" else "unlinked"))
        return found

    def place_row(self, item: r.Occurrence) -> v.Place:
        claim = self.claims[r.split_ref(item.claim)[0]]
        source, stated = self.sources[item.source], claim.predicate
        return v.Place(id=item.id, claim=item.claim, kind="statement" if item.method not in PAIRED else "page" if item.method == SITE_PAGE else "version", text=claim.text,
                       spot=_spot(source.name, item.path, item.locator), language=item.language, edition=item.edition, state=item.state, found=item.status, standing=self.standings[item.id],
                       scope=claim.scope.inherit(source.scope), rests_on=self.place_rests(item), stated=replace(value_of(stated.value, stated.unit), relation=stated.operator) if stated and stated.value is not None else None,
                       copy_of=item.copy_of, translation_of=item.translation_of, today=_now(now) if (now := self.today.of(item)).became != present.STANDS else None)

    def _old(self, item: r.Finding, places: Iterable[str]) -> tuple[v.Earlier, ...]:
        """What became of the sentences that an earlier audit had read."""
        said = {i: self.today.said(i) for i in places} if item.origin else {}
        return tuple(v.Earlier(place=i, said=words, now=_now(self.today.of(self.occurrences[i], words))) for i, words in said.items() if words)

    def proof_row(self, item: r.Evidence) -> v.Proof:
        selector, observed = self.selectors[item.selector], item.observed
        return v.Proof(id=item.ref, spot=_spot(self.proof_source(item), selector.path, item.locator), status=item.status, excerpt=item.excerpt, snapshot=item.snapshot, limitations=item.limitations, rests_on=tuple(sorted(self.proof_rests(item))),
                       observed=value_of(observed, None if isinstance(observed, (str, Mapping)) else key_unit(selector.key)) if observed is not None else None)

    def _steps(self, item: r.Decision | r.Finding, status: str, written: Collection[str] = ()) -> tuple[v.Step, ...]:
        """Earlier revisions that said something else. `written` holds reasons that a person gave for the answers behind it."""
        told, steps = None, []
        for old in self.store.history(item.id):
            now = (getattr(old, status), old.reason)
            if now == told:
                continue
            told = now
            actor, at = self.store.written(old.ref)
            person = old.origin is not None or old.reason in written or old.kind == "decision" and old.basis != "verified" or old.kind == "finding" and actor != "kazproof" and old.status in ("accepted", "withdrawn", "deferred", "closed", "triaged")
            steps.append(v.Step(revision=old.rev, status=now[0], reason=old.reason, actor=old.actor if old.kind == "decision" else actor, at=old.decided_at if old.kind == "decision" else at, person=person))
        return tuple(steps) if len(steps) > 1 else ()

    def answer_row(self, item: r.Decision, before: Mapping[str, str]) -> v.Answer:
        return v.Answer(id=item.id, revision=item.rev, place=r.split_ref(item.occurrence)[0], question=item.question, verdict=item.verdict, basis=item.basis, method=item.method, actor=item.actor,
                        decided_at=item.decided_at, expires_at=item.expires_at, policy=item.policy, reason=item.reason, evidence=apart_from_itself(self.store, item), rests_on=self.answer_rests(item),
                        current=item.id in self.current, before=before.get(item.id), history=self._steps(item, "verdict"))

    def _differences(self, item: r.Finding) -> Iterator[v.Difference]:
        for ident, keys in sorted(((item.extra or {}).get("members") or {}).items()):
            decision = self.decisions[ident]
            for ref in decision.evidence:
                observed = self.proof(ref).observed
                for point in points_of(observed) if isinstance(observed, Mapping) and "points" in observed else ():
                    if key(point)[:16] in keys:
                        yield v.Difference(place=r.split_ref(decision.occurrence)[0], kind=point.kind, severity=point.severity, told=point.told, written=written(point), shown=point.shown, line=point.line or None,
                                           shown_line=point.shown_line or None, view=point.view)

    def finding_row(self, item: r.Finding, before: Mapping[str, str] | None) -> v.Finding:
        answers = [self.decisions[i] for i in item.decisions]
        places = tuple(dict.fromkeys(r.split_ref(a.occurrence)[0] for a in answers))
        rests: set[str] = set()
        for old in self.store.history(item.id):  # Its words can stem from a page that it no longer concerns.
            rests |= {s for i in old.decisions for s in self.answer_rests(self.decisions[i])}
            rests |= {self.proof_source(self.store.get(x)) for x in (old.extra or {}).get("product", ())}  # what the product did when the finding was opened
            rests |= set(((old.extra or {}).get("deciding") or {}).get("sources", ()))  # what its suggestion names
        written = {old.reason for a in item.decisions for old in self.store.history(a) if old.basis != "verified"}  # A correction takes over the reason of the answer.
        return v.Finding(id=item.id, revision=item.rev, status=item.status, severity=item.severity, type=item.type, title=item.title, detail=item.actual, impact=item.impact if item.impact not in findings.SILENT else "", fix=item.suggested_fix,
                         reason=item.reason, owner=item.owner, cause=item.cause, answers=item.decisions, places=places, questions=tuple(sorted({a.question for a in answers})), rests_on=tuple(sorted(rests)),
                         differences=tuple(self._differences(item)), since=None if before is None else _since(before.get(item.id), item.status), supersedes=item.supersedes,
                         origin=item.origin.id if item.origin else None, audit=item.origin.namespace if item.origin else None, earlier=self._old(item, places), person=item.origin is not None or bool(item.reason) and (item.reason in written or item.status in ("accepted", "withdrawn", "deferred", "closed")),
                         history=self._steps(item, "status", written), judged=judged.by(item, answers))

    def earlier(self, item: r.Cause) -> set[str]:
        """The causes that this one was made of, over all steps."""
        found: set[str] = set()
        todo = [item]
        while todo:
            for ident in (r.split_ref(x.source)[0] for x in todo.pop().lineage):
                if ident not in found:
                    found.add(ident)
                    todo.append(self.store.get(ident))
        return found

    @staticmethod
    def rewordings(item: r.Remediation, shown: Collection[str]) -> tuple[v.Rewording, ...]:
        """What the correction writes, as far as it says it. A page that only has to follow or a place that nobody has written has no new words."""
        return tuple(v.Rewording(place=e.occurrence, before=e.before, after=e.after) for e in item.places if e.way == "text" and e.after.strip() and e.occurrence in shown)

    def cause_row(self, item: r.Cause, rests: Mapping[str, Iterable[str]], before: Mapping[str, str] | None, shown: Collection[str]) -> v.Cause:
        fix = self.store.find(r.make_id("remediation", item.id))
        correction = v.Correction(id=fix.id, status=fix.status, summary=fix.summary, outstanding=tuple(sorted({r.split_ref(o)[0] for o in fix.outstanding})), editor=fix.editor, approved_by=fix.approved_by or "",
                                  verifier=fix.verifier or "", reason=fix.reason, words=self.rewordings(fix, shown)) if fix else None
        since = None
        if before is not None and item.status != before.get(item.id):
            if item.status == "resolved":
                since = "resolved"
            elif item.status in causes.ACTIVE and before.get(item.id) == "resolved":
                since = "reopened"
            elif item.status in causes.ACTIVE and item.id not in before and not any(c in before for c in self.earlier(item)):
                since = "new"
        return v.Cause(id=item.id, title=item.title, mechanism=item.mechanism, remedy=item.remedy, owner=item.owner, status=item.status, findings=tuple(i for i in item.members if i in rests),
                       rests_on=tuple(sorted({s for i in item.members for s in rests.get(i, ())})), since=since, correction=correction)

    # What nobody knows yet ---------------------------------------------------------------------------------------

    def _about(self, kind: str, item: r.Occurrence, ident: str, reason: str, answer: r.Decision | None = None, question: str | None = None, more: Iterable[str] = ()) -> v.Open:
        claim = self.claims[r.split_ref(item.claim)[0]]
        rests = {*(self.answer_rests(answer) if answer else self.place_rests(item)), *more}
        return v.Open(kind=kind, id=ident, spot=_spot(_name(item.source), item.path, item.locator), text=claim.text, reason=reason, place=item.id, answer=answer.id if answer else None,
                      question=answer.question if answer else question, rests_on=tuple(sorted(rests)), person=answer is not None and answer.basis != "verified")

    def _reviews(self) -> Iterator[v.Open]:
        for packet in self.store.heads("packet"):
            if packet.status not in ("open", "claimed"):
                continue
            items = [r.split_ref(i)[0] for i in packet.items]
            place = next((self.occurrences[i] for i in items if i in self.occurrences), None)
            answer = next((self.decisions[i] for i in items if i in self.decisions), None)
            more = [self.proof_source(self.store.get(i)) for i in packet.items if i.startswith("evidence:")]
            if place is None and answer is not None:
                place = self.occurrences[r.split_ref(answer.occurrence)[0]]
            if place is None:
                yield v.Open(kind="recheck", id=packet.id, spot=v.Spot(source=sorted(self.frame.basis["snapshots"])[0], path=""), text="", reason=packet.reason, rests_on=tuple(sorted(s.name for s in self.sources.values())))
            else:
                yield self._about("rejudge" if judged.asks(self.store, packet, bool(self.frame.basis.get("judge"))) else "recheck", place, packet.id, packet.reason, answer, more=more)

    def _answers(self) -> Iterator[v.Open]:
        for ident in sorted(self.current):
            item = self.decisions[ident]
            kind = "undecided" if item.method == "unjudged" else item.verdict
            if kind in ("undecided", "insufficient", "partial"):
                yield self._about(kind, self.occurrences[r.split_ref(item.occurrence)[0]], item.id, item.reason, item)

    def _statements(self) -> Iterator[v.Open]:
        ruling, beside = {s.id for s in self.sources.values() if s.role == "obligation"}, comparing.beside(self.store)
        for item in each([*self.occurrences.values()], MAKING):
            state, claim = self.standings[item.id], self.claims[r.split_ref(item.claim)[0]]
            if state == "removed" or item.method in PAIRED:
                continue
            if state == "unlinked":
                yield self._about("unlinked", item, item.id, "No evidence is linked.")
            if state == "agrees":
                governing = self.occurrences[beside[item.id].governing]
                yield self._about("agrees", item, item.id, f"{_name(governing.source)}/{governing.locator.label()} says the same. Nobody confirmed that both speak of the same thing.", more=[_name(governing.source)])
            if claim.disposition == "unclassified" and state != "decided":  # Also in a governing document: the sentence can be a duty that nobody noticed.
                yield self._about("unclassified", item, item.id, (claim.extra or {}).get("why") or "Nobody classified the statement.")
            if item.id in self.unfound:
                yield self._about("place", item, item.id, LOST.get(self.today.of(item).became) or f"The place of the statement is {item.status}.")
            if state != "decided" and item.source in ruling and item.state == "current" and claim.disposition == "checkable" and claim.modality in ("must", "must_not"):
                yield self._about("duty", item, item.id, "Nobody compared this duty with the product.", question="behavior")

    def _evidence(self) -> Iterator[v.Open]:
        for item in proofs(self.store):
            if item.status in ("resolved", "moved"):
                continue
            selector = self.selectors[item.selector]
            for binding in self.store.referrers(selector.id, kind="binding", role="selector"):
                if binding.role != "none":
                    claim = self.claims[binding.claim]
                    places = [o for o in self.store.referrers(claim.id, kind="occurrence", role="claim") if o.state != "removed"]
                    yield v.Open(kind="evidence", id=item.id, spot=_spot(_name(selector.source), selector.path), text=claim.text, question=binding.question,
                                 reason="; ".join(item.limitations) or f"The evidence is {item.status}.", place=places[0].id if len(places) == 1 else None,
                                 rests_on=tuple(sorted({_name(selector.source), *(_name(o.source) for o in places)})), detail=item.status)

    def _documents(self) -> Iterator[v.Open]:
        for item in each(comparing.work(self.store), MAKING):
            sides = [self.occurrences[i] for i in (item.other, item.governing, item.also) if i]
            told = "; ".join(f"{d.aspect}: {d.governing or '-'} / {d.other or '-'}" for d in item.differences)
            yield v.Open(kind="comparison", id=item.id, spot=_spot(_name(sides[0].source), sides[0].path, sides[0].locator), text=self.claims[r.split_ref(sides[0].claim)[0]].text,
                         reason=item.reason or told or item.relation, place=sides[0].id, question=item.question, rests_on=tuple(sorted({_name(s.source) for s in sides})), detail=item.relation, person=bool(item.reason))

    def _surface(self) -> Iterator[v.Open]:
        for item in surface.recorded(self.store):
            source = _name(item.source)
            for name in (item.extra or {}).get(surface.GAP, ()):
                yield v.Open(kind="undocumented", id=f"{item.id} {name}", spot=v.Spot(source=source, path=item.path), text=name, reason="No statement for readers describes it.", rests_on=(source,))
            for gap in item.inaccessible:
                yield v.Open(kind="unread", id=f"{item.id} {gap.subject}", spot=v.Spot(source=source, path=item.path), text=gap.subject, reason=gap.detail or gap.reason, rests_on=(source,), detail=gap.reason)
        for item in self.store.heads("coverage"):
            if item.method in (surface.METHOD, UNREAD) or item.status in ("checked", "not_inspected") and (item.method == extracting.METHOD_COVERAGE or item.status == "checked"):
                continue
            source = _name(item.source)
            for number, gap in enumerate(item.inaccessible or (r.Gap(subject=item.path, reason=item.status),), 1):
                yield v.Open(kind="unread", id=f"{item.id} {number}", spot=v.Spot(source=source, path=item.path), text=gap.subject, reason=gap.detail or gap.reason, rests_on=(source,), detail=gap.reason)

    def _captures(self) -> Iterator[v.Open]:
        ages = self.frame.basis.get("max_ages", {})
        for name, ident in sorted(self.frame.basis["snapshots"].items()):
            if gap := unread(self.store, r.named_id("source", name)):
                yield v.Open(kind="gap", id=f"source:{name} unread", spot=v.Spot(source=name, path=""), text=name, reason="The source could not be read when it was last asked for. What is known about it is older.", rests_on=(name,), detail=gap.reason)
            elif ident is None:
                yield v.Open(kind="gap", id=f"source:{name}", spot=v.Spot(source=name, path=""), text=name, reason="The source was never captured.", rests_on=(name,), detail="no_snapshot")
            if ident is None:
                continue
            snapshot = self.store.get(ident)
            for number, gap in enumerate(snapshot.gaps, 1):
                yield v.Open(kind="gap", id=f"{ident} {number}", spot=v.Spot(source=name, path=gap.subject), text=gap.subject, reason=gap.detail or gap.reason, rests_on=(name,), detail=gap.reason)
            if name in ages and too_old(self.store, snapshot, ages[name], datetime.fromisoformat(self.frame.now)):
                yield v.Open(kind="gap", id=f"{ident} age", spot=v.Spot(source=name, path=""), text=name, reason=f"The capture of {read_at(self.store, snapshot)[:10]} is older than {ages[name]} days.", rests_on=(name,), detail="too_old")

    def _unexamined(self) -> Iterator[v.Open]:
        """Why a report is incomplete although it has nothing else to ask."""
        if examined(self.state):
            return
        captured = sorted(name for name, ident in self.frame.basis["snapshots"].items() if ident is not None)
        for name in never_read(self.store, captured) or captured:
            yield v.Open(kind="unread", id=f"source:{name} statements", spot=v.Spot(source=name, path=""), text=name, reason="No statement of this source is known, so nothing was examined.", rests_on=(name,), detail="never_read")

    def _unseen(self) -> Iterator[v.Open]:
        """Pictures, empty documents and files that a page leads to in vain, and what is lost with a document that decides and that nobody read. The check is complete with them, and whoever reads the report has to know it."""
        views = {name: view_of(self.store, self.store.get(ident)) for name, ident in self.frame.basis["snapshots"].items() if ident is not None}
        deciding = {name for rule in self.frame.basis.get("rules") or () for name in rule.get("authority", ())}
        for item in listing.unseen(self.store, views, deciding):
            spot = v.Spot(source=item.source, path=item.path)
            shown = ", ".join(item.pages[:3]) + (f" and {len(item.pages) - 3} more" if len(item.pages) > 3 else "")
            told = {"picture": f"It is a picture and stands on {shown}. Nobody read what is in it." if shown else "It is a picture. Nobody read what is in it.", "missing": f"It is linked on {shown}, and it is not there.", "empty": "Nothing stands in it."}.get(item.state)
            if told:
                yield v.Open(kind="unseen", id=f"file:{item.source} {item.path}", spot=spot, text="", reason=told, rests_on=(item.source,), detail=item.state)
            if lost := listing.unheard({"decides": item.decides, "state": item.state}):
                yield v.Open(kind="unseen", id=f"file:{item.source} {item.path} decides", spot=spot, text="", reason=f"{lost}.", rests_on=(item.source,), detail="decides")

    def open_rows(self) -> list[v.Open]:
        rows = [*self._reviews(), *self._answers(), *self._statements(), *self._evidence(), *self._documents(), *self._surface(), *self._captures(), *self._unexamined(), *self._unseen()]
        return sorted(rows, key=lambda x: (v.OPEN_KINDS.index(x.kind), x.spot.source, x.spot.path, x.spot.start_line or 0, x.id, x.question or ""))

    # The whole ---------------------------------------------------------------------------------------------------

    def report(self) -> v.Report:
        known = verdicts = None
        if self.since is not None:
            known = {f.id: f.status for f in self.since.store.heads("finding")}
            verdicts = {d.id: d.verdict for d in decisions(self.since.store)}
        findings = [self.finding_row(f, known) for f in each([*self.store.heads("finding")], MAKING)]
        needed = self.current | {a for f in findings for a in f.answers}
        answers = [self.answer_row(self.decisions[i], verdicts or {}) for i in each(sorted(needed), MAKING)]
        shown = {a.place for a in answers} | {i for i, stands in self.standings.items() if stands != "removed"}
        places = sorted((self.place_row(self.occurrences[i]) for i in each([*shown], MAKING)), key=lambda p: (p.spot.source, p.spot.path, p.spot.start_line or 0, p.id))
        proofs_ = [self.proof_row(self.proof(ref)) for ref in sorted({e for a in answers for e in a.evidence})]
        go_on()
        opened = self.open_rows()
        rests = {f.id: f.rests_on for f in findings}
        before = {c.id: c.status for c in self.since.store.heads("cause")} if self.since else None
        grouped = tuple(self.cause_row(c, rests, before, shown) for c in self.store.heads("cause"))
        used = {x.spot.source for table in (places, proofs_, opened) for x in table}
        sources = tuple(self.source_rows(used, {x.spot.source for x in opened if x.kind == "unread"}))
        came = reach(self.state, "partial" if any(x.kind == "gap" for x in opened) else "complete")
        first = v.Report(project=self.store.project, engine=self.frame.engine, release=__version__, moment=self.frame.basis["moment"], complete=came != "partial", waiting=came == "waiting", baseline=self.frame.state,
                         since=self.since.state if self.since else None, selection={}, left_out={}, sources=sources, judge=bool(self.frame.basis.get("judge")),
                         findings=tuple(sorted(findings, key=lambda f: (not f.outstanding, r.SEVERITIES.index(f.severity), f.owner, f.title, f.id))),
                         places=tuple(places), answers=tuple(answers), proofs=tuple(proofs_), open=tuple(opened), causes=grouped)
        return v.verify(v.counted(first))


def _since(before: str | None, now: str) -> str | None:
    """What happened to a finding after the earlier state. Nothing if it is still as open as it was."""
    waiting = "awaiting_verification"
    if before is None:
        return "new" if now not in (*r.IDLE, waiting) else "passed"
    if before in (*r.IDLE, waiting) and now not in (*r.IDLE, waiting):
        return "reopened"
    if now == before or now not in (*r.IDLE, waiting) or now == "uncompared":  # Nobody settled that one.
        return None
    return "corrected" if now == waiting else now
