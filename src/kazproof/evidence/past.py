"""Every content that a file of a source ever had in a capture. It tells which text of a site is an old one, and which page changed last."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace

from ..domain.wire import canonical, loads
from ..sources.manifest import Entry, Manifest
from ..storage.store import Store
from .view import View

FORMAT, SCHEMA = "kazproof-past", 5


@dataclass(frozen=True)
class Content:
    """`starts` numbers the captures in which the file got this content, the last one at the end. The numbers are comparable between sources."""

    entry: Entry
    revision: str
    starts: tuple[int, ...]

    @property
    def since(self) -> int:
        return self.starts[-1]


@dataclass
class Past:
    """Contents by path, the one captured last first. The newest capture is included."""

    contents: dict[str, list[Content]] = field(default_factory=dict)
    captures: list[tuple[str, int]] = field(default_factory=list)
    mark: str = ""  # which documents were left out, because they may not be read any more

    def add(self, snapshot: str, at: int, manifest: Manifest) -> None:
        for entry in manifest.entries:
            if entry.blob is not None:
                known = self.contents.setdefault(entry.path, [])
                if known and known[0].entry.content == entry.content:
                    known[0] = replace(known[0], entry=entry, revision=manifest.revision)
                else:
                    before = next((x.starts for x in known if x.entry.content == entry.content), ())
                    known[:] = [Content(entry, manifest.revision, (*before, at)), *(x for x in known if x.entry.content != entry.content)]
        self.captures.append((snapshot, at))

    def encode(self) -> bytes:
        rows = {p: [[(e := c.entry).blob, e.status, e.size, e.media_type, e.language, e.transcript, c.revision, c.starts] for c in known] for p, known in sorted(self.contents.items())}
        return canonical({"format": FORMAT, "schema": SCHEMA, "captures": self.captures, "mark": self.mark, "contents": rows}).encode("utf-8")

    @classmethod
    def decode(cls, data: bytes) -> Past | None:
        """A summary of another schema is no loss, because the captures tell the same."""
        value = loads(data.decode("utf-8"), "earlier contents")
        if value.get("schema") != SCHEMA:
            return None
        return cls({p: [Content(Entry(path=p, blob=b, status=s, size=n, media_type=m, language=x, transcript=t), when, tuple(starts)) for b, s, n, m, x, t, when, starts in rows] for p, rows in value["contents"].items()},
                   [(ident, at) for ident, at in value["captures"]], value["mark"])


class Earlier:
    """Earlier contents of the files of one capture, read like any other capture."""

    def __init__(self, past: Past, current: View, content: Callable[[str], bytes]):
        self._known = past.contents
        self._former = {p: found for p, known in past.contents.items() if (found := [x for x in known if (now := current.entry(p)) is None or now.content != x.entry.content])}
        self._current, self._content = current, content
        self._views: dict[int, View] = {}

    def __contains__(self, path: str) -> bool:
        return path in self._former

    def paths(self) -> list[str]:
        return sorted(self._former)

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


    def periods(self, path: str, limit: int) -> Iterator[tuple[int, View]]:
        """Views of what the file said, each with the capture from which on it did. The latest comes first, a content that came back has several."""
        depths = {x.entry.content: depth for depth, x in enumerate(self._former.get(path, ()))}
        spans = sorted(((start, x.entry.content) for x in self._known.get(path, ()) for start in x.starts), reverse=True)
        for start, blob in spans[:limit]:
            yield start, self._view(depths[blob]) if blob in depths else self._current


def past_of(store: Store, source: str, stored: Mapping[str, str] | None = None) -> Past:
    """Built from all captures of a source. A stored summary only saves reading the older ones again."""
    captures: Sequence[tuple[str, int]] = store.captures(source)
    kept = (stored or {}).get(source)  # A source that joined the comparison later has none yet.
    found = Past.decode(store.blobs.get(kept)) if kept and store.blobs.has(kept) else None
    mark = store.withheld.mark if store.withheld and store.withheld.of(source) else ""
    if found is None or found.mark != mark or found.captures != list(captures[:len(found.captures)]):
        found = Past(mark=mark)
    for ident, at in captures[len(found.captures):]:
        found.add(ident, at, store.manifest(store.get(ident)))
    return found
