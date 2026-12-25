"""Which evidence a statement has now. A link that no longer applies stays in the history and counts for nothing."""
from __future__ import annotations

from collections.abc import Container, Iterator

from ..domain import records as r
from ..storage.store import Store

SITE_PAGE = "site"  # method of a statement that kazproof makes about a whole page of a site
TRANSLATED = "translation"  # and about a whole page and its version in another language
PAIRED = (SITE_PAGE, TRANSLATED)  # statements about whole pages, which nobody wrote
DERIVED = "derived"  # method of a link that a rule made, which a rule may also withdraw
JUDGED = "judged"  # of a link that an AI made for the place that it judged
MADE = (DERIVED, JUDGED)  # methods of links that no person chose
WITHDRAWN = "withdrawn"  # method of a decision whose question no longer has any link


def linked(store: Store, claim: str, question: str | None = None) -> list[r.Binding]:
    return [b for b in store.referrers(claim, kind="binding") if b.role != "none" and question in (None, b.question)]


def replaced(store: Store) -> set[str]:
    """Decisions that a newer one replaces, or whose statement is gone. They are history."""
    removed = set(store.ids("occurrence", state="removed"))
    gone = {ident for ident, place in store.pointing("decision", "occurrence") if place in removed}
    return gone | {older for ident, older in store.pointing("decision", "supersedes") if older != ident and ident not in gone}


def decisions(store: Store) -> list[r.Decision]:
    """Current answers. A decision that a newer one replaces, or whose question or statement is gone, is history."""
    return [d for d in store.heads("decision", without=replaced(store)) if d.method != WITHDRAWN]


def apart_from_itself(store: Store, decision: r.Decision) -> tuple[str, ...]:
    """The evidence of an answer as somebody reads it. Where nothing decides between two statements, the sentence itself is stored as the one side, and it is no proof against itself."""
    place = r.split_ref(decision.occurrence)[0]
    return tuple(e for e in decision.evidence if store.get(store.get(e).selector).statement != place)


def names_itself(text: str) -> bool:
    """`Length: Length`, the name of a row that a table without a name for this column repeats. Nothing in it can be right or wrong."""
    name, colon, same = text.partition(": ")
    return bool(colon) and name.strip().casefold() == same.strip().casefold()


def unclassified(store: Store, decided: Container[str]) -> list[tuple[str, str]]:
    """Statements that nobody classified and that have no answer: the claim and the place."""
    unknown = set(store.lookup("disposition", "unclassified", kind="claim"))
    if not unknown:
        return []
    removed = set(store.ids("occurrence", state="removed"))
    return sorted((claim, place) for place, claim in store.pointing("occurrence", "claim") if claim in unknown and place not in decided and place not in removed)


def proofs(store: Store) -> Iterator[r.Evidence]:
    """Current evidence that at least one statement still rests on."""
    idle: dict[str, bool] = {}
    for binding in store.heads("binding"):
        idle[binding.selector] = idle.get(binding.selector, True) and binding.role == "none"
    return (e for e in store.heads("evidence") if not idle.get(e.selector, False))
