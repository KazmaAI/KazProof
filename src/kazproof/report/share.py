"""The part of a report that an audience may see. Only what a permission names gets in, and nothing tells how much is missing.

Rows come from the listed sources. A text is shown if everything that it can quote is listed as well.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import fields, replace
import re
from typing import Any, TypeVar

from ..domain.errors import IntegrityError, InvalidInput, NotPermitted
from ..domain.records import KINDS, SEVERITIES
from ..domain.scope import Scope
from ..evidence.comparisons import IMPACT
from ..permissions import DETAILS, Sharing
from .select import kept
from .texts import VALUES
from .view import PARTS, Answer, Approval, Cause, Correction, Difference, Finding, Open, Place, Proof, Report, Shared, Source, State, Step, counted, verify

Row = TypeVar("Row")
_DIGEST = re.compile(r"(?<![\w-])(?:content:)?[0-9a-f]{12,64}(?![\w-])")
_ID = re.compile(rf"(?<![\w-])(?:{'|'.join(KINDS)}):[\w.:@/-]*\w")
RULED = {"", *(text for sentences in IMPACT.values() for text in sentences.values())}  # effects that a rule names, any other is somebody's opinion
UNTOLD = "[…]"  # stands for a text that has to be there and is not shown
LONG = 8  # Shorter remarks such as `ok` would be found in every other sentence.


def only(item: Row, own: str, **decided: Any) -> Row:
    """A new row of the named fields and nothing else. A field that nobody decided about stops the export, so a later version cannot make one public by accident."""
    kept = own.split()
    if left := sorted({f.name for f in fields(item)} - {*kept, *decided}):
        raise IntegrityError(f"nobody decided whether an audience may see {type(item).__name__}.{left[0]}")
    return type(item)(**{name: getattr(item, name) for name in kept}, **decided)


class Numbers:
    """New names for records, because an ID can tell what its author called it."""

    def __init__(self, keep: bool):
        self.keep, self.known, self.count = keep, {}, {}

    def __call__(self, ident: str) -> str:
        if self.keep:
            return ident
        if ident not in self.known:
            kind = ident.partition(":")[0] if ":" in ident else "record"
            self.count[kind] = self.count.get(kind, 0) + 1
            self.known[ident] = f"{kind}:{self.count[kind]}"
        return self.known[ident]


class Words:
    """Decides about every single text."""

    def __init__(self, report: Report, rule: Sharing):
        self.sources, self.show = set(rule.sources), set(rule.show)
        steps = [s for row in (*report.answers, *report.findings) for s in row.history]
        approvers = {s.approval.by for s in (report.baseline, report.since) if s and s.approval}
        correctors = {getattr(c.correction, k) for c in report.causes if c.correction for k in PARTS}
        people = ({x.actor for x in (*report.answers, *steps)} | approvers | correctors) - {"", "kazproof"}
        self.names = re.compile("|".join(rf"(?<!\w){re.escape(n)}(?!\w)" for n in sorted(people, key=len, reverse=True))) if people else None
        remarks = [a.reason for a in report.answers if a.basis != "verified"] + [s.reason for s in steps if s.person] + [f.reason for f in report.findings if f.person]
        self.remarks = {x.strip() for x in remarks if x.strip()}
        self.others = [f"{s.name}/" for s in report.sources if s.name not in self.sources]

    def covers(self, rests: Iterable[str]) -> bool:
        return set(rests) <= self.sources

    def __call__(self, text: str, rests: Iterable[str], person: bool = False) -> str:
        """The text, or nothing. A rule can repeat what a person wrote, so the words themselves are looked at too."""
        person = person or text.strip() in self.remarks or any(len(x) >= LONG and x in text for x in self.remarks)
        if ("remarks" if person else "explanations") not in self.show or not self.covers(rests) or any(x in text for x in self.others):
            return ""
        if "people" not in self.show and self.names and self.names.search(text):
            return ""
        if "revisions" not in self.show:
            text = _DIGEST.sub(UNTOLD, text)
        return text if "ids" in self.show else _ID.sub(UNTOLD, text)


class Export:
    def __init__(self, report: Report, rule: Sharing):
        self.show, self.words, self.number = set(rule.show), Words(report, rule), Numbers("ids" in rule.show)
        self.report, self.rule = report, rule

    def _sees(self, rests: Iterable[str]) -> bool:
        return "conclusions" in self.show or self.words.covers(rests)

    def rows(self) -> Report:
        """What stays, still with every detail."""
        covers, open_ = self.words.covers, "open" in self.show
        found = kept(self.report, place=lambda p: covers((p.spot.source, *p.rests_on)), answer=lambda a: self._sees(a.rests_on), finding=lambda f: self._sees(f.rests_on) and (f.outstanding or "settled" in self.show),
                     open_=lambda o: open_ and covers((o.spot.source,)) and (covers(o.rests_on) or o.place is not None and self._sees(o.rests_on)))
        # A statement whose answer is left out would only show that there is one.
        answered = {a.place for a in found.answers}
        waiting = {o.place for o in found.open}
        places = tuple(p for p in found.places if p.id in answered or p.id in waiting or open_ and p.standing != "decided")
        proofs = {p.id for p in found.proofs if "evidence" in self.show and covers((p.spot.source, *p.rests_on))}
        answers = tuple(replace(a, evidence=tuple(e for e in a.evidence if e in proofs)) for a in found.answers)
        told = {p.id for p in places}
        causes = tuple(replace(c, correction=c.correction and c.correction.among(told)) for c in found.causes if "remarks" in self.show and covers(c.rests_on))
        named = {c.id for c in causes}
        first = {p.id: (p.spot.source, p.spot.path, p.spot.start_line or 0, p.id) for p in places}
        findings = sorted((f if f.cause in named else replace(f, cause=None) for f in found.findings), key=lambda f: (not f.outstanding, SEVERITIES.index(f.severity), min(first[p] for p in f.places), f.type, f.id))
        return replace(found, findings=tuple(findings), places=places, answers=answers, proofs=tuple(p for p in found.proofs if p.id in proofs), causes=causes,
                       sources=tuple(s for s in found.sources if s.name in self.words.sources))

    # One row each ----------------------------------------------------------------------------------------------------
    # Every field is named, either in the list of those that belong to the row itself or with what decides about it.
    # Places, evidence and causes are only kept if everything that they rest on is listed. Answers, findings and open questions can rest on more.

    def rests(self, names: Collection[str]) -> tuple[str, ...]:
        return tuple(x for x in names if x in self.words.sources)

    def steps(self, items: Iterable[Step], rests: Iterable[str]) -> tuple[Step, ...]:
        return tuple(only(s, "revision status actor at person", reason=self.words(s.reason, rests, s.person)) for s in items) if "people" in self.show else ()

    def source(self, item: Source) -> Source:
        read = "revisions" in self.show
        return only(item, "name role kind approval languages completeness", owner=item.owner if "owners" in self.show else None, scope=item.scope if "scopes" in self.show else Scope(), readers=(),
                    revision=item.revision if read else None, snapshot=self.number(item.snapshot) if read and item.snapshot else None, captured_at=item.captured_at if read else None, files=item.files if read else 0)

    def place(self, item: Place, known: Collection[str]) -> Place:
        other = {k: self.number(i) if (i := getattr(item, k)) in known else None for k in ("copy_of", "translation_of")}
        scoped = "scopes" in self.show
        return only(item, "kind text spot language state found standing stated rests_on today", id=self.number(item.id), claim=self.number(item.claim), scope=item.scope if scoped else Scope(), edition=item.edition if scoped else None, **other)

    def proof(self, item: Proof) -> Proof:
        return only(item, "spot status observed excerpt rests_on", id=self.number(item.id), snapshot=self.number(item.snapshot), limitations=tuple(x for text in item.limitations if (x := self.words(text, item.rests_on))))

    def answer(self, item: Answer) -> Answer:
        people, ruled = "people" in self.show, "explanations" in self.show
        return only(item, "question verdict basis current before", id=self.number(item.id), place=self.number(item.place), evidence=tuple(map(self.number, item.evidence)), rests_on=self.rests(item.rests_on),
                    history=self.steps(item.history, item.rests_on), reason=self.words(item.reason, item.rests_on, item.basis != "verified"), method=item.method if ruled else UNTOLD,
                    policy=item.policy if "ids" in self.show and self.words.covers(item.rests_on) else None, actor=item.actor if people else "", decided_at=item.decided_at if people else None, expires_at=item.expires_at if people else None,
                    revision=item.revision if people else 1)

    def finding(self, item: Finding, places: dict[str, Place]) -> Finding:
        def told(text: str, person: bool = False) -> str:
            return self.words(text, item.rests_on, person or item.origin is not None)
        texts = [places[p].text for p in item.places]
        known = item.type in VALUES["type"] or item.type.partition("/")[0] in ("translation", "publication")
        title = item.title if any(t.startswith(item.title) for t in texts) else told(item.title, True) or texts[0][:300]
        remarks, ids = "remarks" in self.show, "ids" in self.show
        return only(item, "status severity questions since judged", id=self.number(item.id), title=title, detail=told(item.detail), impact=told(item.impact, item.impact not in RULED), fix=told(item.fix, True), reason=told(item.reason, item.person),
                    type=item.type if known or remarks and self.words.covers(item.rests_on) else "imported", owner=item.owner if "owners" in self.show else "unassigned", person=item.person and remarks,
                    cause=self.number(item.cause) if item.cause else None, answers=tuple(map(self.number, item.answers)), places=tuple(map(self.number, item.places)), rests_on=self.rests(item.rests_on),
                    differences=tuple(self.difference(d, places[d.place]) for d in item.differences), history=self.steps(item.history, item.rests_on), supersedes=item.supersedes if ids else None,
                    origin=item.origin if ids and remarks else None, audit=item.audit if ids and remarks else None, earlier=tuple(only(x, "said now", place=self.number(x.place)) for x in item.earlier), revision=item.revision if "people" in self.show else 1)

    def difference(self, item: Difference, place: Place) -> Difference:
        """Both texts stand on pages that the place rests on, and the place is only shown if all of them are listed."""
        return only(item, "kind severity written shown line shown_line view", place=self.number(item.place), told=self.words(item.told, place.rests_on))

    def open(self, item: Open) -> Open:
        return only(item, "kind spot text question detail", id=self.number(item.id), place=self.number(item.place) if item.place else None, answer=self.number(item.answer) if item.answer else None, rests_on=self.rests(item.rests_on),
                    reason=self.words(item.reason, item.rests_on, item.person), person=item.person and "remarks" in self.show)

    def cause(self, item: Cause) -> Cause:
        words = {k: self.words(getattr(item, k), item.rests_on, True) or UNTOLD for k in ("title", "mechanism", "remedy")}
        return only(item, "status rests_on since", correction=self.correction(item, item.correction) if item.correction and "open" in self.show else None, id=self.number(item.id), findings=tuple(map(self.number, item.findings)), owner=item.owner if "owners" in self.show else "unassigned", **words)

    def correction(self, cause: Cause, item: Correction) -> Correction:
        names = {k: getattr(item, k) if "people" in self.show else "" for k in PARTS}
        told = lambda text: self.words(text, cause.rests_on, True)  # noqa: E731
        words = tuple(only(x, "", place=self.number(x.place), before=told(x.before), after=after) for x in item.words if (after := told(x.after)))
        return only(item, "status", words=words, id=self.number(item.id), outstanding=tuple(map(self.number, item.outstanding)), summary=self.words(item.summary, cause.rests_on, True), reason=self.words(item.reason, cause.rests_on, True), **names)

    def state(self, item: State | None) -> State | None:
        return only(item, "label created_at moment", id=self.number(item.id), approval=self.approval(item.approval)) if item else None

    def approval(self, item: Approval | None) -> Approval | None:
        """Everybody may know that an approval was taken back. Otherwise a report would claim more than its authors do."""
        return only(item, "at until standing revoked_at", by=item.by if "people" in self.show else "", reason=self.words(item.reason, (), True)) if item else None

    def report_for(self) -> Report:
        rows = self.rows()
        places = {p.id: p for p in rows.places}
        shared = Shared(audience=self.rule.audience, hidden=tuple(x for x in DETAILS if x not in self.show))
        return verify(counted(only(
            rows, "engine release moment complete waiting judge selection left_out", project=self.rule.title, baseline=self.state(rows.baseline), since=self.state(rows.since), findings=tuple(self.finding(f, places) for f in rows.findings),
            places=tuple(self.place(p, places) for p in rows.places), answers=tuple(map(self.answer, rows.answers)), proofs=tuple(map(self.proof, rows.proofs)), open=tuple(map(self.open, rows.open)), causes=tuple(map(self.cause, rows.causes)),
            sources=tuple(map(self.source, rows.sources)), shared=shared, shown_to=(), name="", totals=())))  # The names of groups inside are nothing for others, and `title` of the permission names the project.


def share(report: Report, rule: Sharing, readers: Iterable[tuple[str, Collection[str]]] = ()) -> Report:
    """`readers` names who may read a source by the project file of today, besides what the shown state says."""
    if report.shared or report.selection:
        raise InvalidInput("only a complete report can be prepared for an audience")
    known = {s.name for s in report.sources}
    if missing := [x for x in rule.sources if x not in known]:
        raise InvalidInput(f"the sharing for {rule.audience} names the source {missing[0]}, which the report does not have")
    for name, allowed in (*((s.name, s.readers) for s in report.sources), *readers):
        if name in rule.sources and allowed and rule.audience not in allowed:
            raise NotPermitted(f"the project keeps the source {name} for {', '.join(allowed)}, so it cannot be shared with {rule.audience}")
    return Export(report, rule).report_for()
