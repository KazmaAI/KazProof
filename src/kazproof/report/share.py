"""The part of a report that an audience may see. Only what a permission names gets in, and nothing tells how much is missing.

Rows come from the listed sources. A text is shown if everything that it can quote is listed as well.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import replace
import re

from ..domain.errors import InvalidInput, NotPermitted
from ..domain.records import KINDS, SEVERITIES
from ..domain.scope import Scope
from ..evidence.comparisons import IMPACT
from ..permissions import DETAILS, Sharing
from .select import kept
from .texts import VALUES
from .view import Answer, Cause, Difference, Finding, Open, Place, Proof, Report, Shared, Source, State, Step, counted, verify

_DIGEST = re.compile(r"(?<![\w-])(?:content:)?[0-9a-f]{12,64}(?![\w-])")
_ID = re.compile(rf"(?<![\w-])(?:{'|'.join(KINDS)}):[\w.:@/-]*\w")
RULED = {"", *(text for sentences in IMPACT.values() for text in sentences.values())}  # effects that a rule names, any other is somebody's opinion
LONG = 8  # Shorter remarks such as `ok` would be found in every other sentence.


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
        people = {x.actor for x in (*report.answers, *steps)} - {"", "kazproof"}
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
            text = _DIGEST.sub("[…]", text)
        return text if "ids" in self.show else _ID.sub("[…]", text)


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
        causes = tuple(c for c in found.causes if "remarks" in self.show and covers(c.rests_on))
        named = {c.id for c in causes}
        first = {p.id: (p.spot.source, p.spot.path, p.spot.start_line or 0, p.id) for p in places}
        findings = sorted((f if f.cause in named else replace(f, cause=None) for f in found.findings), key=lambda f: (not f.outstanding, SEVERITIES.index(f.severity), min(first[p] for p in f.places), f.type, f.id))
        return replace(found, findings=tuple(findings), places=places, answers=answers, proofs=tuple(p for p in found.proofs if p.id in proofs), causes=causes,
                       sources=tuple(s for s in found.sources if s.name in self.words.sources))

    # One row each ----------------------------------------------------------------------------------------------------

    def rests(self, names: Collection[str]) -> tuple[str, ...]:
        return tuple(x for x in names if x in self.words.sources)

    def steps(self, items: Iterable[Step], rests: Iterable[str]) -> tuple[Step, ...]:
        return tuple(replace(s, reason=self.words(s.reason, rests, s.person)) for s in items) if "people" in self.show else ()

    def source(self, item: Source) -> Source:
        if "revisions" not in self.show:
            item = replace(item, revision=None, snapshot=None, captured_at=None, files=0)
        return replace(item, owner=item.owner if "owners" in self.show else None, scope=item.scope if "scopes" in self.show else Scope(), readers=(), snapshot=self.number(item.snapshot) if item.snapshot else None)

    def place(self, item: Place, known: Collection[str]) -> Place:
        other = {k: self.number(i) if (i := getattr(item, k)) in known else None for k in ("copy_of", "translation_of")}
        scoped = "scopes" in self.show
        return replace(item, id=self.number(item.id), claim=self.number(item.claim), scope=item.scope if scoped else Scope(), edition=item.edition if scoped else None, **other)

    def proof(self, item: Proof) -> Proof:
        return replace(item, id=self.number(item.id), snapshot=self.number(item.snapshot), limitations=tuple(x for text in item.limitations if (x := self.words(text, item.rests_on))))

    def answer(self, item: Answer) -> Answer:
        people = "people" in self.show
        return replace(item, id=self.number(item.id), place=self.number(item.place), evidence=tuple(map(self.number, item.evidence)), rests_on=self.rests(item.rests_on), history=self.steps(item.history, item.rests_on),
                       reason=self.words(item.reason, item.rests_on, item.basis != "verified"), policy=item.policy if "ids" in self.show and self.words.covers(item.rests_on) else None,
                       **({} if people else {"actor": "", "decided_at": None, "expires_at": None, "revision": 1}))

    def finding(self, item: Finding, places: dict[str, Place]) -> Finding:
        def told(text: str, person: bool = False) -> str:
            return self.words(text, item.rests_on, person or item.origin is not None)
        texts = [places[p].text for p in item.places]
        known = item.type in VALUES["type"] or item.type.partition("/")[0] in ("translation", "publication")
        title = item.title if any(t.startswith(item.title) for t in texts) else told(item.title, True) or texts[0][:300]
        return replace(item, id=self.number(item.id), title=title, detail=told(item.detail), impact=told(item.impact, item.impact not in RULED), fix=told(item.fix, True), reason=told(item.reason, item.person),
                       type=item.type if known or "remarks" in self.show and self.words.covers(item.rests_on) else "imported", owner=item.owner if "owners" in self.show else "unassigned",
                       cause=self.number(item.cause) if item.cause else None, answers=tuple(map(self.number, item.answers)), places=tuple(map(self.number, item.places)), rests_on=self.rests(item.rests_on),
                       differences=tuple(self.difference(d, places[d.place]) for d in item.differences), history=self.steps(item.history, item.rests_on), supersedes=item.supersedes if "ids" in self.show else None,
                       origin=item.origin if "ids" in self.show and "remarks" in self.show else None, **({} if "people" in self.show else {"revision": 1}))

    def difference(self, item: Difference, place: Place) -> Difference:
        return replace(item, place=self.number(item.place), told=self.words(item.told, place.rests_on))

    def open(self, item: Open) -> Open:
        return replace(item, id=self.number(item.id), place=self.number(item.place) if item.place else None, answer=self.number(item.answer) if item.answer else None, rests_on=self.rests(item.rests_on),
                       reason=self.words(item.reason, item.rests_on, item.person))

    def cause(self, item: Cause) -> Cause:
        words = {k: self.words(getattr(item, k), item.rests_on, True) or "[…]" for k in ("title", "mechanism", "remedy")}
        return replace(item, id=self.number(item.id), findings=tuple(map(self.number, item.findings)), owner=item.owner if "owners" in self.show else "unassigned", **words)

    def state(self, item: State | None) -> State | None:
        return replace(item, id=self.number(item.id)) if item else None

    def report_for(self) -> Report:
        rows = self.rows()
        places = {p.id: p for p in rows.places}
        shared = Shared(audience=self.rule.audience, hidden=tuple(x for x in DETAILS if x not in self.show))
        return verify(counted(replace(
            rows, project=self.rule.title, baseline=self.state(rows.baseline), since=self.state(rows.since), findings=tuple(self.finding(f, places) for f in rows.findings), places=tuple(self.place(p, places) for p in rows.places),
            answers=tuple(map(self.answer, rows.answers)), proofs=tuple(map(self.proof, rows.proofs)), open=tuple(map(self.open, rows.open)), causes=tuple(map(self.cause, rows.causes)),
            sources=tuple(map(self.source, rows.sources)), shared=shared)))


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
