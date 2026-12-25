"""What an AI agent judged. Its verdict is a decision like that of a person, and it counts as long as the judge is on and nothing that it rests on has changed.

A person wins over the judge, and the judge over the rules. Nothing is ever taken out of the history: with the judge off its verdicts stay there and stop counting.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any

from ..domain import records as r
from ..domain.wire import plain
from ..storage.store import Store
from .links import JUDGED, PAIRED, decisions
from .points import ANSWERS, said_of

ROLE = "judge"
METHOD = BASIS = JUDGED  # of a decision, and the method of evidence that a judge named
WHOLE = PAIRED  # methods of statements about two whole pages
SPOKEN = ("review", METHOD)  # methods of decisions by somebody who read the sentence and its evidence, and not by a rule
RULES, AI, PERSON, EARLIER = "rules", "ai", "person", "earlier"
WHO = {"verified": RULES, "judged": AI, "reviewed": PERSON, "imported": EARLIER}  # by the basis of a decision
MARKED = "judged"  # in `extra` of a finding about two languages, what the judge said about this one difference
SILENT = "judge_off"  # in `extra` of a decision that a rule made because the judge was switched off


def who(decision: r.Decision) -> str:
    return WHO[decision.basis]


def by_person(item: r.Finding, answers: Iterable[r.Decision]) -> bool:
    """Whether a person spoke of the differences that this finding is about, and not only of the whole pages."""
    members, said = (item.extra or {}).get("members") or {}, {d.id: said_of(d) for d in answers}
    return any(members.values()) and all(k in said.get(ident, {}) for ident, keys in members.items() for k in keys)


def by(item: r.Finding, answers: Iterable[r.Decision]) -> str:
    """Who said last that this is wrong. Of several places the least sure one counts."""
    if by_person(item, answers := list(answers)):
        return PERSON
    if MARKED in (item.extra or {}):
        return AI
    found = {who(a) for a in answers if a.basis != BASIS or "members" not in (item.extra or {})} or {RULES}
    if item.status in ("triaged", "proposed", "applied") and found <= {RULES, PERSON}:
        return PERSON  # Somebody confirmed it, or wrote a correction.
    return next(x for x in (RULES, EARLIER, AI, PERSON) if x in found)


def doubted(item: r.Finding, answers: Iterable[r.Decision], on: bool) -> bool:
    """Whether only rules found it, and the judge that has the last word has not looked."""
    return on and item.status not in r.IDLE and by(item, answers) == RULES


def verdicts(store: Store) -> int:
    """How many answers an AI gave that count now, also those about single differences of two pages and about two documents."""
    whole = [d for d in decisions(store) if d.basis == BASIS]
    told = {c for d in whole for c in (d.extra or {}).get("comparisons", ())}
    return sum("differences" not in (d.extra or {}) for d in whole) + sum(MARKED in (f.extra or {}) and by(f, map(store.get, f.decisions)) == AI for f in store.heads("finding")) + sum(c.role == ROLE and c.id not in told for c in store.heads("comparison"))


CLAIMED, FINE = ("contradicted", "conflict", "outdated", "disagreement", "different"), ("supported", "same", "agrees")  # what rules say if something is wrong in their eyes, and if nothing is


def opposed(before: str, verdict: str) -> bool:
    """Whether the judge says the opposite of what rules had said."""
    wrong = verdict in ("contradicted", "conflict", "different")
    return before in CLAIMED and not wrong or before in FINE and wrong


def before(store: Store, decision: r.Decision) -> dict[str, str]:
    """What rules or an earlier audit had said until the judge answered. The words are read from the history, so they are hidden with what they rest on."""
    said = (decision.extra or {}).get("rules") or {}
    for old in reversed(store.history(decision.id)):
        if old.rev < decision.rev and old.basis in ("verified", "imported"):
            return {"says": old.verdict if old.method != "unjudged" else "undecided", "why": old.reason, "by": who(old)}
    return {"says": said.get("says", ""), "why": "", "by": said.get("by", RULES)}


def last(store: Store, head: r.Decision | None) -> r.Decision | None:
    """The newest verdict of the judge about this question, unless a person has answered after it."""
    if head is None or head.basis in ("reviewed", BASIS) or head.rev == 1:
        return head if head is not None and head.basis == BASIS else None
    for item in reversed(store.history(head.id)):
        if item.basis == "reviewed":
            return None
        if item.basis == BASIS:
            return item
    return None


def summed(store: Store, now: Any, old: r.Decision, said: Mapping[str, Mapping[str, str]], at: str, actor: str = "") -> r.Decision | None:
    """The verdict about two whole pages when the judge or a person has spoken of each of their differences. `said` is what people said about single ones, and `now` how the pages compare. Nothing if the judge has not spoken here, or somebody still has to."""
    if not actor and (old.basis != BASIS or "differences" not in (old.extra or {})):
        return None
    found = [f for f in store.referrers(old.id, kind="finding", role="decisions") if (f.extra or {}).get("members")]
    own = [f.extra["members"].get(old.id) or () for f in found]
    marks = [(f.extra or {}).get(MARKED) for f in found]
    people = [[said[k] for k in keys] if keys and all(k in said for k in keys) else [] for keys in own]
    if not any(m and not p for m, p in zip(marks, people)) or not all(m or p or f.status in r.IDLE for m, p, f in zip(marks, people, found)):
        return None
    if any(p.verdict == "insufficient" for p in (old.breakdown or ())):
        return None
    told = [(any(x["verdict"] != "supported" for x in p), x["reason"]) for p in people for x in p[:1]] + [(m["verdict"] in ("different", "insufficient"), m["reason"]) for m, p in zip(marks, people) if m and not p]
    wrong = [why for bad, why in told if bad]
    before_ = {"says": old.verdict, "by": who(old)} if old.basis != BASIS else plain((old.extra or {}).get("rules"))
    return replace(old, rev=old.rev + 1, occurrence=now.occurrence.ref, verdict="contradicted" if wrong else "supported", reason=". ".join(dict.fromkeys(x.rstrip(".") for x in wrong or [why for _, why in told]))[:2000] + ".", method=METHOD, basis=BASIS, role=ROLE, actor=actor or old.actor,
                   decided_at=at, dependency_key=now.read, breakdown=(), evidence=tuple(e.ref for e in now.records if e.kind == "evidence"), citations=tuple(dict.fromkeys(x for m, p in zip(marks, people) if m and not p for x in m["proof"])),
                   extra={"rules": before_, "change": "none", "differences": [f.id for f in found], **({ANSWERS: plain(said)} if said else {})}, decision_owner=None)


def asks(store: Store, packet: r.Packet, on: bool) -> bool:
    """Whether a verdict that does not hold any more waits for the judge and not for a person. A judge that is off answers nothing, and whether a sentence that is gone was meant to go only a person knows."""
    if not on or packet.purpose != "recheck" or packet.status not in ("open", "claimed"):
        return False
    idents = [r.split_ref(i)[0] for i in packet.items]
    answer = next((store.find(i) for i in idents if i.startswith("decision:")), None)
    if answer is None or answer.basis != BASIS:
        return False
    place = store.get(r.split_ref(answer.occurrence)[0])
    return place.state != "removed" and (place.status == "resolved" or place.method in PAIRED)


def among(store: Store, answers: Iterable[r.Decision]) -> list[r.Decision]:
    """Those that a judge made or once made."""
    return [d for d in answers if last(store, d) is not None]


def here(bindings: Iterable[r.Binding], occurrence: str) -> list[r.Binding]:
    """Evidence that a judge named for one place says nothing about the same sentence on another page."""
    return [b for b in bindings if b.place in (None, occurrence)]


def restored(said: r.Decision, head: r.Decision, occurrence: str, key: str) -> r.Decision:
    """The same verdict again, after the judge was off or the documents are as they were. `key` stands for what is there now."""
    return replace(said, rev=head.rev + 1, occurrence=occurrence, dependency_key=key)
