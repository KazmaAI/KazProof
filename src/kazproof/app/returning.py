"""Statements that stand on their page again after people had settled that they were gone. Their findings go back to a person, with everything that was decided about them."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field, replace

from ..domain import records as r
from ..evidence.links import PAIRED
from ..evidence.resolve import wording
from ..evidence.stated import METHOD
from ..evidence.view import View
from ..extract.text import text_digest
from ..storage.store import Store
from . import present
from .capture import current_view, view_of
from .findings import WAITS, regressed
from .following import times

SETTLED = ("closed", "awaiting_verification")
CONFIRMED = ("remove", "verify")  # Operations in which a person says that a statement is gone. A file of claims or a newer import that leaves one out says something else.
AGAIN = "The statement stands on its page again."


@dataclass
class _Pages:
    """What a page said before a statement was settled, and what it says now."""

    store: Store
    _views: dict[str, View | None] = field(default_factory=dict)
    _then: dict[str, present.Today] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.today = present.newest(self.store)

    def now(self, source: str) -> View | None:
        if source not in self._views:
            self._views[source] = current_view(self.store, source)
        return self._views[source]

    def before(self, source: str, event: int) -> str | None:
        """The capture that was the newest one at that moment."""
        return next((ident for ident, at in reversed(self.store.captures(source)) if at < event), None)

    def returned(self, item: r.Occurrence, said: str, gone: r.Occurrence) -> r.Locator | None:
        """Where these words stand now, if they did not at that time. A page can have the same words for another case, so there have to be more of them."""
        former = self.before(item.source, self.store.order(gone.ref)) if gone.source == item.source else None
        if (view := self.now(item.source)) is None or former == view.snapshot:
            return None
        there = self.today.of(item, said)
        if there.became != present.STANDS or former is None:
            return there.at if there.became == present.STANDS else None
        if former not in self._then:
            old = view_of(self.store, self.store.get(former))
            self._then[former] = present.Today(self.store, lambda _: old)
        then = self._then[former]
        return there.at if then.of(item, said).became != present.STANDS or times(view, there.at.path, said) > times(then.view(item.source), there.at.path, said) else None


def _candidates(store: Store) -> Iterator[r.Occurrence]:
    """What somebody confirmed as gone, and what an earlier audit had said where the finding was settled. KazProof finds what it read itself on its own."""
    places = dict.fromkeys(store.ids("occurrence", state="removed"))
    for found in store.heads("finding", status=SETTLED):
        if found.origin is not None:
            places |= dict.fromkeys(r.split_ref(store.get(d).occurrence)[0] for d in found.decisions)
    yield from (o for o in map(store.get, places) if o.method not in (METHOD, *PAIRED))


def _again(store: Store, pages: _Pages, item: r.Occurrence) -> tuple[r.Occurrence, bool] | None:
    """The statement as it was recorded before, at the place where it stands now, and whether these are the words that its finding is about."""
    history = store.history(item.id)
    if item.state == "removed":
        last = max((n for n, o in enumerate(history) if o.state != "removed"), default=-1) + 1
        if store.event_of(history[last].ref)[2] not in CONFIRMED:
            return None
    first, text = pages.today.said(item.id) if item.method == "import" else "", store.get(item.claim).text
    for said in dict.fromkeys(x for x in (first, text if item.state == "removed" else "") if x):
        held = [n for n, o in enumerate(history) if o.state != "removed" and store.get(o.claim).text == said]
        if not held or held[-1] == len(history) - 1:
            continue
        old = history[held[-1]]
        if (at := pages.returned(item, said, history[held[-1] + 1])) is None:
            continue
        view, claim = pages.now(item.source), store.get(r.split_ref(old.claim)[0])
        return replace(item, claim=claim.ref, state=old.state, status="resolved", locator=at, page=None, snapshot=view.snapshot, quote_digest=text_digest(wording(view, at, None))), not first or said == first
    return None


def refresh(store: Store, *, actor: str) -> list[str]:
    """Record every statement that came back, and open its findings again. The evaluation that follows says whether it is still wrong."""
    pages = _Pages(store)
    found = [x for item in _candidates(store) if (x := _again(store, pages, item)) is not None]
    if not found:
        return []
    with store.change("extract", actor=actor, reason="Statements that stand on their page again") as change:
        for item, meant in found:
            change.save(item)
            for decision in store.referrers(item.id, kind="decision", role="occurrence") if meant else ():
                for finding in store.referrers(decision.id, kind="finding", role="decisions"):
                    if finding.status in SETTLED and any(x.status in WAITS for x in store.history(finding.id)):  # What the earlier audit closed itself stays closed.
                        finding = change.save(replace(finding, status="open", reason=AGAIN))
                        for record in regressed(store, finding):
                            change.save(record)
    return [item.id for item, _ in found]
