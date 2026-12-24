"""What a PDF tells about its own structure: headings, paragraphs, lists, tables and the descriptions of pictures.

Many programs write such a tree beside the drawing. It names marked parts of each page, so the words keep their exact places. A page whose words the tree does not reach is left to `layout`.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
import re
from typing import Any

from .layout import CHECKS, Area, Block, Line, Note, Rows, Word, columns, headers, leans, mark
from .pdf_content import spoken
from .pdf_objects import File, Ref
from .transcript import Piece, Place

Key = tuple[int, int, int]  # the page, the form that holds the part or 0, and the number of the part
DEPTH = 200
SPAN = 200  # columns that one cell can cover
MISSED = 0.3  # so large a part of the words of a page can be missing in the tree

_KINDS = {
    "Document": "box", "DocumentFragment": "box", "Part": "box", "Art": "box", "Article": "box", "Sect": "box", "Div": "box", "Aside": "box", "BlockQuote": "box", "TOC": "box", "Index": "box",
    "P": "paragraph", "TOCI": "paragraph", "Title": "heading", "H": "heading", "Caption": "caption", "Note": "footnote", "FENote": "footnote", "Code": "code",
    "L": "list", "LI": "entry", "Lbl": "label", "LBody": "body", "Table": "table", "TR": "row", "TH": "cell", "TD": "cell", "THead": "", "TBody": "", "TFoot": "", "Figure": "figure", "Formula": "figure", "Artifact": "nothing",
    "Span": "", "Link": "", "Quote": "", "Reference": "", "BibEntry": "", "Annot": "", "Em": "", "Strong": "", "Sub": "", "Form": "", "NonStruct": "", "Private": "", "Ruby": "", "RB": "", "RT": "", "RP": "", "Warichu": "", "WT": "", "WP": ""}
_HEADING = re.compile(r"H(\d{1,2})")


@dataclass(slots=True)
class Part:
    """One marked part of a page. `level` is the direction of its text there."""

    words: list[tuple[int, Word]] = field(default_factory=list)
    pictures: list[Area] = field(default_factory=list)


@dataclass(slots=True)
class _Open:
    """The words that were found since the last block began."""

    words: list[tuple[int, int, Word]] = field(default_factory=list)  # with their page and direction
    pictures: list[tuple[int, Area]] = field(default_factory=list)


@dataclass(slots=True)
class _Entry:
    group: int
    depth: int
    number: int | None = None


class Tree:
    """Walks through the structure once. What it reached is gone from `parts` afterwards."""

    def __init__(self, file: File, pages: dict[int, int], parts: dict[Key, Part], rights: dict[int, bool], turned: bool = False):
        self.turned = turned
        self.file, self.pages, self.parts, self.rights = file, pages, parts, rights
        self.root = file.table(file.trailer, "Root", "StructTreeRoot")
        self.roles = file.table(self.root, "RoleMap")
        self.blocks: list[Block] = []
        self.left: Counter[str] = Counter()
        self.inner: dict[tuple[int, int], list[Key]] = defaultdict(list)
        for key in parts:
            if key[1]:
                self.inner[key[0], key[2]].append(key)
        self.seen: set[int] = set()
        self.open = _Open()
        self.form, self.level = "paragraph", 0
        self.attrs: dict[str, Any] = {}
        self.entry: _Entry | None = None  # an entry of a list whose text comes next
        self.lists: list[int] = []
        self.groups = 0
        self.later: list[Block] = []  # descriptions of pictures in the middle of a sentence
        self.flat = 0  # how many cells are open, because everything in a cell is its text
        self.rows: list[list[tuple[bool, int, int, list[Line]]]] | None = None
        self.title: list[Line] = []
        self.notes: list[Note] = []

    def walk(self) -> list[Block]:
        self._kids(self.root, 0, False, False, 0, 0)
        self._close(False)
        return self.blocks

    # The tree -------------------------------------------------------------------------------

    def _role(self, about: dict[str, Any]) -> str:
        name = self.file.resolve(about.get("S"))
        for _ in range(20):
            if not isinstance(name, str) or name in _KINDS or _HEADING.fullmatch(name):
                break
            name = self.file.at(self.roles, name)
        return name if isinstance(name, str) else ""

    def _kids(self, about: dict[str, Any], page: int, right: bool, inside: bool, sections: int, depth: int) -> None:
        kids = self.file.resolve(about.get("K"))
        for kid in kids if isinstance(kids, list) else () if kids is None else (about["K"],):
            self._visit(kid, page, right, inside, sections, depth + 1)

    def _visit(self, named: Any, page: int, right: bool, inside: bool, sections: int, depth: int) -> None:
        self.file.spend(300)
        about = self.file.resolve(named)
        if type(about) is int:
            self._take(page, 0, about)
            return
        if not isinstance(about, dict) or depth > DEPTH:
            return
        given = about.get("Pg")
        page = self.pages.get(given.number, page) if type(given) is Ref else page
        if "S" not in about:
            number, stream = self.file.at(about, "MCID"), about.get("Stm")
            if type(number) is int:
                self._take(page, stream.number if type(stream) is Ref else 0, number)
            return
        if type(named) is Ref:
            if named.number in self.seen:
                return
            self.seen.add(named.number)
        traits = self._traits(about)
        mode = traits.get("WritingMode")
        right = mode.startswith("Rl") if isinstance(mode, str) else right
        self._element(about, traits, page, right, inside, sections, depth)

    def _traits(self, about: dict[str, Any]) -> dict[str, Any]:
        """What the element says about its looks. It can be one table or many."""
        given = self.file.resolve(about.get("A"))
        found: dict[str, Any] = {}
        for item in given[:100] if isinstance(given, list) else (given,):
            table = self.file.resolve(item)
            if isinstance(table, dict):
                for key in ("WritingMode", "RowSpan", "ColSpan", "BBox"):
                    if key in table:
                        found[key] = self.file.resolve(table[key])
        return found

    def _element(self, about: dict[str, Any], traits: dict[str, Any], page: int, right: bool, inside: bool, sections: int, depth: int) -> None:
        role = self._role(about)
        heading = _HEADING.fullmatch(role)
        kind = "heading" if heading else _KINDS.get(role, "" if inside else "box")

        said = self.file.at(about, "ActualText")

        def kids(within: bool = inside) -> None:
            outer, count = self.open, len(self.blocks)
            if isinstance(said, bytes):
                self.open = _Open()
            self._kids(about, page, right, within, sections + (role in ("Sect", "Part", "Art", "Article")), depth)
            if isinstance(said, bytes):
                if len(self.blocks) == count:
                    self._replace(spoken(said))
                self.open = _Open(outer.words + self.open.words, outer.pictures + self.open.pictures)
        if kind == "nothing":
            outer, self.open = self.open, _Open()
            kids()
            self.left["words that the file marks as decoration"] += len(self.open.words)
            self.open = outer
        elif kind == "figure":
            self._figure(about, traits, page, kids, inside)
        elif self.flat:
            if kind == "table":
                self.notes.append(Note("a table inside of a cell was read as text of the cell", Place(page=page or None)))
            kids()
        elif kind == "table":
            self._table(page, right, kids)
        elif kind == "row" and self.rows is not None:
            self.rows.append([])
            kids()
        elif kind == "cell" and self.rows is not None:
            self._cell(role == "TH", traits, right, kids)
        elif kind == "label" and self.entry or kind == "label" and self.form == "footnote" and not self.open.words:
            outer, self.open = self.open, _Open()
            kids()
            self._label(outer)
        elif kind == "list":
            self._close(right)
            self.groups += 1
            self.lists.append(self.groups)
            kids(False)
            self._close(right)
            self.lists.pop()
        elif kind == "entry" and self.lists:
            self._close(right)
            self.entry = _Entry(self.lists[-1], len(self.lists))
            kids(False)
            self._close(right)
            self.entry = None
        elif not kind or kind == "code" and inside or kind == "body" or kind == "caption" and self.rows is not None and not self.rows:
            kids()
        elif kind == "caption" and self.rows is not None:
            kids()
        else:
            form = "paragraph" if kind in ("box", "entry", "row", "cell", "label") else kind
            self._close(right)
            before = self.form, self.level, self.attrs
            if kind != "paragraph" or self.form not in ("footnote", "caption"):
                self.form, self.level, self.attrs = form, int(heading[1]) if heading else 1 if role == "Title" else max(1, sections), {}
            kids(kind != "box")
            self._close(right)
            self.form, self.level, self.attrs = before

    # Words ----------------------------------------------------------------------------------

    def _take(self, page: int, form: int, number: int) -> None:
        key = page, form, number
        if key not in self.parts and not form and len(self.inner.get((page, number), ())) == 1:  # Some programs do not say that the part stands in a form.
            key = self.inner[page, number][0]
        part = self.parts.pop(key, None)
        if part:
            self.open.words += [(page, level, word) for level, word in part.words]
            self.open.pictures += [(page, box) for box in part.pictures]

    def _replace(self, said: str) -> None:
        """The file says what the letters mean, and that counts more than the letters."""
        words = self.open.words
        if not words or "".join(said.split()) == "".join(w.text for _, _, w in words):
            return
        if said.strip():
            self.open.words = [_joined(words, " ".join(said.split()))]
        else:
            self.left["signs that have no text, as the file says"] += len(words)
            self.open.words = []

    def _label(self, outer: _Open) -> None:
        """The mark of a list is notation, and the number of a note is its name. Everything else is text."""
        words, self.open = self.open.words, outer
        text = "".join(w.text for _, _, w in words).strip()
        if not self.entry:
            self.attrs["note"] = text.strip("[]().") or None
            return
        found = mark(replace(words[0][2], text=text, drawn=(text,))) if words and text and text not in CHECKS else None
        if found:
            self.entry.number = found[1]
        elif text.isdecimal() and len(text) < 10:
            self.entry.number = int(text)
        elif any(x.isalnum() for x in text) or text in CHECKS:
            outer.words[:0] = words

    def _figure(self, about: dict[str, Any], traits: dict[str, Any], page: int, kids: Callable[[], None], inside: bool) -> None:
        """A picture with a description. Words that are drawn in it are text of the page as well."""
        outer, self.open = self.open, _Open()
        self.flat += 1
        kids()
        self.flat -= 1
        inner, self.open = self.open, outer
        said = self.file.at(about, "Alt")
        said = " ".join(spoken(said).split()) if isinstance(said, bytes) else ""
        if not said:
            if inner.words and (inside or self.flat):
                self.open.words += inner.words
            else:
                self._lines(inner.words)
            self.left["pictures without a description"] += not inner.words and bool(inner.pictures)
            return
        boxes = [w.place or w.box for _, _, w in inner.words] + [box for _, box in inner.pictures]
        page = inner.words[0][0] if inner.words else inner.pictures[0][0] if inner.pictures else page
        if self.flat and boxes and not inner.words:  # A sign in a cell, such as a tick with the description "yes".
            box = _around(boxes)
            self.open.words.append((page, 0, Word(said, box, min(12.0, max(1.0, box[3] - box[1])), base=box[3], place=box)))
            return
        shown = [round(x) for x in _around(boxes)] if boxes else None
        blocks = [Block("alt", page or 1, [], pieces=[Piece(said, Place("", page or None, tuple(shown) if shown else None))])]
        if self.flat or inside:
            self.open.words += inner.words
            self.later += blocks
        else:
            self._close(False)
            self.blocks += blocks
            self._lines(inner.words)

    def _lines(self, words: Sequence[tuple[int, int, Word]]) -> None:
        """Words that stand anywhere in a picture, line by line."""
        for line in _ordered(words, self.rights):
            self._close(False)
            self.blocks.append(Block("paragraph", line.page or 1, [line], leans([line], self.rights.get(line.page or 1, False)), self.turned))

    # Blocks ---------------------------------------------------------------------------------

    def _close(self, right: bool) -> None:
        """End the block that is open."""
        words, self.open = self.open.words, _Open()
        lines = _ordered(words, self.rights)
        if lines:
            page = lines[0].page or 1
            block = Block(self.form, page, lines, leans(lines, right or self.rights.get(page, False)), self.turned, level=self.level, attrs=self.attrs)
            self.attrs = {}
            if self.entry and self.form in ("paragraph", "code"):
                block.form, block.number, block.nest = "list_item", self.entry.number, (self.entry.group, self.entry.depth)
                self.entry = None
            self.blocks.append(block)
        self.blocks += self.later
        self.later = []

    def _table(self, page: int, right: bool, kids: Callable[[], None]) -> None:
        self._close(right)
        outer = self.rows, self.title, self.notes
        self.rows, self.title, self.notes = [], [], []
        kids()
        self.title += _ordered(self.open.words, self.rights)  # What stands in no cell is the caption.
        self.open = _Open()
        rows, title, notes = self.rows, self.title, self.notes
        self.rows, self.title, self.notes = outer
        lines = [line for row in rows for _, _, _, cell in row for line in cell]
        if not lines:
            return
        page = lines[0].page or page or 1
        block = Block("table", page, lines, leans(lines, right or self.rights.get(page, False)), self.turned, title=title, title_page=page, notes=notes, around=self.rights.get(page))
        block.table, heads = _placed(rows)
        named = any(head for row in rows for head, _, _, _ in row)
        block.headers = heads if named else headers(block.table)
        self.blocks.append(block)
        self.blocks += self.later
        self.later = []

    def _cell(self, head: bool, traits: dict[str, Any], right: bool, kids: Callable[[], None]) -> None:
        if not self.rows:
            self.rows.append([])
        outer, self.open = self.open, _Open()
        self.flat += 1
        kids()
        self.flat -= 1
        words, self.open = self.open.words, outer

        def span(key: str) -> int:
            value = traits.get(key)
            return min(max(value, 1), SPAN if key == "ColSpan" else 10_000) if type(value) is int else 1
        self.rows[-1].append((head, span("RowSpan"), span("ColSpan"), _ordered(words, self.rights)))


def _around(boxes: Sequence[Area]) -> Area:
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def _joined(words: Sequence[tuple[int, int, Word]], said: str) -> tuple[int, int, Word]:
    """One word in the place of many. If they stood on several lines, it takes the place of the first line."""
    page, level, first = words[0]
    line = [w for p, n, w in words if p == page and n == level and w.base == first.base]
    whole = [w.place or w.box for p, _, w in words if p == page]
    return page, level, replace(first, text=said, box=_around([w.box for w in line]), place=_around(whole), drawn=())


def _ordered(words: Iterable[tuple[int, int, Word]], rights: dict[int, bool]) -> list[Line]:
    """The lines of one part of the text. It can go on in the next column or on the next page."""
    groups: dict[tuple[int, int], list[Word]] = defaultdict(list)
    for page, level, word in words:
        groups[page, level].append(word)
    found = []
    for (page, _), inner in groups.items():
        for line in columns(inner, rights.get(page, False)):
            line.page = page
            found.append(line)
    return found


def _placed(rows: Sequence[Sequence[tuple[bool, int, int, list[Line]]]]) -> tuple[Rows, int]:
    """Cells at their columns, and how many rows at the top only name the columns."""
    table: Rows = [[] for _ in rows]
    taken: set[tuple[int, int]] = set()
    heads, counting, room = 0, True, 200_000
    for y, row in enumerate(rows):
        x = 0
        for _, tall, wide, lines in row:
            while (y, x) in taken:
                table[y].append(None)
                x += 1
            tall = min(tall, len(rows) - y)
            if tall * wide > room:
                tall = wide = 1
            if tall > 1:
                taken |= {(y + dy, x + dx) for dy in range(1, tall) for dx in range(wide)}
            room -= tall * wide
            table[y] += [(tall, wide, lines), *[None] * (wide - 1)]
            x += wide
        while (y, x) in taken:
            table[y].append(None)
            x += 1
        said = [head for head, _, _, lines in row if lines]
        counting = counting and bool(said) and all(said)
        heads += counting
    return table, heads


def merged(blocks: Sequence[Block], others: Sequence[Block]) -> list[Block]:
    """Put what the tree does not name behind the last block above it."""
    found = list(blocks)
    ends: dict[int, int] = {}
    for n, block in enumerate(blocks):
        for page in {block.page, *(x.page for x in block.lines if x.page)}:
            ends[page] = n
    added: dict[int, list[Block]] = defaultdict(list)
    on: dict[int, list[tuple[int, float, float, float]]] = defaultdict(list)  # the blocks of a page: number, bottom, left and right
    for n, block in enumerate(blocks):
        by: dict[int, list[Area]] = defaultdict(list)
        for line in block.lines:
            by[line.page or block.page] += [w.place or w.box for w in line.words]
        for page, boxes in by.items():
            box = _around(boxes)
            on[page].append((n, box[3], box[0], box[2]))
    pages = sorted(ends)
    for block in others:
        at = -1
        boxes = [w.place or w.box for x in block.lines for w in x.words]
        if boxes and block.page in on:
            box = _around(boxes)
            above = [n for n, bottom, left, right in on[block.page] if bottom <= (box[1] + box[3]) / 2 and left < box[2] and right > box[0]]
            at = max(above) if above else min(n for n, _, _, _ in on[block.page]) - 1
        else:
            before = bisect_left(pages, block.page)
            at = max((ends[p] for p in pages[:before]), default=-1) if before else -1
        added[at].append(block)
    result = added.pop(-1, [])
    for n, block in enumerate(found):
        result.append(block)
        result += added.pop(n, ())
    return result


def wild(blocks: Sequence[Block]) -> set[int]:
    """Pages whose tree cannot be right, because it calls it one paragraph what is clearly more than one."""
    found = set()
    for block in blocks:
        if block.form not in ("paragraph", "list_item", "heading") or len(block.lines) < 3:
            continue
        for a, b in zip(block.lines, block.lines[1:]):
            if a.page == b.page and a.left < b.right and a.right > b.left and (b.top - a.bottom > 2.5 * max(a.size, b.size) or min(len(a.words), len(b.words)) > 2 and max(a.size, b.size) > 1.5 * min(a.size, b.size)):
                found.add(a.page or block.page)
    return found
