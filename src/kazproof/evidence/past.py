"""Every content that a file of a source ever had in a capture. It tells which text of a site is an old one, and which page changed last."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace

from ..domain.wire import canonical, loads
from ..sources.manifest import Entry, Manifest
from ..storage.store import Store
from .view import View

FORMAT, SCHEMA = "kazproof-past", 2


@dataclass(frozen=True)
class Content:
    """`since` is the number of the capture in which the file got this content last. It is comparable between sources."""

    entry: Entry
    revision: str
    since: int


@dataclass
class Past:
    """Contents by path, the one captured last first. The newest capture is included."""

    contents: dict[str, list[Content]] = field(default_factory=dict)
    captures: list[tuple[str, int]] = field(default_factory=list)

    def add(self, snapshot: str, at: int, manifest: Manifest) -> None:
        for entry in manifest.entries:
            if entry.blob is not None:
                known = self.contents.setdefault(entry.path, [])
                if known and known[0].entry.blob == entry.blob:
                    known[0] = replace(known[0], entry=entry, revision=manifest.revision)
                else:
                    known[:] = [Content(entry, manifest.revision, at), *(x for x in known if x.entry.blob != entry.blob)]
        self.captures.append((snapshot, at))

    def encode(self) -> bytes:
        rows = {p: [[(e := c.entry).blob, e.status, e.size, e.media_type, e.language, c.revision, c.since] for c in known] for p, known in sorted(self.contents.items())}
        return canonical({"format": FORMAT, "schema": SCHEMA, "captures": self.captures, "contents": rows}).encode("utf-8")

    @classmethod
    def decode(cls, data: bytes) -> Past | None:
        """A summary of another schema is no loss, because the captures tell the same."""
        value = loads(data.decode("utf-8"), "earlier contents")
        if value.get("schema") != SCHEMA:
            return None
        return cls({p: [Content(Entry(path=p, blob=b, status=s, size=n, media_type=m, language=x), when, at) for b, s, n, m, x, when, at in rows] for p, rows in value["contents"].items()},
                   [(ident, at) for ident, at in value["captures"]])


class Earlier:
    """Earlier contents of the files of one capture, read like any other capture."""

    def __init__(self, past: Past, current: View, content: Callable[[str], bytes]):
        self._former = {p: found for p, known in past.contents.items() if (found := [x for x in known if (now := current.entry(p)) is None or now.blob != x.entry.blob])}
        self._since = {p: known[0].since for p, known in past.contents.items() if (now := current.entry(p)) is not None and now.blob == known[0].entry.blob}
        self._current, self._content = current, content
        self._views: dict[int, View] = {}

    def __contains__(self, path: str) -> bool:
        return path in self._former

    def paths(self) -> list[str]:
        return sorted(self._former)

    def since(self, path: str) -> int:
        """The capture in which the file got its present content, or 0 if it is not known."""
        return self._since.get(path, 0)

    def _view(self, depth: int) -> View:
        if depth not in self._views:
            entries = tuple(known[depth].entry for p, known in sorted(self._former.items()) if len(known) > depth)
            manifest = Manifest(source=self._current.manifest.source, adapter="past", adapter_version="1", revision=str(depth), policy={}, entries=entries)
            self._views[depth] = View(self._current.source, f"past:{depth}", manifest, self._content)
        return self._views[depth]

    def of(self, path: str, limit: int) -> Iterator[tuple[View, Content]]:
        """Views in which the file has its earlier contents. The latest comes first."""
        for depth, content in enumerate(self._former.get(path, ())[:limit]):
            yield self._view(depth), content


def past_of(store: Store, source: str, stored: Mapping[str, str] | None = None) -> Past:
    """Built from all captures of a source. A stored summary only saves reading the older ones again."""
    captures: Sequence[tuple[str, int]] = store.captures(source)
    found = Past.decode(store.blobs.get(stored[source])) if stored and store.blobs.has(stored.get(source, "")) else None
    if found is None or found.captures != list(captures[:len(found.captures)]):
        found = Past()
    for ident, at in captures[len(found.captures):]:
        found.add(ident, at, Manifest.decode(store.blobs.get(store.get(ident).manifest)))
    return found
