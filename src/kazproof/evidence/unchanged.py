"""Whether two whole pages can still be told apart in another way than when they were compared last. If nothing that the comparison looks at is different, its answer stands."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from .. import __version__
from ..domain.records import named_id
from ..domain.wire import digest, plain
from . import comparisons
from .links import SITE_PAGE
from .past import Past
from .view import View


def _files(view: View | None, whole: bool) -> Any:
    """Everything that a capture holds. The words of a page are left out unless `whole` asks for them, because each pair names the pages that it read."""
    if view is None:
        return None
    known = view.manifest
    return [[[*(getattr(e, n) for n in ("path", "status", "media_type", "language", "detail", "address")), e.transcript is not None, e.content if whole or not view.is_page(e.path) else None] for e in known.entries],
            [[x.path, x.rule] for x in known.ignored], [[g.subject, g.reason, g.detail] for g in known.gaps], known.absent, sorted((known.redirects or {}).items())]


class Unchanged:
    """One site or translation at one time. `mark` gives a pair of pages one name as long as its comparison must come to the same answer: the same rules and words of the project, the same release, the same files in the same places, the same words on every page that was read, and the same earlier words of both."""

    def __init__(self, spec: comparisons.Spec, engine: str, view: Callable[[str], View | None], languages: Callable[[str], Iterable[str]], past: Callable[[str], Past]):
        self.spec, self._view, self._past = spec, view, past
        self.names = [named_id("source", x) for x in comparisons.sources(spec)]
        self.site = comparisons.method(spec) == SITE_PAGE  # Its pages explain each other in many ways, so any other file counts.
        before = [past(named_id("source", x)).captures for x in comparisons.historic(spec)] if self.site else []
        self.shared = digest([__version__, engine, comparisons.method(spec), plain(spec), list(languages(self.names[0])), before, [_files(view(x), self.site) for x in self.names]])

    def mark(self, kind: str, path: str, place: str, reads: Iterable[str]) -> str:
        """`path` is the page on the other side and `place` the original. `reads` are the files that the last comparison named, as `file:SOURCE PATH`."""
        return digest([self.shared, kind, path, place, [[x, self._content(x)] for x in sorted(reads)], [] if self.site else [self._former(self.names[0], place), self._former(self.names[1], path)]])

    def _content(self, name: str) -> str | None:
        source, _, path = name.removeprefix("file:").partition(" ")
        entry = found.entry(path) if (found := self._view(source)) is not None else None
        return entry.content if entry else None

    def _former(self, source: str, path: str) -> Any:
        """What the file said in every capture, and since when."""
        return [[c.entry.content, c.entry.status, c.entry.media_type, c.entry.language, list(c.starts)] for c in self._past(source).contents.get(path, ())]
