"""Answers of two people at once. Whoever read an older state is told so, and nothing is overwritten."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from itertools import chain
from contextlib import contextmanager

from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput
from ..storage.store import Store


# Operations in which somebody says something. The others are runs of the program.
PEOPLE = ("review", "accept", "dismiss", "classify", "triage", "withdraw", "remove", "assist", "group", "evidence", "fix", "verify", "claims", "import")


def links_of(store: Store, claim: str) -> list[r.Binding]:
    """The evidence that is named for a statement now, and what a person took away from it."""
    return [b for b in store.referrers(claim, kind="binding") if b.role != "none" or any(store.event_of(x.ref)[2] in PEOPLE for x in store.history(b.id))]


def looked_at(store: Store, records: Iterable[r.Record]) -> list[str]:
    """What somebody has to name to say that these records are still what was looked at. With a statement goes the evidence that is named for it, or nobody would notice a link that somebody else added."""
    return list(dict.fromkeys(chain.from_iterable([x.ref, *([b.ref for b in links_of(store, x.id)] if x.kind == "claim" else [])] for x in records)))


@contextmanager
def untouched(store: Store, seen: Iterable[str]) -> Iterator[None]:
    """`seen` names the revisions that somebody looked at, as `ID@REVISION`. What the block writes counts only if all of them are still the newest and no evidence was named meanwhile for a statement among them, and nobody else can write in between."""
    refs = list(dict.fromkeys(seen))
    if not refs:
        yield
        return
    if wrong := next((x for x in refs if r.split_ref(x)[1] is None), None):
        raise InvalidInput(f"--seen expects a record with its revision, such as {wrong}@1")
    with store.together():
        for ref in refs:
            ident, rev = r.split_ref(ref)
            now = store.get(ident)
            if now.rev != rev:
                actor, time, _, reason = store.event_of(now.ref)
                raise Conflict(f"{ident} changed since you looked at it, by {actor} on {time[:16].replace('T', ' ')} UTC{f': {reason[:200]}' if reason else ''}. Nothing was recorded, look at it again")
        for claim in (i for i, _ in map(r.split_ref, refs) if store.get(i).kind == "claim"):
            if new := next((b for b in links_of(store, claim) if b.ref not in refs), None):
                actor, time, _, reason = store.event_of(new.ref)
                raise Conflict(f"evidence was named for {claim} since you looked at it, by {actor} on {time[:16].replace('T', ' ')} UTC{f': {reason[:200]}' if reason else ''}. Nothing was recorded, look at it again")
        yield
