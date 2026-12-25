"""Versioned records of the verification engine. Immutable values, no I/O.

Every record has a stable opaque ID and a revision. References name the exact kind they point
to. A pinned reference (`claim:x@2`) binds one revision, an open one (`claim:x`) the identity.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, fields
from functools import lru_cache
import re
from typing import Annotated, Any, ClassVar, Literal, get_args, get_origin, get_type_hints

from .errors import InvalidInput, UnsupportedSchema
from .people import same_person
from .scope import Scope
from .wire import (Check, Count, Digest, Positive, Structure, Text, Time, build, canonical, coerce,
                   digest, loads, plain)

SCHEMA = 1
PREFIX = {"occurrence": "occ", "remediation": "fix"}
_BODY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:#/+-]{0,199}")

Question = Literal["behavior", "obligation", "publication", "measurement", "translation"]
Verdict = Literal["supported", "contradicted", "partial", "conflict", "insufficient", "out_of_scope", "no_claim"]  # `no_claim`: somebody looked, and nothing in the sentence can be right or wrong
Severity = Literal["Critical", "High", "Medium", "Low"]
# The same values for whoever lists them. A test compares them with the types.
QUESTIONS = ("behavior", "obligation", "publication", "measurement", "translation")
SEVERITIES = ("Critical", "High", "Medium", "Low")
FindingStatus = Literal["open", "triaged", "proposed", "applied", "awaiting_verification", "closed", "accepted", "withdrawn", "deferred", "uncompared"]
STATUSES = ("open", "triaged", "proposed", "applied", "awaiting_verification", "closed", "accepted", "withdrawn", "deferred", "uncompared")  # `uncompared` is one whose two pages are still there and that the project no longer compares
CLOSED = ("closed", "withdrawn", "accepted")  # findings that need nothing more
IDLE = (*CLOSED, "uncompared")  # and those of which nobody can say anything now
Owner = Literal["docs", "product", "publication", "translation", "policy", "unassigned"]
SIDES = ("docs", "product", "publication", "translation", "policy")  # who can act
OWNERS = (*SIDES, "unassigned")
Completeness = Literal["complete", "partial", "unknown"]


@dataclass(frozen=True)
class RefTo:
    """Marks an annotation as a reference and names the kind it must point to."""

    kind: str
    pinned: bool


def prefix(kind: str) -> str:
    return PREFIX.get(kind, kind)


def make_id(kind: str, *parts: Any) -> str:
    """Deterministic opaque ID from the identity a record had when it was created."""
    return f"{prefix(kind)}:{digest([kind, *parts])[:24]}"


def named_id(kind: str, name: str) -> str:
    """Readable ID for a name chosen by an author, such as a configured source."""
    value = f"{prefix(kind)}:{name}"
    if not is_id(value, kind):
        raise InvalidInput(f"{ascii(name)} cannot name a {kind}, use ASCII letters, digits and _.:#/+-")
    return value


def is_id(value: str, kind: str) -> bool:
    head, _, body = value.partition(":")
    return head == prefix(kind) and bool(_BODY.fullmatch(body))


def split_ref(value: str) -> tuple[str, int | None]:
    name, sep, rev = value.partition("@")
    if sep and (not rev.isdecimal() or not rev.isascii() or rev != str(int(rev)) or int(rev) < 1):
        raise InvalidInput(f"invalid reference {value}")
    return name, int(rev) if sep else None


def _reference(kind: str, pinned: bool) -> Any:
    def valid(value: str) -> bool:
        name, sep, rev = value.partition("@")
        return is_id(name, kind) and (rev.isascii() and rev.isdecimal() and rev[0] != "0" if pinned else not sep)
    label = f"a {kind} {'revision such as ' + prefix(kind) + ':name@1' if pinned else 'ID'}"
    return Annotated[str, Check(label, valid), RefTo(kind, pinned)]


def _relative(value: str) -> bool:
    return (bool(value) and not value.startswith("/") and "\\" not in value and "\0" not in value
            and not re.match(r"[A-Za-z]:", value) and all(p not in ("", ".", "..") for p in value.split("/")))


# A digest whose bytes must exist in the content store of the same workspace.
Blob = Annotated[Digest, RefTo("blob", True)]
RelativePath = Annotated[str, Check("a relative path with forward slashes and no dot segments", _relative)]


@dataclass(frozen=True)
class Origin(Structure):
    """Where a record came from before this workspace, kept verbatim."""

    namespace: Text
    id: Text
    raw: Blob | None = None
    row: Positive | None = None
    run: Text | None = None


class Place:
    """How a place in a file is named, for whoever knows its coordinates."""

    __slots__ = ()
    path: str | None
    start_line: int | None
    end_line: int | None
    pointer: str | None
    page: int | None
    reader: str | None

    @property
    def line(self) -> int | None:
        """The first line in the file itself. The text that was read out of a PDF has lines, the PDF has none."""
        return None if self.reader else self.start_line

    @property
    def inside(self) -> str:
        """Where it is inside of the file: `:12`, `page 3 box 72 60 118 72` or `Prices!B4`."""
        if self.line:
            return f":{self.start_line}" + (f"-{self.end_line}" if self.end_line != self.start_line else "")
        return " ".join(x for x in (f"page {self.page}" if self.page else "", self.pointer or "") if x)

    def label(self) -> str:
        where, inside = self.path or "?", self.inside
        return where + inside if inside.startswith(":") else f"{where} {inside}".rstrip()


@dataclass(frozen=True)
class Locator(Structure, Place):
    """Coordinates inside one captured artifact. Never an identity."""

    path: RelativePath | None = None
    start_line: Positive | None = None
    end_line: Positive | None = None
    start_byte: Count | None = None
    end_byte: Count | None = None
    heading: tuple[str, ...] = ()
    pointer: str | None = None
    page: Positive | None = None
    reader: Text | None = None  # who read the text in which lines and bytes count, if the file has no lines of its own
    confidence: Count | None = None  # percent, if a program recognized the characters in a picture

    def check(self) -> None:
        if self.confidence is not None and self.confidence > 100:
            raise InvalidInput("locator confidence is a percentage")
        for name in ("line", "byte"):
            start, end = getattr(self, f"start_{name}"), getattr(self, f"end_{name}")
            if (start is None) != (end is None) or start is not None and start > end:
                raise InvalidInput(f"locator {name} range must have an ordered start and end")


@dataclass(frozen=True)
class Gap(Structure):
    """Something that was required but could not be inspected."""

    subject: Text
    reason: Text
    detail: str = ""


Operator = Literal["eq", "ne", "lt", "le", "gt", "ge", "in", "contains", "exists", "absent", "matches", "states"]


@dataclass(frozen=True)
class Predicate(Structure):
    """The checkable core of a statement."""

    subject: Text
    operator: Operator
    value: Any = None
    unit: Text | None = None


@dataclass(frozen=True)
class Lineage(Structure):
    relation: Literal["moved", "revised", "split", "merged", "copied", "translated", "supersedes", "imported"]
    source: Text


@dataclass(frozen=True)
class Record:
    kind: ClassVar[str] = ""
    id: str
    rev: Positive
    project: Text

    def __post_init__(self) -> None:
        coerce(self, self.kind)
        if not is_id(self.id, self.kind):
            raise InvalidInput(f"{self.kind}.id expected {prefix(self.kind)}:NAME")
        self.check()

    def check(self) -> None:
        """Override for rules that involve several fields."""

    @property
    def ref(self) -> str:
        return f"{self.id}@{self.rev}"


KINDS: dict[str, type[Record]] = {}


def _register(kind: str):
    def add(cls):
        cls.kind = kind
        KINDS[kind] = cls
        return cls
    return add


@_register("source")
@dataclass(frozen=True)
class SourceRecord(Record):
    name: Text
    connector: Text
    role: Question
    owner: Text | None = None
    languages: tuple[Text, ...] = ()
    revision_policy: Literal["latest", "pinned"] = "latest"
    approval: Literal["approved", "draft", "unstated"] = "unstated"
    scope: Scope = field(default_factory=Scope)
    readers: tuple[Text, ...] = ()


@_register("snapshot")
@dataclass(frozen=True)
class Snapshot(Record):
    source: _reference("source", False)
    revision: Text
    manifest: Blob
    retrieved_at: Time
    adapter: Text
    adapter_version: Text
    completeness: Completeness
    artifacts: Count = 0
    gaps: tuple[Gap, ...] = ()
    parent: _reference("snapshot", False) | None = None
    readers: tuple[Text, ...] = ()

    def check(self) -> None:
        if self.completeness == "complete" and self.gaps:
            raise InvalidInput("a complete snapshot cannot have gaps")
        if self.completeness == "partial" and not self.gaps:
            raise InvalidInput("a partial snapshot must name its gaps")


@_register("artifact")
@dataclass(frozen=True)
class Artifact(Record):
    snapshot: _reference("snapshot", False)
    path: RelativePath
    status: Literal["captured", "binary", "link", "too_large", "unreadable", "changed_while_reading",
                    "submodule", "pointer", "denied"]
    blob: Blob | None = None
    size: Count | None = None
    media_type: Text | None = None
    language: Text | None = None
    detail: str = ""

    def check(self) -> None:
        if self.status in ("captured", "binary") and (self.blob is None or self.size is None):
            raise InvalidInput("a captured artifact needs its digest and size")


@_register("region")
@dataclass(frozen=True)
class Region(Record):
    artifact: _reference("artifact", False)
    form: Text
    locator: Locator
    raw_digest: Digest
    text_digest: Digest
    text: str = ""
    status: Literal["parsed", "unsupported", "malformed", "excluded"] = "parsed"
    detail: str = ""


@_register("coverage")
@dataclass(frozen=True)
class Coverage(Record):
    source: _reference("source", False)
    path: Text
    method: Text
    status: Literal["checked", "partial", "not_inspected", "inaccessible"]
    sample: bool = False
    language: Text | None = None
    completed: tuple[Text, ...] = ()
    excluded: tuple[Gap, ...] = ()
    inaccessible: tuple[Gap, ...] = ()
    reviewer: Text | None = None
    snapshot: _reference("snapshot", False) | None = None
    origin: Origin | None = None
    extra: Any = None

    def check(self) -> None:
        if self.status == "checked" and (self.sample or self.inaccessible):
            raise InvalidInput("a sample or inaccessible content cannot count as checked")


@_register("claim")
@dataclass(frozen=True)
class Claim(Record):
    text: Text
    language: Text
    predicate: Predicate | None = None
    modality: Literal["is", "must", "must_not", "should", "may", "can", "will"] = "is"
    polarity: Literal["positive", "negative"] = "positive"
    quantifier: Text | None = None
    conditions: tuple[Text, ...] = ()
    exceptions: tuple[Text, ...] = ()
    scope: Scope = field(default_factory=Scope)
    context: tuple[str, ...] = ()
    disposition: Literal["checkable", "narrative", "procedure", "example", "unclassified"] = "checkable"
    parent: _reference("claim", False) | None = None
    order: Positive | None = None
    lineage: tuple[Lineage, ...] = ()
    origin: Origin | None = None
    extra: Any = None


@_register("occurrence")
@dataclass(frozen=True)
class Occurrence(Record):
    claim: _reference("claim", True)
    source: _reference("source", False)
    path: Text
    locator: Locator
    language: Text
    edition: Text | None = None
    state: Literal["current", "archived", "draft", "removed", "unknown"] = "current"
    method: Text = "manual"
    snapshot: _reference("snapshot", False) | None = None
    quote_digest: Digest | None = None
    copy_of: _reference("occurrence", False) | None = None
    translation_of: _reference("occurrence", False) | None = None
    status: Literal["resolved", "ambiguous", "missing", "unresolved", "inaccessible"] = "unresolved"
    origin: Origin | None = None
    page: Text | None = None  # new path of the document if it was renamed after the statement was lost
    ended: Time | None = None  # when a later edition of its document takes over


VALUES = ("key", "symbol", "cell")  # selectors that name one value


@_register("selector")
@dataclass(frozen=True)
class Selector(Record):
    source: _reference("source", False)
    form: Literal["file", "lines", "bytes", "quote", "heading", "key", "symbol", "element", "cell", "page",
                  "inventory", "absence", "receipt", "statement", "interface", "invocation", "counterpart"]
    path: Text
    key: Text | None = None
    lines: tuple[Positive, ...] = ()
    quote: str | None = None
    context: tuple[str, ...] = ()
    scope: Scope = field(default_factory=Scope)
    dependency: Literal["value", "context", "policy", "absence", "inventory"] = "value"
    origin: Origin | None = None
    statement: _reference("occurrence", False) | None = None  # a recorded statement of a governing document, followed wherever it moves
    limit: Literal["maximum", "minimum"] | None = None  # what the value is, if its name does not say so
    at: Text | None = None  # where a quote stands, as `kazproof read` names the place, if its words stand in the file more than once

    def check(self) -> None:
        if (self.form == "statement") is (self.statement is None):
            raise InvalidInput("a statement selector names its statement, other selectors do not")
        if self.form == "counterpart" and len(self.context) != 1:
            raise InvalidInput("a counterpart selector names the page it is compared with")
        needs_key = ("key", "symbol", "element", "cell", "inventory", "absence", "receipt", "heading", "interface", "invocation", "counterpart")
        if self.form in needs_key and not self.key:
            raise InvalidInput(f"a {self.form} selector needs a key")
        if self.form in ("lines", "bytes", "page") and (len(self.lines) != 2 or self.lines[0] > self.lines[1]):
            raise InvalidInput(f"a {self.form} selector needs an ordered start and end")
        if self.form == "quote" and not (self.quote or "").strip():
            raise InvalidInput("a quote selector needs the exact quoted text")
        if self.at is not None and self.form != "quote":
            raise InvalidInput(f"only a quote has a place of its own, a {self.form} selector names it already")
        if self.limit is not None and self.form not in VALUES:
            raise InvalidInput(f"only a single value can be a {self.limit}, name it with {' or '.join(VALUES)}")


@_register("binding")
@dataclass(frozen=True)
class Binding(Record):
    """Declares that a claim depends on a selector when answering one question."""

    claim: _reference("claim", False)
    selector: _reference("selector", False)
    question: Question
    role: Literal["decisive", "context", "none"] = "decisive"  # `none` keeps the history of a link that no longer applies
    agreed: Digest | None = None  # over both statements when a person confirmed that they say the same
    method: Text | None = None  # how it came about, empty for a person or an import
    place: _reference("occurrence", False) | None = None  # the only place of the statement that it counts for, if somebody judged that one alone


@_register("evidence")
@dataclass(frozen=True)
class Evidence(Record):
    selector: _reference("selector", False)
    snapshot: _reference("snapshot", False)
    status: Literal["resolved", "moved", "ambiguous", "missing", "inaccessible"]
    locator: Locator | None = None
    content_digest: Digest | None = None
    dependencies: Mapping[str, Digest] = field(default_factory=dict)
    observed: Any = None
    excerpt: str = ""
    limitations: tuple[Text, ...] = ()
    receipt: _reference("receipt", False) | None = None
    page: Text | None = None  # new path of the file if it was renamed after the content was lost

    def check(self) -> None:
        if self.status in ("resolved", "moved") and (self.locator is None or self.content_digest is None):
            raise InvalidInput("resolved evidence needs its location and content digest")


@_register("receipt")
@dataclass(frozen=True)
class Receipt(Record):
    """A recorded test, measurement or inspection. Definitions alone never prove a run."""

    name: Text
    method: Text
    outcome: Literal["passed", "failed", "skipped", "error", "measured"]
    performed_at: Time
    revision: Text | None = None
    environment: Text | None = None
    population: Text | None = None
    value: Any = None
    unit: Text | None = None
    artifact: Blob | None = None
    limitations: tuple[Text, ...] = ()
    scope: Scope = field(default_factory=Scope)


@dataclass(frozen=True)
class Part(Structure):
    subject: Text
    verdict: Verdict
    reason: Text


@_register("decision")
@dataclass(frozen=True)
class Decision(Record):
    occurrence: _reference("occurrence", True)
    question: Question
    verdict: Verdict
    reason: Text
    method: Text
    actor: Text
    decided_at: Time | None = None
    evidence: tuple[_reference("evidence", True), ...] = ()
    citations: tuple[Text, ...] = ()
    policy: Text | None = None
    basis: Literal["verified", "imported", "reviewed", "judged"] = "verified"  # by a rule, by an earlier audit, by a person or by an AI
    role: Text = "rule"
    confidence: Text | None = None
    breakdown: tuple[Part, ...] = ()
    decision_owner: Owner | None = None
    supersedes: _reference("decision", True) | None = None
    dependency_key: Digest | None = None
    expires_at: Time | None = None
    origin: Origin | None = None
    extra: Any = None

    def check(self) -> None:
        if self.basis != "imported":
            if self.decided_at is None:
                raise InvalidInput("a decision made here needs its time, only an imported one may leave it unknown")
            if self.verdict in ("supported", "contradicted") and not self.evidence:
                raise InvalidInput(f"a {self.verdict} verdict needs positive evidence")
            if self.verdict == "conflict" and len(self.evidence) < 2:
                raise InvalidInput("a conflict needs at least two evidence revisions")
        if self.verdict == "partial" and not self.breakdown and self.basis != "imported":
            raise InvalidInput("a partial verdict needs a breakdown of its parts")
        if self.verdict == "out_of_scope" and not self.policy:
            raise InvalidInput("an out_of_scope verdict needs the policy that excludes it")


@_register("finding")
@dataclass(frozen=True)
class Finding(Record):
    decisions: tuple[_reference("decision", False), ...]
    type: Text
    severity: Severity
    title: Text
    impact: Text
    owner: Owner = "unassigned"
    status: FindingStatus = "open"
    reason: str = ""
    actual: str = ""
    suggested_fix: str = ""
    cause: _reference("cause", False) | None = None
    supersedes: _reference("finding", False) | None = None
    origin: Origin | None = None
    extra: Any = None

    def check(self) -> None:
        if not self.decisions:
            raise InvalidInput("a finding needs at least one decision")
        if self.status in ("withdrawn", "accepted", "deferred", "closed") and not self.reason.strip():
            raise InvalidInput(f"a {self.status} finding needs a reason")


@dataclass(frozen=True)
class Contrast(Structure):
    """One aspect in which two statements differ. An empty side does not mention it."""

    aspect: Text
    governing: str = ""
    other: str = ""


@_register("comparison")
@dataclass(frozen=True)
class Comparison(Record):
    """What two statements about the same subject have to do with each other, or what one figure or date lacks. A proposal for a person, never a verdict."""

    question: Question
    relation: Literal["same", "agrees", "conflict", "outdated", "upcoming", "unclear", "qualifier", "missing", "extra", "order", "disagreement", "basis", "stale"]
    key: Digest  # over both statements, so an answer holds until one of them changes
    rule: Text | None = None  # none if no rule says what governs, as between two pages
    governing: _reference("occurrence", False) | None = None
    other: _reference("occurrence", False) | None = None
    also: _reference("occurrence", False) | None = None  # the statement that governs until the other one takes effect
    differences: tuple[Contrast, ...] = ()
    page: Text | None = None  # source and path of another document that the differences name, such as the page that lacks the statement
    since: Time | None = None
    status: Literal["open", "accepted", "dismissed", "closed"] = "open"
    actor: Text | None = None
    reason: str = ""
    role: Text | None = None  # `judge` if an AI answered, and nothing for a person

    def check(self) -> None:
        if self.governing is None and self.other is None:
            raise InvalidInput("a comparison names at least one statement")
        if self.status in ("accepted", "dismissed") and not (self.actor and self.reason.strip()):
            raise InvalidInput("an accepted or dismissed comparison needs its actor and reason")


@dataclass(frozen=True)
class Position(Structure):
    """What somebody said about who has to act."""

    actor: Text
    owner: Owner
    reason: Text
    at: Time


@_register("cause")
@dataclass(frozen=True)
class Cause(Record):
    title: Text
    mechanism: Text
    members: tuple[_reference("finding", False), ...]
    remedy: Text
    owner: Owner = "unassigned"
    scope: Scope = field(default_factory=Scope)
    status: Literal["candidate", "confirmed", "disputed", "split", "merged", "withdrawn", "resolved"] = "candidate"
    reason: str = ""
    lineage: tuple[Lineage, ...] = ()
    origin: Origin | None = None
    positions: tuple[Position, ...] = ()  # of those who disagreed about the owner, oldest first


@dataclass(frozen=True)
class Edit(Structure):
    """What one place needs. Without `after` a person has to write it, or somebody has to act elsewhere."""

    occurrence: Text
    decision: Text  # the revision that said what is wrong
    way: Literal["text", "publish", "product", "policy"]
    before: str = ""
    after: str = ""
    value: Any = None  # that the statement gives afterwards
    note: str = ""


@_register("remediation")
@dataclass(frozen=True)
class Remediation(Record):
    cause: _reference("cause", False)
    status: Literal["proposed", "approved", "rejected", "applied", "awaiting_verification", "verified", "failed",
                    "reopened"]
    editor: Text
    summary: Text
    patch: Blob | None = None
    before: tuple[_reference("snapshot", False), ...] = ()
    after: tuple[_reference("snapshot", False), ...] = ()
    outstanding: tuple[_reference("occurrence", False), ...] = ()
    verifier: Text | None = None
    checks: tuple[_reference("receipt", False), ...] = ()
    approved_by: Text | None = None
    reason: str = ""
    affected: tuple[_reference("occurrence", True), ...] = ()  # every place of the cause as it was when somebody proposed the correction
    places: tuple[Edit, ...] = ()

    def check(self) -> None:
        if self.places and [e.occurrence for e in self.places] != [split_ref(x)[0] for x in self.affected]:
            raise InvalidInput("a correction names what every affected place needs")
        if self.approved_by and same_person(self.approved_by, self.editor):
            raise InvalidInput("somebody else than the editor approves a correction")
        if self.status == "verified":
            if not self.verifier or same_person(self.verifier, self.editor):
                raise InvalidInput("verification needs a verifier other than the editor")
            if self.outstanding or not self.after or not self.checks:
                raise InvalidInput("verification needs a new revision, checks and no outstanding occurrences")


@dataclass(frozen=True)
class Remainder(Structure):
    """Something that was still open when a state was approved."""

    reason: Text
    count: Positive


@_register("baseline")
@dataclass(frozen=True)
class Baseline(Record):
    """A frozen state with the label `audit`, or what somebody made of one. An approval names its state as parent."""

    label: Literal["audit", "provisional", "exceptions", "clean"]
    manifest: Blob
    snapshots: tuple[_reference("snapshot", False), ...]
    engine: Text
    policy: Digest
    created_at: Time
    parent: _reference("baseline", False) | None = None
    open_findings: Count = 0
    unknowns: Count = 0
    exceptions: tuple[_reference("finding", False), ...] = ()
    approved_by: Text | None = None
    expires_at: Time | None = None
    reason: str = ""
    frozen_by: Text | None = None
    left_open: tuple[Remainder, ...] = ()
    revoked_by: Text | None = None
    revoked_at: Time | None = None
    judged: Count = 0  # verdicts of an AI in it, so that whoever approves it knows

    def check(self) -> None:
        if self.label == "clean":
            if self.open_findings or self.unknowns or self.exceptions or self.left_open:
                raise InvalidInput("a clean baseline cannot carry open findings, unknowns or exceptions")
            if not self.approved_by:
                raise InvalidInput("a clean baseline needs an approver")
        if self.label == "exceptions" and (self.left_open or not (self.exceptions and self.expires_at and self.approved_by)):
            raise InvalidInput("a baseline with exceptions needs its exceptions, an approver and an expiry, and leaves nothing else open")
        if self.label == "provisional" and not (self.expires_at and self.approved_by):
            raise InvalidInput("a provisional baseline needs an approver and an expiry")
        if (self.revoked_by is None) != (self.revoked_at is None) or self.revoked_by and self.label == "audit":
            raise InvalidInput("a revoked approval needs a person and a time, and a frozen state cannot be revoked")


@_register("run")
@dataclass(frozen=True)
class Run(Record):
    operation: Text
    input_digest: Digest
    engine: Text
    status: Literal["running", "staged", "completed", "failed", "cancelled", "abandoned"]
    started_at: Time
    attempt: Positive = 1
    cursor: Count = 0
    finished_at: Time | None = None
    predecessor: _reference("run", False) | None = None
    diagnostics: tuple[Gap, ...] = ()
    stats: Any = None


@_register("packet")
@dataclass(frozen=True)
class Packet(Record):
    """Bounded review work handed to a person or agent. It grants no write access."""

    run: _reference("run", False)
    ordinal: Positive
    reason: Text
    items: tuple[Text, ...]
    status: Literal["open", "claimed", "answered", "expired"] = "open"
    assignee: Text | None = None
    purpose: Literal["recheck", "review", "assist"] = "review"


Money = Annotated[str, Check("an exact amount such as 0.0125", lambda v: bool(re.fullmatch(r"\d{1,30}(\.\d{1,12})?", v, re.ASCII)))]


USAGES = ("sent", "answered", "refused", "invalid", "busy", "timeout", "failed", "cancelled")


@_register("usage")
@dataclass(frozen=True)
class Usage(Record):
    """One request to a model. It is written before anything is sent, so that an interrupted one counts as well."""

    run: _reference("run", False)
    ordinal: Positive
    provider: Text  # its name in the permission file
    model: Text
    purpose: Literal["classify", "judge", "trial", "check"]
    status: Literal["sent", "answered", "refused", "invalid", "busy", "timeout", "failed", "cancelled"]
    request: Blob  # exactly what was sent, after everything private was taken out
    permission: Digest  # of the file that allowed it
    retention: Text
    started_at: Time
    attempt: Positive = 1
    response: Blob | None = None
    finished_at: Time | None = None
    input_tokens: Count = 0
    output_tokens: Count = 0
    cost: Money = "0"
    currency: str = ""
    counted: Literal["reserve", "report", "nothing"] = "reserve"  # the most that it can have used, what the provider told, or no work
    served_by: Text | None = None  # the model that the answer names
    simulated: bool = False
    redacted: Mapping[str, Count] = field(default_factory=dict)
    items: tuple[Text, ...] = ()  # the statements that it was about
    detail: str = ""

    def check(self) -> None:
        if (self.status == "sent") != (self.finished_at is None):
            raise InvalidInput("a request is finished as soon as it has any other status than sent")
        if self.status == "answered" and self.response is None:
            raise InvalidInput("an answered request keeps its answer")


@dataclass(frozen=True)
class Cited(Structure):
    """Words that a model says it found in one of the passages that it was shown."""

    passage: Text
    quote: str
    status: Literal["verbatim", "altered", "unknown"]  # there word by word, not there, or no such passage
    evidence: _reference("evidence", True) | None = None


@_register("proposal")
@dataclass(frozen=True)
class Proposal(Record):
    """What a model suggests about one statement. It decides nothing, and no rule reads it."""

    run: _reference("run", False)
    purpose: Literal["classify", "judge"]
    occurrence: _reference("occurrence", True)
    key: Digest  # of everything that the answer depends on
    provider: Text
    model: Text
    outcome: Literal["proposed", "unresolved"]
    reason: Text  # of the model, or why there is no usable answer
    proposed_at: Time
    question: Question | None = None
    answer: Text | None = None  # a verdict or a disposition
    citations: tuple[Cited, ...] = ()
    usage: _reference("usage", False) | None = None  # none if nothing was sent
    simulated: bool = False
    against: tuple[Text, ...] = ()  # what speaks against it by rule
    status: Literal["open", "accepted", "dismissed", "outdated"] = "open"
    actor: Text | None = None
    remark: str = ""

    def check(self) -> None:
        if (self.outcome == "proposed") != (self.answer is not None):
            raise InvalidInput("a proposal has an answer, and something unresolved has none")
        if (self.purpose == "judge") != (self.question is not None):
            raise InvalidInput("a verdict answers a question, a classification does not")
        if (self.status in ("accepted", "dismissed")) != (self.actor is not None):
            raise InvalidInput("a person settles a proposal")

    @property
    def served_as(self) -> str:
        return f"{self.provider}: {self.model}"


@_register("event")
@dataclass(frozen=True)
class Event(Record):
    """One committed change. Events form a digest chain and are never edited."""

    sequence: Positive
    operation: Text
    actor: Text
    time: Time
    content: Digest
    subjects: Count
    reason: str = ""
    previous: Digest | None = None


def to_wire(record: Record) -> dict[str, Any]:
    return {"schema": SCHEMA, "kind": record.kind, **plain(record)}


_LATER = {"binding": ("place",), "comparison": ("role",), "baseline": ("judged",)}  # Fields that came later. Without a value they are left out, so that a record of an earlier version is still the same text.


def dump(record: Record) -> str:
    left = [n for n in _LATER.get(record.kind, ()) if not getattr(record, n)]
    return canonical({"schema": SCHEMA, "kind": record.kind,
                      **{f.name: getattr(record, f.name) for f in fields(record) if f.name not in left}})


def from_wire(data: Any, where: str = "record") -> Record:
    if not isinstance(data, Mapping):
        raise InvalidInput(f"{where} expected an object")
    version = data.get("schema")
    if type(version) is not int:
        raise InvalidInput(f"{where} needs an integer schema version")
    if version != SCHEMA:
        raise UnsupportedSchema(f"{where} uses schema {version}, this release reads schema {SCHEMA}")
    kind = data.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        raise InvalidInput(f"{where} has an unknown record kind")
    return build(KINDS[kind], {k: v for k, v in data.items() if k not in ("schema", "kind")}, kind)


def load(text: str, where: str = "record") -> Record:
    return from_wire(loads(text, where), where)


@lru_cache(maxsize=None)
def _reference_fields(cls: type) -> tuple[tuple[str, RefTo, bool], ...]:
    def find(hint: Any, many: bool) -> Iterator[tuple[RefTo, bool]]:
        if get_origin(hint) is Annotated:
            yield from ((a, many) for a in get_args(hint)[1:] if isinstance(a, RefTo))
        else:
            for arg in get_args(hint):
                yield from find(arg, many or get_origin(hint) is tuple)
    hints = get_type_hints(cls, include_extras=True)
    return tuple((f.name, *found) for f in fields(cls) for found in find(hints[f.name], False))


def references(record: Record) -> Iterator[tuple[str, str, int | None, str]]:
    """Yield field, target ID, pinned revision and expected kind for each reference."""
    for name, target, many in _reference_fields(type(record)):
        if target.kind == "blob":
            continue
        value = getattr(record, name)
        for item in value if many else (() if value is None else (value,)):
            ident, rev = split_ref(item)
            yield name, ident, rev, target.kind


def blobs(record: Record) -> Iterator[str]:
    """Digests named by the record itself. Members listed inside a manifest are not included."""
    for name, target, _ in _reference_fields(type(record)):
        if target.kind == "blob" and (value := getattr(record, name)) is not None:
            yield value
    origin = getattr(record, "origin", None)
    if origin is not None and origin.raw is not None:
        yield origin.raw


WITH_CONTENT = tuple(sorted(kind for kind, cls in KINDS.items() if any(target.kind == "blob" for _, target, _ in _reference_fields(cls))))  # kinds that name content in a field of their own


def check_references(items: Iterable[Record]) -> None:
    """Validate a closed set of records. Reports the first broken reference by name."""
    known: dict[str, set[int]] = {}
    items = list(items)
    for item in items:
        revisions = known.setdefault(item.id, set())
        if item.rev in revisions:
            raise InvalidInput(f"duplicate record {item.ref}")
        revisions.add(item.rev)
    for item in items:
        for name, ident, rev, _ in references(item):
            if ident not in known or rev is not None and rev not in known[ident]:
                target = ident if rev is None else f"{ident}@{rev}"
                raise InvalidInput(f"{item.ref} {name} points to missing {target}")


def pair_digest(governing: Claim, other: Claim) -> str:
    """Identifies what two statements say, so that an answer about them ends when one of them changes."""
    return digest([[c.text, *(plain(getattr(c, name)) for name in MATERIAL)] for c in (governing, other)])


MATERIAL = ("predicate", "modality", "polarity", "quantifier", "conditions", "exceptions", "scope")


def claim_change(old: Claim, new: Claim) -> Literal["unchanged", "wording", "material"]:
    """A material change needs fresh decisions. New wording alone needs a wording review."""
    if any(plain(getattr(old, name)) != plain(getattr(new, name)) for name in MATERIAL):
        return "material"
    return "unchanged" if old.text == new.text else "wording"


def examples(moment: str) -> list[Record]:
    """One small fictional instance of the kinds that are easy to get wrong. Used by documentation and tests."""
    zero = "0" * 64
    common = dict(rev=1, project="sample-help")
    return [
        Artifact(id="artifact:guide", snapshot="snapshot:v2", path="guide.md", status="captured", blob=zero, size=12,
                 media_type="text/markdown", language="en", **common),
        Region(id="region:guide-2", artifact="artifact:guide", form="paragraph",
               locator=Locator(path="guide.md", start_line=2, end_line=2, heading=("Settings",)),
               raw_digest=zero, text_digest=zero, text="Retention is 30 days.", **common),
        Coverage(id="coverage:guide", source="source:help", path="guide.md", method="manual", status="partial",
                 sample=True, completed=("1-4",), inaccessible=(Gap(subject="5-9", reason="login required"),), **common),
        Binding(id="binding:retention", claim="claim:retention", selector="selector:defaults", question="behavior",
                **common),
        Receipt(id="receipt:export-test", name="export command", method="integration test", outcome="passed",
                performed_at=moment, revision="2", environment="fixture", **common),
        Finding(id="finding:retention", decisions=("decision:17",), type="stale-value", severity="High",
                title="Guide still promises 30 days", impact="Readers expect data that is already deleted.",
                owner="docs", **common),
        Comparison(id="comparison:retention", rule="policy", question="obligation", relation="conflict", key=zero, governing="occ:policy-3",
                   other="occ:help-en-8", differences=(Contrast(aspect="value", governing="14 days", other="30 days"),), **common),
        Cause(id="cause:retention", title="Default changed", mechanism="retention.days changed from 30 to 14",
              members=("finding:retention",), remedy="State 14 days for the basic plan", **common),
        Remediation(id="fix:retention", cause="cause:retention", status="proposed", editor="writer-1",
                    summary="Replace 30 with 14 in the current guide", **common),
        Baseline(id="baseline:v2", label="audit", manifest=zero, snapshots=("snapshot:v2",), engine="0",
                 policy=zero, created_at=moment, open_findings=1, **common),
        Run(id="run:1", operation="observe", input_digest=zero, engine="0", status="completed", started_at=moment,
            finished_at=moment, stats={"direct": 1}, **common),
        Packet(id="packet:1", run="run:1", ordinal=1, reason="changed evidence", items=("claim:retention",), **common),
        Usage(id="usage:1", run="run:1", ordinal=1, provider="local", model="small-model", purpose="judge", status="answered", request=zero, response=zero, permission=zero,
              retention="Nothing leaves this computer.", started_at=moment, finished_at=moment, input_tokens=900, output_tokens=60, cost="0.0012", currency="USD", counted="report",
              redacted={"email": 1}, items=("occ:help-en-8",), **common),
        Proposal(id="proposal:1", run="run:1", purpose="judge", occurrence="occ:help-en-8@1", question="behavior", key=zero, provider="local", model="small-model", outcome="proposed",
                 answer="contradicted", reason="The settings keep data for 14 days.", proposed_at=moment, usage="usage:1",
                 citations=(Cited(passage="E1", quote="days = 14", status="verbatim", evidence="evidence:defaults@1"),), **common),
        Event(id="event:1", sequence=1, operation="init", actor="operator", time=moment, content=zero, subjects=1,
              **common),
    ]
