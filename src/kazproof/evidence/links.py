"""Which evidence a statement has now. A link that no longer applies stays in the history and counts for nothing."""
from __future__ import annotations

from collections.abc import Iterator

from ..domain import records as r
from ..storage.store import Store

SITE_PAGE = "site"  # method of a statement that kazproof makes about a whole page of a site
TRANSLATED = "translation"  # and about a whole page and its version in another language
PAIRED = (SITE_PAGE, TRANSLATED)  # statements about whole pages, which nobody wrote
DERIVED = "derived"  # method of a link that a rule made, which a rule may also withdraw
WITHDRAWN = "withdrawn"  # method of a decision whose question no longer has any link


def linked(store: Store, claim: str, question: str | None = None) -> list[r.Binding]:
    return [b for b in store.referrers(claim, kind="binding") if b.role != "none" and question in (None, b.question)]


def decisions(store: Store) -> list[r.Decision]:
    """Current answers. A decision that a newer one replaces, or whose question or statement is gone, is history."""
    gone = {o.id for o in store.heads("occurrence") if o.state == "removed"}
    found = [d for d in store.heads("decision") if r.split_ref(d.occurrence)[0] not in gone]
    replaced = {older for d in found if d.supersedes and (older := r.split_ref(d.supersedes)[0]) != d.id}
    return [d for d in found if d.id not in replaced and d.method != WITHDRAWN]


def proofs(store: Store) -> Iterator[r.Evidence]:
    """Current evidence that at least one statement still rests on."""
    idle: dict[str, bool] = {}
    for binding in store.heads("binding"):
        idle[binding.selector] = idle.get(binding.selector, True) and binding.role == "none"
    return (e for e in store.heads("evidence") if not idle.get(e.selector, False))
