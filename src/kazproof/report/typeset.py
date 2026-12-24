"""Turn a text with links and foreign words into lines of glyphs. It decides where each sign goes, and `pdf` writes it down."""
from __future__ import annotations

from bisect import bisect_right
from collections.abc import Container, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from itertools import accumulate
import re
import unicodedata

from .bidi import FSI, LRI, MIRRORED, PDI, RLI, levels, order, shaped, through
from .document import Code, Link, Mark, Name, Strong, Text, direction, visible
from .fonts import Font, Shelf

INK, SOFT, BLUE = "0.106 0.122 0.141", "0.341 0.376 0.416", "0.039 0.345 0.651"
TONES = {"critical": "0.561 0.114 0.114", "high": "0.643 0.22 0.043", "medium": "0.478 0.322 0", "low": "0.239 0.318 0.4", "good": "0.11 0.42 0.227", "open": "0.357 0.243 0.588", "plain": INK}
# Signs without a shape of their own. They steer how others join or run, and draw nothing.
_SILENT = frozenset("\u00ad\u034f\u061c\u200c\u200d\u200e\u200f\u2060" + LRI + RLI + FSI + PDI) | {chr(x) for x in range(0xFE00, 0xFE10)}
_BLANK = frozenset(" \t\n\u00a0\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u205f\u3000")
_SPACES = str.maketrans({"\t": "    ", "\n": " ", "\r": " ", "\v": " ", "\f": " ", "\u2028": " ", "\u2029": " ", "\u0085": " ", "\u200b": "[U+200B]", "\u2060": "[U+2060]"})
# These marks stand next to the letter, whatever their order in the text. A vowel under the sign for a doubled letter would be another vowel.
_NEAR = {"\u0654": 0, "\u0655": 0, "\u0651": 1}
_WORD = re.compile(r"[ \t\n]+|(?<=[^ \-–—][-–—])(?![ \-–—0-9])")  # the same places as in `_breaks`
_PATH = re.compile(_WORD.pattern + "|(?<=/)(?!/)")
# Scripts whose letters change shape or place in ways that only a shaping engine knows.
_COMPLEX = re.compile("[\u0700-\u074f\u0780-\u07bf\u0900-\u0dff\u0f00-\u0fff\u1000-\u109f\u1780-\u17ff\u1800-\u18af\ua8e0-\ua8ff\U00011000-\U000114ff]")


@dataclass(frozen=True)
class Style:
    face: str = "regular"
    size: float = 9.5
    color: str = INK


@dataclass(frozen=True)
class Glyph:
    font: int  # in `Press.used`
    code: str  # two bytes in hex, as they stand in the page
    width: float  # of one unit of size
    box: tuple[float, float, float, float] | None = None
    mark: bool = False


NOTHING = Glyph(-1, "", 0.0)


@dataclass
class Used:
    """One font in a document with the glyphs that it lends. A number stands for a glyph and the letters that it shows, so that they can be copied."""

    font: Font
    known: dict[tuple[int, str], int] = field(default_factory=dict)

    def number(self, glyph: int, text: str) -> int:
        return self.known.setdefault((glyph, text), len(self.known) + 1)


class Press:
    """All fonts of one document."""

    def __init__(self, shelf: Shelf):
        self.shelf, self.used = shelf, []
        self.places: dict[int, int] = {}
        self.cases: dict[str, dict[tuple[str, str], Glyph]] = {"regular": {}, "bold": {}, "mono": {}}

    def lacking(self, signs: Iterable[str]) -> set[str]:
        """What no font has. Letters that join need the shapes for that as well."""
        found = set()
        for sign in signs:
            if sign not in _SILENT and sign not in _BLANK and self.shelf.pick("".join(dict.fromkeys(shaped(sign))), "regular") is None:
                found.add(sign)
        return found

    def glyph(self, shape: str, text: str, face: str) -> Glyph:
        case = self.cases[face]
        found = case.get((shape, text))
        if found is None:
            found = case[shape, text] = self._make(shape, text, face)
        return found

    def _make(self, shape: str, text: str, face: str) -> Glyph:
        if shape in _SILENT:
            return NOTHING
        font = self.shelf.pick(" " if shape in _BLANK else shape, face) or (self.shelf.pick(text, face) if text and shape != text else None)
        if font is None:
            return NOTHING
        glyph = font.signs[ord(" " if shape in _BLANK else shape if ord(shape) in font.signs else text[0])]
        place = self.places.setdefault(id(font), len(self.used))
        if place == len(self.used):
            self.used.append(Used(font))
        scale, box = font.units, font.bounds(glyph)
        mark = unicodedata.category(shape) in ("Mn", "Me")
        return Glyph(place, f"{self.used[place].number(glyph, text):04X}", 0.0 if mark else font.widths[glyph] / scale, tuple(x / scale for x in box) if box else None, mark)  # type: ignore[arg-type]


@dataclass
class Run:
    """Neighbouring glyphs of one font in one colour."""

    x: float
    font: int
    size: float
    color: str
    codes: str
    rise: float = 0.0


@dataclass
class Line:
    width: float
    runs: list[Run]
    links: list[tuple[float, float, Link]]  # from, to


@dataclass(frozen=True)
class Span:
    text: str
    style: Style
    link: Link | None = None
    code: bool = False


def spans(text: Text, style: Style, runs: str, codes: Mapping[int, str] = {}, link: Link | None = None) -> Iterator[Span]:
    """The signs to set. Foreign words are isolated, so that they never change the order of what stands around them."""
    for part in text:
        if isinstance(part, Strong):
            yield from spans(part.parts, Style("bold", style.size, style.color), runs, codes, link)
        elif isinstance(part, Link):
            yield from spans(part.parts, Style(style.face, style.size, BLUE), runs, codes, part)
        elif isinstance(part, Mark):
            yield Span(part.text, Style("bold", style.size, style.color if link else TONES[part.tone]), link)
        elif isinstance(part, str):
            yield Span(part, style, link)
        else:
            words = clean(part.text).translate(codes)
            if isinstance(part, Code):
                yield Span(f"{LRI}{words}{PDI}", Style("mono", style.size * 0.9, style.color), link, True)
            elif isinstance(part, Name):
                yield Span(f"{FSI}{words}{PDI}", style, link)
            else:
                opened, closed = "«»" if runs == "rtl" else "“”"
                start = FSI if not part.language else RLI if direction(part.language) == "rtl" else LRI
                yield Span(f"{opened}{start}{words}{PDI}{closed}", style, link)


def clean(text: str) -> str:
    return unicodedata.normalize("NFC", visible(text).translate(_SPACES))


def _breaks(text: str, code: list[bool]) -> list[int]:
    """After which signs a line can end, as positions of the next sign."""
    found = []
    for n, sign in enumerate(text[:-1]):
        if sign == " " and text[n + 1] != " " or sign in "-–—" and n and text[n - 1] not in " -–—" and text[n + 1] not in " -–—0123456789" or sign == "/" and code[n] and text[n + 1] != "/":
            found.append(n + 1)
        elif sign > "\u2e7f" and unicodedata.east_asian_width(sign) in "WF" and unicodedata.category(text[n + 1])[0] not in "PM":
            found.append(n + 1)
    return found


class Setter:
    """Sets paragraphs of one document."""

    def __init__(self, press: Press, runs: str, codes: Mapping[int, str]):
        self.words: dict[tuple[str, str], float] = {}
        self.press, self.runs, self.codes = press, runs, codes  # `codes` stand for signs that no font has

    def widest(self, text: Text, style: Style) -> float:
        """The room that the longest word needs. A line never ends inside of it if it gets that."""
        found = 0.0
        for item in spans(text, style, self.runs, self.codes):
            for word in (_PATH if item.code else _WORD).split(item.text):
                key = (word, item.style.face)
                if key not in self.words:
                    self.words[key] = sum(self.press.glyph(shape, letter, item.style.face).width for shape, letter in zip(shaped(word), word) if shape)
                found = max(found, self.words[key] * item.style.size)
        return found

    def lines(self, text: Text, style: Style, width: float) -> list[Line]:
        return self.set(list(spans(text, style, self.runs, self.codes)), width, 1 if self.runs == "rtl" else 0)

    def set(self, items: list[Span], width: float, base: int) -> list[Line]:
        items = [x for x in items if x.text]
        text = "".join(x.text for x in items)
        if not text.strip():
            return [Line(0.0, [], [])]
        owner = [n for n, x in enumerate(items) for _ in x.text]
        shapes = shaped(text)
        glyphs = []
        for n, shape in enumerate(shapes):
            if shape == "":
                glyphs.append(NOTHING)
                continue
            letters = text[n]
            if n + 1 < len(text) and shape != text[n] and "\ufef5" <= shape <= "\ufefc":  # A lam that stands for the alef as well.
                letters += next(text[m] for m in range(n + 1, len(text)) if shapes[m] == "")
            glyphs.append(self.press.glyph(shape, letters, items[owner[n]].style.face))
        found = levels(text, base)
        for n, sign in enumerate(text):  # Before anything is measured: a font can give the two signs of a pair different widths.
            if found[n] % 2 and sign in MIRRORED:
                glyphs[n] = self.press.glyph(MIRRORED[sign], sign, items[owner[n]].style.face)
        sizes = [x.style.size for x in items]
        ends = [0.0, *accumulate(g.width * sizes[o] for g, o in zip(glyphs, owner))]
        mixed = base == 1 or any(found)
        breaks = _breaks(text, [items[o].code for o in owner])
        lines, start = [], 0
        while start < len(text):
            stop = self._stop(text, ends, breaks, start, width)
            lines.append(self._line(text, glyphs, items, owner, found, start, stop) if mixed else self._plain(text, glyphs, items, owner, ends, start, stop))
            start = stop
        return lines

    @staticmethod
    def _stop(text: str, ends: list[float], breaks: list[int], start: int, width: float) -> int:
        limit = ends[start] + width + 0.01
        if ends[-1] <= limit:
            return len(text)
        at = bisect_right(ends, limit) - 1  # as many signs as fit
        last = bisect_right(breaks, at)
        while at < len(text) and text[at] == " ":  # a blank may hang over the edge
            at += 1
            last = bisect_right(breaks, at)
        if last and breaks[last - 1] > start:
            return breaks[last - 1]
        at = max(at, start + 1)
        cut = at
        while cut > start + 1 and through(text[cut]):  # Never between a letter and its mark.
            cut -= 1
        while cut < len(text) and through(text[cut]):
            cut += 1
        return cut

    def _plain(self, text: str, glyphs: list[Glyph], items: list[Span], owner: list[int], ends: list[float], start: int, stop: int) -> Line:
        """The short way for a line that only runs to the right."""
        last = _last(text, start, stop)
        return self._place(text, [(n, glyphs[n]) for n in range(start, last)], items, owner, ends[last] - ends[start])

    def _line(self, text: str, glyphs: list[Glyph], items: list[Span], owner: list[int], found: list[int], start: int, stop: int) -> Line:
        mine = found[start:_last(text, start, stop)]
        placed = [(place + start, glyphs[place + start]) for place in order(mine)]
        return self._place(text, placed, items, owner, sum(g.width * items[owner[n]].style.size for n, g in placed))

    @staticmethod
    def _place(text: str, placed: list[tuple[int, Glyph]], items: list[Span], owner: list[int], width: float) -> Line:
        runs: list[Run] = []
        links: list[tuple[float, float, Link]] = []
        x, at = 0.0, {}
        current: Run | None = None
        before = None
        marks = []
        for n, glyph in placed:
            item = items[owner[n]]
            size = item.style.size
            if glyph.mark:
                marks.append((n, glyph, item, text[n]))
                continue
            if glyph.code:
                at[n] = (x, glyph, size)
                if current is None or (current.font, current.size, current.color) != (glyph.font, size, item.style.color):
                    current = Run(x, glyph.font, size, item.style.color, "")
                    runs.append(current)
                current.codes += glyph.code
            step = glyph.width * size
            if item.link is not None and step:
                if before is item.link:
                    links[-1] = (links[-1][0], x + step, item.link)
                else:
                    links.append((x, x + step, item.link))
            if step:
                before = item.link
            x += step
        lift: dict[int, tuple[float, float]] = {}
        for home, _, _, glyph, item in sorted(((_letter(n, at), _NEAR.get(sign, 2), n, glyph, item) for n, glyph, item, sign in marks), key=lambda x: x[:3]):
            # A mark goes over or under the middle of its letter, and over the marks that are there already.
            left, letter, size = at.get(home, (0.0, NOTHING, item.style.size))
            if glyph.box is None:
                continue
            body = letter.box or (0.0, 0.0, letter.width, 0.5)
            low, high = lift.get(home, (body[1], body[3]))
            rise = 0.0
            if glyph.box[1] + glyph.box[3] > 0.5 and glyph.box[1] < high + 0.03:
                rise = high + 0.03 - glyph.box[1]
            elif glyph.box[1] + glyph.box[3] <= 0.5 and glyph.box[3] > low - 0.03:
                rise = low - 0.03 - glyph.box[3]
            lift[home] = (min(low, glyph.box[1] + rise), max(high, glyph.box[3] + rise))
            middle = left + (body[0] + body[2]) / 2 * size
            runs.append(Run(middle - (glyph.box[0] + glyph.box[2]) / 2 * size, glyph.font, size, item.style.color, glyph.code, rise * size))
        return Line(width, runs, links)


def _last(text: str, start: int, stop: int) -> int:
    """The end of a line without its last blanks. They would take room, and in a mixed line they could stand anywhere."""
    while stop > start and (text[stop - 1] in _BLANK or text[stop - 1] in _SILENT):
        stop -= 1
    return stop


def _letter(mark: int, letters: Container[int]) -> int:
    """The sign before a mark that it belongs to, or -1."""
    while mark >= 0 and mark not in letters:
        mark -= 1
    return mark


def complex_script(text: str) -> bool:
    return bool(_COMPLEX.search(text))
