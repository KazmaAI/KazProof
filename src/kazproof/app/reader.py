"""The workspace for whoever asks for many thousands of records again and again. Looking changes nothing."""
from __future__ import annotations

from collections.abc import Callable, Container, Iterable, Iterator
from functools import cached_property
import json
from operator import itemgetter
import threading
from typing import Any, TypeVar

from ..domain import records as r
from ..domain.scope import Scope
from ..domain.wire import Structure, digest, loads, plain
from ..storage.store import Store
from . import present

KIND_OF = {r.prefix(k): k for k in r.KINDS}
WORKSPACES = 8  # whose records are kept in memory at once
SENTENCES = 20_000  # pages whose sentences are kept
BIG = {  # Kinds of which a large project has many thousands, with the fields that lists and totals ask for.
    "occurrence": ("rev", "claim", "source", "path", "language", "state", "status", "method", "snapshot", "page", "ended", "edition", "copy_of", "translation_of", "locator.path", "locator.start_line", "locator.end_line", "locator.reader", "locator.page", "locator.pointer", "locator.heading", "locator.start_byte"),
    "claim": ("rev", "text", "language", "disposition", "modality", "predicate", "scope"),
    "comparison": ("rev", "rule", "question", "relation", "governing", "other", "also", "page", "since", "status", "actor", "reason", "differences"),
    "decision": ("rev", "occurrence", "question", "verdict", "reason", "method", "actor", "basis", "supersedes", "decided_at", "expires_at", "evidence", "policy"),
    "evidence": ("rev", "selector", "snapshot", "status"),
    "binding": ("rev", "claim", "selector", "question", "role", "method"),
}
MANY = ("occurrence", "claim", "comparison")
_LOADING = threading.Lock()
T = TypeVar("T")


class Reader:
    """The workspace, with every record read only once. A revision never changes within one history, so the window can go on with what it read for the page before. A state that was put back has another history."""

    _known: dict[str, dict[str, Any]] = {}  # by workspace

    def __init__(self, store: Store):
        self._store, self._revisions = store, {}
        name = digest([str(store.root), store.mark])
        alone = store.past or store.changing  # What is not stored yet can still be taken back.
        kept: dict[str, Any] = {} if alone else self._known.pop(name, {})
        number, said = kept.get("until", (0, None))
        self.kept = kept if store.event_digest(number) == said else {}
        if not alone:
            self._known[name] = self.kept
        for old in list(self._known)[:-WORKSPACES]:
            self._known.pop(old, None)
        self._used: dict[str, r.Record] = {}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._store, name)

    def _newest(self, ident: str) -> int | None:
        kind = KIND_OF.get(ident.partition(":")[0], "")
        if kind not in self._revisions:
            self._revisions[kind] = {i: rev for i, rev, _ in self._store.digests(kind)}
        return self._revisions[kind].get(ident)

    def get(self, ref: str) -> Any:
        ident, rev = r.split_ref(ref)
        rev = rev or self._newest(ident)
        if rev is None:
            return self._store.get(ref)  # It tells what is wrong.
        name = f"{ident}@{rev}"
        if name not in self._used:
            self._used[name] = self.kept.get("records", {}).get(name) or self._store.get(name)
        return self._used[name]

    def heads(self, kind: str, *, without: Container[str] = (), **fields: Any) -> Iterator[Any]:
        return (self.get(i) for i in self._store.ids(kind, **fields) if i not in without)

    def share(self) -> None:
        """Keep what was read for the next look, beside what another page read. Of each record only the revisions that were used last."""
        used = {name.partition("@")[0] for name in self._used}
        self.kept.update(records={**{k: v for k, v in self.kept.get("records", {}).items() if k.partition("@")[0] not in used}, **self._used}, until=self._store.last_event())

    def keep(self, **found: Any) -> None:
        """Older revisions are forgotten with this."""
        self.kept.update(records=self._used, until=self._store.last_event(), **found)


class _At(r.Place):
    """Where a statement stands, as far as a list shows it."""

    __slots__ = ("_whole", "path", "start_line", "end_line", "reader", "page", "pointer", "_heading", "start_byte")

    def __init__(self, whole: Any, values: tuple[Any, ...]):
        self._whole = whole
        self.path, self.start_line, self.end_line, self.reader, self.page, self.pointer, self._heading, self.start_byte = values

    @property
    def heading(self) -> tuple[str, ...]:
        return tuple(json.loads(self._heading))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._whole().locator, name)


class Light:
    """A few fields of the newest revision of a record. Any other one is read from the record itself."""

    __slots__ = ("_reader", "id", "_row")
    kind = ""

    def __init__(self, reader: Quick, ident: str, row: tuple[Any, ...]):
        self._reader, self.id, self._row = reader, ident, row

    @property
    def ref(self) -> str:
        return f"{self.id}@{self._row[0]}"

    def whole(self) -> Any:
        """The record itself. Kinds of which there are tens of thousands are not kept, or all of them would be in memory soon."""
        return self._reader._store.get(self.ref) if self.kind in MANY else Reader.get(self._reader, self.ref)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        return getattr(self.whole(), name)


def _light(kind: str) -> type[Light]:
    names = [x for x in BIG[kind] if "." not in x]
    more: dict[str, Any] = {name: property(lambda item, get=itemgetter(n): get(item._row)) for n, name in enumerate(names)}
    for name in {"copy_of", "translation_of", "supersedes"}.intersection(names):  # They can name a record that nobody may see now.
        more[name] = property(lambda item, name=name, n=names.index(name): getattr(item.whole(), name) if item._row[n] is not None and item._reader.withheld else item._row[n])
    if kind == "claim":
        more["predicate"] = property(lambda item, n=names.index("predicate"): r.Predicate(**loads(item._row[n])) if item._row[n] is not None else None)
        more["scope"] = property(lambda item, n=names.index("scope"): Scope(**loads(item._row[n])))
    if kind == "occurrence":
        more["locator"] = property(lambda item, n=len(names): _At(item.whole, item._row[n:]))
    if kind == "comparison":
        more["differences"] = property(lambda item, n=names.index("differences"): tuple(r.Contrast(**x) for x in json.loads(item._row[n])))
    if kind == "decision":
        more["evidence"] = property(lambda item, n=names.index("evidence"): tuple(json.loads(item._row[n])))
    return type(kind.capitalize(), (Light,), {"__slots__": (), "kind": kind, **more})


_LIGHT = {kind: _light(kind) for kind in BIG}


def _field(record: r.Record, name: str) -> Any:
    """A field as the database gives it."""
    value: Any = record
    for part in name.split("."):
        value = getattr(value, part)
    return json.dumps(plain(value), ensure_ascii=False) if isinstance(value, (tuple, Structure, Scope)) else value


def _held(kind: str, names: Iterable[str]) -> bool:
    return kind in BIG and all(name in BIG[kind] for name in names)


class Quick(Reader):
    """The same for lists and totals. Records of which there are many thousands come only with a few fields. Each one was held against its digest when it was read, and after a change only those that it wrote are read again."""

    def __init__(self, store: Store):
        self.now = store.last_event()  # Asked first. What somebody writes meanwhile is read twice then, and never missed.
        super().__init__(store)
        self._tables: dict[str, dict[str, tuple[Any, ...]]] = {}
        self._asked: set[str] | None = None
        self._touched: dict[int, tuple[set[str], set[str]]] = {}

    def table(self, kind: str) -> dict[str, tuple[Any, ...]]:
        """The fields of every newest record of a kind by its ID, in the order of the IDs."""
        if kind not in self._tables:
            with _LOADING:  # Two pages that ask at once load it once.
                self._tables[kind] = self._loaded(kind)
        return self._tables[kind]

    def _loaded(self, kind: str) -> dict[str, tuple[Any, ...]]:
        store, now = self._store, self.now
        event, said, rows = self.kept.get(f"table {kind}", (0, None, None))
        if rows is None or event > now[0] or store.event_digest(event) != said:
            words: dict[str, str] = {}  # The same paths and states stand in thousands of records.
            rows = {ident: tuple([words.setdefault(x, x) if type(x) is str and len(x) < 100 else x for x in found]) for ident, *found in store.proven(kind, *BIG[kind])}
        elif event < now[0] and (changed := store.changed_since(event, (kind,))):
            fresh = {i: tuple(_field(x, name) for name in BIG[kind]) for i in changed if (x := store.find(i)) is not None}
            rows = {**rows, **fresh} if fresh.keys() <= rows.keys() else dict(sorted({**rows, **fresh}.items()))
        self.kept[f"table {kind}"] = (*now, rows)
        return rows

    def memory(self, name: str, *, named: bool = False) -> dict[str, tuple[Iterable[str], Any]]:
        """What was put together under this name for a page before, by ID and each with the records that it rests on, without everything that a change since then can have made another. Whoever puts something together adds it.
        `named` also takes out what rests on a record that a new one names, for whoever asked what names it."""
        event, said, known = self.kept.get(f"memory {name}", (0, None, None))
        if known is None or event > self.now[0] or self._store.event_digest(event) != said:
            known = {}
        elif event < self.now[0]:
            if event not in self._touched:
                self._touched[event] = self._store.touched(event)
            changed, also = self._touched[event]
            other = changed | also if named else changed
            known = {} if any(x.startswith(("snapshot:", "source:")) for x in changed) else {i: x for i, x in [*known.items()] if i not in other and other.isdisjoint(x[0])}  # Another page can add to it meanwhile.
        self.kept[f"memory {name}"] = (*self.now, known)
        return known

    def traced(self, make: Callable[[], T]) -> tuple[Iterable[str], T]:
        """What comes, and every record that it was made from."""
        before, self._asked = self._asked, set()
        try:
            return self._asked, make()
        finally:
            self._asked = before

    def get(self, ref: str) -> Any:
        ident, rev = r.split_ref(ref)
        if self._asked is not None:
            self._asked.add(ident)
        kind = KIND_OF.get(ident.partition(":")[0], "")
        if kind in BIG and (row := self.table(kind).get(ident)) is not None and rev in (None, row[0]):
            return _LIGHT[kind](self, ident, row)
        return super().get(ref)

    def _chosen(self, kind: str, fields: dict[str, Any]) -> Iterable[tuple[str, tuple[Any, ...]]]:
        """The rows with these values, or one of these values."""
        found: Iterable[tuple[str, tuple[Any, ...]]] = self.table(kind).items()
        for name, value in fields.items():
            n, wanted = BIG[kind].index(name), (value,) if isinstance(value, str) else tuple(value)
            found = [x for x in found if x[1][n] in wanted]
        return found

    def heads(self, kind: str, *, without: Container[str] = (), **fields: Any) -> Iterator[Any]:
        if not _held(kind, fields):
            return super().heads(kind, without=without, **fields)
        light = _LIGHT[kind]
        return (light(self, i, row) for i, row in self._chosen(kind, fields) if i not in without)

    def ids(self, kind: str, **fields: Any) -> list[str]:
        return [i for i, _ in self._chosen(kind, fields)] if fields and _held(kind, fields) else self._store.ids(kind, **fields)

    def distinct(self, kind: str, field: str, **fields: Any) -> list[str]:
        return sorted({x for _, x in self.values(kind, field, **fields) if x is not None}) if _held(kind, (field, *fields)) else self._store.distinct(kind, field, **fields)

    def pointing(self, kind: str, role: str) -> list[tuple[str, str]]:
        return [(i, x.partition("@")[0]) for i, x in self.values(kind, role) if x is not None] if _held(kind, (role,)) and role != "evidence" else self._store.pointing(kind, role)

    def values(self, kind: str, *names: str, **fields: Any) -> Iterator[tuple[Any, ...]]:
        if not _held(kind, (*names, *fields)):
            return self._store.values(kind, *names, **fields)
        at = [BIG[kind].index(name) for name in names]
        return ((i, *[row[n] for n in at]) for i, row in self._chosen(kind, fields))

    @cached_property
    def today(self) -> present.Today:
        """What stands on the pages of the newest captures."""
        found = present.newest(self)
        found.known = self.kept.setdefault("sentences", {})
        if len(found.known) > SENTENCES:
            found.known.clear()
        return found


def quick(store: Any) -> Quick:
    """For a question about thousands of records."""
    return store if isinstance(store, Quick) else Quick(store._store if isinstance(store, Reader) else store)
