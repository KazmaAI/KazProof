"""What the drawing commands of a PDF page put on the paper: runs of letters with their place, ruling lines and pictures.

A page is a small program without loops. It can call other parts of the file many times, so all work is counted against the budget of the file.
Everything is measured from the upper left corner of the page as a reader sees it, in points.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from math import atan2, cos, degrees, hypot, radians, sin
from typing import Any

from .direction import RIGHT
from .pdf_fonts import Font, drawn, spelled
from .pdf_objects import ARRAY, ARRAY_END, HEX, NAME, NUMBER, OPEN, STRING, TABLE, TOKEN, WORD, File, Ref, Stream, literal, name as read_name, number as read_number, parse, unhex
from .structured import Malformed

Matrix = tuple[float, float, float, float, float, float]
Area = tuple[float, float, float, float]

DEPTH = 12  # forms inside of forms
SHAPES = 20_000  # lines and areas of one page
RUNS = 1_000_000  # of one page
STATES = 500  # saved states
SAID = 4000  # characters that replace what is drawn
FAR = 1e6
THIN = 3.0  # an area that is not wider than this is a line
ARTIFACT = -1  # what the file itself calls decoration
FIELD = -2  # what stands in a form
_PLAIN: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def times(a: Matrix, b: Matrix) -> Matrix:
    """First `a`, then `b`."""
    return a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]


def around(matrix: Matrix, left: float, top: float, right: float, bottom: float) -> Area:
    a, b, c, d, e, f = matrix
    xs = [a * x + c * y + e for x, y in ((left, top), (right, top), (left, bottom), (right, bottom))]
    ys = [b * x + d * y + f for x, y in ((left, top), (right, top), (left, bottom), (right, bottom))]
    return min(xs), min(ys), max(xs), max(ys)


@dataclass(slots=True, eq=False)
class Run:
    """Letters that one command drew beside each other, without a blank. `start`, `end` and `base` belong to a page that was turned until this text is level."""

    text: str  # as it stands on the page, from left to right
    start: float
    end: float
    base: float
    size: float
    font: Font
    angle: int
    go: int  # What has the same number was drawn without a new position.
    mark: Any  # which part of the structure of the file it belongs to
    before: bool = False  # whether the same command drew a blank before it, and behind it
    after: bool = False
    unseen: bool = False
    white: int = -1  # the number of painted areas below it, if its letters have the colour of the paper
    whole: bool = False  # whether the text is in the order of reading, because the file says it apart from the letters
    more: list[Run] | None = None  # what stood on other lines and was replaced by the text of this one
    signs: str = ""  # the codes behind the text


@dataclass(slots=True, eq=False)
class Picture:
    """The matrix turns a square of the size one to the place on the page."""

    box: Area
    source: Any
    matrix: Matrix
    mark: Any


@dataclass(slots=True)
class Drawn:
    runs: list[Run] = field(default_factory=list)
    rules: list[Area] = field(default_factory=list)
    pictures: list[Picture] = field(default_factory=list)
    paints: list[Area] = field(default_factory=list)
    shapes: int = 0  # everything that is neither text nor a picture nor a ruling line
    left: Counter[str] = field(default_factory=Counter)
    faults: list[str] = field(default_factory=list)


class _State:
    __slots__ = ("ctm", "font", "size", "chars", "words", "scale", "lead", "rise", "mode", "white", "space", "clip", "line", "clear", "dark")

    def __init__(self, ctm: Matrix, clip: Area):
        self.ctm, self.clip = ctm, clip
        self.font: Font | None = None
        self.size = self.chars = self.words = self.lead = self.rise = 0.0
        self.scale, self.line, self.mode = 1.0, 1.0, 0
        self.white = False  # whether areas are filled with the colour of the paper
        self.dark = True  # whether lines are drawn with another one
        self.clear = False  # whether nothing that is drawn can be seen
        self.space: Any = None

    def copy(self) -> _State:
        other = _State.__new__(_State)
        for key in _State.__slots__:
            setattr(other, key, getattr(self, key))
        return other


class Painter:
    """Runs the commands of one page after the other. The fonts are kept for the whole file."""

    def __init__(self, file: File, hidden: frozenset[int] = frozenset()):
        self.file, self.hidden = file, hidden  # the numbers of layers that are switched off
        self.fonts: dict[Any, Font | None] = {}
        self.held: list[Any] = []  # so that no other value gets the identity of a font
        self.spaces: dict[Any, Any] = {}
        self.go = 0
        self.usual: Font | None = None
        self.steps: dict[bytes, Callable[[list[Any]], None]] = {
            b"Tj": self._show, b"TJ": self._show_all, b"'": self._next_show, b'"': self._spaced_show, b"Td": self._move, b"TD": self._move_lead, b"Tm": self._set, b"T*": self._next, b"BT": self._begin,
            b"Tf": self._choose, b"Tc": self._chars, b"Tw": self._words, b"Tz": self._scale, b"TL": self._lead, b"Ts": self._rise, b"Tr": self._mode, b"q": self._save, b"Q": self._restore, b"cm": self._concat,
            b"re": self._box, b"m": self._start, b"l": self._line, b"c": self._curve, b"v": self._curve, b"y": self._curve, b"h": self._close, b"W": self._cut, b"W*": self._cut, b"n": self._end,
            b"f": self._fill, b"F": self._fill, b"f*": self._fill, b"S": self._stroke, b"s": self._stroke, b"B": self._both, b"B*": self._both, b"b": self._both, b"b*": self._both, b"w": self._wide, b"sh": self._shade,
            b"rg": self._color, b"g": self._color, b"k": self._ink, b"sc": self._other, b"scn": self._other, b"cs": self._space, b"RG": self._line_color, b"G": self._line_color, b"K": self._line_ink, b"SC": self._line_other,
            b"SCN": self._line_other, b"Do": self._call, b"gs": self._change, b"BDC": self._open, b"BMC": self._open, b"EMC": self._shut}

    # One page -------------------------------------------------------------------------------

    def page(self, data: bytes, resources: Any, base: Matrix, width: float, height: float) -> Drawn:
        self.out, self.base, self.size = Drawn(), base, (width, height)
        self.state, self.saved = _State(base, (0.0, 0.0, width, height)), []
        self.text = self.start_of_line = _PLAIN
        self.shift = 0.0  # how far the text went since its matrix was set
        self.frame: tuple[Any, ...] | None = None
        self.path: list[tuple[float, float, float, float, bool]] = []
        self.bent, self.pen, self.first, self.cutting = False, (0.0, 0.0), (0.0, 0.0), False
        self.marks: list[tuple[Any, bool, int, str | None, int]] = []
        self.mark: Any = None
        self.unseen = 0
        self.gap = False  # whether the last command ended with a blank
        self.calls: list[int] = []  # for each open form, how many states were saved before it
        self.inside: list[int] = []  # the numbers of the open forms
        self.low = 0  # marked parts below this one belong to the page around the form
        self._run(data, resources, 0, 0)
        while self.marks:
            self._shut([])
        return self.out

    def over(self, matrix: Matrix, form: Stream) -> None:
        """Something that is drawn on the finished page, such as the value of a field."""
        self.state, self.mark, self.unseen = _State(times(matrix, self.base), (0.0, 0.0, *self.size)), FIELD, 0
        self._new()
        self.form(form, 0)

    def say(self, text: str, box: Area) -> None:
        """A text that has a place, but no drawing."""
        a, b, c, d = around(self.base, *box)
        lines = [x for x in text.splitlines() if x.strip()][:1000]
        if self.usual is None:
            self.usual = Font(self.file, {"Subtype": "Type1", "BaseFont": "Helvetica"})
        size = min(10.0, max(1.0, (d - b) * 0.7))
        for n, line in enumerate(lines):
            self.out.runs.append(Run(" ".join(line.split()), a, c, b + size * (1 + 1.2 * n), size, self.usual, 0, self._new(), FIELD, whole=True))

    def _run(self, data: bytes, resources: Any, owner: int, depth: int) -> None:
        """The commands of a page or a form. `owner` is the number of the form, because numbers of marked parts count for themselves there."""
        before = self.resources if depth else None, self.owner if depth else 0
        self.resources, self.owner = resources, owner
        self.file.spend(len(data) * 250 + 15_000)
        args: list[Any] = []
        array: list[Any] | None = None
        steps, at, end = self.steps, 0, len(data)
        push = args.append
        try:
            while at < end:
                go_on = end
                for found in TOKEN.finditer(data, at):
                    kind = found.lastindex
                    if kind == NUMBER:
                        try:
                            value: Any = float(found[1])
                        except ValueError:
                            value = float(read_number(found[1]))
                        push(value) if array is None else array.append(value)
                    elif kind == WORD:
                        word = found[9]
                        step = steps.get(word)
                        if step:
                            step(args)
                        elif word == b"BI":
                            go_on = self._inline(data, found.end())
                            args.clear()
                            break
                        args.clear()
                        if array is not None:
                            array = None
                    elif kind == STRING:
                        push(found[3]) if array is None else array.append(found[3])
                    elif kind == HEX:
                        push(unhex(found[4])) if array is None else array.append(unhex(found[4]))
                    elif kind == ARRAY:
                        array = []
                    elif kind == ARRAY_END:
                        if array is not None:
                            push(array)
                            array = None
                    elif kind == NAME:
                        push(read_name(found[2])) if array is None else array.append(read_name(found[2]))
                    elif kind == OPEN:
                        value, go_on = literal(data, found.end())
                        push(value) if array is None else array.append(value)
                        break
                    elif kind == TABLE or found[11] == b"<":  # Letters can be written as numbers with blanks between them.
                        value, go_on = parse(data, found.start())
                        push(value) if array is None else array.append(value)
                        break
                    if len(args) > 200:
                        del args[:100]
                at = go_on
        except Malformed as error:
            if type(error) is not Malformed:
                raise
            self.out.faults.append("a part of what it draws is damaged")
        finally:
            if depth:
                self.resources, self.owner = before

    def _named(self, kind: str, name: Any) -> tuple[Any, Any]:
        """An entry of the resources: how it is named in the file, and its value."""
        found = self.file.table(self.file.table(self.resources).get(kind)).get(name) if isinstance(name, str) else None
        return found, self.file.resolve(found)

    # State ----------------------------------------------------------------------------------

    def _save(self, args: list[Any]) -> None:
        if len(self.saved) < STATES:
            self.saved.append(self.state)
            self.state = self.state.copy()
        else:
            raise Malformed("too many states")

    def _restore(self, args: list[Any]) -> None:
        if len(self.saved) > (self.calls[-1] if self.calls else 0):
            self.state = self.saved.pop()
            self.frame = None

    def _concat(self, args: list[Any]) -> None:
        if len(args) >= 6:
            self.state.ctm = times(tuple(map(_real, args[-6:])), self.state.ctm)
            self.frame = None

    def _change(self, args: list[Any]) -> None:
        table = self._named("ExtGState", args[-1] if args else None)[1]
        if not isinstance(table, dict):
            return
        clear = self.file.resolve(table.get("ca"))
        if type(clear) in (int, float):
            self.state.clear = clear < 0.02
        font = self.file.list(table.get("Font"))
        if len(font) == 2:
            self.state.font, self.state.size = self._font(font[0]), _real(self.file.resolve(font[1]))
            self.frame = None
        line = self.file.resolve(table.get("LW"))
        if type(line) in (int, float):
            self.state.line = line

    def _wide(self, args: list[Any]) -> None:
        self.state.line = _real(args[-1]) if args else 1.0

    # Colours: only whether something has the colour of the paper --------------------------------------------------------

    def _color(self, args: list[Any]) -> None:
        self.state.white, self.state.space = bool(args) and all(_real(x) >= 0.99 for x in args), None

    def _ink(self, args: list[Any]) -> None:
        self.state.white, self.state.space = len(args) == 4 and all(_real(x) <= 0.01 for x in args), None

    def _space(self, args: list[Any]) -> None:
        name = args[-1] if args else None
        self.state.space, self.state.white = self._kind(name), False

    def _kind(self, name: Any) -> str:
        """Whether the largest or the smallest value of a colour is white."""
        if name in ("DeviceRGB", "DeviceGray", "CalRGB", "CalGray"):
            return "light"
        if name == "DeviceCMYK":
            return "ink"
        key, value = self._named("ColorSpace", name)
        if key is None:
            return ""
        key = key if type(key) is Ref else (id(self.resources), name)
        if key not in self.spaces:
            kind = ""
            items = value if isinstance(value, list) else [value]
            first = self.file.resolve(items[0]) if items else None
            if first == "ICCBased" and len(items) > 1:
                kind = {1: "light", 3: "light", 4: "ink"}.get(self.file.at(items[1], "N"), "")
            elif first in ("Separation", "DeviceN"):
                kind = "ink"
            elif isinstance(first, str) and first in ("DeviceRGB", "DeviceGray", "CalRGB", "CalGray", "DeviceCMYK"):
                kind = "ink" if first == "DeviceCMYK" else "light"
            self.spaces[key] = kind
        return self.spaces[key]

    def _other(self, args: list[Any]) -> None:
        values = [x for x in args if type(x) is float]
        kind = self.state.space
        self.state.white = len(values) == len(args) > 0 and (kind == "light" and min(values) >= 0.99 or kind == "ink" and max(values) <= 0.01)

    def _line_color(self, args: list[Any]) -> None:
        self.state.dark = not args or not all(_real(x) >= 0.99 for x in args)

    def _line_ink(self, args: list[Any]) -> None:
        self.state.dark = len(args) != 4 or any(_real(x) > 0.01 for x in args)

    def _line_other(self, args: list[Any]) -> None:
        self.state.dark = True

    # Shapes ---------------------------------------------------------------------------------

    def _point(self, x: float, y: float) -> tuple[float, float]:
        a, b, c, d, e, f = self.state.ctm
        return a * x + c * y + e, b * x + d * y + f

    def _box(self, args: list[Any]) -> None:
        if len(args) >= 4 and len(self.path) < SHAPES:
            x, y, w, h = map(_real, args[-4:])
            self.path.append((*around(self.state.ctm, x, y, x + w, y + h), True))
            self.pen = self.first = self._point(x, y)

    def _start(self, args: list[Any]) -> None:
        if len(args) >= 2:
            self.pen = self.first = self._point(_real(args[-2]), _real(args[-1]))

    def _line(self, args: list[Any]) -> None:
        if len(args) >= 2:
            self._to(self._point(_real(args[-2]), _real(args[-1])))

    def _to(self, point: tuple[float, float]) -> None:
        if len(self.path) < SHAPES:
            self.path.append((*self.pen, *point, False))
        self.pen = point

    def _curve(self, args: list[Any]) -> None:
        if len(args) >= 4:
            self.bent = True
            self._to(self._point(_real(args[-2]), _real(args[-1])))

    def _close(self, args: list[Any]) -> None:
        if self.pen != self.first:
            self._to(self.first)

    def _cut(self, args: list[Any]) -> None:
        self.cutting = True

    def _end(self, args: list[Any]) -> None:
        if self.cutting:
            boxes = [_level(*p[:4]) for p in self.path]
            clip = self.state.clip
            if boxes:
                self.state.clip = (max(clip[0], min(b[0] for b in boxes)), max(clip[1], min(b[1] for b in boxes)), min(clip[2], max(b[2] for b in boxes)), min(clip[3], max(b[3] for b in boxes)))
            else:
                self.state.clip = (0.0, 0.0, 0.0, 0.0)
        self.path, self.bent, self.cutting = [], False, False

    def _seen(self) -> bool:
        return not (self.unseen or self.state.clear)

    def _fill(self, args: list[Any]) -> None:
        self._paint(True, False)

    def _stroke(self, args: list[Any]) -> None:
        self._paint(False, True)

    def _both(self, args: list[Any]) -> None:
        self._paint(True, True)

    def _paint(self, fill: bool, stroke: bool) -> None:
        out, state, left, top, right, bottom = self.out, self.state, *self.state.clip
        if self.path and self._seen():
            fill, stroke = fill and not state.white, stroke and state.dark
            line = state.line * hypot(state.ctm[0], state.ctm[1])
            areas = [p for p in self.path if p[4]]
            lines = [p for p in self.path if not p[4]]
            found: list[Area] = []
            if fill:
                if lines:
                    boxes = [_level(*p[:4]) for p in lines]
                    areas.append((min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes), not self.bent))
                for a, b, c, d, straight in areas:
                    if straight and min(c - a, d - b) <= THIN:
                        found.append((a, b, c, d))
                    else:
                        out.shapes += 1
                        if len(out.paints) < SHAPES:
                            out.paints.append((a, b, c, d))
            if stroke:
                half = min(line, THIN) / 2
                for a, b, c, d, area in self.path:
                    if area:
                        found += [(a, b - half, c, b + half), (a, d - half, c, d + half), (a - half, b, a + half, d), (c - half, b, c + half, d)] if c - a > THIN and d - b > THIN else [(a, b, c, d)]
                    elif not self.bent and (abs(a - c) < 0.5 or abs(b - d) < 0.5):
                        a, b, c, d = _level(a, b, c, d)
                        found.append((a - half, b, c + half, d) if c - a < d - b else (a, b - half, c, d + half))
                    else:
                        out.shapes += 1
            for a, b, c, d in found:
                a, b, c, d = max(a, left), max(b, top), min(c, right), min(d, bottom)
                if a <= c and b <= d and len(out.rules) < SHAPES:
                    out.rules.append((a, b, c, d))
        self._end([])

    def _shade(self, args: list[Any]) -> None:
        if self._seen() and len(self.out.paints) < SHAPES:
            self.out.paints.append(self.state.clip)
            self.out.shapes += 1

    # Pictures and forms ---------------------------------------------------------------------

    def _call(self, args: list[Any]) -> None:
        name, value = self._named("XObject", args[-1] if args else None)
        if not isinstance(value, Stream):
            return
        kind = self.file.at(value, "Subtype")
        if self._layer_off(value.about.get("OC")):
            self.out.left["pictures and forms on layers that are switched off"] += 1
        elif kind == "Image":
            self._picture(name if type(name) is Ref else value)
        elif kind == "Form":
            self.form(value, name.number if type(name) is Ref else 0)

    def form(self, form: Stream, number: int) -> None:
        if number and number in self.inside:
            return
        if len(self.calls) >= DEPTH:
            self.out.faults.append("its forms are nested too deeply")
            return
        body, _, fault = self.file.unpack(form)
        if fault:
            self.out.faults.append(f"a part of what it draws could not be read, because {fault}")
        matrix = self.file.numbers(form.about.get("Matrix"), 6)
        saved = self.state, self.text, self.start_of_line, self.shift, self.path, self.pen, self.first
        self.state = self.state.copy()
        if matrix:
            self.state.ctm = times(tuple(map(float, matrix)), self.state.ctm)
        box = self.file.numbers(form.about.get("BBox"), 4)
        if box:
            a, b, c, d = around(self.state.ctm, *box)
            clip = self.state.clip
            self.state.clip = max(a, clip[0]), max(b, clip[1]), min(c, clip[2]), min(d, clip[3])
        self.path, self.frame = [], None
        self.calls.append(len(self.saved))
        self.inside.append(number)
        low, self.low = self.low, len(self.marks)
        try:
            self._run(body, form.about.get("Resources", self.resources), number, len(self.calls))
        finally:
            while len(self.marks) > self.low:
                self._shut([])
            self.low = low
            del self.saved[self.calls.pop():]
            self.inside.pop()
            self.state, self.text, self.start_of_line, self.shift, self.path, self.pen, self.first = saved
            self.frame, self.bent, self.cutting = None, False, False

    def _picture(self, source: Any) -> None:
        box = around(self.state.ctm, 0.0, 0.0, 1.0, 1.0)
        a, b, c, d = self.state.clip
        shown = max(box[0], a), max(box[1], b), min(box[2], c), min(box[3], d)
        if not self._seen():
            self.out.left["pictures that cannot be seen"] += 1
        elif not (shown[0] < shown[2] and shown[1] < shown[3]):
            self.out.left["pictures outside of the page"] += 1
        elif len(self.out.pictures) < SHAPES:
            self.out.pictures.append(Picture(shown, source, self.state.ctm, self.mark))
            self.out.paints.append(shown)

    def _inline(self, data: bytes, at: int) -> int:
        """A picture inside of the commands. Its data can hold everything, so its end is searched with care."""
        about: dict[str, Any] = {}
        while True:
            key, at = parse(data, at)
            if key == "ID":
                break
            value, at = parse(data, at)
            if isinstance(key, str):
                about[_LONG.get(key, key)] = value
        start = at + (data[at:at + 1] in (b" ", b"\n", b"\r", b"\t")) + (data[at:at + 2] == b"\r\n")
        wide, high, bits = about.get("Width"), about.get("Height"), about.get("BitsPerComponent", 1)
        plain = {"DeviceGray": 1, "G": 1, "DeviceRGB": 3, "RGB": 3, "DeviceCMYK": 4, "CMYK": 4}.get(about.get("ColorSpace"), 1 if about.get("ImageMask") else 0)
        after = start
        if "Filter" not in about and plain and all(type(x) is int and x > 0 for x in (wide, high, bits)):
            after = start + (wide * plain * bits + 7) // 8 * high
        while True:
            end = data.find(b"EI", after)
            self.file.spend(max(0, (end if end >= 0 else len(data)) - after) + 50)
            if end < 0:
                raise Malformed("a picture has no end", len(data))
            after = end + 2
            if data[end - 1:end] in (b" ", b"\n", b"\r", b"\t", b"") or "Filter" in about and data[end - 1:end] == b">" or end == start:
                rest = data[after:after + 40]
                if (not rest or rest[:1] in b" \n\r\t") and all(x in _TEXTUAL for x in rest):
                    break
        self._picture(Stream(about, data, start, end))
        return after

    # Marked parts ---------------------------------------------------------------------------

    def _open(self, args: list[Any]) -> None:
        tag = args[0] if args else None
        about = args[1] if len(args) > 1 else None
        if isinstance(about, str):
            named, value = self._named("Properties", about)
            if tag == "OC":
                off = self._layer_off(named)
                self.marks.append((self.mark, off, len(self.out.runs), None, len(self.out.pictures)))
                self.unseen += off
                return
            about = value
        about = about if isinstance(about, dict) else {}
        said = self.file.resolve(about.get("ActualText"))
        self.marks.append((self.mark, False, len(self.out.runs), spoken(said) if isinstance(said, bytes) and not any(m[3] is not None for m in self.marks) else None, len(self.out.pictures)))
        number = about.get("MCID")
        if type(number) is int and number >= 0:
            self.mark = (self.owner, number)
        elif tag == "Artifact" and self.mark is None:
            self.mark = ARTIFACT
        if len(self.marks) > STATES:
            raise Malformed("too many parts inside of each other")

    def _shut(self, args: list[Any]) -> None:
        if len(self.marks) > self.low:
            self.mark, off, start, said, pictures = self.marks.pop()
            self.unseen -= off
            if said is not None:
                self._replace(said, start, pictures)

    def _layer_off(self, layer: Any) -> bool:
        """Whether the file switches a layer off. A group of layers is seen as long as one of them is."""
        if not self.hidden or layer is None:
            return False
        if type(layer) is Ref and layer.number in self.hidden:
            return True
        group = self.file.resolve(layer)
        if not isinstance(group, dict) or group.get("Type") != "OCMD":
            return False
        members = group.get("OCGs")
        members = members if isinstance(members, list) else self.file.list(members) or [members]
        off = [type(x) is Ref and x.number in self.hidden for x in members[:1000] if x is not None]
        rule = self.file.at(group, "P")
        return bool(off) and (any(off) if rule == "AllOn" else not any(off) if rule == "AnyOff" else not all(off) if rule == "AllOff" else all(off))

    def _replace(self, said: str, start: int, pictures: int) -> None:
        """The file says what the letters mean, and that counts more than the letters."""
        every = self.out.runs[start:]
        runs = [r for r in every if r.text != " "] or every
        if not runs:
            if said.strip() and len(self.out.pictures) > pictures and self.state.font:
                box = self.out.pictures[pictures].box
                self.out.runs.append(Run(said.strip(), box[0], box[2], box[3], min(12.0, box[3] - box[1]), self.state.font, 0, self._new(), self.mark, whole=True))
                del self.out.pictures[pictures:]
            return
        del self.out.runs[start:]
        first = max(runs, key=lambda r: r.end - r.start)  # Marks above a letter have no width and stand higher.
        words = said.split()
        if not words:
            if said:  # The letters stand for a blank.
                first.text = " "
                self.out.runs.append(first)
            self.out.left["signs that have no text, as the file says"] += not said
            return
        line = [r for r in runs if r.angle == first.angle and abs(r.base - first.base) < 0.5 * first.size]
        ends = min(r.start for r in line), max(r.end for r in line)
        mixed = bool(RIGHT.search(said)) and any(x.isalnum() and not RIGHT.match(x) for x in said)
        first.before = runs[0].before or said[:1].isspace()
        first.after = runs[-1].after or said[-1:].isspace()
        if len(words) > 1 and len(words) == len(line) == len(runs) and not RIGHT.search(said):
            for run, word in zip(sorted(line, key=lambda r: r.start), words):
                run.text, run.signs = word, ""
            self.out.runs += runs
            return
        first.signs = ""
        first.text, first.whole = (drawn(words[0]), False) if len(words) == 1 and not mixed else (" ".join(words), True)
        first.start, first.end = ends
        first.more = [r for r in runs if r not in line] or None
        first.size = max(r.size for r in line)
        self.out.runs.append(first)

    # Text -----------------------------------------------------------------------------------

    def _new(self) -> int:
        self.go += 1
        self.gap = False
        return self.go

    def _begin(self, args: list[Any]) -> None:
        self.text = self.start_of_line = _PLAIN
        self.shift, self.frame = 0.0, None
        self._new()

    def _choose(self, args: list[Any]) -> None:
        if len(args) >= 2:
            self.state.font, self.state.size = self._font(self._named("Font", args[-2])[0]), _real(args[-1])
            self.frame = None

    def _font(self, named: Any) -> Font | None:
        key = named if type(named) is Ref else id(named)
        if key not in self.fonts:
            table = self.file.resolve(named)
            self.file.spend(1_000_000)
            self.fonts[key] = Font(self.file, table) if isinstance(table, dict) else None
            self.held.append(named)
        return self.fonts[key]

    def _chars(self, args: list[Any]) -> None:
        self.state.chars = _real(args[-1]) if args else 0.0

    def _words(self, args: list[Any]) -> None:
        self.state.words = _real(args[-1]) if args else 0.0

    def _scale(self, args: list[Any]) -> None:
        self.state.scale, self.frame = (_real(args[-1]) if args else 100.0) / 100, None

    def _lead(self, args: list[Any]) -> None:
        self.state.lead = _real(args[-1]) if args else 0.0

    def _rise(self, args: list[Any]) -> None:
        self.state.rise = _real(args[-1]) if args else 0.0

    def _mode(self, args: list[Any]) -> None:
        self.state.mode = int(_real(args[-1])) if args else 0

    def _go(self, x: float, y: float) -> None:
        a, b, c, d, e, f = self.start_of_line
        self.text = self.start_of_line = a, b, c, d, x * a + y * c + e, x * b + y * d + f
        self.shift, self.frame = 0.0, None
        self._new()

    def _move(self, args: list[Any]) -> None:
        if len(args) >= 2:
            self._go(_real(args[-2]), _real(args[-1]))

    def _move_lead(self, args: list[Any]) -> None:
        if len(args) >= 2:
            self.state.lead = -_real(args[-1])
            self._go(_real(args[-2]), _real(args[-1]))

    def _set(self, args: list[Any]) -> None:
        if len(args) >= 6:
            self.text = self.start_of_line = tuple(map(_real, args[-6:]))
            self.shift, self.frame = 0.0, None
            self._new()

    def _next(self, args: list[Any]) -> None:
        self._go(0.0, -self.state.lead)

    def _next_show(self, args: list[Any]) -> None:
        self._next(args)
        self._show(args)

    def _spaced_show(self, args: list[Any]) -> None:
        if len(args) >= 3:
            self.state.words, self.state.chars = _real(args[-3]), _real(args[-2])
        self._next_show(args)

    def _show_all(self, args: list[Any]) -> None:
        if not args or not isinstance(args[-1], list):
            return
        state = self.state
        for item in args[-1]:
            if type(item) is float:
                self.shift -= item * state.size * (state.scale if not state.font or not state.font.upright else 1.0) / 1000
            elif type(item) is bytes:
                self._draw(item)

    def _show(self, args: list[Any]) -> None:
        if args and type(args[-1]) is bytes:
            self._draw(args[-1])

    def _level_text(self) -> tuple[Any, ...]:
        """How the text lies on the page: the matrix, its angle, and how much larger it is there."""
        state = self.state
        a, b, c, d, e, f = times(self.text, state.ctm)
        side = -1.0 if state.size < 0 else 1.0
        along = state.scale < 0
        x, y = (-a * side, -b * side) if along else (a * side, b * side)
        if state.font and state.font.upright:  # Such text runs down, so the page is turned to read it.
            x, y = -c * side, -d * side
        large = hypot(x, y)
        if not large or not large < FAR:
            return ()
        area = abs(a * d - b * c) / large
        angle = 0 if y == 0 and x > 0 else round(degrees(atan2(y, x))) % 360
        self.frame = found = a, b, c, d, e, f, angle, cos(radians(angle)), sin(radians(angle)), large, area * abs(state.size)
        return found

    def _draw(self, text: bytes) -> None:
        state = self.state
        font = state.font
        if font is None or not text:
            if text:
                self.out.left["texts without a font"] += 1
            return
        frame = self.frame or self._level_text()
        signs = font.split(text)
        said = signs.translate(font.letters)
        cut = font.cut
        pieces = cut.split(signs) if cut and cut.search(signs) else (signs,)
        wide, size, chars, scale = font.wide.__getitem__, state.size, state.chars, state.scale
        upright = font.upright
        at, blank = 0, False
        out, clip = self.out, state.clip
        even = len(said) == len(signs)
        for piece in pieces:
            if piece:
                count = len(piece)
                step = sum(map(wide, piece)) * size + count * chars
                if state.words:
                    step += state.words * font.spaces(piece)
                step *= -1.0 if upright else scale
                if blank:
                    last = out.runs[-1] if out.runs else None
                    if last and last.go == self.go and last.text != " ":
                        last.after = True
                    elif frame:  # A blank that was drawn on its own shows where the direction of the text changes.
                        self._add(" ", step, frame, font, clip)
                    self.gap = True
                elif frame:
                    self._add(said[at:at + count] if even else piece.translate(font.letters), step - (0 if upright else chars * scale), frame, font, clip, piece)
                else:
                    out.left["words without a size"] += 1
                self.shift += step
                at += count
            blank = not blank

    def _add(self, text: str, step: float, frame: tuple[Any, ...], font: Font, clip: Area, signs: str = "") -> None:
        a, b, c, d, e, f, angle, turn_x, turn_y, large, size = frame
        state, shift = self.state, self.shift
        if not text:
            return
        if font.upright:
            x, y = c * shift + e, d * shift + f
            length = -step * large if step < 0 else step * large
        else:
            x, y = a * shift + c * state.rise + e, b * shift + d * state.rise + f
            length = abs(step) * large
        if angle:
            x, y = x * turn_x + y * turn_y, y * turn_x - x * turn_y
        middle = x + length / 2, y - 0.3 * size
        if angle:
            middle = middle[0] * turn_x - middle[1] * turn_y, middle[0] * turn_y + middle[1] * turn_x
        if not (clip[0] <= middle[0] <= clip[2] and clip[1] <= middle[1] <= clip[3]) or not 0 < size < 5000:
            self.out.left["words outside of the visible page"] += text != " "
            return
        if self.unseen:
            self.out.left["words on layers that are switched off"] += text != " "
            return
        runs = self.out.runs
        if len(runs) >= RUNS:
            raise Malformed("too many words")
        if size < 1:
            self.out.left["words in letters smaller than one point"] += text != " "
            return
        if font.upright:
            y += 0.35 * size
        run = Run(text, x, x + length, y, size, font, angle, self.go, self.mark, self.gap, False, state.mode == 3 or state.clear, len(self.out.paints) if state.white and state.mode in (0, 4) else -1, signs=signs)
        self.gap = False
        runs.append(run)


_LONG = {"BPC": "BitsPerComponent", "CS": "ColorSpace", "D": "Decode", "DP": "DecodeParms", "F": "Filter", "H": "Height", "IM": "ImageMask", "W": "Width"}
_TEXTUAL = frozenset(b"\t\n\r" + bytes(range(32, 127)))


def _real(value: Any) -> float:
    return value if type(value) is float else float(value) if type(value) is int else 0.0


def _level(a: float, b: float, c: float, d: float) -> Area:
    return min(a, c), min(b, d), max(a, c), max(b, d)


def spoken(text: bytes) -> str:
    """A text of the file that was written for people."""
    if text.startswith(b"\xfe\xff"):
        said = text[2:].decode("utf-16-be", "replace")
    elif text.startswith(b"\xff\xfe"):
        said = text[2:].decode("utf-16-le", "replace")
    elif text.startswith(b"\xef\xbb\xbf"):
        said = text[3:].decode("utf-8", "replace")
    else:
        said = "".join(_DOC.get(x) or chr(x) for x in text)
    return spelled(said.replace("\u001b", ""))[:SAID]


_DOC = {n + 0x18: sign for n, sign in enumerate("˘ˇˆ˙˝˛˚˜")} | {n + 0x80: sign for n, sign in enumerate("•†‡…—–ƒ⁄‹›−‰„“”‘’‚™ﬁﬂŁŒŠŸŽıłœšž")} | {0xA0: "€"}
