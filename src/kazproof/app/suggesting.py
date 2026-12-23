"""Statements that rules leave to a person, in the form in which a model may be asked about them, and what it suggested. Nothing here asks a model."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace

from ..assist import prose, redact, tasks
from ..assist.contract import Question
from ..domain import records as r
from ..domain.errors import IntegrityError, NotFound
from ..domain.wire import digest, plain
from ..evidence.assess import Assessment, Assessor
from ..evidence.links import PAIRED, decisions, linked
from ..evidence.resolve import EXCERPT
from ..storage.store import Store
from .auditing import waiting

RULES = (tasks.VERSION, prose.VERSION, redact.VERSION)
COMPARED = ("statement", "interface", "invocation")  # evidence that rules compare word by word


@dataclass(frozen=True)
class Item:
    """One statement and question. Equal keys mean that a model would be shown the same."""

    occurrence: r.Occurrence
    question: str | None
    key: str
    sentence: tasks.Sentence
    claim: r.Claim
    passages: tuple[tasks.Passage, ...] = ()
    sources: frozenset[str] = frozenset()  # whose text it would show
    differs: tuple[str, ...] = ()  # what rules found different, without being able to decide
    earlier: tuple[str, str] | None = None  # who decided what about the former evidence


@dataclass(frozen=True)
class Task:
    """One request. Several items can have the same key, because pages repeat statements."""

    ask: Question
    items: tuple[tuple[Item, ...], ...]  # in the order of their names in the request

    @property
    def all(self) -> list[Item]:
        return [x for same in self.items for x in same]


def _sentence(occurrence: r.Occurrence, claim: r.Claim) -> tasks.Sentence:
    scope = {k: v for k, v in {**plain(claim.scope.dims), "effective_from": claim.scope.effective_from, "effective_to": claim.scope.effective_to}.items() if v}
    return tasks.Sentence(claim.text, tuple(claim.context), scope or None, occurrence.id)


def _name(source: str) -> str:
    return source.partition(":")[2]


def passage(worker: Assessor, selector: r.Selector, evidence: r.Evidence) -> tasks.Passage:
    """The words of the evidence itself. Its excerpt is made for tables and is short."""
    at, text = evidence.locator, evidence.excerpt
    whole = selector.form == "statement" or len(text) < EXCERPT
    if selector.form not in ("statement", "inventory", "absence", "page") and at is not None and at.path and evidence.snapshot:
        try:
            data = worker.old_view(evidence.snapshot).data(at.path)
            if own := data[at.start_byte:at.end_byte].decode("utf-8", errors="replace").strip("\r\n"):
                text, whole = own, True
        except (NotFound, IntegrityError):
            pass  # The captured file is gone. What was recorded about it remains.
    if not text.strip() and evidence.observed is not None:
        text = str(plain(evidence.observed))
    return tasks.Passage(selector.form, text[:tasks.LONGEST], whole and len(text) <= tasks.LONGEST, evidence.ref)


def judged(store: Store, worker: Assessor, item: Assessment) -> Item | None:
    """What a model would see about this question, or none if a person has to look for evidence first."""
    aside = {c.ref for c, _ in item.ruling.set_aside} if item.ruling else set()  # It speaks about another version, plan or time, or something governs it.
    ruled_out = {e.selector for e in item.records if e.kind == "evidence" and e.ref in aside}
    decisive = {b.selector for b in linked(store, item.claim.id, item.question) if b.role == "decisive"} - ruled_out
    found = [e for e in item.records if e.kind == "evidence" and e.selector in decisive]
    if item.state == "gone" or item.occurrence.status != "resolved" or not found or len(found) < len(decisive) or any(e.status not in ("resolved", "moved") for e in found):
        return None
    selectors = [store.get(e.selector) for e in found]
    passages = tuple(passage(worker, s, e) for s, e in zip(selectors, found))
    sentence = _sentence(item.occurrence, item.claim)
    key = digest(["judge", RULES, tasks.judging(sentence, item.question, passages).material])
    differs = tuple(c.judgment.reason for c in item.ruling.used if c.form in COMPARED and c.judgment and c.judgment.state == "unknown") if item.ruling else ()
    before = item.decision if item.state == "stale" and item.decision and item.decision.basis == "reviewed" else None
    return Item(item.occurrence, item.question, key, sentence, item.claim, passages, frozenset(map(_name, (item.occurrence.source, *(s.source for s in selectors)))), differs, (before.actor, before.verdict) if before else None)


def undecided(store: Store) -> dict[str, set[str]]:
    """Questions by occurrence that wait for a person: no rule applies, or the evidence changed after somebody decided."""
    result: dict[str, set[str]] = {}
    for packets in waiting(store).values():
        for packet in packets:
            for decision in (store.get(i) for i in packet.items if i.startswith("decision:")):
                result.setdefault(r.split_ref(decision.occurrence)[0], set()).add(decision.question)
    for decision in decisions(store):
        if decision.method == "unjudged":
            result.setdefault(r.split_ref(decision.occurrence)[0], set()).add(decision.question)
    return result


def unclassified(store: Store) -> Iterator[tuple[r.Occurrence, r.Claim]]:
    decided = {r.split_ref(d.occurrence)[0] for d in decisions(store)}
    for claim in map(store.get, store.lookup("disposition", "unclassified", kind="claim")):
        for occurrence in store.referrers(claim.id, kind="occurrence", role="claim"):
            if occurrence.state != "removed" and occurrence.id not in decided:
                yield occurrence, claim


def to_judge(store: Store, worker: Assessor, only: Iterable[str] | None = None) -> tuple[list[Item], int]:
    """Items, and how many statements have no readable evidence that a model could look at."""
    found, without = [], 0
    chosen = None if only is None else set(only)
    for ident, questions in sorted(undecided(store).items()):
        if chosen is not None and ident not in chosen or store.get(ident).method in PAIRED:
            continue
        for item in worker.assess(ident):
            if item.question in questions:
                one = judged(store, worker, item)
                found += [one] if one else []
                without += one is None
    return found, without


def to_classify(store: Store, only: Iterable[str] | None = None) -> list[Item]:
    chosen = None if only is None else set(only)
    found = []
    for occurrence, claim in unclassified(store):
        if chosen is None or occurrence.id in chosen:
            sentence = _sentence(occurrence, claim)
            key = digest(["classify", RULES, sentence.text, sentence.under, sentence.scope])
            found.append(Item(occurrence, None, key, sentence, claim, (), frozenset([_name(occurrence.source)])))
    return found


def _place(item: Item) -> tuple[str, str, int, str]:
    return item.occurrence.source, item.occurrence.locator.path or item.occurrence.path, item.occurrence.locator.start_byte or 0, item.occurrence.id


def together(purpose: str, items: Iterable[Item]) -> list[Task]:
    """Requests in the order of the pages. A sentence that speaks to a model is alone, so that it holds back no other."""
    same: dict[str, list[Item]] = {}
    for item in sorted(items, key=_place):
        same.setdefault(item.key, []).append(item)
    if purpose == "judge":
        return [Task(tasks.judging(x[0].sentence, x[0].question, x[0].passages), (tuple(x),)) for x in same.values()]
    pages: dict[tuple[str, ...], list[tuple[Item, ...]]] = {}
    for group in same.values():
        first = group[0]
        alone = (first.key,) if any(map(prose.addressed, (first.sentence.text, *first.sentence.under))) else ()
        pages.setdefault((*_place(first)[:2], *alone), []).append(tuple(group))
    return [Task(tasks.classifying(x[0].sentence for x in part), tuple(part)) for page in pages.values() for part in (page[n:n + tasks.AT_ONCE] for n in range(0, len(page), tasks.AT_ONCE))]


def proposal_id(item: Item, purpose: str, provider: str) -> str:
    return r.make_id("proposal", purpose, item.occurrence.id, item.question, provider)


def _open(store: Store) -> list[r.Proposal]:
    return [p for p in store.heads("proposal") if p.status == "open"]


def by_place(items: Iterable[r.Proposal]) -> dict[tuple[str, str | None], list[r.Proposal]]:
    result: dict[tuple[str, str | None], list[r.Proposal]] = {}
    for item in items:
        result.setdefault((r.split_ref(item.occurrence)[0], item.question), []).append(item)
    return result


def current(store: Store) -> dict[tuple[str, str | None], list[r.Proposal]]:
    """Open suggestions by occurrence and question, also those about a former state."""
    return by_place(_open(store))


def live(store: Store, worker: Assessor) -> list[r.Proposal]:
    """Open suggestions about statements that still wait, and about exactly the evidence that they have now."""
    items = _open(store)
    asked = {p: {r.split_ref(x.occurrence)[0] for x in items if x.purpose == p} for p in ("judge", "classify")}
    now = {(x.occurrence.id, x.question, x.key) for x in (*(to_judge(store, worker, asked["judge"])[0] if asked["judge"] else ()), *(to_classify(store, asked["classify"]) if asked["classify"] else ()))}
    return [p for p in items if (r.split_ref(p.occurrence)[0], p.question, p.key) in now]


def disputed(about: Iterable[r.Proposal]) -> bool:
    """A rule or another model says something else, so a person looks there first."""
    about = [p for p in about if p.outcome == "proposed"]
    return any(p.against for p in about) or len({p.answer for p in about}) > 1


def settled(item: r.Proposal, taken: r.Proposal | None, actor: str, answer: str, reason: str) -> r.Proposal:
    """A suggestion after a person decided. What this person did not take over is only out of date."""
    if taken is not None and item.id == taken.id:
        return replace(item, status="accepted", actor=actor, remark=reason)
    return replace(item, status="outdated", remark=f"{actor} decided {answer}.")
