"""What is known of the documents of another system between two captures. It is working state and no history, so losing it only costs a full list."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import astuple, fields
import json

from ..domain.wire import build, canonical, loads
from ..sources.feed import Known, Progress
from ..sources.manifest import Entry
from .store import Store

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
        rows = self.store.db.execute("SELECT id, version, position, state, entry, path, seen FROM feed_item WHERE source=? AND scope=? AND id IN (SELECT value FROM json_each(?))",
                                     (self.source, scope, json.dumps(list(ids))))
        return {row[0]: _known(row[1:]) for row in rows}

    def write(self, scope: str, items: Mapping[str, Known], progress: Progress) -> None:
        with self.store.writing():
            self.store.db.executemany(
                "INSERT INTO feed_item VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(source, scope, id) DO UPDATE SET"
                " version=excluded.version, position=excluded.position, state=excluded.state, entry=excluded.entry, path=excluded.path, seen=excluded.seen",
                [(self.source, scope, k, v.version, v.position, v.state, canonical(v.entry) if v.entry else None, v.path, v.seen) for k, v in items.items()])
            self.store.db.execute(f"INSERT OR REPLACE INTO feed_scope(source, scope, {_COLUMNS}) VALUES(?,?{',?' * len(_PROGRESS)})", (self.source, scope, *astuple(progress)))

    def missing(self, scope: str, number: int, position: int) -> list[str]:
        return self._ids("scope=? AND state<>'deleted' AND seen<? AND position<=?", scope, number, position)

    def waiting(self, scope: str) -> list[str]:
        return self._ids("scope=? AND state='present' AND entry IS NULL", scope)

    def _ids(self, where: str, *values: object) -> list[str]:
        return [row[0] for row in self.store.db.execute(f"SELECT id FROM feed_item WHERE source=? AND {where} ORDER BY id", (self.source, *values))]

    def rows(self) -> Iterable[tuple[str, str, Known]]:
        for scope, ident, *rest in self.store.db.execute("SELECT scope, id, version, position, state, entry, path, seen FROM feed_item WHERE source=? ORDER BY scope, id", (self.source,)):
            yield scope, ident, _known(rest)

    def forget(self) -> None:
        """Begin again with a full list."""
        with self.store.writing():
            for table in ("feed_item", "feed_scope"):
                self.store.db.execute(f"DELETE FROM {table} WHERE source=?", (self.source,))


def _known(row: Sequence[object]) -> Known:
    version, position, state, entry, path, seen = row
    return Known(version, position, state, build(Entry, loads(entry), "entry") if entry else None, path, seen)
