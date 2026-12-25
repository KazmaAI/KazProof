"""Where recorded statements stand now. Reading a page and evaluating it must agree on that."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput
from ..domain.wire import plain
from ..evidence.assess import Assessor
from ..evidence.resolve import cut, quotes
from ..evidence.view import View
from ..storage.store import Store
from .capture import current_view, view_of

INPUTS = ("engine", "policy", "moment", "snapshots", "statements", "sources", "rules", "max_age_days", "pairs", "captured", "withheld", "judge")


def evaluated(store: Store) -> dict[str, Any] | None:
    """Inputs of the newest completed evaluation of the whole workspace."""
    for run in reversed(store.runs()):
        if run.status == "completed" and run.operation in ("audit", "watch"):
            return {"judge": True, **{k: plain(run.stats[k]) for k in INPUTS if k in run.stats}}  # An earlier version knew no switch, and without one the judge is on.
    return None


def last_evaluation(store: Store) -> dict[str, Any]:
    if (last := evaluated(store)) is None:
        since = "since some documents may not be read any more" if store.withheld else "yet"
        raise Conflict(f"nothing was evaluated {since}, run kazproof audit first")
    return last


def looked(store: Store) -> dict[str, str]:
    """The snapshot of each source that the last evaluation of the whole workspace used."""
    return {r.named_id("source", k): v for k, v in (evaluated(store) or {}).get("snapshots", {}).items() if v}


def by_page(items: Iterable[r.Occurrence]) -> dict[str, list[r.Occurrence]]:
    pages: dict[str, list[r.Occurrence]] = {}
    for item in items:
        pages.setdefault(item.locator.path or item.path, []).append(item)
    return pages


def followed(store: Store, items: Iterable[r.Occurrence]) -> list[r.Occurrence]:
    """The same statements at their places in the newest captures. Nothing is stored."""
    worker = Assessor(store, (), (), "", current=lambda source: current_view(store, source), older=lambda ident: view_of(store, store.get(ident)), looked=looked(store))
    return [worker.locate(item, store.get(item.claim))[0] for item in items]


# Whether a sentence is still said --------------------------------------------------------------------------------

def left_out(view: View | None, path: str) -> str:
    """The rule of the project file that hides a file which still exists."""
    return next((x.rule for x in view.manifest.ignored if path == x.path or path.startswith(f"{x.path.rstrip('/')}/")), "") if view is not None else ""


class Captures:
    """Reads each capture once, however many places it has."""

    def __init__(self, store: Store):
        self.store = store
        self._now: dict[str, View | None] = {}
        self._then: dict[str, View] = {}

    def now(self, source: str) -> View | None:
        if source not in self._now:
            self._now[source] = current_view(self.store, source)
        return self._now[source]

    def then(self, occurrence: r.Occurrence) -> View | None:
        """The capture in which a statement was found."""
        if occurrence.snapshot is None:
            return None
        if occurrence.snapshot not in self._then:
            self._then[occurrence.snapshot] = view_of(self.store, self.store.get(occurrence.snapshot))
        return self._then[occurrence.snapshot]


def times(view: View | None, path: str, text: str) -> int:
    """How often a page has these words."""
    if view is None or path not in view.entries:
        return 0
    try:
        body = view.text(path).text
        return sum(not cut(body, h.start, h.end) for h in quotes(view, path, text))
    except InvalidInput:
        return 0


def fewer(seen: Captures, before: r.Occurrence, path: str) -> bool:
    """Whether a sentence was taken from its page. The page can have the same words for another case."""
    said = seen.store.get(before.claim).text
    return times(seen.now(before.source), path, said) < max(1, times(seen.then(before), path, said))


def moved_to(seen: Captures, before: r.Occurrence, path: str) -> str:
    """Another file that got the sentence since then, for example because the page has a new name."""
    old, view, said = seen.then(before), seen.now(before.source), seen.store.get(before.claim).text
    if view is None or old is None:
        return ""

    def blob(at: View, name: str) -> str | None:
        return at.entries[name].blob if name in at.entries else None

    return next((p for p in view.entries if p != path and view.is_document(p) and blob(view, p) != blob(old, p) and times(view, p, said) > times(old, p, said)), "")


def silent(seen: Captures, before: r.Occurrence) -> bool:
    """Whether the sentence is neither on its page any more nor on another one, as far as the newest capture can tell."""
    view, path = seen.now(before.source), before.locator.path or before.path
    return view is not None and not left_out(view, path) and fewer(seen, before, path) and not moved_to(seen, before, path)
