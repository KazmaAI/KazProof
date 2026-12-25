"""Findings that one correction settles together.

Equal wording alone is no reason to join two findings. They share a cause if they rest on the same evidence, state the same value and apply
to the same case, or if one event explains them, such as a site that was not published again. Everything else is up to a person.
"""
from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
import re
from typing import Any

from ..compare.values import key_unit, show
from ..domain import records as r
from ..domain.scope import Scope
from ..domain.wire import digest, plain
from ..evidence import judged
from ..evidence.links import PAIRED, SITE_PAGE
from ..evidence.points import Point, key, points_of
from ..extract.text import squash
from ..storage.store import Store

ACTIVE = ("candidate", "confirmed", "disputed")  # causes that findings can belong to


@dataclass(frozen=True)
class Mechanism:
    """Why a finding exists. Findings with an equal `key` have the same cause."""

    key: str
    title: str
    text: str
    remedy: str
    scope: Scope = Scope()


@dataclass(frozen=True)
class Proposal:
    """A group that a rule found. `joins` names the cause that already holds findings of the same kind."""

    id: str
    mechanism: Mechanism
    members: tuple[r.Finding, ...]
    owner: r.Owner
    joins: str | None = None


def outstanding(store: Store) -> Iterator[r.Finding]:
    return (f for f in store.heads("finding") if f.status not in r.IDLE)


def side(findings: Iterable[r.Finding]) -> r.Owner:
    """Who has to act. Nobody is named if the findings do not agree."""
    owners = {f.owner for f in findings}
    return owners.pop() if len(owners) == 1 else "unassigned"


def _seen(store: Store, evidence: r.Evidence, unit: str | None) -> str:
    """The value of the evidence as a person writes it."""
    value = evidence.observed
    if isinstance(value, Mapping) and "value" in value:
        return show(value["value"], value.get("unit") or unit)
    number = isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)
    return show(value, key_unit(store.get(evidence.selector).key) or unit if number else None)[:120]


def _valued(observed: object) -> bool:
    """A policy shows a text and no value, and an option of a program has many facts."""
    return observed is not None and not (isinstance(observed, Mapping) and "value" not in observed)


def mechanism(store: Store, found: r.Finding) -> Mechanism:
    """The best explanation that the records give. A finding without any stands alone."""
    decisions = [store.get(d) for d in found.decisions]
    occurrence = store.get(decisions[0].occurrence)
    if (named := _named(found, decisions)) is not None:
        return named
    if occurrence.method in PAIRED:
        return _pages(store, found, decisions, occurrence)
    first, *others = (stated(store, found, d) for d in decisions)
    return first if all(x.key == first.key for x in others) else _alone(found)


def _named(found: r.Finding, decisions: list[r.Decision]) -> Mechanism | None:
    """The judge read all places and gave each mistake a name. Places with one name and one side that acts belong together."""
    mark = (found.extra or {}).get(judged.MARKED)
    names = {" ".join(x.split()) for x in ([mark["cause"]] if mark else [(d.extra or {}).get("cause") or "" for d in decisions if d.basis == judged.BASIS])}
    if len(names) != 1 or not mark and any(d.basis != judged.BASIS for d in decisions) or not (name := names.pop()):
        return None
    return Mechanism(digest(["judge", name.casefold(), found.owner]), name[:300], mark["reason"] if mark else decisions[0].reason, found.suggested_fix or _remedy(found, ()), Scope())


def stated(store: Store, found: r.Finding, first: r.Decision) -> Mechanism:
    """Why a statement is wrong, by one answer about it."""
    claim = store.get(store.get(first.occurrence).claim)
    evidence = [store.get(e) for e in first.evidence]
    said = [claim.predicate.operator, plain(claim.predicate.value), claim.predicate.unit] if claim.predicate else [squash(claim.text).casefold()]
    fix = squash(found.suggested_fix).casefold()
    duty = bool((found.extra or {}).get("product"))  # A policy asks for what the statement says, so the page stays and the product changes.
    case = [duty, plain(claim.scope), claim.modality, claim.polarity, *(sorted(squash(x).casefold() for x in items) for items in (claim.conditions, claim.exceptions))]
    if evidence:
        rests = sorted(e.selector for e in evidence)
    elif first.citations and fix:  # An earlier audit named the lines and the correction.
        rests, said = sorted(first.citations), []
    else:
        return _alone(found, claim)
    unit = claim.predicate.unit if claim.predicate else None
    seen = {_seen(store, e, unit) for e in evidence} if all(_valued(e.observed) for e in evidence) else set()
    remedy = found.suggested_fix or _remedy(found, seen)
    return Mechanism(digest(["statement", rests, said, fix, case]), found.title, _wrong(store, found, first), remedy, claim.scope)


def _wrong(store: Store, found: r.Finding, answer: r.Decision) -> str:
    """What was wrong. When the newest answer agrees, its reason tells nothing about the mistake, and the last one that disagreed does."""
    if answer.verdict in ("contradicted", "conflict"):
        return answer.reason
    return next((x.reason for x in reversed(list(store.history(answer.id))) if x.verdict in ("contradicted", "conflict")), found.actual or answer.reason)


def _alone(found: r.Finding, claim: r.Claim | None = None) -> Mechanism:
    return Mechanism(digest(["finding", found.id]), found.title, found.actual or found.reason or found.title, found.suggested_fix or _remedy(found, ()), claim.scope if claim else Scope())


def _remedy(found: r.Finding, seen: Collection[str]) -> str:
    if found.type == "conflict":
        return "Decide which of the sources is right."
    if found.owner == "product":
        return "Change the product back, or withdraw the promise where it was made."
    if found.owner == "policy":
        return "Decide what the policy says from now on."
    return f"State {next(iter(seen))} in every place, or show why the statement is right." if len(seen) == 1 else "Correct the statement in every place, or show why it is right."


_RULED = re.compile(r"Decide which of the sources is right\.|Change the product back, or withdraw the promise where it was made\.|Decide what the policy says from now on\."
                    r"|State .+ in every place, or show why the statement is right\.|Correct the statement in every place, or show why it is right\.", re.S)


def renewed(store: Store, cause: r.Cause, found: r.Finding) -> dict[str, str]:
    """The words of a cause that rest on earlier evidence, replaced by those of today. What a person wrote stays."""
    past, why = store.history(found.id), mechanism(store, found)
    result = {}
    if any(x.actual.startswith(cause.mechanism) for x in past):
        result["mechanism"] = why.text
    if _RULED.fullmatch(cause.remedy) or cause.remedy in {x.suggested_fix for x in past}:
        result["remedy"] = why.remedy
    return result


def unpublished(store: Store, found: r.Finding) -> bool:
    """Whether a page of a site is only behind the written one, so that publishing it settles the finding."""
    first = store.get(found.decisions[0])
    return store.get(first.occurrence).method == SITE_PAGE and mechanism(store, found).key == _late((found.extra or {}).get(SITE_PAGE, ""))


def _late(name: str) -> str:
    return digest(["not published", name])


def _pages(store: Store, found: r.Finding, decisions: list[r.Decision], occurrence: r.Occurrence) -> Mechanism:
    """Pages of a site or of a translation. Old text has one reason, whatever each page shows."""
    extra = found.extra or {}
    members, name = extra.get("members") or {}, extra.get(occurrence.method, "")
    points: list[Point] = []
    for decision in decisions:
        for ref in decision.evidence:
            evidence = store.get(ref)
            if isinstance(evidence.observed, Mapping) and "points" in evidence.observed:
                points += [p for p in points_of(evidence.observed) if key(p)[:16] in members.get(decision.id, ())]
    if not points or not all(p.note for p in points):
        remedy = "Correct the site so that readers get what was written, publish it and capture it." if occurrence.method == SITE_PAGE else "Correct the page that is wrong, or confirm that both say the same."
        return replace(_alone(found), remedy=found.suggested_fix or remedy)
    if occurrence.method == SITE_PAGE:
        return Mechanism(_late(name), f"The site {name} shows earlier texts", "The written pages changed and the site was not published again.", "Publish the site again and capture it.")
    page = store.get(store.get(decisions[0].evidence[0]).selector).path
    passages = sorted({squash(p.text or p.shown) for p in points})
    return Mechanism(digest(["not translated", name, page, passages]), f"{page} changed and a version did not follow", f"The original of “{passages[0][:200]}” changed later than its version.", "Translate the passage again in every language that is named.")


def groups(store: Store, findings: Iterable[r.Finding]) -> dict[str, tuple[Mechanism, list[r.Finding]]]:
    return _groups(findings, lambda found: mechanism(store, found))


def _groups(findings: Iterable[r.Finding], mechanism_: Callable[[r.Finding], Mechanism]) -> dict[str, tuple[Mechanism, list[r.Finding]]]:
    result: dict[str, tuple[Mechanism, list[r.Finding]]] = {}
    for found in findings:
        why = mechanism_(found)
        result.setdefault(why.key, (why, []))[1].append(found)
    return result


def proposals(store: Store) -> list[Proposal]:
    """Every outstanding finding without a cause belongs to exactly one proposal."""
    def place(found: r.Finding) -> tuple[Any, ...]:
        """Words in the first language of a source come first, so that a cause has a title in it."""
        where = store.get(store.get(found.decisions[0]).occurrence)
        tags = store.get(where.source).languages
        return tags.index(where.language) if where.language in tags else len(tags), where.source, where.path, where.locator.start_line or 0, found.id

    kept = store.memory("mechanisms", named=True) if hasattr(store, "memory") else {}  # A window asks again after every decision.

    def why_(found: r.Finding) -> Mechanism:
        if found.id not in kept:
            kept[found.id] = store.traced(lambda: mechanism(store, found)) if hasattr(store, "traced") else ((), mechanism(store, found))
        return kept[found.id][1]

    known: dict[str, set[str]] = {}
    alone = []
    for found in outstanding(store):
        if found.cause is None:
            alone.append(found)
        else:
            known.setdefault(why_(found).key, set()).add(found.cause)
    result = []
    for name, (why, members) in _groups(alone, why_).items():
        members.sort(key=place)
        there = known.get(name, set())
        result.append(Proposal(r.make_id("cause", name, *sorted(f.id for f in members)), why_(members[0]), tuple(members), side(members), next(iter(there)) if len(there) == 1 else None))
    return sorted(result, key=lambda p: (r.SEVERITIES.index(min((f.severity for f in p.members), key=r.SEVERITIES.index)), -len(p.members), p.id))


def problems(store: Store) -> list[str]:
    """Causes and findings have to name each other."""
    causes = {c.id: c for c in store.heads("cause")}
    held = {(f, c.id) for c in causes.values() if c.status in (*ACTIVE, "resolved") for f in c.members}
    named = {(f.id, f.cause) for f in store.heads("finding") if f.cause}
    return [f"{finding} belongs to {cause}, which is {causes[cause].status} and does not name it" for finding, cause in sorted(named - held)] + [f"{cause} names {finding}, which belongs to {store.get(finding).cause or 'no cause'}" for finding, cause in sorted(held - named)]
