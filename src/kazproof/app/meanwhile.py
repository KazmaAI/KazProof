"""Answers of two people at once. Whoever read an older state is told so, and nothing is overwritten."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput
from ..storage.store import Store


@contextmanager
def untouched(store: Store, seen: Iterable[str]) -> Iterator[None]:
    """`seen` names the revisions that somebody looked at, as `ID@REVISION`. What the block writes counts only if all of them are still the newest, and nobody else can write in between."""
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
        yield
