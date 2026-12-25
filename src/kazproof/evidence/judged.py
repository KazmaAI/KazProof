"""What an AI agent judged. Its verdict is a decision like that of a person, and it counts as long as the judge is on and nothing that it rests on has changed.

A person wins over the judge, and the judge over the rules. Nothing is ever taken out of the history: with the judge off its verdicts stay there and stop counting.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from ..domain import records as r
from ..storage.store import Store
from .links import JUDGED, PAIRED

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


def among(store: Store, answers: Iterable[r.Decision]) -> list[r.Decision]:
    """Those that a judge made or once made."""
    return [d for d in answers if last(store, d) is not None]


def here(bindings: Iterable[r.Binding], occurrence: str) -> list[r.Binding]:
    """Evidence that a judge named for one place says nothing about the same sentence on another page."""
    return [b for b in bindings if b.place in (None, occurrence)]


def restored(said: r.Decision, head: r.Decision, occurrence: str) -> r.Decision:
    """The same verdict again, after the judge was off or the documents are as they were."""
    return replace(said, rev=head.rev + 1, occurrence=occurrence)
