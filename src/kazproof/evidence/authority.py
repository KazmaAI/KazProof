"""Who may answer a question, for whom and when. Newer never means more authoritative."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from ..compare.values import Judgment
from ..domain.records import Claim, Occurrence, Part, SourceRecord
from ..domain.scope import ANY, Scope
from ..domain.wire import plain, utc_text
from ..project import Rule

VERSION = "3"  # Part of every dependency key.
OWNERS = {"obligation": "policy", "translation": "translation", "publication": "publication"}


def responsible(question: str, target: SourceRecord, verdict: str = "contradicted") -> str:
    """Who looks first at a statement that is wrong."""
    if verdict == "conflict" or question in ("translation", "publication"):
        return OWNERS.get(question, "unassigned")
    return "product" if target.role == "obligation" else "docs"


@dataclass(frozen=True)
class Candidate:
    """One bound piece of evidence. `judgment` is empty when its place could not be resolved."""

    ref: str
    name: str
    source: SourceRecord
    scope: Scope
    judgment: Judgment | None
    status: str = "resolved"
    form: str = ""


@dataclass
class Ruling:
    verdict: str
    reason: str
    used: list[Candidate] = field(default_factory=list)
    set_aside: list[tuple[Candidate, str]] = field(default_factory=list)
    breakdown: tuple[Part, ...] = ()
    expires_at: str | None = None
    owner: str | None = None


class Authority:
    """Rules of the project. Without a rule, a source answers the question its role names."""

    def __init__(self, rules: Sequence[Rule]):
        self.rules = tuple(rules)

    @staticmethod
    def covers(rule: Rule, claim: Claim) -> bool:
        """`within` names a subject, a parent of it, a context entry, or `all`."""
        within = rule.within.casefold()
        subject = claim.predicate.subject.casefold() if claim.predicate else ""
        return within == "all" or subject == within or subject.startswith(within + ".") or within in (c.casefold() for c in claim.context)

    def matching(self, claim: Claim, question: str) -> list[Rule]:
        return [x for x in self.rules if x.question == question and self.covers(x, claim)]

    def applicable(self, claim: Claim, question: str, target: str) -> list[Rule]:
        return [x for x in self.matching(claim, question) if target in x.targets]

    def outranks(self, claim: Claim, question: str) -> Mapping[str, set[str]]:
        """Every source together with all sources it governs, directly or through others."""
        direct: dict[str, set[str]] = {}
        for rule in self.matching(claim, question):
            for name in rule.authority:
                direct.setdefault(name, set()).update(rule.targets)
        result = {}
        for name in direct:
            seen: set[str] = set()
            pending = list(direct[name])
            while pending:
                item = pending.pop()
                if item not in seen:
                    seen.add(item)
                    pending += direct.get(item, ())
            result[name] = seen
        return result

    def key(self, claim: Claim, question: str) -> Any:
        """The part of the policy that can change this answer."""
        return [[x.id, x.within, list(x.authority), list(x.targets), x.require_approval] for x in self.matching(claim, question)]


def statement_time(scope: Scope, moment: str) -> str:
    """A statement about a closed period is judged inside that period."""
    if scope.effective_from and moment < scope.effective_from:
        return scope.effective_from
    if scope.effective_to and moment >= scope.effective_to:
        return utc_text(datetime.fromisoformat(scope.effective_to) - timedelta(seconds=1))
    return moment


def next_boundary(scopes: Iterable[Scope], moment: str) -> str | None:
    """The first instant after which the same evidence could give another answer."""
    return min((t for s in scopes for t in (s.effective_from, s.effective_to) if t and t > moment), default=None)


def every_version(scope: Scope) -> Scope:
    """What a policy speaks about. It is valid for each version of the product, unless it names some."""
    return scope if "version" in scope.dims else replace(scope, dims={**scope.dims, "version": (ANY,)})


def _within(part: Scope, duty: Scope) -> bool:
    """Whether a duty holds for everything that this evidence is about, such as one of several versions."""
    return every_version(duty).applies_to(part).state == "yes"


def eligible(candidate: Candidate, scope: Scope, question: str, rules: Sequence[Rule], at: str, *, duty: bool = False) -> str:
    """Why evidence cannot answer, or an empty text."""
    source = candidate.source
    if candidate.form == "counterpart":
        return ""  # What a site shows is decided by the site alone.
    if rules:
        if not any(source.name in x.authority for x in rules):
            return f"{source.name} is no authority under rule {', '.join(x.id for x in rules)}"
    elif source.role != question:
        return f"{source.name} answers {source.role}, not {question}"
    if source.approval == "draft":
        return f"{source.name} is a draft"
    if source.approval != "approved" and any(x.require_approval for x in rules):
        return f"{source.name} is not marked as approved"
    if not candidate.scope.effective(at):
        since, until = candidate.scope.effective_from, candidate.scope.effective_to
        if candidate.form == "receipt" and until and at >= until:
            return f"the recorded run is too old since {until[:10]}"
        return f"it takes effect on {since}" if since and at < since else f"it ended on {until}"
    match = candidate.scope.applies_to(scope)
    if match.state != "yes" and not (duty and _within(candidate.scope, scope)):
        return ("it applies to another scope: " if match.state == "no" else "its scope is not settled: ") + "; ".join(match.reasons)
    return ""


def weigh(claim: Claim, occurrence: Occurrence, target: SourceRecord, question: str, candidates: Sequence[Candidate],
          authority: Authority, moment: str, products: Iterable[Scope] = ()) -> Ruling:
    """`products` are the captured versions of the product. A duty has to be met by each of them that it speaks about."""
    scope, duty = claim.scope.inherit(target.scope), target.role == "obligation" and question in ("behavior", "measurement")
    at = statement_time(scope, moment)
    rules = authority.applicable(claim, question, target.name)
    accepted, aside = [], []
    for candidate in candidates:
        why = eligible(candidate, scope, question, rules, at, duty=duty)
        if why:
            aside.append((candidate, why))
        else:
            accepted.append(candidate)
    governs = authority.outranks(claim, question)
    top = []
    for candidate in accepted:
        above = [o.source.name for o in accepted if candidate.source.name in governs.get(o.source.name, ())]
        if above:
            aside.append((candidate, f"{above[0]} governs {candidate.source.name}"))
        else:
            top.append(candidate)
    ruling = _decide(claim, question, target, top, _untested(scope, top, products) if duty else [])
    ruling.set_aside = aside
    ruling.expires_at = next_boundary([scope, *(c.scope for c in candidates)], moment)
    if not top:
        ruling.reason = "No applicable evidence. " + ". ".join(f"{c.name}: {why}" for c, why in aside[:5]) if aside else "No evidence is linked."
    return ruling


def _untested(duty: Scope, top: Sequence[Candidate], products: Iterable[Scope]) -> list[str]:
    """Captured versions of the product that a duty speaks about and no evidence covers."""
    only = lambda scope: Scope(dims={"version": scope.dims.get("version", (ANY,))})  # noqa: E731
    wanted = dict.fromkeys(v for p in products if _within(p, duty) for v in p.dims.get("version", ()) if v != ANY)
    return [v for v in wanted if not any(only(c.scope).applies_to(Scope(dims={"version": (v,)})).state == "yes" for c in top)]


def _decide(claim: Claim, question: str, target: SourceRecord, top: list[Candidate], untested: Sequence[str]) -> Ruling:
    groups: dict[str, list[Candidate]] = {"agrees": [], "disagrees": [], "unknown": [], "unresolved": []}
    for candidate in top:
        groups[candidate.judgment.state if candidate.judgment else "unresolved"].append(candidate)
    agrees, disagrees = groups["agrees"], groups["disagrees"]
    doubt = [f"{c.name}: {c.judgment.reason if c.judgment else 'no rule compares it with the statement' if c.status in ('resolved', 'moved') else f'its place is {c.status}'}" for c in (*groups["unknown"], *groups["unresolved"])]
    tell = lambda items: ". ".join(f"{c.name}: {c.judgment.reason}" for c in items)  # noqa: E731
    apart = all(a.scope.applies_to(d.scope).state == "no" for a in agrees for d in disagrees)  # One version meets a duty, another one breaks it.
    if agrees and disagrees and not apart:
        return Ruling("conflict", f"Equal authorities disagree. {tell([*agrees, *disagrees])}.", [*agrees, *disagrees], owner=responsible(question, target, "conflict"))
    if disagrees:
        rest = f" Still open: {'; '.join(doubt)}." if doubt else ""
        return Ruling("contradicted", f"{tell(disagrees)}.{rest}", disagrees, breakdown=tuple(p for c in disagrees for p in c.judgment.parts), owner=responsible(question, target))
    if doubt or not agrees:
        return Ruling("insufficient", ". ".join(doubt) + "." if doubt else "", [*agrees, *groups["unknown"], *groups["unresolved"]],
                      breakdown=tuple(p for c in groups["unknown"] for p in c.judgment.parts))
    if any(c.judgment.complete for c in agrees):
        return Ruling("supported", f"{tell(agrees)}.", agrees)
    parts = [Part(subject=text, verdict="insufficient", reason=f"This {kind} was not tested by the linked evidence")
             for kind, items in (("condition", claim.conditions), ("exception", claim.exceptions)) for text in items]
    if untested:
        met = Part(subject=claim.predicate.subject if claim.predicate else claim.text[:300], verdict="supported", reason=tell(agrees))
        lost = [Part(subject=f"version {v}", verdict="insufficient", reason="No linked evidence is about this version") for v in untested]
        return Ruling("partial", f"{tell(agrees)}. Not compared with version {', '.join(untested)}.", agrees, breakdown=(met, *lost, *parts))
    if parts:
        value = Part(subject=claim.predicate.subject if claim.predicate else claim.text[:300], verdict="supported", reason=tell(agrees))
        return Ruling("partial", f"{'The value holds' if claim.predicate else tell(agrees)}. {len(parts)} conditions or exceptions are not tested.", agrees, breakdown=(value, *parts))
    return Ruling("supported", f"{tell(agrees)}.", agrees)


def scope_key(scope: Scope, at: str) -> Any:
    """Scope as it matters now. Time that crosses no boundary leaves it unchanged."""
    return [plain(scope), scope.effective(at)]
