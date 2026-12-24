"""The text of a file that has no lines of its own, such as a PDF, with the exact place of every part and everything that could not be read."""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
import re
from typing import Any

from ..domain.errors import InvalidInput, UnsupportedSchema
from ..domain.wire import canonical, loads
from .regions import Block, Document, Outline
from .text import Text, squash

FORMAT = "kazproof.transcript"
SCHEMA = 1
LONGEST = 20_000_000  # characters of one file
MOST = 1_000_000  # blocks of one file
PROBLEMS = 500  # The rest is counted.
NAMED = 4  # areas in one pointer
CERTAIN = 90  # percent. Below that, a quarter or more of the recognized numbers were wrong when it was measured, see evidence/S11.md
FORMS = ("heading", "paragraph", "list_item", "cell", "caption", "code", "alt", "footnote")
_CONTROL = re.compile("[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f\ufffe\uffff]")
_BLANK = re.compile(r"\s+")
_LOST = re.compile("[\ud800-\udfff]")

Box = tuple[int, int, int, int]


@dataclass(frozen=True)
class Place:
    """Where a part stands in the file, in words that another program can follow.

    `box` is left, top, right and bottom, counted from the upper left corner of the page as a reader sees it. The unit is a point of a PDF or a pixel of a picture.
    """

    where: str = ""  # such as word/document.xml /body/p[12] or Prices!B4
    page: int | None = None
    box: Box | None = None
    confidence: int | None = None  # percent, only if a program recognized the characters in a picture

    def beside(self, other: Place) -> bool:
        return (self.where, self.page, self.box is None) == (other.where, other.page, other.box is None)

    def label(self) -> str:
        return " ".join(x for x in (self.where, "box " + " ".join(map(str, self.box)) if self.box else "") if x)


@dataclass(frozen=True)
class Piece:
    """A part of a block that has one place."""

    text: str
    place: Place
    code: bool = False


@dataclass(frozen=True)
class Cell:
    pieces: tuple[Piece, ...]
    columns: int = 1
    rows: int = 1


@dataclass(frozen=True)
class Problem:
    reason: str  # unsupported or malformed
    detail: str
    place: Place = Place()
    at: int = 0  # position in the text where the missing part would be


@dataclass(frozen=True)
class Part:
    form: str
    start: int
    end: int
    attrs: Mapping[str, Any] = field(default_factory=dict)
    codes: tuple[tuple[int, int], ...] = ()  # inside of the part


@dataclass(frozen=True)
class Area:
    """One place, or several that follow each other, behind a range of the text."""

    page: int | None
    pointer: str
    confidence: int | None


@dataclass(frozen=True)
class Transcript:
    reader: str
    version: str
    text: str
    parts: tuple[Part, ...]
    places: tuple[tuple[int, int, Place], ...]
    problems: tuple[Problem, ...] = ()
    left_out: Mapping[str, int] = field(default_factory=dict)  # what a reader of the file does not see, or what has no text
    unit: str = ""  # what `page` counts: page, slide or nothing
    pages: int = 0
    failed: str = ""  # why nothing at all could be read
    pictures: int = 0  # pictures of text that nobody recognized so far
    recognizer: str = ""  # which program recognized the others, as the operator calls it

    # Places ---------------------------------------------------------------------------------

    @cached_property
    def _starts(self) -> list[int]:
        return [start for start, _, _ in self.places]

    def within(self, start: int, end: int) -> list[Place]:
        first = max(0, bisect_right(self._starts, start) - 1)
        found = []
        for at in range(first, len(self.places)):  # A slice would copy the rest of the file for every part.
            low, high, place = self.places[at]
            if low >= max(end, start + 1):
                break
            if high > start:
                found.append(place)
        return found

    def area(self, start: int, end: int) -> Area:
        """Neighbouring boxes on one page become one. The first page is the page of the whole."""
        found: list[Place] = []
        for place in self.within(start, end):
            if found and found[-1].beside(place):
                last = found[-1]
                box = (min(last.box[0], place.box[0]), min(last.box[1], place.box[1]), max(last.box[2], place.box[2]), max(last.box[3], place.box[3])) if last.box and place.box else None
                known = [c for c in (last.confidence, place.confidence) if c is not None]
                found[-1] = Place(place.where, place.page, box, min(known) if known else None)
            else:
                found.append(place)
        if not found:
            return Area(None, "", None)
        first = found[0].page
        labels = [(f"{self.unit or 'page'} {p.page} " if p.page != first and p.page else "") + p.label() for p in found]
        labels = [x for x in dict.fromkeys(labels) if x.strip()]
        shown = "; ".join(labels[:NAMED]) + (f"; and {len(labels) - NAMED} more" if len(labels) > NAMED else "")
        known = [p.confidence for p in found if p.confidence is not None]
        return Area(first, shown, min(known) if known else None)

    # Reading --------------------------------------------------------------------------------

    def document(self) -> Document:
        """The same shape as every other page, so that later steps need not know the format."""
        outline, blocks = Outline(), []
        for part in self.parts:
            if part.attrs.get("apart"):
                outline = Outline()
            said = self.text[part.start:part.end]
            chain = outline.enter(part.attrs["level"], squash(said)) if part.form == "heading" else outline.chain
            page = next((p.page for p in self.within(part.start, part.end) if p.page), None)
            attrs = {**part.attrs, **({"page": page} if page else {})}
            blocks.append(Block(part.form, part.start, part.end, said, chain, attrs=attrs, runs=((0, part.start, part.end - part.start),) if said else (), codes=part.codes))
        problems = [Block("text", p.at, p.at, status=p.reason, detail=p.detail, attrs={"place": self.named(p.place.page, p.place.label()) or "the file"}) for p in self.problems]
        return Document(self.reader, Text(self.text.encode("utf-8")), blocks, problems=problems, place=self.where, left_out=self.left_out)

    def named(self, page: int | None, label: str) -> str:
        return " ".join(x for x in (f"{self.unit or 'page'} {page}" if page else "", label) if x)

    def where(self, start: int, end: int) -> str:
        area = self.area(start, end)
        return self.named(area.page, area.pointer) or "the file"

    # Storage --------------------------------------------------------------------------------

    def encode(self) -> bytes:
        def place(item: Place) -> list[Any]:
            return [item.where, item.page, list(item.box) if item.box else None, item.confidence]
        return canonical({
            "format": FORMAT, "schema": SCHEMA, "reader": self.reader, "version": self.version, "unit": self.unit, "pages": self.pages, "failed": self.failed,
            "pictures": self.pictures, "recognizer": self.recognizer, "text": self.text,
            "parts": [[p.form, p.start, p.end, dict(p.attrs), [list(c) for c in p.codes]] for p in self.parts],
            "places": [[start, end, *place(item)] for start, end, item in self.places],
            "problems": [[p.reason, p.detail, p.at, *place(p.place)] for p in self.problems], "left_out": dict(self.left_out)}).encode("utf-8")

    @classmethod
    def decode(cls, data: bytes) -> Transcript:
        """Stored content can come from an import, so nothing in it is taken for granted."""
        value = loads(data.decode("utf-8", "strict"), "transcript")
        if not isinstance(value, dict) or value.get("format") != FORMAT:
            raise InvalidInput("not a transcript")
        if value.get("schema") != SCHEMA:
            raise UnsupportedSchema("unsupported transcript schema")
        try:
            text = value["text"]
            result = cls(_text(value["reader"]), _text(value["version"]), _text(text),
                         tuple(Part(_text(f), _within(s, 0, len(text)), _within(e, s, len(text)), _table(a), tuple((_within(x, 0, e - s), _within(y, x, e - s)) for x, y in c)) for f, s, e, a, c in value["parts"]),
                         tuple((_within(s, 0, len(text)), _within(e, s, len(text)), _place(p)) for s, e, *p in value["places"]),
                         tuple(Problem(_text(reason), _text(detail), _place(p), _within(at, 0, len(text))) for reason, detail, at, *p in value["problems"]),
                         {_text(k): _within(n, 0, 10**12) for k, n in _table(value["left_out"]).items()}, _text(value["unit"]), _within(value["pages"], 0, 10**9), _text(value["failed"]),
                         _within(value["pictures"], 0, 10**9), _text(value["recognizer"]))
        except (KeyError, TypeError, ValueError):
            raise InvalidInput("the transcript is damaged") from None
        starts = [p.start for p in result.parts], [s for s, _, _ in result.places]
        if any(x != sorted(x) for x in starts) or any(p.form not in FORMS or p.form == "heading" and type(p.attrs.get("level")) is not int for p in result.parts):
            raise InvalidInput("the transcript is damaged")
        return result

    @classmethod
    def failure(cls, reader: str, version: str, why: str) -> Transcript:
        return cls(reader, version, "", (), (), failed=why)


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError
    return value


def _table(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TypeError
    return value


def _within(value: Any, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError
    return value


def _place(value: Sequence[Any]) -> Place:
    where, page, box, confidence = value
    if box is not None and (len(box) != 4 or any(type(x) is not int for x in box)):
        raise ValueError
    return Place(_text(where), None if page is None else _within(page, 1, 10**9), tuple(box) if box is not None else None, None if confidence is None else _within(confidence, 0, 100))


class TooMuch(InvalidInput):
    """The file holds more text than one transcript can have."""


class Scribe:
    """Writes a transcript. Every block is one line, except for code."""

    def __init__(self, reader: str, version: str, *, unit: str = ""):
        self.reader, self.version, self.unit = reader, version, unit
        self.length, self.tables, self.lists = 0, 0, 0
        self.pictures = 0  # that show text which was not recognized
        self._apart = False
        self.lines: list[str] = []
        self.parts: list[Part] = []
        self.places: list[tuple[int, int, Place]] = []
        self.problems: list[Problem] = []
        self.left_out: Counter[str] = Counter()

    def add(self, form: str, pieces: Iterable[Piece], **attrs: Any) -> bool:
        """One block. White space is joined as on a page, and control characters are dropped. Without any text nothing is added, except for an empty cell."""
        written, codes, size, gap = [], [], 0, False
        begin = self.length
        keep = form == "code"
        for piece in pieces:
            said = _LOST.sub("\ufffd", _CONTROL.sub("", piece.text.replace("\r\n", "\n").replace("\r", "\n")))
            if not keep:
                body = _BLANK.sub(" ", said)
                gap = gap or body.startswith(" ")
                after, body = body.endswith(" ") and body != " ", body.strip(" ")
                if not body:
                    continue
                if gap and size:
                    written.append(" ")
                    size += 1
                said, gap = body, after
            elif not size:
                said = said.lstrip("\n")
            if not said:
                continue
            start = begin + size
            written.append(said)
            size += len(said)
            if self.places and self.places[-1][2] == piece.place and self.places[-1][0] >= begin:
                self.places[-1] = (self.places[-1][0], begin + size, piece.place)
            else:
                self.places.append((start, begin + size, piece.place))
            if piece.code and form != "code":
                if codes and codes[-1][1] == start - begin:
                    codes[-1] = (codes[-1][0], size)
                else:
                    codes.append((start - begin, size))
        text = "".join(written)
        if keep and text.endswith("\n"):
            text = text.rstrip("\n")
            size = len(text)
            self.places = [(a, min(b, begin + size), p) for a, b, p in self.places if a < begin + size or a < begin]
        if not text and form != "cell":
            return False
        if self.length + size > LONGEST or len(self.parts) >= MOST:
            raise TooMuch(f"it holds more than {LONGEST:,} characters or {MOST:,} parts")
        if self._apart:
            attrs, self._apart = {**attrs, "apart": True}, False
        self.parts.append(Part(form, begin, begin + size, {k: v for k, v in attrs.items() if v is not None}, tuple(codes)))
        self.lines.append(text)
        self.length += size + 1
        return True

    def apart(self) -> None:
        """What follows stands under none of the headings so far, such as a slide without a title."""
        self._apart = True

    def heading(self, level: int, pieces: Iterable[Piece], *, label: str | None = None) -> bool:
        """`label` is the number that a program shows in front and that the text does not hold, such as 2.1."""
        return self.add("heading", pieces, level=max(1, min(level, 9)), label=label)

    def item(self, pieces: Iterable[Piece], *, group: int, depth: int = 1, number: int | None = None, within: int | None = None, label: str | None = None) -> int:
        """One entry of a list. `group` names the list, and `within` is what this returned for the entry around it. `label` is the whole number as shown, such as 2.1 or b)."""
        at = self.length
        self.add("list_item", pieces, ordered=number is not None, ordinal=number, list=group, item=at, within=within, depth=depth, label=label)
        return at

    def group(self) -> int:
        """A new list."""
        self.lists += 1
        return self.lists

    def table(self, rows: Sequence[Sequence[Cell | None]], *, headers: int = 1, caption: Iterable[Piece] = ()) -> None:
        """Rows with their cells in the order of the columns. `None` stands where a cell from above or from the left reaches in.

        The first `headers` rows name the columns, and the first cell of a row names the row.
        """
        self.tables += 1
        number = self.tables
        self.add("caption", caption, table=number)
        shown = lambda cell: squash("".join(p.text for p in cell.pieces))  # noqa: E731
        covered: dict[tuple[int, int], str] = {}
        merged = 0
        for y, row in enumerate(rows):
            for x, cell in enumerate(row):
                if cell is None:
                    continue
                merged += cell.columns > 1 and y >= headers or cell.rows > 1 and x > 0 and y >= headers
                for dy in range(cell.rows):
                    for dx in range(cell.columns):
                        covered[y + dy, x + dx] = shown(cell)
        width = max((len(row) for row in rows), default=0)
        names = [" \u203a ".join(dict.fromkeys(n for y in range(min(headers, len(rows))) if (n := covered.get((y, x), "")))) for x in range(width)]
        for y, row in enumerate(rows):
            for x, cell in enumerate(row):
                if cell is not None:
                    self.add("cell", cell.pieces, table=number, row=y, column=x, header=y < headers, column_name=names[x], row_name="" if y < headers else covered.get((y, 0), ""))
        if merged:
            first = next((p.place for row in rows for cell in row if cell for p in cell.pieces), Place())
            self.problem("unsupported", f"{merged} merged cell{'s' if merged > 1 else ''} in table {number} {'are' if merged > 1 else 'is'} named by the first row and column only", first)

    def problem(self, reason: str, detail: str, place: Place = Place()) -> None:
        if len(self.problems) < PROBLEMS:
            self.problems.append(Problem(reason, detail, place, min(self.length, max(0, self.length - 1))))
        else:
            self.left_out["further problems"] += 1

    def leave(self, kind: str, count: int = 1) -> None:
        """Something that a reader of the file does not see, or that has no text."""
        if count:
            self.left_out[kind] += count

    def done(self, pages: int = 0) -> Transcript:
        return Transcript(self.reader, self.version, "\n".join(self.lines), tuple(self.parts), tuple(self.places), tuple(self.problems), dict(sorted(self.left_out.items())), self.unit, pages, pictures=self.pictures)
