"""What is known of the documents of another system between two captures. It is working state and no history. It also tells which documents may not be read any more, see `withheld`."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import astuple, fields
import json

from ..domain.wire import canonical
from ..sources.feed import CLOSED, Known, Progress
from .store import Store
from .withheld import entry_of

_ITEM = "version, position, state, entry, path, seen, unread, readers"

_PROGRESS = tuple(f.name for f in fields(Progress))
_COLUMNS = ", ".join(f'"{x}"' for x in _PROGRESS)  # `then` is a word of SQL.
_FLAGS = ("denied", "moved", "names_hidden", "stable")


class Feed:
    """The rows of one source."""

    def __init__(self, store: Store, source: str):
        self.store, self.source = store, source

    def progress(self, scope: str) -> Progress:
        row = self.store.db.execute(f"SELECT {_COLUMNS} FROM feed_scope WHERE source=? AND scope=?", (self.source, scope)).fetchone()
        if row is None:
            return Progress()
        return Progress(**{k: bool(v) if k in _FLAGS else v for k, v in zip(_PROGRESS, row)})

    def known(self, scope: str, ids: Sequence[str]) -> dict[str, Known]:
        rows = self.store.db.execute(f"SELECT id, {_ITEM} FROM feed_item WHERE source=? AND scope=? AND id IN (SELECT value FROM json_each(?))",
                                     (self.source, scope, json.dumps(list(ids))))
        return {row[0]: _known(row[1:]) for row in rows}

    def write(self, scope: str, items: Mapping[str, Known], progress: Progress) -> None:
        with self.store.writing():
            before = self.known(scope, [k for k, v in items.items() if v.state in CLOSED])
            closed = any(v.state in CLOSED and (k not in before or before[k].state not in CLOSED) for k, v in items.items())
            if closed or progress.denied and not self.progress(scope).denied:
                self.store.db.execute("INSERT OR REPLACE INTO withholding SELECT ?, (SELECT coalesce(max(seq), 0) FROM main.event), (SELECT coalesce(max(number), 0) FROM main.run)", (self.source,))
            self.store.db.executemany("INSERT OR IGNORE INTO feed_path VALUES(?,?,?)", [(self.source, k, v.path) for k, v in items.items() if v.path])
            self.store.db.executemany(
                f"INSERT OR REPLACE INTO feed_item(source, scope, id, {_ITEM}) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                [(self.source, scope, k, v.version, v.position, v.state, canonical(v.entry) if v.entry else None, v.path, v.seen, v.unread, None if v.readers is None else canonical(list(v.readers))) for k, v in items.items()])
            self.store.db.execute(f"INSERT OR REPLACE INTO feed_scope(source, scope, {_COLUMNS}) VALUES(?,?{',?' * len(_PROGRESS)})", (self.source, scope, *astuple(progress)))

    def missing(self, scope: str, number: int, position: int) -> list[str]:
        return self._ids("scope=? AND state NOT IN ('deleted', 'gone') AND seen<? AND position<=?", scope, number, position)

    def waiting(self, scope: str) -> list[str]:
        return self._ids("scope=? AND state='present' AND entry IS NULL", scope)

    def _ids(self, where: str, *values: object) -> list[str]:
        return [row[0] for row in self.store.db.execute(f"SELECT id FROM feed_item WHERE source=? AND {where} ORDER BY id", (self.source, *values))]

    def rows(self) -> Iterable[tuple[str, str, Known]]:
        for scope, ident, *rest in self.store.db.execute(f"SELECT scope, id, {_ITEM} FROM feed_item WHERE source=? ORDER BY scope, id", (self.source,)):
            yield scope, ident, _known(rest)

    def limited(self) -> Iterable[tuple[str, tuple[str, ...]]]:
        """Documents whose system says who may read them, by ID, once for every scope. A deleted one keeps its last readers."""
        for ident, readers in self.store.db.execute("SELECT id, readers FROM feed_item WHERE source=? AND readers IS NOT NULL ORDER BY id, scope", (self.source,)):
            yield ident, tuple(json.loads(readers))

    def places(self, ids: Iterable[str]) -> set[str]:
        return {row[0] for row in self.store.db.execute("SELECT path FROM feed_path WHERE source=? AND id IN (SELECT value FROM json_each(?))", (self.source, json.dumps(list(ids))))}


def _known(row: Sequence[object]) -> Known:
    version, position, state, entry, path, seen, unread, readers = row
    return Known(version, position, state, entry_of(entry), path, seen, unread, None if readers is None else tuple(json.loads(readers)))
