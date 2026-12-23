"""Every content that a file of a source ever had in a capture. It tells which text of a site is an old one."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from ..domain.wire import canonical, loads
from ..sources.manifest import Entry, Manifest
from ..storage.store import Store
from .view import View

FORMAT = "kazproof-past"


@dataclass
class Past:
    """Contents by path, the one captured last first. The newest capture is included."""

    contents: dict[str, list[tuple[Entry, str]]] = field(default_factory=dict)
    snapshots: list[str] = field(default_factory=list)

    def add(self, snapshot: str, manifest: Manifest) -> None:
        for entry in manifest.entries:
            if entry.blob is not None:
                known = self.contents.setdefault(entry.path, [])
                known[:] = [(entry, manifest.revision), *(x for x in known if x[0].blob != entry.blob)]
        self.snapshots = [*(x for x in self.snapshots if x != snapshot), snapshot]

    def encode(self) -> bytes:
        rows = {p: [[e.blob, e.status, e.size, e.media_type, e.language, when] for e, when in known] for p, known in sorted(self.contents.items())}
        return canonical({"format": FORMAT, "schema": 1, "snapshots": self.snapshots, "contents": rows}).encode("utf-8")

    @classmethod
    def decode(cls, data: bytes) -> Past:
        value = loads(data.decode("utf-8"), "earlier contents")
        return cls({p: [(Entry(path=p, blob=b, status=s, size=n, media_type=m, language=x), when) for b, s, n, m, x, when in rows] for p, rows in value["contents"].items()}, list(value["snapshots"]))


class Earlier:
    """Earlier contents of the files of one capture, read like any other capture."""

    def __init__(self, past: Past, current: View, content: Callable[[str], bytes]):
        self._former = {p: found for p, known in past.contents.items() if (found := [x for x in known if (now := current.entry(p)) is None or now.blob != x[0].blob])}
        self._current, self._content = current, content
        self._views: dict[int, View] = {}

    def __contains__(self, path: str) -> bool:
        return path in self._former

    def paths(self) -> list[str]:
        return sorted(self._former)

    def _view(self, depth: int) -> View:
        if depth not in self._views:
            entries = tuple(known[depth][0] for p, known in sorted(self._former.items()) if len(known) > depth)
            manifest = Manifest(source=self._current.manifest.source, adapter="past", adapter_version="1", revision=str(depth), policy={}, entries=entries)
            self._views[depth] = View(self._current.source, f"past:{depth}", manifest, self._content)
        return self._views[depth]

    def of(self, path: str, limit: int) -> Iterator[tuple[View, str]]:
        """Views in which the file has its earlier contents, and the revision that had them. The latest comes first."""
        for depth, (_, when) in enumerate(self._former.get(path, ())[:limit]):
            yield self._view(depth), when


def _rest(known: Sequence[str], captured: Sequence[str]) -> list[str] | None:
    """Captures that are newer than a stored summary, or nothing if it does not belong to this history."""
    same = 0
    for snapshot in known:
        same += same < len(captured) and captured[same] == snapshot
    rest = list(captured[same:])
    return rest if set(known) <= set(captured) else None


def past_of(store: Store, source: str, stored: Mapping[str, str] | None = None) -> Past:
    """Built from all captures of a source. A stored summary only saves reading the older ones again."""
    captured, found, rest = store.recorded("snapshot", source=source), Past(), None
    if stored and store.blobs.has(stored.get(source, "")):
        found = Past.decode(store.blobs.get(stored[source]))
        rest = _rest(found.snapshots, captured)
    if rest is None:
        found, rest = Past(), captured
    for ident in rest:
        found.add(ident, Manifest.decode(store.blobs.get(store.get(ident).manifest)))
    return found
