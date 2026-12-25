"""One captured snapshot with parsed content, read from the content store only."""
from __future__ import annotations

from collections import OrderedDict, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
import re
from typing import Any

from ..domain.errors import InvalidInput
from ..domain.records import Locator
from ..extract.catalogs import Messages, read_messages
from ..extract.documents import DOCUMENTS, FOREIGN, PAGES, read
from ..extract.html import Page
from ..extract.python import Module
from ..extract.regions import Block, Document
from ..extract.structured import Malformed, Node, parse
from ..extract.text import Text, squash
from ..extract.transcript import Transcript
from ..sources.manifest import Entry, Manifest
from .interface import Interface

KEPT = 256
_BAR = re.compile("[|\u00a6]")
_BETWEEN = re.compile(r"(?:[\s|\u00a6\u00b7\u2022\u203a\u2192]|[:;,\u060c\u061b](?=\s)|(?<=\s)[-\u2013\u2014/](?=\s))*")  # What people and programs write between two cells. A comma or a dash without a space belongs to a number.
IN_CELLS = ("cell", "paragraph", "list_item", "heading")  # Many programs put a paragraph into each cell.
LAID_OUT = 300  # characters of several paragraphs in one cell, from which on the table only holds the parts of a page in place


class Unreadable(InvalidInput):
    """The content is known but this reader cannot interpret it."""


@dataclass(frozen=True)
class Row:
    """The cells of one row of a table, as somebody reads or copies them together. `blocks` are the numbers of their blocks."""

    start: int
    end: int
    cells: tuple[str, ...]  # without the empty ones
    blocks: tuple[int, ...]
    heading: tuple[str, ...] = ()
    columns: tuple[int, ...] = ()  # where each of the cells stands
    width: int = 0  # with the empty cells

    @property
    def text(self) -> str:
        return " | ".join(self.cells)

    def is_said(self, words: str) -> bool:
        """Whether these words are this row, whatever stands between its cells. Each cell has to be there as a whole, and in this order. Bars say where a cell ends, and with as many of them as the table has columns also which cell is empty."""
        parts = [x.strip() for x in _BAR.split(words.strip())]
        parts = parts[len(parts) > 1 and not parts[0]:len(parts) - (len(parts) > 2 and not parts[-1])]
        filled = tuple(n for n, x in enumerate(parts) if x)
        if len(filled) not in (1, len(self.cells)) or len(filled) > 1 and len(parts) == self.width and filled != self.columns:
            return False
        ends = {0}
        for number, cell in enumerate(self.cells):  # All places where a cell can end are followed at once, because a cell can begin with a sign that also stands between cells.
            found = set()
            for end in ends:
                last = _BETWEEN.match(words, end).end()
                found.update(at + len(cell) for at in range(end + (number > 0), last + 1) if words.startswith(cell, at))
            ends = found
        return any(_BETWEEN.match(words, end).end() == len(words) for end in ends)


class View:
    def __init__(self, source: str, snapshot: str, manifest: Manifest, content: Callable[[str], bytes]):
        self.source, self.snapshot, self.manifest, self.content = source, snapshot, manifest, content
        self.entries = manifest.by_path()
        self.alignments: dict[tuple[str, str, str], list] = {}  # filled while selectors are followed
        self.differences: dict[str, Any] = {}
        self._kept: OrderedDict[tuple[str, str], Any] = OrderedDict()

    def _parsed(self, kind: str, path: str, build: Callable[[], Any]) -> Any:
        name = (kind, path)
        if name in self._kept:
            self._kept.move_to_end(name)
            value = self._kept[name]
        else:
            try:
                value = build()
            except InvalidInput as error:
                value = Unreadable(str(error))
            self._kept[name] = value
            if len(self._kept) > KEPT:
                self._kept.popitem(last=False)
        if isinstance(value, Unreadable):
            raise value
        return value

    def hidden(self, path: str) -> str:
        """Why an absent path cannot be called deleted, or nothing when the listing was complete."""
        for gap in self.manifest.gaps:
            if gap.subject == "*" or gap.subject.endswith("/") and path.startswith(gap.subject):
                return f"{gap.subject} was not listed ({gap.reason})"
        if self.manifest.absent is None or path in self.manifest.absent or path in (self.manifest.redirects or ()):
            return ""
        return "nobody asked the site for it"

    def unread(self, path: str) -> str:
        """Why nobody knows what stands at a path, or nothing if it was read or does not exist."""
        entry = self.entries.get(path)
        if entry is None:
            return self.hidden(path)
        if entry.blob is None:
            return entry.detail or entry.status
        if entry.transcript is not None:
            return self.transcript(path).failed
        return "it has binary content" if entry.status == "binary" and (entry.media_type or "").startswith("text/") else ""

    def entry(self, path: str) -> Entry | None:
        return self.entries.get(path)

    def data(self, path: str) -> bytes:
        entry = self.entries.get(path)
        if entry is None or entry.blob is None:
            raise Unreadable(f"{path} was not read ({entry.status if entry else 'absent'})")
        return self.content(entry.blob)

    def transcript(self, path: str) -> Transcript | None:
        """What was read out of a file without lines when it was captured."""
        entry = self.entries.get(path)
        if entry is None or entry.transcript is None:
            return None
        return self._parsed("transcript", path, lambda: Transcript.decode(self.content(entry.transcript)))

    def body(self, path: str) -> bytes:
        """The bytes in which places count. They are those of the file, unless it has no lines."""
        found = self.transcript(path)
        return self.data(path) if found is None else found.text.encode("utf-8")

    def locate(self, path: str, start: int, end: int, *, heading: tuple[str, ...] = (), pointer: str | None = None) -> Locator:
        """The place of a range of the text, as somebody finds it in the file itself."""
        text, found = self.text(path), self.transcript(path)
        if found is None:
            return text.locate(start, end, path=path, heading=heading, pointer=pointer)
        area = found.area(start, end)
        return text.locate(start, end, path=path, heading=heading, pointer=area.pointer or pointer, page=area.page, confidence=area.confidence, reader=found.reader)

    def at_line(self, path: str, line: int) -> str:
        """A line of the text as the file itself names the place: `:12`, or `page 3 box 72 60 118 72` in a file without lines."""
        if self.transcript(path) is None:
            return f":{line}"
        text = self.text(path)
        if not 0 < line <= text.line_count:
            return ""
        start = text.starts[line - 1]
        return self.locate(path, start, max(start + 1, text.ends[line - 1])).inside

    def text(self, path: str) -> Text:
        def build() -> Text:
            if (found := self.transcript(path)) is not None:
                if found.failed:
                    raise Unreadable(found.failed)
                return Text(found.text.encode("utf-8"))
            data = self.data(path)
            if self.entries[path].status == "binary":
                raise Unreadable("binary content has no lines")
            return Text(data)
        return self._parsed("text", path, build)

    def media_type(self, path: str) -> str | None:
        entry = self.entries.get(path)
        return entry.media_type if entry else None

    def is_document(self, path: str) -> bool:
        """It holds sentences for readers."""
        return self.media_type(path) in DOCUMENTS or self.entries[path].transcript is not None

    def is_foreign(self, path: str) -> bool:
        """It holds sentences for readers, in a format that nobody here can read."""
        return self.media_type(path) in FOREIGN

    def is_page(self, path: str) -> bool:
        """A site shows it as a page."""
        return self.media_type(path) in PAGES

    def document(self, path: str) -> Document:
        def build() -> Document:
            if (found := self.transcript(path)) is not None:
                if found.failed:
                    raise Unreadable(found.failed)
                return found.document()
            data = self.data(path)
            if self.entries[path].status == "binary" and (self.media_type(path) or "").startswith("text/"):
                raise Unreadable("the file has the name of a text format and binary content")
            return read(data, self.media_type(path), path)
        return self._parsed("document", path, build)

    def searchable(self, path: str) -> list[str]:
        """Squashed text of each block, or of the whole file, to rule out most places before an exact search."""
        return self._parsed("search", path, lambda: [squash(b.text) for b in self.document(path).blocks] if self.is_document(path)
                            else [squash(self.text(path).text)])

    def rows(self, path: str) -> list[Row]:
        """The rows of every table of a document, in the order in which they begin."""
        def build() -> list[Row]:
            found: dict[tuple[Any, Any], dict[int, list[tuple[int, Block]]]] = defaultdict(lambda: defaultdict(list))
            for number, block in enumerate(self.document(path).blocks):
                if block.form in IN_CELLS and block.status == "parsed" and block.attrs.get("row") is not None and "column" in block.attrs:
                    found[block.attrs.get("table"), block.attrs["row"]][block.attrs["column"]].append((number, block))
            rows = []
            for row in found.values():
                cells = {n: words for n, x in sorted(row.items()) if (words := squash(" ".join(b.text for _, b in x)))}
                if len(cells) < 2 or any(len(row[n]) > 1 and len(x) > LAID_OUT for n, x in cells.items()):
                    continue
                parts = [x for n in cells for x in row[n]]
                rows.append(Row(parts[0][1].start, max(b.end for _, b in parts), tuple(cells.values()), tuple(sorted(n for n, _ in parts)), parts[0][1].heading, tuple(cells), max(row) + 1))
            return rows
        return self._parsed("rows", path, build) if self.is_document(path) else []

    def node(self, path: str) -> Node:
        def build() -> Node:
            document = self._kept.get(("document", path))
            if isinstance(document, Document) and document.data is not None:
                return document.data
            if self.media_type(path) == "text/markdown":
                data = self.document(path).data
                if data is None:
                    raise Malformed("this page has no front matter")
                return data
            return parse(self.text(path).text, self.media_type(path) or "unknown")
        return self._parsed("node", path, build)

    def messages(self, path: str, tag: str) -> Messages:
        """Texts of a program in one language, by key."""
        return self._parsed(f"messages {tag}", path, lambda: read_messages(self.data(path), path, self.media_type(path), tag))

    def module(self, path: str) -> Module:
        if self.media_type(path) != "text/x-python":
            raise Unreadable(f"{path} is not Python, use a quote, key or lines selector")
        return self._parsed("module", path, lambda: Module(self.text(path)))

    def interface(self) -> Interface:
        """Every command line that the Python files of this snapshot define."""
        def build() -> Interface:
            sources = {}
            for path, entry in self.entries.items():
                if entry.media_type == "text/x-python" and entry.blob is not None and entry.status != "binary":
                    try:
                        sources[path] = self.text(path).text
                    except InvalidInput:
                        continue  # An unreadable file is a gap of the capture and is reported there.
            return Interface(self, sources)
        return self._parsed("interface", "", build)

    def page(self, path: str) -> Page:
        if self.media_type(path) != "text/html":
            raise Unreadable(f"{path} is not HTML")
        return self._parsed("page", path, lambda: Page(self.text(path).text))
