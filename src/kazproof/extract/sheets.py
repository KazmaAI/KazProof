"""Excel files as text with places. A sheet is a plane of cells, so the tables on it have to be found first."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from itertools import accumulate
import re

from .drawing import ADORNING, PLAIN, STRUCK, UNSEEN, adorning, alternative, diagram, line, unseen
from .formats import BUILT_IN, Format, compiled
from .office import Names, Nest, Node, Package, Relation, chosen, fixed, moved, on, said, signs, whole
from .structured import Malformed
from .transcript import LONGEST, MOST, Cell, Piece, Place, Scribe, TooMuch, Transcript

VERSION = "1"
ROWS, COLUMNS = 1_048_576, 16_384
EFFORT = 5_000_000  # steps for all merged cells of a sheet
CUTS = 40  # how often a sheet is cut into smaller parts, one inside of the other
SPARSE, SMALL = 20, 10_000  # A region with more than this many empty places for every filled one is no table.

VOLATILE = re.compile(r"\b(?:TODAY|NOW|RAND|RANDBETWEEN|RANDARRAY)\s*\(", re.I)
_REFERENCE = re.compile(r"\$?([A-Za-z]{1,3})\$?([0-9]{1,7})")
_ESCAPED = re.compile("_x([0-9A-Fa-f]{4})_")
_LIKE_CELL = re.compile(r"([A-Z]{1,3})0*([1-9][0-9]{0,7})", re.I)
_LIKE_ROW = re.compile(r"(?:R0*([1-9][0-9]{0,7})|R?C0*([1-9][0-9]{0,7}))(?![.0-9])", re.I)
_QUOTED = re.compile("[^\\w.\u0080-\U0010ffff]|[\u00a0\u00a2\u00a3\u00a5\u00a6\u00a9\u00ab-\u00ac\u00ae\u00bb\u20a4\u20ac\u2022\u201e\u2713\u060c\u061b\u066a\u066b]|^[0-9.]|(?![0-9])\\d")

_BESIDE = {"s:oleObject": "embedded objects", "s:control": "fields of forms", "s:picture": PLAIN, "?:sparkline": "small charts inside of cells",
           **{f"s:{x}{y}": "headers and footers" for x in ("odd", "even", "first") for y in ("Header", "Footer")}}
# What a cell holds.
TEXT, NUMBER, MISSING, MOVING, STRANGE = "text", "number", "missing", "moving", "strange"
GAPS = {MISSING: "{} formula{s} without a stored result", MOVING: "{} value{s} that change{x} with every opening {are} not read", STRANGE: "{} value{s} that cannot be read"}  # A cell with one stays in its table, without a text.


def quoted(name: str) -> str:
    """The name of a sheet as Excel writes it in front of a cell."""
    cell, row = _LIKE_CELL.fullmatch(name), _LIKE_ROW.match(name)
    like = cell and column(cell[1]) <= COLUMNS and int(cell[2]) <= ROWS or row and int(row[1] or 0) <= ROWS and int(row[2] or 0) <= COLUMNS
    return "'" + name.replace("'", "''") + "'" if like or _QUOTED.search(name) or name.upper() in ("R", "C", "RC", "TRUE", "FALSE") else name


def column(letters: str) -> int:
    number = 0
    for letter in letters.upper():
        number = number * 26 + ord(letter) - 64
    return number


def letters(number: int) -> str:
    text = ""
    while number:
        number, rest = divmod(number - 1, 26)
        text = chr(65 + rest) + text
    return text


@dataclass(frozen=True)
class _Run:
    text: str
    font: str | None = None
    struck: bool | None = None
    raised: str = ""


@dataclass(frozen=True)
class _Style:
    format: Format
    code: str
    known: bool = True
    bold: bool = False
    struck: bool = False
    font: str = ""
    raised: str = ""


@dataclass(frozen=True)
class _Area:
    top: int
    left: int
    bottom: int
    right: int

    def name(self) -> str:
        first = f"{letters(self.left)}{self.top}"
        return first if (self.top, self.left) == (self.bottom, self.right) else f"{first}:{letters(self.right)}{self.bottom}"

    def holds(self, row: int, col: int) -> bool:
        return self.top <= row <= self.bottom and self.left <= col <= self.right


@dataclass
class _Raw:
    """A sheet as the file stores it."""

    cells: dict[int, dict[int, tuple[str, object, int]]] = field(default_factory=dict)  # row, column: what it is, its value and its style
    hidden_rows: set[int] = field(default_factory=set)
    listed_rows: set[int] = field(default_factory=set)
    hidden_columns: list[tuple[int, int]] = field(default_factory=list)
    merged: list[_Area] = field(default_factory=list)
    filters: list[_Area] = field(default_factory=list)
    links: list[tuple[str, str]] = field(default_factory=list)  # kind and ID of what belongs to the sheet
    sparse: bool = False  # rows that are not listed are hidden
    zeros: bool = True
    beside: set[tuple[str, str]] = field(default_factory=set)  # what is only counted, with a name so that nothing counts twice


@dataclass
class _Item:
    """A cell that a person sees. Its rows and columns count only the visible ones."""

    row: int
    col: int
    bottom: int
    right: int
    area: _Area
    pieces: list[Piece]
    kind: str
    bold: bool


_ALL_SEEN = [False] * (COLUMNS + 2)
_LOST = _Style(compiled("General"), "", False)


def read_sheets(data: bytes) -> Transcript:
    return _Book(data).read()


class _Book:
    def __init__(self, data: bytes):
        self.package = Package(data)
        self.main = self.package.main("Excel")
        self.links = self.package.relations(self.main)
        self.scribe = Scribe("excel", VERSION)
        self.leave, self.problem = self.scribe.leave, self.scribe.problem
        self.book = self.package.tree(self.main, "s:workbook")
        about, counting = self.book.first("s:workbookPr"), self.book.first("s:calcPr")
        self.late = about is not None and on(about.attrs.get("date1904"))
        self.stale = counting is not None and on(counting.attrs.get("fullCalcOnLoad"))
        self.styles, self.usual = [_Style(compiled("General"), "General")], ""
        self._other("styles", self._read_styles, "the styles, which say how numbers look,")
        self.strings: list[str | tuple[_Run, ...]] | None = None
        self.size = 0
        self._other("sharedStrings", self._read_strings, "the texts of the cells")

    def _other(self, kind: str, read, what: str) -> None:
        name = next((x.target for x in self.links.values() if x.kind == kind and not x.outside), "")
        if name:
            try:
                read(name)
            except Malformed as error:
                self.problem("malformed", f"{what} cannot be read, {error}", Place(name))

    # Shared parts ---------------------------------------------------------------------------

    def _read_styles(self, name: str) -> None:
        root = self.package.tree(name, "s:styleSheet")
        codes = {whole(x.attrs.get("numFmtId"), -1): x.attrs.get("formatCode", "") for group in root.all("s:numFmts") for x in group.all("s:numFmt")}
        value = lambda node, tag: x.attrs.get("val", "") if (x := node.first(tag)) is not None else ""  # noqa: E731
        fonts = [(_marked(x, "s:b"), _marked(x, "s:strike"), value(x, "s:name"), value(x, "s:vertAlign")) for group in root.all("s:fonts") for x in group.all("s:font")]
        self.usual = fonts[0][2] if fonts else ""
        found = []
        for group in root.all("s:cellXfs"):
            for node in group.all("s:xf"):
                number, at = whole(node.attrs.get("numFmtId"), 0), whole(node.attrs.get("fontId"), 0)
                code = codes.get(number, BUILT_IN.get(number))
                bold, struck, font, raised = fonts[at] if at < len(fonts) else (False, False, "", "")
                found.append(_Style(compiled(code or "General"), code or "", code is not None, bold, struck, font, raised))
        self.styles = found or self.styles

    def _read_strings(self, name: str) -> None:
        """The texts that cells share, one after the other. There can be hundreds of thousands."""
        found: list[str | tuple[_Run, ...]] = []
        reader = _Rich()
        names = Names()

        def start(raw: str, attrs: dict[str, str]) -> None:
            reader.start(names(raw)[0], attrs, names)

        def end(raw: str) -> None:
            tag = names(raw)[0]
            reader.end(tag)
            if tag == "s:si":
                found.append(reader.take())
        self.package.parse(name, start, end, reader.characters)
        self.strings = found

    # The sheets -----------------------------------------------------------------------------

    def read(self) -> Transcript:
        listed = self.book.first("s:sheets")
        sheets = listed.all("s:sheet") if listed is not None else []
        if not sheets:
            raise Malformed("the file has no sheets")
        read = set()
        for node in sheets:
            name, relation = _plain(node.attrs.get("name", "")), self.links.get(node.attrs.get("r:id", ""))
            if node.attrs.get("state", "visible") != "visible":
                self.leave("hidden sheets")
                continue
            place = Place(quoted(name))
            self.scribe.heading(1, [Piece(name, place)])
            if relation is None or relation.outside or not self.package.has(relation.target) or relation.target in read:
                self.problem("malformed", "a sheet is missing", place)
                continue
            read.add(relation.target)
            if relation.kind == "chartsheet":
                self.problem("unsupported", "a chart is not read", place)
            elif relation.kind != "worksheet":
                self.problem("unsupported", "a sheet of an old kind is not read", place)
            else:
                try:
                    raw = self._parse(relation.target)
                except Malformed as error:
                    self.problem("malformed", f"a sheet cannot be read, {error}", place)
                    continue
                _Sheet(self, quoted(name), relation.target, raw).read()
        self.leave("macros", sum(x.casefold().endswith("vbaproject.bin") for x in self.package.names))
        return self.scribe.done()

    def _parse(self, name: str) -> _Raw:
        """Read a sheet as a stream, because a tree of all its cells would need too much memory."""
        raw, names, reader = _Raw(), Names(), _Rich()
        moving: set[str] = set()  # shared formulas whose result changes with every opening
        row = col = style = count = 0
        kind, value, formula, inside, strange = "", "", "", "", False
        cells: dict[int, tuple[str, object, int]] = {}
        shared, held, rich = "", [], False

        def start(tag: str, attrs: dict[str, str]) -> None:
            nonlocal row, col, style, kind, value, formula, inside, strange, cells, shared, held, rich
            tag = names(tag)[0]
            if tag == "s:c":
                place = attrs.get("r")
                if place is None:
                    col += 1
                elif (found := _REFERENCE.fullmatch(place)) is not None:
                    col = column(found[1])
                    if int(found[2]) != row:
                        raise Malformed("its cells stand in other rows than they say")
                else:
                    raise Malformed("a cell has no place")
                style, kind, strange = whole(attrs.get("s"), 0), attrs.get("t", "n"), "vm" in attrs
                value, formula, shared, held, rich = None, None, "", [], False
            elif tag == "s:v":
                inside, held = "v", []
            elif tag == "s:f":
                inside, held, shared = "f", [], attrs.get("si", "") if attrs.get("t") == "shared" else ""
            elif rich:
                reader.start(tag, attrs, names)
            elif tag == "s:is":
                rich = True
            elif tag == "s:row":
                row = whole(attrs.get("r"), row + 1, 1, ROWS + 1)
                col = 0
                if row > ROWS:
                    raise Malformed("it has too many rows")
                cells = raw.cells.setdefault(row, {})
                raw.listed_rows.add(row)
                if on(attrs.get("hidden")) or _nothing(attrs.get("ht")):
                    raw.hidden_rows.add(row)
            else:
                self._around(raw, tag, {names(k)[0]: v for k, v in attrs.items()})

        def end(tag: str) -> None:
            nonlocal value, formula, inside, rich, count
            tag = names(tag)[0]
            if tag == "s:v":
                value, inside = "".join(held), ""
            elif tag == "s:f":
                formula, inside = "".join(held), ""
                if shared and VOLATILE.search(formula):
                    moving.add(shared)
            elif tag == "s:is":
                value, rich = reader.take(), False
            elif rich:
                reader.end(tag)
            elif tag == "s:c":
                if not 0 < col <= COLUMNS or col in cells:
                    raise Malformed("a cell stands beyond its last column" if col not in cells else "a cell stands in it twice")
                if formula is not None and (VOLATILE.search(formula) or shared in moving):
                    found = MOVING, None, style
                elif formula is not None and (value is None or self.stale):
                    found = MISSING, None, style
                elif value is None or value == "":
                    return
                elif strange and kind == "e":
                    found = STRANGE, None, style
                else:
                    found = self._value(kind, value, style)
                count += 1
                if count > MOST:
                    raise TooMuch(f"a sheet holds more than {MOST:,} cells")
                cells[col] = found

        def characters(text: str) -> None:
            if inside:
                held.append(text)
            elif rich:
                reader.characters(text)
        self.package.parse(name, start, end, characters, names)
        return raw

    def _value(self, kind: str, value: object, style: int) -> tuple[str, object, int]:
        if kind == "s":
            at = whole(value, -1) if isinstance(value, str) else -1
            if self.strings is None or not 0 <= at < len(self.strings):
                return STRANGE, None, style
            return TEXT, self.strings[at], style
        if kind == "b":
            return "logic", "FALSE" if value == "0" else "TRUE", style
        if kind == "e":
            return "error", value, style
        if kind in ("str", "inlineStr"):
            return TEXT, _plain(value) if kind == "str" else value, style
        if kind == "d" and isinstance(value, str):
            serial = _serial(value)
            return (TEXT, value, style) if serial is None else (NUMBER, serial if not self.late else str(Decimal(serial) - 1462), style)
        return NUMBER, value, style

    def _around(self, raw: _Raw, tag: str, attrs: dict[str, str]) -> None:
        """What stands around the cells of a sheet."""
        if tag == "s:sheetFormatPr":
            raw.sparse = on(attrs.get("zeroHeight"))
        elif tag == "s:sheetView":
            raw.zeros = raw.zeros and on(attrs.get("showZeros"), True)
        elif tag == "s:col":
            if (on(attrs.get("hidden")) or _nothing(attrs.get("width"))) and len(raw.hidden_columns) < COLUMNS:
                first = whole(attrs.get("min"), 0, 1, COLUMNS)
                raw.hidden_columns += [(first, whole(attrs.get("max"), first, first, COLUMNS))] if first else []
        elif tag in ("s:mergeCell", "s:autoFilter"):
            if (area := _area(attrs.get("ref", ""))) is not None:
                (raw.merged if tag == "s:mergeCell" else raw.filters).append(area)
        elif tag in ("s:drawing", "s:tablePart"):
            raw.links.append((tag[2:], attrs.get("r:id", "")))
        elif tag == "s:hyperlink":
            if "r:id" in attrs:
                raw.beside.add(("addresses of links", attrs.get("ref", "")))
        elif tag in _BESIDE:
            raw.beside.add((_BESIDE[tag], attrs.get("shapeId") or attrs.get("r:id") or (str(len(raw.beside)) if tag.endswith("sparkline") else "")))


class _Rich:
    """Collects a text that can have parts with looks of their own. Readings above the words are left out."""

    def __init__(self) -> None:
        self.runs: list[_Run] = []
        self.parts: list[str] = []
        self.font: str | None = None
        self.struck: bool | None = None
        self.raised = ""
        self.formed = self.writing = False
        self.reading = 0

    def start(self, tag: str, attrs: dict[str, str], names: Names) -> None:
        if tag == "s:t":
            self.writing = not self.reading
        elif tag == "s:rPh":
            self.reading += 1
        elif tag == "s:r":
            self._flush()
        elif tag == "s:rFont":
            self.font, self.formed = attrs.get("val"), True
        elif tag == "s:strike":
            self.struck, self.formed = on(attrs.get("val"), True), True
        elif tag == "s:vertAlign":
            self.raised, self.formed = attrs.get("val", ""), True

    def end(self, tag: str) -> None:
        if tag == "s:t":
            self.writing = False
        elif tag == "s:rPh":
            self.reading -= 1
        elif tag == "s:r":
            self._flush()

    def characters(self, text: str) -> None:
        if self.writing:
            self.parts.append(text)

    def _flush(self) -> None:
        if self.parts:
            self.runs.append(_Run(_plain("".join(self.parts)), self.font, self.struck, self.raised))
        self.parts, self.font, self.struck, self.raised = [], None, None, ""

    def take(self) -> str | tuple[_Run, ...]:
        self._flush()
        found = tuple(self.runs) if self.formed else "".join([x.text for x in self.runs])
        self.runs, self.formed, self.writing, self.reading = [], False, False, 0
        return found


def _plain(text: str) -> str:
    """Characters that XML cannot hold are written as _x000D_ in these files."""
    return _ESCAPED.sub(lambda m: chr(int(m[1], 16)), text) if "_x" in text else text


def _marked(node: Node, tag: str) -> bool:
    found = node.first(tag)
    return found is not None and on(found.attrs.get("val"), True)


def _nothing(size: str | None) -> bool:
    """A row or column without any size is as good as hidden."""
    return size is not None and re.fullmatch(r"0+(?:\.0*)?", size) is not None


def _area(text: str) -> _Area | None:
    first, _, last = text.partition(":")
    a, b = _REFERENCE.fullmatch(first), _REFERENCE.fullmatch(last or first)
    if a is None or b is None:
        return None
    rows, cols = sorted((int(a[2]), int(b[2]))), sorted((column(a[1]), column(b[1])))
    return _Area(rows[0], cols[0], rows[1], cols[1]) if rows[0] > 0 and rows[1] <= ROWS and cols[1] <= COLUMNS else None


def _serial(text: str) -> str | None:
    """The number of days behind a date that is written out."""
    try:
        found = datetime.fromisoformat(text.strip().removesuffix("Z"))
    except ValueError:
        return None
    if found.tzinfo is not None or found.year < 1900:
        return None
    days = found - datetime(1899, 12, 30)
    return str(Decimal(days.days - (days.days <= 60)) + Decimal(days.seconds * 10**6 + days.microseconds) / Decimal(86400 * 10**6))


class _Sheet:
    def __init__(self, book: _Book, name: str, part: str, raw: _Raw):
        self.book, self.name, self.part, self.raw = book, name, part, raw
        self.scribe, self.package = book.scribe, book.package
        self.leave, self.problem = book.leave, book.problem
        self.links = self.package.relations(part)
        self.gaps: dict[tuple[str, str], list[tuple[int, int]]] = {}  # what is told of cells, for all of them together
        steps = [0] * (COLUMNS + 2)
        for first, last in raw.hidden_columns:
            steps[first] += 1
            steps[last + 1] -= 1
        self.unseen_columns = [n > 0 for n in accumulate(steps)] if raw.hidden_columns else _ALL_SEEN
        self.columns_shown = [n - 1 for n in accumulate(not x for x in self.unseen_columns)] if raw.hidden_columns else range(COLUMNS + 2)
        self.hidden = sorted(raw.hidden_rows)
        self.listed = sorted(raw.listed_rows - raw.hidden_rows)

    def place(self, area: _Area) -> Place:
        return Place(f"{self.name}!{area.name()}")

    # What a person sees ---------------------------------------------------------------------

    def _row(self, row: int) -> int:
        """How many visible rows stand above a row, together with itself. A hidden row counts as the visible one before it."""
        return bisect_right(self.listed, row) if self.raw.sparse else row - bisect_right(self.hidden, row)

    def _unseen_row(self, row: int) -> bool:
        return row in self.raw.hidden_rows or self.raw.sparse and row not in self.raw.listed_rows

    def items(self) -> list[_Item]:
        """The cells that can be seen, with the reach of merged ones."""
        cells, raw = self.raw.cells, self.raw
        tops: dict[tuple[int, int], _Area] = {}
        covered, effort = 0, EFFORT
        for area in raw.merged:
            if area.top == area.bottom and area.left == area.right:
                continue
            effort -= min(area.bottom - area.top, len(cells)) + 1
            if effort < 0:
                self.problem("unsupported", "a sheet has too many merged cells, not all of them are joined", self.place(area))
                break
            rows = range(area.top, area.bottom + 1) if area.bottom - area.top < len(cells) else [x for x in cells if area.top <= x <= area.bottom]
            for row in rows:
                if (line := cells.get(row)) is None:
                    continue
                effort -= min(area.right - area.left, len(line))
                inside = [x for x in line if area.left <= x <= area.right] if len(line) < area.right - area.left else [x for x in range(area.left, area.right + 1) if x in line]
                for col in inside:
                    if (row, col) == (area.top, area.left):
                        tops[row, col] = area
                    else:
                        del line[col]
                        covered += 1
        self.leave("values that a merged cell covers", covered)
        found = []
        rows_left, columns_left = set(), set()
        for row in sorted(cells):
            row_unseen = self._unseen_row(row)
            for col, (kind, value, style) in sorted(cells[row].items()):
                area = tops.get((row, col)) or _Area(row, col, row, col)
                if row_unseen or self.unseen_columns[col]:
                    top, left = self._row(area.bottom) - (self._row(area.top) - (not row_unseen)), self.columns_shown[area.right] - self.columns_shown[area.left - 1]
                    if top <= 0 or left <= 0:  # Of a merged cell, some part can still be seen.
                        (rows_left if row_unseen else columns_left).add(row if row_unseen else col)
                        continue
                item = self._item(area, kind, value, style)
                if item is not None:
                    found.append(item)
        self.leave("hidden rows", len(rows_left))
        self.leave("hidden columns", len(columns_left))
        return found

    def _item(self, area: _Area, kind: str, value: object, number: int) -> _Item | None:
        book = self.book
        style = book.styles[number] if number < len(book.styles) else _LOST
        at = area.top, area.left
        if kind in GAPS:
            self._tell("unsupported", GAPS[kind], at)
            return self._found(area, [], kind, style.bold)
        place = self.place(area)
        if kind in (TEXT, "logic") and not style.format.words("x").strip():
            self.leave("values that their format hides")
            return None
        if kind == NUMBER:
            shown = style.format.show(value, late=book.late)
            if not shown.certain or not style.known:
                self._tell("unsupported", "the format of {} value{s} is not certain, the stored one is shown", at)
            if not shown.text.strip() or not self.raw.zeros and _zero(value):
                self.leave("values that their format hides")
                return None
            runs: Iterable[_Run] = (_Run(shown.text),)
        elif kind == TEXT:
            runs = (_Run(style.format.words(value)),) if isinstance(value, str) else value
        else:
            runs = (_Run(style.format.words(value) if kind == "logic" else value),)
        pieces = []
        for run in runs:
            if style.struck if run.struck is None else run.struck:
                self.leave(STRUCK)
                continue
            font = style.font if run.font is None else run.font
            text, lost = signs(run.text, font)
            if lost:
                self._tell("unsupported", "{} cell{s} with a sign that has no known letter", at)
            raised = run.raised or style.raised
            if raised in ("superscript", "subscript"):
                text = moved(text, raised == "superscript")
            book.size += len(text)  # Many cells can share one long text.
            if book.size > LONGEST:
                raise TooMuch(f"its cells hold more than {LONGEST:,} characters")
            pieces.append(Piece(text, place, fixed(font) and not fixed(book.usual)))
        if not said(pieces):
            return None
        return self._found(area, pieces, kind, style.bold)

    def _found(self, area: _Area, pieces: list[Piece], kind: str, bold: bool) -> _Item:
        row, col = self._row(area.top), self.columns_shown[area.left]
        row, col = row + self._unseen_row(area.top), col + self.unseen_columns[area.left]
        return _Item(row, col, max(row, self._row(area.bottom)), max(col, self.columns_shown[area.right]), area, pieces, kind, bold)

    def _tell(self, reason: str, detail: str, at: tuple[int, int]) -> None:
        self.gaps.setdefault((reason, detail), []).append(at)

    def _gaps(self) -> None:
        """One problem for cells below each other, because a column often has the same one in every row."""
        for (reason, detail), cells in self.gaps.items():
            cells.sort(key=lambda x: (x[1], x[0]))
            first = 0
            for n in range(1, len(cells) + 1):
                if n < len(cells) and cells[n][1] == cells[n - 1][1] and cells[n][0] == cells[n - 1][0] + 1:
                    continue
                many = n - first > 1
                words = detail.replace("{s}", "s" if many else "").replace("{x}", "" if many else "s").replace("{are}", "are" if many else "is").replace("{}", str(n - first))
                self.problem(reason, words, self.place(_Area(cells[first][0], cells[first][1], cells[n - 1][0], cells[first][1])))
                first = n

    # Tables ---------------------------------------------------------------------------------

    def read(self) -> None:
        raw = self.raw
        items = self.items()
        self._gaps()
        regions: list[tuple[int, int, list[_Item], int | None]] = []
        for area, headers in self._declared():
            inside = [x for x in items if area.holds(x.area.top, x.area.left)]
            if inside:
                items = [x for x in items if not area.holds(x.area.top, x.area.left)]
                visible = sum(not self._unseen_row(area.top + n) for n in range(headers))
                regions.append((min(x.row for x in inside), min(x.col for x in inside), inside, visible))
        regions += [(min(x.row for x in part), min(x.col for x in part), part, None) for part in _parts(items)]
        regions.sort(key=lambda x: x[:2])
        for _, _, part, headers in regions:
            if any(x.pieces for x in part):
                self._region(part, headers)
        self._beside()
        for kind, _ in sorted(raw.beside):
            self.leave(kind)

    def _declared(self) -> Iterator[tuple[_Area, int]]:
        """The areas that the file itself calls tables, with the number of their header rows."""
        for kind, ident in self.raw.links:
            if kind != "tablePart" or (link := self.links.get(ident)) is None or link.outside:
                continue
            try:
                node = self.package.tree(link.target, "s:table")
            except Malformed as error:
                self.problem("malformed", f"a table is not known, {error}", Place(self.name))
                continue
            if (area := _area(node.attrs.get("ref", ""))) is not None:
                yield area, whole(node.attrs.get("headerRowCount"), 1, 0, 1)

    def _region(self, items: list[_Item], headers: int | None) -> None:
        """One table, or texts that stand below each other."""
        rows: dict[int, list[_Item]] = {}
        for item in items:
            rows.setdefault(item.row, []).append(item)
        order = sorted(rows)
        columns = {x.col for x in items}
        if len(columns) == 1 and headers is None:
            for row in order:
                self._paragraph(rows[row])
            return
        if headers is None:  # Titles above a table and remarks below it are no rows of it.
            left = min(columns)
            first = next((n for n, row in enumerate(order) if len(rows[row]) > 1 or rows[row][0].col > left and rows[row][0].right == rows[row][0].col), 0)
            last = len(order)
            while last - 1 > first and len(rows[order[last - 1]]) == 1 and _sentence(rows[order[last - 1]][0]):
                last -= 1
            for row in order[:first]:
                self._paragraph(rows[row])
            body, after = order[first:last], order[last:]
        else:
            body, after = order, []
        self._table([x for row in body for x in rows[row]], headers)
        for row in after:
            self._paragraph(rows[row])

    def _paragraph(self, items: Sequence[_Item]) -> None:
        for item in items:
            coded = all(x.code for x in item.pieces if x.text.strip())
            self.scribe.add("code" if coded else "paragraph", item.pieces)

    def _table(self, items: list[_Item], headers: int | None) -> None:
        starts, rows = sorted({x.col for x in items}), sorted({x.row for x in items})
        if len(starts) * len(rows) > SPARSE * len(items) + SMALL:
            self.problem("unsupported", "cells stand too far apart for a table, they are read one by one", self.place(items[0].area))
            return self._paragraph(items)
        at_col, at_row = {x: n for n, x in enumerate(starts)}, {x: n for n, x in enumerate(rows)}
        grid: list[list[Cell | None]] = [[Cell(())] * len(starts) for _ in rows]
        room = len(starts) * len(rows)  # Merged cells that lie on each other would need more, and Excel does not know them.
        for item in items:
            y, x = at_row[item.row], at_col[item.col]
            wide, high = bisect_right(starts, item.right) - x, bisect_right(rows, item.bottom) - y
            room -= wide * high
            if room < 0:
                wide = high = 1
            for dy in range(high):
                for dx in range(wide):
                    grid[y + dy][x + dx] = None
            grid[y][x] = Cell(tuple(item.pieces), wide, high)
        if headers is None:
            headers = self._headers(items, rows)
        self.scribe.table(grid, headers=min(headers, max(0, len(rows) - 1)))

    def _headers(self, items: Sequence[_Item], rows: Sequence[int]) -> int:
        """How many rows name the columns. A first row only does if it looks different from what stands below it."""
        if len(rows) < 2:
            return 0
        lines: list[list[_Item]] = [[], [], []]
        for item in items:
            if (n := bisect_left(rows, item.row)) < 3:
                lines[n].append(item)
        first, second, third = lines
        if any(x.top == first[0].area.top and any(x.holds(y.area.top, y.area.left) for y in first) for x in self.raw.filters):
            return 1
        texts = lambda line: all(x.kind == TEXT for x in line)  # noqa: E731
        bold = lambda line: bool(line) and all(x.bold for x in line)  # noqa: E731
        if any(x.right > x.col for x in first) and third and (texts(first) or bold(first)) and (bold(second) and not bold(third) or texts(second) and self._above(second, items)):
            return 2
        if bold(first) and not bold(second):
            return 1
        return int(texts(first) and self._above(first, items))

    @staticmethod
    def _above(line: Sequence[_Item], items: Sequence[_Item]) -> bool:
        """Whether some text of a row stands above values that are all of another kind."""
        named = {x.col for x in line}
        kinds: dict[int, set[str]] = {}
        for item in items:
            if item.row > line[0].row and item.col in named:
                kinds.setdefault(item.col, set()).add("text" if item.kind == TEXT else "value")
        return any(x == {"value"} for x in kinds.values())

    # Beside the cells -----------------------------------------------------------------------

    def _beside(self) -> None:
        """Pictures, charts and comments."""
        for kind, ident in self.raw.links:
            if kind == "drawing" and (link := self.links.get(ident)) is not None and not link.outside:
                try:
                    root = self.package.tree(link.target, "xdr:wsDr")
                except Malformed as error:
                    self.problem("malformed", f"the pictures of a sheet cannot be read, {error}", Place(self.name))
                    continue
                _Shapes(self, link.target).read(root)
        for link in dict.fromkeys(self.links.values()):
            if link.outside or link.kind not in ("comments", "threadedComment") or not self.package.has(link.target):
                continue
            try:
                self.leave("comments", self._comments(link))
            except Malformed as error:
                self.problem("malformed", f"the comments of a sheet cannot be read, {error}", Place(self.name))

    def _comments(self, link: Relation) -> int:
        """The newer kind of comments stands in the file once more in the older form, so only its answers count."""
        if link.kind == "comments":
            return sum(len(x.all("s:comment")) for x in self.package.tree(link.target, "s:comments").all("s:commentList"))
        found = 0

        def start(raw: str, attrs: dict[str, str]) -> None:
            nonlocal found
            found += raw.rpartition(" ")[2] == "threadedComment" and "parentId" in attrs
        self.package.parse(link.target, start, lambda _: None, lambda _: None)
        return found


class _Shapes:
    """What lies on top of the cells. The cell below its upper left corner is its place."""

    def __init__(self, sheet: _Sheet, part: str):
        self.sheet, self.part, self.scribe = sheet, part, sheet.scribe
        self.leave, self.problem = sheet.leave, sheet.problem
        self.links = sheet.package.relations(part)

    def read(self, root: Node) -> None:
        for anchor in root.nodes:
            if anchor.tag == "mc:AlternateContent":
                option = chosen(anchor)
                for inside in option.nodes if option is not None else ():
                    self._anchor(inside, f"/{anchor.step}/{option.step}/{inside.step}")
            else:
                self._anchor(anchor, f"/{anchor.step}")

    def _anchor(self, node: Node, path: str) -> None:
        start = node.first("xdr:from")
        number = lambda tag: whole(x.text, 0, 0, ROWS) if start is not None and (x := start.first(tag)) is not None else 0  # noqa: E731
        row, col = number("xdr:row") + 1, min(number("xdr:col") + 1, COLUMNS)
        where = self.sheet.place(_Area(row, col, row, col)).where
        for item in node.nodes:
            if item.name not in ("from", "to", "ext", "pos", "clientData"):
                self.shape(item, where, f"{path}/{item.step}")

    def shape(self, node: Node, where: str, path: str) -> None:
        if node.tag == "mc:AlternateContent":
            if (option := chosen(node)) is not None:
                for item in option.nodes:
                    self.shape(item, where, f"{path}/{option.step}/{item.step}")
            return
        about = next((y for x in node.nodes if x.name.startswith("nv") and (y := x.first("xdr:cNvPr")) is not None), None)
        place = Place(where)
        if unseen(about):
            self.leave(UNSEEN)
            return
        text, _ = alternative(about, path)
        if text:
            self.scribe.add("alt", [Piece(text, place)])
        if node.tag == "xdr:grpSp":
            for item in node.nodes:
                if not item.name.endswith("Pr"):
                    self.shape(item, where, f"{path}/{item.step}")
        elif node.tag == "xdr:sp":
            body = node.first("xdr:txBody")
            written = False
            for part in body.all("a:p") if body is not None else ():
                written = self.scribe.add("paragraph", line(part, Place(f"{where} {self.part} {path}/{body.step}/{part.step}"), self)) or written
            if not written and not text:
                self.leave("shapes without a text")
        elif node.tag == "xdr:graphicFrame":
            held = node.first("a:graphic", "a:graphicData")
            inside = held.nodes if held is not None else []
            if inside and inside[0].tag == "dgm:relIds":
                nest = Nest(self.scribe)
                for depth, key, pieces in diagram(self.sheet.package, self.links, inside[0], None, self, place):
                    nest.item([Piece(x.text, Place(f"{where} {x.place.where}"), x.code) for x in pieces], max(0, depth - 1), "diagram")
            elif any(x.name == "chart" for x in inside):
                self.problem("unsupported", "a chart is not read", place)
            else:
                self.problem("unsupported", "an object on a sheet is not read", place)
        elif node.tag != "xdr:cxnSp" and not text:
            if adorning(about):
                self.leave(ADORNING)
            else:
                self.problem("unsupported", "a picture without an alternative text is not read", place)


def _zero(value: object) -> bool:
    try:
        return not Decimal(str(value).strip())
    except ArithmeticError:
        return False


def _sentence(item: _Item) -> bool:
    text = "".join(x.text for x in item.pieces).strip()
    return item.kind == TEXT and (len(text.split()) > 4 or text.endswith((".", "!", "?", ":", "\u061f")))


def _parts(items: list[_Item]) -> list[list[_Item]]:
    """Cut a sheet at its empty rows and columns, and the parts again, as long as something changes."""
    done, waiting = [], [(items, 0, 0)]
    while waiting:
        part, still, depth = waiting.pop()
        if still > 1 or depth > CUTS or len(part) < 2:
            done += [part] if part else []
            continue
        by_row = depth % 2 == 0
        part = sorted(part, key=(lambda x: x.row) if by_row else (lambda x: x.col))
        cut, reach = 0, 0
        pieces = []
        for n, item in enumerate(part):
            low, high = (item.row, item.bottom) if by_row else (item.col, item.right)
            if n and low > reach + 1:
                pieces.append(part[cut:n])
                cut = n
            reach = max(reach, high)
        pieces.append(part[cut:])
        waiting += [(x, 0 if len(pieces) > 1 else still + 1, depth + 1) for x in pieces]
    return done
