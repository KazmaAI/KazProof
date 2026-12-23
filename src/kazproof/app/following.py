"""Where recorded statements stand now. Reading a page and evaluating it must agree on that."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ..domain import records as r
from ..domain.wire import plain
from ..evidence.assess import Assessor
from ..storage.store import Store
from .capture import current_view, view_of

INPUTS = ("engine", "policy", "moment", "snapshots", "statements", "sources", "rules", "max_age_days", "pairs", "captured")


def evaluated(store: Store) -> dict[str, Any] | None:
    """Inputs of the newest completed evaluation of the whole workspace."""
    for run in reversed(store.runs()):
        if run.status == "completed" and run.operation in ("audit", "watch"):
            return {k: plain(run.stats[k]) for k in INPUTS if k in run.stats}
    return None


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
