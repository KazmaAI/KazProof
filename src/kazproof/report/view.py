"""One versioned view of an audit state. Every format of a report is made from it and from nothing else.

A total is never stored on its own. It is counted from the rows, and `verify` counts it again when a view is read back.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, fields, replace
from hashlib import sha256
from io import BytesIO
import json
import re
from typing import Any, Literal

from ..domain.errors import IntegrityError, UnsupportedSchema
from ..domain.pace import go_on
from ..domain.records import IDLE, FindingStatus, Operator, Owner, Question, Severity, Verdict
from ..domain.scope import Scope
from ..domain.wire import Count, Positive, Structure, Text, Time, build, canonical, loads, plain

FORMAT, SCHEMA = "kazproof.report", 1
NONE = "none"  # stands in totals for a value that is absent

Kind = Literal["statement", "page", "version"]
Standing = Literal["decided", "agrees", "differs", "unlinked", "unclassified", "set aside", "governs", "asserts nothing", "removed"]
OpenKind = Literal["recheck", "rejudge", "undecided", "insufficient", "partial", "comparison", "agrees", "unlinked", "unclassified", "place", "evidence", "undocumented", "unread", "gap", "unseen", "duty"]
Since = Literal["new", "reopened", "corrected", "closed", "withdrawn", "accepted", "passed"]
SINCE = ("new", "reopened", "corrected", "closed", "withdrawn", "accepted", "passed")
OPEN_KINDS = ("recheck", "rejudge", "undecided", "insufficient", "partial", "comparison", "agrees", "unlinked", "unclassified", "place", "evidence", "undocumented", "unread", "gap", "unseen", "duty")
DECISIONS = ("dispute", "approve", "verify", "triage")
PARTS = ("editor", "approved_by", "verifier")  # who takes part in a correction
LIVE = ("candidate", "confirmed", "disputed", "resolved")  # causes that were not replaced by others or given up
HARMLESS = ("unseen", "duty")  # what is told, although an audit is complete with it
WHOLE = {"statements": "statement", "pages": "page", "versions": "version"}  # tables of answers by what they are about


@dataclass(frozen=True)
class Source(Structure):
    name: Text
    role: Question
    kind: Text
    owner: Text | None
    approval: Literal["approved", "draft", "unstated"]
    languages: tuple[Text, ...]
    scope: Scope
    readers: tuple[Text, ...]
    revision: Text | None
    snapshot: Text | None
    captured_at: Time | None
    completeness: Literal["complete", "partial", "unknown", "missing"]
    files: Count


@dataclass(frozen=True)
class Spot(Structure):
    """Where something stands inside a source."""

    source: Text
    path: str
    start_line: Positive | None = None
    end_line: Positive | None = None
    pointer: str | None = None
    page: Positive | None = None
    heading: tuple[str, ...] = ()

    @property
    def inside(self) -> str:
        """The place in the file apart from its lines, such as a page and an area, a cell or a key."""
        return " ".join(x for x in (f"page {self.page}" if self.page else "", self.pointer or "") if x)

    def label(self) -> str:
        where = f"{self.source}/{self.path}" if self.path else self.source
        if self.start_line:
            return f"{where}:{self.start_line}" + (f"-{self.end_line}" if self.end_line and self.end_line != self.start_line else "")
        return f"{where} {self.inside}".rstrip()


@dataclass(frozen=True)
class Value(Structure):
    """A value that can be compared, such as 30 with the unit day."""

    form: Literal["number", "text", "truth", "list", "nothing"]
    value: str
    unit: Text | None = None
    relation: Operator = "eq"  # what a statement says about it, `le` for `at most`


Became = Literal["stands", "changed", "gone", "unread"]
BECAME = ("stands", "unread", "changed", "gone")


@dataclass(frozen=True)
class Today(Structure):
    """What a page says now in place of a recorded sentence. `text` is empty if nothing there resembles it, and `near` tells that it is the most similar sentence and not only what stands at the old line. `corrected` tells that the earlier audit itself recorded it there later, and `valued` that nothing is like the old sentence and only this one has the same value."""

    became: Became
    text: str = ""
    near: bool = False
    line: Positive | None = None
    corrected: bool = False
    valued: bool = False


@dataclass(frozen=True)
class Place(Structure):
    """One statement where a reader meets it, or one whole page that is compared with another one."""

    id: Text
    claim: Text
    kind: Kind
    text: Text
    spot: Spot
    language: Text
    edition: Text | None
    state: Literal["current", "archived", "draft", "removed", "unknown"]
    found: Literal["resolved", "ambiguous", "missing", "unresolved", "inaccessible"]
    standing: Standing
    scope: Scope
    rests_on: tuple[Text, ...]  # every source that the text can quote
    stated: Value | None = None  # what can be checked
    copy_of: Text | None = None
    translation_of: Text | None = None
    today: Today | None = None  # only if the page does not have the words of `text` now


@dataclass(frozen=True)
class Earlier(Structure):
    """What an earlier audit had read at one place, and what became of that sentence. Nobody judged this, only words are compared."""

    place: Text
    said: str
    now: Today


@dataclass(frozen=True)
class Proof(Structure):
    id: Text
    spot: Spot
    status: Literal["resolved", "moved", "ambiguous", "missing", "inaccessible"]
    observed: Value | None
    excerpt: str
    snapshot: Text
    rests_on: tuple[Text, ...]  # every source that the value or the excerpt can come from
    limitations: tuple[Text, ...] = ()


@dataclass(frozen=True)
class Step(Structure):
    """An earlier revision, oldest first. `person` tells that somebody wrote the reason."""

    revision: Positive
    status: Text
    reason: str
    actor: Text
    at: Time | None
    person: bool = False


@dataclass(frozen=True)
class Answer(Structure):
    """What was decided about one question at one place. `rests_on` names every source that the reason can quote."""

    id: Text
    revision: Positive
    place: Text
    question: Question
    verdict: Verdict
    basis: Literal["verified", "imported", "reviewed", "judged"]
    method: Text
    actor: str
    decided_at: Time | None
    expires_at: Time | None
    policy: Text | None
    reason: str
    evidence: tuple[Text, ...]
    rests_on: tuple[Text, ...]
    current: bool = True  # not for one that was replaced or whose statement is gone, which only explains a finding
    before: Verdict | None = None  # in the earlier state that the report is compared with
    history: tuple[Step, ...] = ()


@dataclass(frozen=True)
class Difference(Structure):
    """One way in which a page differs from the one that it belongs to."""

    place: Text
    kind: Text
    severity: Severity
    told: str
    written: str = ""
    shown: str = ""
    line: Positive | None = None
    shown_line: Positive | None = None
    view: str = ""  # the screens, paper or setting that it concerns


@dataclass(frozen=True)
class Finding(Structure):
    id: Text
    revision: Positive
    status: FindingStatus
    severity: Severity
    type: Text
    title: Text
    detail: str
    impact: str  # empty if nobody rated it, then the severity is only the default
    fix: str
    reason: str
    owner: Owner
    cause: Text | None
    answers: tuple[Text, ...]
    places: tuple[Text, ...]
    questions: tuple[Question, ...]
    rests_on: tuple[Text, ...]
    differences: tuple[Difference, ...] = ()
    since: Since | None = None
    supersedes: Text | None = None
    origin: Text | None = None
    person: bool = False  # whether somebody wrote the reason
    history: tuple[Step, ...] = ()
    audit: Text | None = None  # the earlier audit that `origin` is a number of
    earlier: tuple[Earlier, ...] = ()  # one for each place of such a finding
    judged: Literal["rules", "ai", "person", "earlier"] = "rules"  # who said last that this is wrong

    @property
    def became(self) -> str | None:
        """What became of a finding of an earlier audit. It is still there as long as one place has the old sentence."""
        states = {x.now.became for x in self.earlier}
        return next((x for x in BECAME if x in states), None)

    @property
    def outstanding(self) -> bool:
        """Also true for a correction that nobody has verified."""
        return self.status not in IDLE


@dataclass(frozen=True)
class Open(Structure):
    """One thing that nobody knows yet. `id` is the record behind it, and the row number if there is none."""

    kind: OpenKind
    id: Text
    spot: Spot
    text: str
    reason: str
    place: Text | None = None
    answer: Text | None = None
    question: Question | None = None
    rests_on: tuple[Text, ...] = ()
    detail: str = ""  # the kind of a comparison or the reason of a gap
    person: bool = False  # whether the reason quotes somebody


@dataclass(frozen=True)
class Rewording(Structure):
    """What a correction writes at one place. Its `status` tells whether somebody has agreed to it, applied it or verified it."""

    place: Text
    before: str
    after: Text


@dataclass(frozen=True)
class Correction(Structure):
    """What people do about a cause. Whoever wrote a part of it can neither approve nor verify it."""

    id: Text
    status: Text
    summary: str
    outstanding: tuple[Text, ...]  # places that still have to follow
    editor: str = ""
    approved_by: str = ""
    verifier: str = ""
    reason: str = ""
    words: tuple[Rewording, ...] = ()  # only for places whose new words are known

    @property
    def rewritten(self) -> tuple[str, ...]:
        return tuple(x.place for x in self.words)

    def among(self, places: Collection[str]) -> Correction:
        """The same without what concerns other places."""
        return replace(self, outstanding=tuple(p for p in self.outstanding if p in places), words=tuple(x for x in self.words if x.place in places))


@dataclass(frozen=True)
class Cause(Structure):
    id: Text
    title: Text
    mechanism: Text
    remedy: Text
    owner: Owner
    status: Text
    findings: tuple[Text, ...]
    rests_on: tuple[Text, ...]
    since: Literal["new", "reopened", "resolved"] | None = None
    correction: Correction | None = None


@dataclass(frozen=True)
class Approval(Structure):
    """What somebody made of a frozen state. It ends by itself at `until`, whatever `standing` says."""

    at: Time
    until: Time | None
    standing: Literal["current", "superseded", "revoked"]
    revoked_at: Time | None = None
    by: str = ""  # empty if the audience may not see it
    reason: str = ""  # of the approval, or why it was taken back


@dataclass(frozen=True)
class State(Structure):
    """A frozen state that a report shows or is compared with."""

    id: Text
    label: Text
    created_at: Time  # when it was frozen, not when somebody approved it
    moment: Time
    approval: Approval | None = None


@dataclass(frozen=True)
class Shared(Structure):
    """Whom a report was made for, and which kinds of details it leaves out. How much is missing is not told."""

    audience: Text
    hidden: tuple[Text, ...]


@dataclass(frozen=True)
class Tally(Structure):
    """Rows of one table by one property. Each row counts once, so the counts always add up to the total."""

    table: Literal["findings", "outstanding", "affected", "places", "answers", "statements", "pages", "versions", "open", "changes", "causes", "decisions"]
    by: Text
    total: Count
    counts: Mapping[str, Count]


@dataclass(frozen=True)
class Report(Structure):
    project: Text
    engine: Text
    release: Text
    moment: Time
    complete: bool  # whether everything that is required was examined, whatever this report shows of it
    baseline: State | None  # the frozen state that is shown, or none for the newest evaluation
    since: State | None
    selection: Mapping[str, tuple[Text, ...]]  # what the reader asked for, by property
    left_out: Mapping[str, Count]  # rows that the selection leaves out, by table
    sources: tuple[Source, ...]
    findings: tuple[Finding, ...]
    places: tuple[Place, ...]
    answers: tuple[Answer, ...]
    proofs: tuple[Proof, ...]
    open: tuple[Open, ...]
    causes: tuple[Cause, ...]
    totals: tuple[Tally, ...] = ()
    shared: Shared | None = None  # none if it holds everything
    shown_to: tuple[Text, ...] = ()  # the people or groups whose rights decided what was evaluated, or nobody in particular
    name: str = ""  # what people read in place of `project`, if that ID says nothing to them
    waiting: bool = False  # whether there are documents that nobody has read yet, although every question has an answer
    judge: bool = False  # whether an AI judges here what the rules find. Then nothing that only a rule said is a fact

    @property
    def title(self) -> str:
        return self.name or self.project

    @property
    def whole(self) -> bool:
        """Whether anybody may call the audit complete. `complete` alone speaks of the questions that were asked."""
        return self.complete and not self.waiting

    def doubted(self, item: Finding) -> bool:
        """Whether only rules found it, and the judge that has the last word has not looked."""
        return self.judge and item.judged == "rules" and item.outstanding

    @property
    def unjudged(self) -> int:
        return sum(map(self.doubted, self.findings))

    def total(self, table: str, by: str) -> Tally:
        return next(t for t in self.totals if (t.table, t.by) == (table, by))

    def count(self, table: str) -> int:
        return next((t.total for t in self.totals if t.table == table), 0)

    def hides(self, detail: str) -> bool:
        return self.shared is not None and detail in self.shared.hidden


def numbered(text: str) -> tuple[Any, ...]:
    """The order in which people read the numbers of an earlier audit: F-2 stands before F-10."""
    return tuple((0, int(x), "") if x.isdecimal() else (1, 0, x.casefold()) for x in re.findall(r"\d+|\D+", text))


TABLES = ("sources", "findings", "places", "answers", "proofs", "open", "causes")


def scope_text(scope: Scope) -> str:
    parts = [f"{k} {', '.join(v)}" for k, v in sorted(scope.dims.items())]
    if scope.effective_from or scope.effective_to:
        parts.append(f"from {scope.effective_from or 'the start'} until {scope.effective_to or 'further notice'}")
    return "; ".join(parts)


def affected(report: Report) -> Iterator[tuple[Finding, Place]]:
    """Every place of every outstanding finding. A finding that several places share appears once for each."""
    places = {p.id: p for p in report.places}
    return ((f, places[i]) for f in report.findings if f.outstanding for i in f.places)


@dataclass(frozen=True)
class Decision:
    """A step that only a person can take. It follows from the rows, so it is counted and not stored."""

    kind: str
    owner: str
    findings: tuple[Finding, ...]
    cause: Cause | None = None


def explained(answers: Mapping[str, Answer], item: Finding) -> tuple[Any, ...]:
    """Equal for findings that are read together: they have one cause, or the same evidence contradicts them."""
    if item.cause:
        return "cause", item.cause
    cited = tuple(sorted({e for a in item.answers for e in answers[a].evidence}))
    return ("evidence", item.type, item.questions, cited) if cited and not item.differences else ("finding", item.id)


def decisions(report: Report) -> Iterator[Decision]:
    """What has to be decided next. A place that nobody has corrected yet is work and no decision."""
    waiting: dict[str | None, list[Finding]] = {}
    for item in report.findings:
        if item.outstanding:
            waiting.setdefault(item.cause, []).append(item)
    changed: set[str | None] = set()
    for cause in report.causes:
        if not (found := tuple(waiting.get(cause.id, ()))):
            continue
        state = cause.correction.status if cause.correction else ""
        if state in ("applied", "awaiting_verification"):
            changed.add(cause.id)
        if cause.status == "disputed":
            yield Decision("dispute", cause.owner, found, cause)
        if state == "proposed":
            yield Decision("approve", cause.owner, found, cause)
        elif cause.id in changed and not cause.correction.outstanding:
            yield Decision("verify", cause.owner, found, cause)
    answers, owners = {a.id: a for a in report.answers}, {c.id: c.owner for c in report.causes}
    single: dict[tuple[Any, ...], list[Finding]] = {}
    for item in report.findings:
        kind = "triage" if item.status == "open" else "verify" if item.status == "awaiting_verification" and item.cause not in changed else ""
        if kind:
            single.setdefault((kind, owners.get(item.cause, item.owner), *explained(answers, item)), []).append(item)
    for (kind, owner, *_), found in single.items():
        yield Decision(kind, owner, tuple(found))


def _by_place(of: Callable[[Any], Place]) -> dict[str, Callable[[Any], str]]:
    return {"source": lambda x: of(x).spot.source, "language": lambda x: of(x).language, "state": lambda x: of(x).state, "edition": lambda x: of(x).edition or NONE,
            "scope": lambda x: scope_text(of(x).scope) or NONE, "kind": lambda x: of(x).kind}


def _groups(report: Report) -> Iterator[tuple[str, list[Any], Mapping[str, Callable[[Any], str]]]]:
    """Each table with its rows and the properties that they are counted by."""
    places = {p.id: p for p in report.places}
    found = {"status": lambda f: f.status, "severity": lambda f: f.severity, "owner": lambda f: f.owner, "type": lambda f: f.type, "cause": lambda f: f.cause or NONE,
             "question": lambda f: ", ".join(f.questions), "judged": lambda f: f.judged}
    yield "findings", list(report.findings), found
    yield "outstanding", [f for f in report.findings if f.outstanding], found
    yield "affected", list(affected(report)), {"severity": lambda x: x[0].severity, "owner": lambda x: x[0].owner, "cause": lambda x: x[0].cause or NONE, **_by_place(lambda x: x[1])}
    yield "places", [p for p in report.places if p.standing != "removed"], {"standing": lambda p: p.standing, "found": lambda p: p.found, **_by_place(lambda p: p)}
    current = [a for a in report.answers if a.current]
    said = {"verdict": lambda a: a.verdict, "question": lambda a: a.question, "basis": lambda a: a.basis, "source": lambda a: places[a.place].spot.source,
            "language": lambda a: places[a.place].language}
    yield "answers", current, {"kind": lambda a: places[a.place].kind, **said}
    for name, kind in WHOLE.items():
        yield name, [a for a in current if places[a.place].kind == kind], said
    yield "open", list(report.open), {"kind": lambda o: o.kind, "source": lambda o: o.spot.source, "question": lambda o: o.question or NONE}
    live = [c for c in report.causes if c.status in LIVE and c.findings]
    yield "causes", live, {"status": lambda c: c.status, "owner": lambda c: c.owner, "since": lambda c: c.since or NONE}
    if not (report.hides("open") or report.hides("remarks")):
        yield "decisions", list(decisions(report)), {"kind": lambda d: d.kind, "owner": lambda d: d.owner}
    if report.since is not None:
        yield "changes", [f for f in report.findings if f.since], {"since": lambda f: f.since, "owner": lambda f: f.owner, "severity": lambda f: f.severity}


def counted(report: Report) -> Report:
    """The same rows with their totals."""
    return replace(report, totals=tuple(Tally(table=name, by=by, total=len(rows), counts=dict(sorted(Counter(map(of, rows)).items())))
                                        for name, rows, properties in _groups(report) for by, of in properties.items()))


def problems(report: Report) -> list[str]:
    """What does not add up. An empty list is the only good answer."""
    found = []
    known: dict[str, set[str]] = {}
    for name in ("findings", "places", "answers", "proofs", "causes"):
        ids = [x.id for x in getattr(report, name)]
        known[name] = set(ids)
        if len(ids) != len(known[name]):
            found.append(f"{name} contains an ID twice")
    names = {s.name for s in report.sources}

    def linked(rows: Iterable[Any], table: str, name: str) -> None:
        for row in rows:
            value = getattr(row, name)
            for ident in (value,) if isinstance(value, str) else value or ():
                if ident not in known[table]:
                    found.append(f"{row.id} names {ident}, which is not in {table}")
    linked(report.findings, "answers", "answers")
    linked(report.findings, "places", "places")
    linked(report.findings, "causes", "cause")
    found += [f"{f.id} tells about {x.place}, which is none of its places" for f in report.findings for x in f.earlier if x.place not in f.places]
    linked([c.correction for c in report.causes if c.correction], "places", "outstanding")
    linked([c.correction for c in report.causes if c.correction], "places", "rewritten")
    linked(report.answers, "places", "place")
    linked(report.answers, "proofs", "evidence")
    linked(report.open, "places", "place")
    linked(report.open, "answers", "answer")
    linked(report.causes, "findings", "findings")
    found += [f"{x.id} stands in {x.spot.source}, which is not in sources" for table in (report.places, report.proofs, report.open) for x in table if x.spot.source not in names]
    held = {a.id: a.place for a in report.answers}
    found += [f"{f.id} names other places than its answers" for f in report.findings if {held.get(a) for a in f.answers} != {*f.places}]
    if not found and plain(counted(report).totals) != plain(report.totals):
        found.append("the totals do not match the rows")
    return found


def verify(report: Report) -> Report:
    if wrong := problems(report):
        raise IntegrityError(f"the report does not add up: {wrong[0]}")
    return report


_LATER = ("shown_to", "name", "judge")  # fields that an earlier report did not have, so they are only there if they say something


def to_wire(report: Report) -> dict[str, Any]:
    return {"format": FORMAT, "schema": SCHEMA, **{k: v for k, v in plain(report).items() if v or k not in _LATER}}


def checksum(report: Report) -> str:
    """The digest of `to_wire` in its canonical form, one row after the other. The whole text of a large report takes more memory than the report."""
    found, rest = sha256(), {**{f.name: getattr(report, f.name) for f in fields(report)}, "format": FORMAT, "schema": SCHEMA}
    for number, name in enumerate(sorted(k for k, v in rest.items() if v or k not in _LATER)):
        found.update(f"{',' if number else '{'}{canonical(name)}:".encode())
        if name not in TABLES:
            found.update(canonical(rest[name]).encode("utf-8"))
            continue
        found.update(b"[")
        for place, row in enumerate(rest[name]):
            go_on()
            found.update((("," if place else "") + canonical(row)).encode("utf-8"))
        found.update(b"]")
    found.update(b"}")
    return found.hexdigest()


def from_wire(data: Any) -> Report:
    if not isinstance(data, Mapping) or data.get("format") != FORMAT:
        raise UnsupportedSchema("this is no report of KazProof")
    if data.get("schema") != SCHEMA:
        raise UnsupportedSchema(f"report schema {data.get('schema')} is not supported, this release reads {SCHEMA}")
    return verify(build(Report, {k: v for k, v in data.items() if k not in ("format", "schema")}, "report"))


def dumps(report: Report) -> str:
    """The complete view as text. `read` accepts exactly this."""
    return json.dumps(to_wire(report), ensure_ascii=False, indent=1) + "\n"


def encoded(report: Report) -> bytes:
    """The bytes of `dumps`, put together row by row. All rows at once as plain values take more memory than the report."""
    out, rows = BytesIO(), {k: getattr(report, k) for k in TABLES}
    written = lambda value, inside: json.dumps(plain(value), ensure_ascii=False, indent=1).replace("\n", "\n" + " " * inside).encode("utf-8")  # noqa: E731 - a text holds no line end of its own there
    for number, (name, value) in enumerate(to_wire(replace(report, **{k: () for k in TABLES})).items()):
        out.write(b",\n " if number else b"{\n ")
        out.write(json.dumps(name).encode("ascii") + b": ")
        if not rows.get(name):
            out.write(written(value, 1))
            continue
        for place, row in enumerate(rows[name]):
            go_on()
            out.write(b",\n  " if place else b"[\n  ")
            out.write(written(row, 2))
        out.write(b"\n ]")
    out.write(b"\n}\n")
    return out.getvalue()


def read(text: str) -> Report:
    return from_wire(loads(text, "report"))
