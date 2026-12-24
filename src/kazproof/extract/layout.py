"""From words with boxes to headings, paragraphs, lists and tables in the order of reading. It knows neither PDF nor pictures.

`compose` takes one `Sheet` for each page. Boxes are left, top, right and bottom from the upper left corner, in any unit, as long as one page uses the same for all.
The order of the words does not matter. The text of a word is in the order of reading, and a word can also hold a whole line with blanks.

What the rules are built on:
- Lines are read from the middle of the letters, so boxes may differ by some pixels.
- Lines with a wide gap at the same place, one below the other, stand in columns. Long lines are columns of text, short ones are a table.
- A line ends a paragraph if the next word would still have had room on it.
- Text is a heading if it is clearly larger than every size in which sentences stand, or bold and on its own.
- What cannot be decided is read line by line, and a problem names the place.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from operator import attrgetter
import re
from statistics import median, median_low
from typing import Any, NamedTuple

from .direction import RIGHT, Reader, Sign, kind, nature
from .transcript import Box, Cell, Piece, Place, Scribe

Area = tuple[float, float, float, float]

WIDE = 0.7  # a gap between columns, in heights of the letters
STRETCHED = 2.5  # no blank between two words is as wide as this
WORDS = 50_000  # on one page
LINES = 4000  # ruling lines on one page
CROSSINGS = 3_000_000  # pairs of lines that are compared on one page
PITCH = 1.4  # the usual distance from line to line, if a page does not tell it
BESIDE = 3  # words whose boxes together tell the height of a line at that place
NEIGHBOURS = 40  # entries of a list that are compared with one another
SIGNS = 2000  # in a line whose direction changes
DEEP = 6  # columns inside of columns
FEW = 6  # foreign words that can stand alone in a page to the left, such as the name of a program in a table
POOR = 50  # words of which a program is less sure than this are guesses
LARGE = 0.02  # part of a page from which on a picture could hide text that matters
UNTOLD = "a program recognized the text of this page and does not say how sure it is, so a person has to compare it"
REPEATED = "lines repeated at the top or bottom of pages"
_BULLETS = frozenset("•◦▪▫‣●○■□➢❖◆◇❑❒∙►▶➤⁃◻◼➔·")
_CHECKS = frozenset("✓✔✗✘☐☑☒")  # these say something, so they stay in the text
_DASHES = frozenset("-–—*o")
_MARK = re.compile(r"\(?(\d{1,3})[.)]|\(?([a-z])[.)]|\(?([A-Z])[.)]|\(?([ivx]{2,6})[.)]|([\u0621-\u064a])[.)\-]")
_TURNED = re.compile(r"[.)\-](\d{1,3})\(?")
_END = re.compile("[.!?:;؟؛۔。][\"'”’»)\\]]*$")
_QUOTES = "\"'()[]{}«»“”‘’‹›"
_PAUSES = (",", ";", ":", "،", "؛")
_RAISED = str.maketrans("0123456789+-−=()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾")
_LOWERED = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_HYPHENS = ("-", "\u2010", "\u00ad")
_ROMAN = re.compile(r"[ivxlc]{1,7}", re.I)
_LETTER = re.compile(r"[^\W\d_]")
_FOREIGN = re.compile("(?!" + RIGHT.pattern + r")[^\W\d_]")  # a letter that is read to the right
_NOTE = re.compile(r"(?:[⁰¹²³⁴⁵⁶⁷⁸⁹]+|[*†‡§]{1,3}|\d{1,3}|\[\d{1,3}\])$")
_NAMED = re.compile(r"(?:table|tab\.|figure|fig\.|listing|tabelle|abbildung|الجدول|جدول|الشكل|شكل|الرسم)\s*[\d\u0660-\u0669]+", re.I)
_TERMINAL = ".،؛:!?؟,;"
_DOTS = re.compile(r"(?:[.·]\s?){4,}|…{2,}")
_COUNTS = re.compile(r"\d+")


@dataclass(slots=True)
class Word:
    """`box` and `size`, the height of its letters, have the unit of the page. The fields from `glued` on are only known if a program wrote the page, and not if it was recognized."""

    text: str
    box: Area
    size: float
    confidence: int | None = None
    code: bool = False
    bold: bool = False
    glued: bool = False  # nothing stands between it and the word on its left
    base: float | None = None  # the line on which its letters stand
    drawn: tuple[str, ...] = ()  # its signs from left to right, as they stand on the page, divided where the program began anew
    tied: int = 0  # how the blank on its left was drawn: 1 with the word before, 2 with this one, 3 with both, 4 on its own, 0 not known
    place: Area | None = None  # the box to report, if the words were turned to be read
    loose: bool = False  # whether the way in which it was drawn says nothing about its order
    foot: float | None = None  # where a recognized word stands, if the program tells it apart from its box
    line: int = 0  # words of one page with the same number stand in one line, as the program that recognized them says


class Note(NamedTuple):
    detail: str
    place: Place
    reason: str = "unsupported"


@dataclass(slots=True)
class Sheet:
    """`rules` are the ruling lines, as thin boxes. `pictures` are those without a description, they are only counted. `photos` are parts of a recognized page that the program took for pictures."""

    width: float
    height: float
    words: Sequence[Word]
    rules: Sequence[Area] = ()
    pictures: Sequence[Area] = ()
    turned: bool = False  # whether brackets in a text to the left have to be turned, because the page only tells their shape
    number: int | None = None  # of the page, if it is not one more than the one before
    notes: Sequence[Note] = ()  # what could not be read on it
    aside: bool = False  # whether its text runs in another direction than the rest of the page, so that no sentence goes on there
    around: bool = False  # whether the pages around it are read to the left. It counts if nothing on the page tells its own direction
    photos: Sequence[Area] = ()


class Line:
    """Words beside each other, from left to right. A table takes the place of a line as well, as `solid`."""

    __slots__ = ("words", "left", "right", "top", "bottom", "base", "size", "bold", "code", "rough", "solid", "gaps", "page")

    def __init__(self, words: Sequence[Word], solid: Grid | None = None):
        self.words, self.solid = words, solid
        self.page: int | None = None  # if it can be another one than that of its block
        self.gaps: list[tuple[float, float]] | None = None
        if solid:
            self.left, self.top, self.right, self.bottom = solid.box
            self.base, self.size, self.bold, self.code, self.rough = self.top, solid.unit, False, False, False
            return
        self.left, self.right = words[0].box[0], max(w.box[2] for w in words)
        size = words[0].size
        if all(w.size == size for w in words):
            self.size = size
        else:
            weights: dict[float, int] = defaultdict(int)
            for w in words:
                weights[w.size] += len(w.text)
            half, total = 0, sum(weights.values()) / 2
            for size, weight in sorted(weights.items()):
                half += weight
                if half >= total:
                    break
            self.size = size
        main = [w for w in words if w.size >= 0.8 * size] or words
        self.top, self.bottom = min(w.box[1] for w in main), max(w.box[3] for w in main)
        first = main[0].base
        self.base = first if first is not None else median(w.box[3] if w.foot is None else w.foot for w in main)
        self.bold, self.code = all(w.bold for w in words), all(w.code for w in words)
        self.rough = words[0].confidence is not None

    @property
    def raw(self) -> str:
        """The words from left to right, to compare lines and never to read them."""
        return " ".join(w.text for w in self.words)


# Lines ----------------------------------------------------------------------------------------------------------------


def rows(words: Iterable[Word]) -> list[list[Word]]:
    """Words at one height, from left to right, and the heights from top to bottom."""
    words = [w for w in words if w.text and not w.text.isspace()]
    if not words:
        return []
    if any(w.base is None for w in words):
        return _chained(words)
    words.sort(key=attrgetter("base"))
    found: list[list[Word]] = [[words[0]]]
    for word in words[1:]:
        last = found[-1]
        if word.base - last[0].base <= 0.2 * min(word.size, last[-1].size):
            last.append(word)
        else:
            found.append([word])
    # Raised and lowered signs stand at a height of their own, and belong to the line beside them.
    for n in range(len(found)):
        if len(found[n]) > 40:
            continue
        size = max(w.size for w in found[n])
        for other, reach in ((n + 1, 0.7), (n - 1, 0.35)):
            if 0 <= other < len(found) and found[other] and abs(found[other][0].base - found[n][0].base) < reach * (large := max(w.size for w in found[other])) and size < 0.8 * large \
                    and all(any(-0.5 * large < w.box[0] - o.box[2] < 0.4 * large or -0.5 * large < o.box[0] - w.box[2] < 0.4 * large for o in found[other]) for w in found[n]):
                found[other] += found[n]
                found[n] = []
                break
    left = attrgetter("box")
    return [sorted(row, key=left) for row in found if row]


def _chained(words: Iterable[Word]) -> list[list[Word]]:
    """Recognized words. A page that was not laid straight has lines that rise, so a word or a line that the program names is only compared with the words beside it."""
    groups: list[list[Word]] = []
    named: dict[int, list[Word]] = {}
    for word in sorted(words, key=lambda w: (w.box[0], w.box[1])):
        if word.line and word.line in named:
            named[word.line].append(word)
        else:
            groups.append([word])
            if word.line:
                named[word.line] = groups[-1]
    unit = max(1e-6, median_low(w.box[3] - w.box[1] for group in groups for w in group))
    found: list[list[Word]] = []
    near: dict[int, list[tuple[list[Word], Area]]] = defaultdict(list)  # rows with the box of their last words, by the height at which they end so far
    for group in groups:
        left, top, _, bottom = _joined(group[:BESIDE])
        best, most = None, 0.45
        at, reach = int((top + bottom) / 2 / unit), min(8, 2 + int((bottom - top) / unit))
        for n in range(at - reach, at + reach + 1):
            for entry in near.get(n, ())[-50:]:
                _, above, end, below = entry[1]
                shared = (min(bottom, below) - max(top, above)) / max(1e-6, min(bottom - top, below - above))
                if shared > most and left > end - 0.7 * max(bottom - top, below - above):
                    best, most = (n, entry), shared
        if best is None:
            found.append(row := [])
        else:
            near[best[0]].remove(best[1])
            row = best[1][0]
        row += group
        last = _joined(row[-BESIDE:])
        near[int((last[1] + last[3]) / 2 / unit)].append((row, last))
    return sorted(found, key=lambda row: median((w.box[1] + w.box[3]) / 2 for w in row))


def _joined(words: Sequence[Word]) -> Area:
    return min(w.box[0] for w in words), min(w.box[1] for w in words), max(w.box[2] for w in words), max(w.box[3] for w in words)


def _starts_mark(text: str) -> bool:
    return text in _BULLETS or text in _CHECKS or text in _DASHES or bool(_MARK.fullmatch(text) or _TURNED.fullmatch(text))


def _gaps(line: Line) -> list[tuple[float, float]]:
    """Where the line has a gap that is much wider than its other blanks. The gap behind the mark of a list does not count."""
    if line.gaps is None:
        words, least = line.words, WIDE * line.size
        line.gaps = []
        if len(words) > 1 and not _leads(line):
            ends, end = [], words[0].box[2]
            for word in words[1:]:
                ends.append((end, word.box[0]))
                end = max(end, word.box[2])
            if any(b - a >= least for a, b in ends):
                if len(ends) > 2:  # All blanks of a line can be wide, if it was stretched to the width of its column.
                    least = min(max(least, 1.8 * min(b - a for a, b in ends)), STRETCHED * line.size)
                line.gaps = [(a, b) for n, (a, b) in enumerate(ends) if b - a >= least and not (n == 0 and _starts_mark(words[0].text) or n == len(ends) - 1 and _starts_mark(words[-1].text))]
    return line.gaps


# Ruling lines ---------------------------------------------------------------------------------------------------------


@dataclass(slots=True, eq=False)
class Grid:
    """A table whose cells are divided by lines."""

    box: Area
    columns: list[float]
    rows: list[float]
    unit: float
    cells: dict[tuple[int, int], tuple[int, int, list[Word]]] = field(default_factory=dict)  # row and column to the numbers of rows and columns, and the words
    uncertain: bool = False
    crossed: int = 0


def _merged(lines: list[tuple[float, float, float]], near: float) -> list[tuple[float, float, float]]:
    """Pieces of one line become one. Each has its height and the two ends."""
    found: list[tuple[float, float, float]] = []
    lines.sort()
    n = 0
    while n < len(lines):
        stop = n
        while stop < len(lines) and lines[stop][0] - lines[n][0] <= near:
            stop += 1
        at = sum(x[0] for x in lines[n:stop]) / (stop - n)
        low = high = None
        for _, a, b in sorted(lines[n:stop], key=lambda x: x[1]):
            if high is not None and a <= high + near:
                high = max(high, b)
            else:
                if high is not None:
                    found.append((at, low, high))
                low, high = a, b
        found.append((at, low, high))
        n = stop
    return found


def _places(values: Iterable[float], near: float) -> list[float]:
    found: list[float] = []
    for value in sorted(values):
        if not found or value - found[-1] > near:
            found.append(value)
    return found


def _index(places: Sequence[float], value: float, near: float) -> int:
    at = bisect_right(places, value + near) - 1
    return at if at >= 0 and value - places[at] <= 2 * near else -1


def grids(rules: Sequence[Area], unit: float) -> tuple[list[Grid], list[tuple[float, float, float]], bool]:
    """Tables between lines, the flat lines that belong to none, and whether there were too many lines to look at."""
    near = 0.3 * unit
    flat = _merged([((t + b) / 2, l, r) for l, t, r, b in rules if r - l >= b - t and r - l > 0.5 * unit], near)
    steep = _merged([((l + r) / 2, t, b) for l, t, r, b in rules if b - t > r - l and b - t > 0.5 * unit], near)
    if len(flat) > LINES or len(steep) > LINES or len(flat) * len(steep) > CROSSINGS:
        return [], [], True
    parent = list(range(len(flat) + len(steep)))

    def top(n: int) -> int:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n
    for v, (x, above, below) in enumerate(steep, len(flat)):
        first, last = bisect_right(flat, (above - near,)), bisect_right(flat, (below + near, float("inf")))
        for h in range(first, last):
            if flat[h][1] - near <= x <= flat[h][2] + near:
                parent[top(h)] = top(v)
    groups: dict[int, tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]]] = {}
    for n in range(len(parent)):
        group = groups.setdefault(top(n), ([], []))
        group[n >= len(flat)].append(flat[n] if n < len(flat) else steep[n - len(flat)])
    found, alone = [], []
    for across, down in groups.values():
        grid = _grid(across, down, unit, near) if across and down else None
        if grid:
            found.append(grid)
        else:
            alone += across
    return found, sorted(alone), False


def _grid(across: list[tuple[float, float, float]], down: list[tuple[float, float, float]], unit: float, near: float) -> Grid | None:
    columns, levels = _places((x for x, _, _ in down), near), _places((y for y, _, _ in across), near)
    # A table can be open at its sides, if at least half of its lines reach over the last one. In a recognized picture a single line is often too long.
    left, right, above, below = [a for _, a, _ in across if a < columns[0] - 2 * near], [b for _, _, b in across if b > columns[-1] + 2 * near], [a for _, a, _ in down if a < levels[0] - 2 * near], [b for _, _, b in down if b > levels[-1] + 2 * near]
    many, more = len(levels), len(columns)
    if 2 * len(left) >= many:
        columns.insert(0, min(left))
    if 2 * len(right) >= many:
        columns.append(max(right))
    if 2 * len(above) >= more:
        levels.insert(0, min(above))
    if 2 * len(below) >= more:
        levels.append(max(below))
    wide, tall = len(columns) - 1, len(levels) - 1
    if wide < 1 or tall < 1 or wide * tall < 2 or wide * tall > 200_000:
        return None
    walls, floors = set(), set()  # a wall is on the right of a cell, a floor below it
    for x, a, b in down:
        c = _index(columns, x, near) - 1
        walls |= {(r, c) for r in range(tall) if a - near <= (levels[r] + levels[r + 1]) / 2 <= b + near}
    for y, a, b in across:
        r = _index(levels, y, near) - 1
        floors |= {(r, c) for c in range(wide) if a - near <= (columns[c] + columns[c + 1]) / 2 <= b + near}
    grid = Grid((columns[0], levels[0], columns[-1], levels[-1]), columns, levels, unit)
    seen: set[tuple[int, int]] = set()
    for r in range(tall):
        for c in range(wide):
            if (r, c) in seen:
                continue
            seen.add((r, c))
            waiting, members = [(r, c)], [(r, c)]
            while waiting:
                y, x = waiting.pop()
                for ny, nx, closed in ((y, x + 1, (y, x) in walls), (y, x - 1, (y, x - 1) in walls), (y + 1, x, (y, x) in floors), (y - 1, x, (y - 1, x) in floors)):
                    if 0 <= ny < tall and 0 <= nx < wide and not closed and (ny, nx) not in seen:
                        seen.add((ny, nx))
                        waiting.append((ny, nx))
                        members.append((ny, nx))
            low, high = min(x for _, x in members), max(x for _, x in members)
            last = max(y for y, _ in members)
            if len(members) == (high - low + 1) * (last - r + 1):
                grid.cells[r, low] = (last - r + 1, high - low + 1, [])
            else:  # The lines leave a shape that is no rectangle.
                grid.uncertain = True
                grid.cells.update({member: (1, 1, []) for member in members})
    if len(grid.cells) < 2 or wide < 2 or tall < 2:
        return None
    return grid


def _fill(found: list[Grid], words: Sequence[Word]) -> tuple[list[Grid], list[Word]]:
    """Words into the cells around them. A drawing with a few words is no table, its words are read like all others."""
    found = sorted(found, key=lambda g: (g.box[2] - g.box[0]) * (g.box[3] - g.box[1]), reverse=True)
    kept: list[Grid] = []
    for grid in found:  # A table inside of a cell is read as text of the cell.
        outer = next((g for g in kept if g.box[0] <= grid.box[0] and g.box[1] <= grid.box[1] and g.box[2] >= grid.box[2] and g.box[3] >= grid.box[3]), None)
        if outer:
            outer.uncertain = True
        else:
            kept.append(grid)
    rest, inside = [], defaultdict(list)
    for word in words:
        x, y = (word.box[0] + word.box[2]) / 2, (word.box[1] + word.box[3]) / 2
        for n, grid in enumerate(kept):
            if grid.box[0] <= x <= grid.box[2] and grid.box[1] <= y <= grid.box[3]:
                inside[n].append((word, x, y))
                break
        else:
            rest.append(word)
    good = []
    for n, grid in enumerate(kept):
        owner = {(r + y, c + x): (r, c) for (r, c), (tall, wide, _) in grid.cells.items() for y in range(tall) for x in range(wide)}
        for word, x, y in inside[n]:
            r, c = min(bisect_right(grid.rows, y), len(grid.rows) - 1) - 1, min(bisect_right(grid.columns, x), len(grid.columns) - 1) - 1
            at = owner[max(r, 0), max(c, 0)]
            cell = grid.cells[at]
            cell[2].append(word)
            grid.crossed += word.box[0] < grid.columns[at[1]] - word.size or word.box[2] > grid.columns[at[1] + cell[1]] + word.size
        full = [at for at, cell in grid.cells.items() if cell[2]]
        if len({r for r, _ in full}) > 1 and len({c for _, c in full}) > 1 and len(full) >= 0.3 * len(grid.cells):
            good.append(grid)
        else:
            rest += [word for word, _, _ in inside[n]]
    return good, rest


# Tables whose rows are divided by lines, but not their columns ---------------------------------------------------------


def _chains(flat: Sequence[tuple[float, float, float]], near: float) -> list[list[tuple[float, float, float]]]:
    """Flat lines below each other that begin and end at the same places."""
    found: list[list[tuple[float, float, float]]] = []
    ends: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    for line in sorted(flat):
        a, b = round(line[1] / near), round(line[2] / near)
        chain = next((ends[x, y] for x in (a, a - 1, a + 1) for y in (b, b - 1, b + 1) if (x, y) in ends), None)
        if chain is None:
            found.append(chain := [])
            ends[a, b] = chain
        chain.append(line)
    return [x for x in found if len(x) > 2]


def _gutters(rows_: Sequence[Sequence[Word]], size: float) -> list[tuple[float, float]]:
    """Gaps that go through all lines. A narrow one counts if it is wider than a blank and the words beside it begin or end below each other."""
    spans = sorted((w.box[0], w.box[2]) for row in rows_ for w in row)
    found, end = [], spans[0][1]
    for a, b in spans[1:]:
        if a - end >= 0.3 * size:
            found.append((end, a))
        end = max(end, b)
    good = []
    for low, high in found:
        starts, stops, blanks = [], [], []
        for row in rows_:
            before = next((w for w in reversed(row) if w.box[2] <= low + 0.01), None)
            after = next((w for w in row if w.box[0] >= high - 0.01), None)
            if before:
                stops.append(before.box[2])
            if after:
                starts.append(after.box[0])
            if before and after:
                usual = 0.6 if before.code and after.code else 0.28
                blanks.append((after.box[0] - before.box[2]) / (usual * max(before.size, after.size)) if after.tied != 3 else 0.0)
        flush = any(n == len(x) or n > 2 and n >= 0.7 * len(x) for x, end in ((starts, high), (stops, low)) if (n := sum(abs(y - end) < 0.15 * size for y in x)))
        if len(starts) > 1 and len(stops) > 1 and min(blanks, default=9.0) >= 1.4 and (high - low >= 1.5 * size or (flush or high - low >= WIDE * size and len(rows_) > 3)):
            good.append((low, high))
    return good


def _apart(before: Sequence[Line], line: Line, room: float, pitch: float) -> bool:
    """Whether more room than usual is between a line and those before it, in heights of its letters. The boxes of recognized words end where their letters end, so the lines on which they stand must be apart as well."""
    return line.top - max(x.bottom for x in before) > room * line.size and (not line.rough or line.base - max(x.base for x in before) > (pitch + room - 0.25) * line.size)


def _prose(lines: Sequence[Line], cells: Sequence[Sequence[Sequence[Word]]], parts: Sequence[Sequence[Line]], pitch: float) -> bool:
    """Whether every column is running text or a list, and the rows beside each other have nothing to do with each other."""
    strong, weak = 0, 0
    for part in parts:
        if not part:
            continue
        wide = max(x.right for x in part) - min(x.left for x in part)
        counts = [sum(len(w.text.split()) for w in x.words) for x in part]
        full = sum(x.right - x.left >= 0.7 * wide for x in part)
        marks = sum(_starts_mark(x.words[0].text) or _starts_mark(x.words[-1].text) for x in part if len(x.words) > 1)
        if len(part) >= 3 and median(counts) >= 4 and full >= 0.5 * len(part) or marks >= 2:
            strong += 1
        elif median(counts) >= 4 or marks:
            weak += 1
        else:
            return False
    if not strong:
        return False
    if len(parts) > 1 and strong + weak == len(parts):
        # Rows of a table with long texts are divided at the same heights in every column.
        breaks = [n for n in range(1, len(lines)) if _apart(lines[max(0, n - 4):n], lines[n], 0.35, pitch)]
        if len(breaks) >= 2 and all(all(cells[n]) for n in [0, *breaks]) and max(b - a for a, b in zip([0, *breaks], [*breaks, len(lines)])) <= 6:
            return False
    return True


def ladders(flat: Sequence[tuple[float, float, float]], words: list[Word], unit: float) -> tuple[list[Grid], list[Word]]:
    """Tables with a line below every row, and the words that belong to none."""
    near = 0.3 * unit
    found: list[Grid] = []
    for chain in _chains(flat, near):
        left, right = min(x[1] for x in chain) - near, max(x[2] for x in chain) + near
        inside = sorted((w for w in words if left <= (w.box[0] + w.box[2]) / 2 <= right), key=lambda w: w.box[1] + w.box[3])
        middles = [(w.box[1] + w.box[3]) / 2 for w in inside]
        parts = [inside[bisect_left(middles, a[0]):bisect_left(middles, b[0])] for a, b in zip(chain, chain[1:])]
        shares = [(min(w.box[1] for w in p) - a[0], b[0] - max(w.box[3] for w in p)) if p else (0.0, 0.0) for p, a, b in zip(parts, chain, chain[1:])]

        def alike(a: int, b: int) -> bool:
            """Whether the words of two rows keep the same distance to their lines."""
            return all(abs(x - y) < 0.25 * unit for x, y in zip(shares[a], shares[b]))

        def title(a: int, b: int) -> bool:
            """Whether a row begins with one text in larger letters than its neighbour has. It is the heading of the next table."""
            first = rows(parts[a])[0]
            return first[0].size > 1.2 * median_low(w.size for w in parts[b]) and not any(y.box[0] - x.box[2] > y.size for x, y in zip(first, first[1:]))
        n = 0
        while n < len(parts):
            stop = n + 1
            while parts[n] and stop < len(parts) and parts[stop] and (alike(stop - 1, stop) or stop == n + 1 and (stop + 1 == len(parts) or not parts[stop + 1] or alike(stop, stop + 1))) \
                    and not title(stop, stop - 1):
                stop += 1
            tried = [_ladder(chain[begin:stop + 1], parts[begin:stop], inside, middles, left, right) for begin in (n, n + 1) if stop - begin > 1 and (begin > n or not title(n, n + 1))]
            grid, taken = max(tried, key=lambda x: len(x[0].columns) if x[0] else 0, default=(None, []))  # The first row can have more room, or it is something else.
            if grid:
                found.append(grid)
                gone = {id(w) for w in taken}
                words = [w for w in words if id(w) not in gone]
            n = stop
    return found, words


def _ladder(chain: Sequence[tuple[float, float, float]], parts: Sequence[list[Word]], inside: Sequence[Word], middles: Sequence[float], left: float, right: float) -> tuple[Grid | None, list[Word]]:
    parts = [rows(x) for x in parts]
    lines = [line for part in parts for line in part]
    size = median_low(w.size for line in lines for w in line)
    if any(min(w.box[1] for w in b) - max(w.box[3] for w in a) > 1.2 * size for part in parts for a, b in zip(part, part[1:])):
        return None, []  # So much room is between the parts of a page, and not in a row.
    gutters = _gutters(lines, size)
    if not gutters or len(lines) < 3:
        return None, []
    ends = [(a + b) / 2 for a, b in gutters]

    def cells(line: Sequence[Word]) -> set[int]:
        return {bisect_right(ends, (w.box[0] + w.box[2]) / 2) for w in line}

    def fits(line: Sequence[Word]) -> bool:
        """Whether a line outside of the ruling lines has the same columns. The name of a column can be wider than what stands below it."""
        return len(cells(line)) > 1 and len(_gutters([*lines, line], size)) == len(gutters)

    def top(line: Sequence[Word]) -> float:
        return min(w.box[1] for w in line)

    def bottom(line: Sequence[Word]) -> float:
        return max(w.box[3] for w in line)
    # The first row can stand above the first line, and the last one below the last line. Their distance to it is the same as in the other rows.
    over = median(b[0] - bottom(p[-1]) for p, b in zip(parts, chain[1:]))
    under = median(top(p[0]) - a[0] for p, a in zip(parts, chain))
    first, last = chain[0][0], chain[-1][0]
    above = rows(inside[bisect_left(middles, first - 3 * size):bisect_left(middles, first)])
    if above and abs(first - bottom(above[-1]) - over) < 0.2 * size and fits(above[-1]) and (len(above) < 2 or top(above[-1]) - bottom(above[-2]) > 0.5 * size):
        parts.insert(0, [above[-1]])
        first = top(above[-1]) - under
    below = rows(inside[bisect_left(middles, last):bisect_left(middles, last + 3 * size)])
    if below and abs(top(below[0]) - last - under) < 0.2 * size and fits(below[0]) and (len(below) < 2 or top(below[1]) - bottom(below[0]) > 0.5 * size):
        parts.append([below[0]])
        last = bottom(below[0]) + over
    found: list[list[list[Word]]] = []
    count = len(ends) + 1
    for part in parts:
        whole = all(len(cells(x)) == count for x in part)
        steps = [top(b) - top(a) for a, b in zip(part, part[1:])]
        if len(part) > 1 and whole and (len(parts) < 3 or len(part) > 3 or min(steps) > 1.45 * size):
            found += [[x] for x in part]
            continue
        bold = next((n for n, x in enumerate(part) if not all(w.bold for w in x)), len(part))
        found += [part[:bold], part[bold:]] if not found and 0 < bold < len(part) and len(cells([w for x in part[:bold] for w in x])) > 1 else [part]
    columns_ = [left, *ends, right]
    if len(found) < 2 or any(sum(c in cells([w for x in row for w in x]) for row in found) < 2 for c in range(count)):
        return None, []
    if len(parts) < 3 and _prose(told := [Line(x) for x in lines], [[[w for w in x if bisect_right(ends, (w.box[0] + w.box[2]) / 2) == c] for c in range(count)] for x in lines],
                                 [[Line(y) for x in lines if (y := [w for w in x if bisect_right(ends, (w.box[0] + w.box[2]) / 2) == c])] for c in range(count)], _pitch(told) or PITCH):
        return None, []
    levels = [first, *(top(row[0]) for row in found[1:]), last]
    grid = Grid((left, first, right, last), columns_, levels, size)
    for r, row in enumerate(found):
        for c in range(count):
            grid.cells[r, c] = (1, 1, [w for x in row for w in x if bisect_right(ends, (w.box[0] + w.box[2]) / 2) == c])
    return grid, [w for row in found for x in row for w in x]


# Columns --------------------------------------------------------------------------------------------------------------


Free = list[tuple[float, float]]
_FAR = 1e12


def _free(line: Line) -> Free:
    return [(-_FAR, line.left), *([] if line.solid else _gaps(line)), (line.right, _FAR)]


def _shared(a: Free, b: Free, least: float) -> Free:
    found, i, j = [], 0, 0
    while i < len(a) and j < len(b):
        low, high = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if high - low >= least:
            found.append((low, high))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return found


def _beside(a: Line, b: Line) -> bool:
    return b.top < a.bottom - 0.1 * a.size and (a.right + WIDE * a.size < b.left or b.right + WIDE * b.size < a.left)


def _band(lines: Sequence[Line], first: int) -> tuple[int, Free] | None:
    """How far down a gap goes that begins at this line, and all gaps that go so far."""
    free, best, most = _free(lines[first]), None, 0
    for n in range(first, len(lines)):
        if n > first:
            free = _shared(free, _free(lines[n]), 0.9 * WIDE * min(lines[first].size, lines[n].size))
        inner = [x for x in free if x[0] > -_FAR and x[1] < _FAR]
        if not inner and n > first or n - first >= 3 and len(inner) < most:
            break
        if inner:
            best = n, inner
        most = len(inner)
    return best


Rows = list[list[tuple[int, int, list[Line]] | None]]  # each cell with the numbers of rows and columns that it covers


@dataclass(slots=True, eq=False)
class Block:
    """Lines that belong together, or a table. `start` is the side where reading begins, and it grows with every step to the inside."""

    form: str
    page: int
    lines: list[Line]
    right: bool = False  # whether it is read to the left
    turned: bool = False
    start: float = 0.0
    width: float = 0.0  # of its column
    first: bool = False  # in its column
    lone: bool = False  # whether its last line is short or the only one of its column, so that its end says nothing
    room: float = 0.0  # behind its last line
    mark: str = ""  # what kind of mark stands before an entry of a list
    number: int | None = None  # of that entry
    whole: Line | None = None  # its first line with the mark
    level: int = 0
    more: list[tuple[list[Line], int]] = field(default_factory=list)  # lines on the next page or in the next column
    table: Rows = field(default_factory=list)
    later: list[tuple[Rows, int]] = field(default_factory=list)  # rows on the next pages
    headers: int = 1
    columns: tuple[float, ...] = ()
    title: list[Line] = field(default_factory=list)  # of a table
    title_page: int = 0
    notes: list[Note] = field(default_factory=list)  # what is not certain about it
    pieces: list[Piece] | None = None  # if its text is known already
    aside: bool = False
    nest: tuple[int, int] | None = None  # the list of an entry and its depth, if the file tells them
    attrs: dict[str, Any] = field(default_factory=dict)
    around: bool | None = None  # whether the page of a table is read to the left, if the table was judged on its own
    untold: bool = False  # whether a program recognized it that does not say how sure it is

    @property
    def size(self) -> float:
        return median_low(x.size for x in self.lines) if self.lines else 0.0

    @property
    def rough(self) -> bool:
        return any(x.rough for x in self.lines)

    @property
    def guessed(self) -> bool:
        """Whether a program could hardly recognize it."""
        return self.rough and not self.untold and median(w.confidence or 0 for x in self.lines for w in x.words) < POOR

    @property
    def raw(self) -> str:
        return " ".join(x.raw for x in self.lines)

    @property
    def end(self) -> Word:
        """The word with which reading ends."""
        line = (self.more[-1][0] if self.more else self.lines)[-1]
        return line.words[0 if self.right else -1]


class _Page:
    """One page on its way from words to blocks."""

    def __init__(self, sheet: Sheet, number: int):
        self.sheet, self.number = sheet, number
        known = [w.confidence for w in sheet.words if w.confidence is not None]
        self.rough = bool(known)
        self.untold = self.rough and not any(known)  # Nobody is unsure of every single word, so the program does not say it.
        self.notes: list[Note] = list(sheet.notes)
        words = [w if w.size > 0 else replace(w, size=max(1.0, w.box[3] - w.box[1])) for w in sheet.words if w.text and not w.text.isspace()]
        if len(words) > WORDS:
            self.notes.append(Note(f"the page has {len(words):,} words, and only the first {WORDS:,} were read", Place(page=number)))
            del words[WORDS:]
        self.unit = median_low(w.size for w in words) if words else 1.0
        self.right = self.mixed = False
        found, self.flat, many = grids(sheet.rules, self.unit)
        if many:
            self.notes.append(Note("the page has too many lines to find its tables, so all words were read as text", Place(page=number)))
        self.grids, rest = _fill(found, words)
        others, rest = ladders(self.flat, rest, self.unit)
        self.grids += others
        self.lines = [Line(row) for row in rows(rest)]
        self.pitch = _pitch(self.lines) or PITCH

    def place(self, lines: Iterable[Line]) -> Place:
        boxes = [w.place or w.box for x in lines for w in x.words]
        return Place(page=self.number, box=_around(boxes) if boxes else None)

    def blocks(self) -> list[Block]:
        lines_ = [x.words for x in self.lines] + [line for g in self.grids for line in rows(w for _, _, cell in g.cells.values() for w in cell)]
        self.mixed = any(RIGHT.search(w.text) for line in lines_ for w in line)
        side = leftward(lines_) if self.mixed else False
        self.right = self.sheet.around if side is None else side
        self.notes += _doubts(self)
        lines = self.lines + [Line((), g) for g in self.grids]
        lines.sort(key=lambda x: x.base if not x.solid else x.top + 0.8 * x.size)
        found = self._flow(lines, 0)
        if not found and self.notes:
            found = [Block("", self.number, [])]
        if found:
            found[0].notes[:0] = self.notes
        for block in found:
            block.aside, block.untold = self.sheet.aside, self.untold
        return found

    # Columns and tables ---------------------------------------------------------------------

    def _flow(self, lines: list[Line], depth: int) -> list[Block]:
        if not lines:
            return []
        simple = not any(_gaps(x) for x in lines if not x.solid) and not any(_beside(a, b) for a, b in zip(lines, lines[1:]))
        if simple or depth >= DEEP:
            return self._column(lines)
        found: list[Block] = []
        single: list[Line] = []
        n = 0
        while n < len(lines):
            line = lines[n]
            band = _band(lines, n) if _gaps(line) or n + 1 < len(lines) and _beside(line, lines[n + 1]) else None
            if not band:
                single.append(line)
                n += 1
                continue
            stop, gutters = band[0] + 1, band[1]
            taken = lines[n:stop]
            above = self._above(single, taken, gutters)
            stop = n + self._until(taken, gutters)
            cut = n + self._cut(lines[n:stop], gutters)
            stop = cut if cut == stop else n + self._until(lines[n:cut], gutters)
            taken = lines[n:stop]
            blocks = self._divided(above + taken, gutters, depth)
            if blocks is None:
                single += taken
            else:
                if above:
                    del single[-len(above):]
                found += self._column(single) if single else []
                single = []
                found += blocks
            n = stop
        return found + (self._column(single) if single else [])

    def _above(self, single: Sequence[Line], taken: Sequence[Line], gutters: Free) -> list[Line]:
        """Lines before that begin a column of these lines, because the column beside them starts lower."""
        found: list[Line] = []
        last = taken[0]
        for line in reversed(single):
            side = next((x for x in (last, *taken[:6]) if min(x.right, line.right) > max(x.left, line.left)), last)
            if line.solid or any(line.left < b and line.right > a for a, b in gutters) or _apart([line], side, 0.5, self.pitch) or abs(side.size - line.size) > 0.12 * line.size:
                break
            found.insert(0, line)
            last = line
        return found

    def _until(self, taken: Sequence[Line], gutters: Free) -> int:
        """Where the columns end. Short lines below them fit into the first column, but only belong there if they go on without a gap."""
        def side(line: Line) -> set[int]:
            return {bisect_right([b for _, b in gutters], (w.box[0] + w.box[2]) / 2) for w in line.words} if not line.solid else {bisect_right([b for _, b in gutters], (line.left + line.right) / 2)}
        sides = [side(x) for x in taken]
        begin = len(gutters) if self.right else 0
        last = max((n for n, s in enumerate(sides) if s != {begin}), default=0)
        stop = last + 1
        while stop < len(taken):
            before = next((taken[n] for n in range(stop - 1, -1, -1) if begin in sides[n]), taken[stop - 1])
            line = taken[stop]
            if line.solid or _apart([before], line, 0.45, self.pitch) or abs(line.size - before.size) > 0.12 * before.size or line.bold != before.bold:
                break
            stop += 1
        return stop

    def _cut(self, taken: list[Line], gutters: Free) -> int:
        """Where a table begins below columns of text, if one of its gaps happens to stand below the gap between the columns."""
        tried = 0
        for n, line in enumerate(taken):
            if n > 2 and tried < 20 and _apart(taken[max(0, n - 8):n], line, 0.45, self.pitch):
                tried += 1
                below = _band(taken, n)
                if below and below[0] > n and len(below[1]) > len(gutters) and _prose(taken[:n], *self._split(taken[:n], gutters), self.pitch):
                    return n
        return len(taken)

    def _split(self, lines: Sequence[Line], gutters: Free) -> tuple[list[list[list[Word]]], list[list[Line]]]:
        """The words of each line by their column, and the lines of each column."""
        ends = [(a + b) / 2 for a, b in gutters]
        cells: list[list[list[Word]]] = []
        parts: list[list[Line]] = [[] for _ in range(len(gutters) + 1)]
        for line in lines:
            row: list[list[Word]] = [[] for _ in parts]
            for word in line.words:
                row[bisect_right(ends, (word.box[0] + word.box[2]) / 2)].append(word)
            cells.append(row)
            if line.solid:
                parts[bisect_right(ends, (line.left + line.right) / 2)].append(line)
            for c, words in enumerate(row):
                if words:
                    parts[c].append(Line(words) if len(words) < len(line.words) else line)
        return cells, parts

    def _divided(self, lines: list[Line], gutters: Free, depth: int) -> list[Block] | None:
        """Lines with gaps at the same places: columns of text, a table, or something that cannot be told."""
        ends = [(a + b) / 2 for a, b in gutters]
        count = len(gutters) + 1
        order = range(count - 1, -1, -1) if self.right else range(count)
        cells, parts = self._split(lines, gutters)
        if any(x.solid for x in lines) or _prose(lines, cells, parts, self.pitch):
            return [b for c in order for b in self._flow(parts[c], depth + 1)]
        both = sum(sum(map(bool, row)) > 1 for row in cells)
        if both == 1 and len(lines) == 1:  # Words at the two ends of one line, such as a name and a date.
            if max(b - a for a, b in gutters) < 3 * lines[0].size:
                return None
            return [b for c in order for b in self._column(parts[c])]
        if both == 1 and max(b - a for a, b in gutters) < 1.5 * self.unit:  # One wide blank above or below lines that are shorter.
            return None
        flats = [y for y, a, b in self.flat if lines[0].top - self.unit < y < lines[-1].bottom + self.unit and b - a > 0.6 * (max(x.right for x in lines) - min(x.left for x in lines))]
        inside = any(all(b <= low or a >= high for low, high in gutters) for line in lines for a, b in _gaps(line))  # A gap that other rows do not have.
        groups = None if inside else self._table_rows(lines, cells, flats, order[0])
        if groups:
            block = Block("table", self.number, lines, self.right, self.sheet.turned, columns=tuple(ends))
            block.table = [[(1, 1, [Line(lines_cells) for n in group if (lines_cells := cells[n][c])]) for c in order] for group in groups]
            block.first = lines[0] is self.lines[0]
            block.headers = self._heads(block.table)
            return [block]
        found = [Block("paragraph", self.number, [line], self._leans([line]), self.sheet.turned) for line in lines]
        found[0].notes.append(Note("words stand below each other as in a table without lines, but not every row fits, so they were read line by line", self.place(lines)))
        return found

    @staticmethod
    def _heads(table: Rows) -> int:
        """How many rows name the columns. If only the first column is bold, it names the rows, and there is no such row."""
        def bold(cell: tuple[int, int, list[Line]] | None) -> bool:
            return bool(cell and cell[2]) and all(x.bold for x in cell[2])
        first = [cell for cell in table[0] if cell]
        if any(sum(len(x.words) for x in cell[2]) > 8 and not bold(cell) for cell in first):  # Names of columns are short.
            return 0
        if len(table) > 1 and first and bold(table[0][0]) and all(bold(row[0]) for row in table if row and row[0]) and not any(bold(cell) for row in table for cell in row[1:]):
            return 0
        if any(cell[1] > 1 for cell in first) and len(table) > 2:
            return max(2, max(cell[0] for cell in first))
        return 1

    @staticmethod
    def _table_rows(lines: Sequence[Line], cells: Sequence[Sequence[Sequence[Word]]], flats: Sequence[float], first: int) -> list[list[int]] | None:
        """The lines of each row, or nothing if that is not certain."""
        size = len(lines)
        whole = [all(row) for row in cells]
        if size < 2 or size < 3 and len(flats) < 2 or any(sum(bool(row[c]) for row in cells) < 2 for c in range(len(cells[0]))):
            return None
        middles = [(x.top + x.bottom) / 2 for x in lines]
        between = [sum(a < y < b for y in flats) for a, b in zip(middles, middles[1:])]
        if sum(map(bool, between)) >= max(1, 0.6 * (size - 1)) or flats and sum(map(bool, between)) >= 2 and not all(whole):
            groups = [[0]]
            for n in range(1, size):
                if between[n - 1]:
                    groups.append([n])
                else:
                    groups[-1].append(n)
            # Between two rules there can be one row of several lines, or several rows of one line.
            found: list[list[int]] = []
            for group in groups:
                found += [[n] for n in group] if all(whole[n] for n in group) else [group]
            return found if all(cells[g[0]][first] or len(g) == 1 for g in found) else None
        if all(whole):
            return [[n] for n in range(size)]
        steps = [b.base - a.base for a, b in zip(lines, lines[1:])]
        inner, outer = [s for s, x in zip(steps, whole[1:]) if not x], [s for s, x in zip(steps, whole[1:]) if x]
        if whole[0] and outer and min(outer) > 1.12 * max(inner):  # Every row begins with a line that fills all cells, and keeps a distance.
            starts = [n for n, x in enumerate(whole) if x]
            return [list(range(a, b)) for a, b in zip(starts, [*starts[1:], size])]
        small, large = min(steps), max(steps)
        if large > 1.22 * small:
            limit = (small + large) / 2 if large < 1.8 * small else 1.35 * small
            groups = [[0]]
            for n, step in enumerate(steps, 1):
                if step > limit:
                    groups.append([n])
                else:
                    groups[-1].append(n)
            ragged = any(limit * 0.93 < s < limit * 1.07 for s in steps)
            if len(groups) >= 2 and not ragged and all(sum(map(bool, cells[g[0]])) == len(cells[0]) for g in groups):
                return groups
            return None
        if small > 1.75 * max(x.size for x in lines) and all(row[first] for row in cells) and whole[0]:
            return [[n] for n in range(size)]  # Lines this far apart are rows, and some of their cells are empty.
        return None

    # Lines into blocks ----------------------------------------------------------------------

    def _leans(self, lines: Sequence[Line]) -> bool:
        return self.mixed and leans(lines, self.right)

    def _column(self, lines: list[Line]) -> list[Block]:
        """Paragraphs, entries of lists, code and tables between lines, from top to bottom."""
        found: list[Block] = []
        group: list[Line] = []
        plain = [x for x in lines if not x.solid]
        left, right = min((x.left for x in plain), default=0.0), max((x.right for x in plain), default=0.0)
        marks = self._marks(plain)
        for n, line in enumerate(lines):
            if line.solid:
                found += self._paragraphs(group, marks, left, right)
                group = []
                found.append(self._ruled(line.solid))
                continue
            group.append(line)
        found += self._paragraphs(group, marks, left, right)
        if found:
            found[0].first = True
            found[0].lone = found[0].lone or len(lines) == 1
        return found

    def _ruled(self, grid: Grid) -> Block:
        tall, wide = len(grid.rows) - 1, len(grid.columns) - 1
        words = [w for _, _, cell in grid.cells.values() for w in cell]
        text = "".join(w.text for w in words)
        head = "".join(w.text for (r, _), (_, _, cell) in grid.cells.items() if not r for w in cell)
        foreign, letters = len(_FOREIGN.findall(text)), len(_LETTER.findall(text))
        own, other = RIGHT.search(head) is not None, _FOREIGN.search(head) is not None
        # A table can run to the left on a page that does not. Its head tells it, and if the head does not, it holds hardly any foreign letters.
        right = self.right or (own and 2 * foreign < letters if own != other else letters > 8 * foreign)
        table: list[list[tuple[int, int, list[Line]] | None]] = [[None] * wide for _ in range(tall)]
        for (r, c), (down, across, cell) in grid.cells.items():
            table[r][wide - c - across if right else c] = (down, across, [Line(row) for row in rows(cell)])
        block = Block("table", self.number, [Line(row) for row in rows(words)], right, self.sheet.turned, table=table, columns=tuple(grid.columns), around=self.right)
        first = [cell for cell in table[0] if cell]
        if len(first) == 1 and first[0][1] == wide and first[0][0] == 1 and tall > 2 and first[0][2]:  # The name of the table stands in its first row.
            block.title, block.title_page = first[0][2], self.number
            del table[0]
        block.headers = self._heads(table)
        if grid.uncertain:
            block.notes.append(Note("the lines of a table do not make clear which cells belong together", Place(page=self.number, box=_around([grid.box]))))
        if grid.crossed:
            block.notes.append(Note(f"{grid.crossed} word{'s' if grid.crossed > 1 else ''} of a table reach{'' if grid.crossed > 1 else 'es'} over the line between two cells", Place(page=self.number, box=_around([grid.box]))))
        return block

    def _begin(self, line: Line) -> Word:
        """The word at which reading begins."""
        return line.words[-1] if self.right and (self.mixed and self._leans([line]) or not self.mixed) else line.words[0]

    def _start(self, line: Line) -> float:
        return -line.right if self.right and not line.code else line.left

    @staticmethod
    def _mark(word: Word) -> tuple[str, int | None] | None:
        """The kind of a mark at the beginning of a list entry, and its number."""
        text = word.text.split(" ", 1)[0]
        if text in _BULLETS or text in _CHECKS:
            return "bullet", None
        if text in _DASHES:
            return "dash " + text, None
        found = _MARK.fullmatch(text)
        if not found:
            turned = _TURNED.fullmatch(text)
            return ("number", int(turned[1])) if turned and RIGHT.search(text) is None and len(word.drawn) > 0 else None
        if found[1]:
            return "number" + text[-1] + text[0] * (text[0] == "("), int(found[1])
        if found[2] or found[3]:
            letter = found[2] or found[3]
            return ("small" if found[2] else "large") + text[-1], ord(letter) - ord("a" if found[2] else "A") + 1
        if found[4]:
            return "small" + text[-1], _roman(found[4])
        order = "ابتثجحخدذرزسشصضطظعغفقكلمنهوي"
        abjad = "ابجدهوزحطيكلمنسعفصقرشتثخذضظغ"
        letter = "ا" if found[5] in "أإآ" else found[5]
        return ("letter" + text[-1], (abjad if letter in "جده" and letter != "ج" else order).find(letter) + 1) if letter in order else None

    def _marks(self, lines: Sequence[Line]) -> dict[int, tuple[str, int | None]]:
        """Which lines begin an entry of a list, by their identity. A mark alone proves little: a sentence can wrap so that a line begins with `30.`"""
        seen: list[tuple[Line, str, int | None, float]] = []
        for line in lines:
            word = self._begin(line)
            found = self._mark(word)
            if found and (len(line.words) > 1 or " " in word.text):
                seen.append((line, *found, self._start(line)))
        sure: dict[int, tuple[str, int | None]] = {}
        near = 0.6 * self.unit
        at = {id(x): n for n, x in enumerate(lines)}
        wide = max((x.right - x.left for x in lines), default=0.0)
        for n, (line, form, value, start) in enumerate(seen):
            others = [(seen[k][2], k) for k in range(max(0, n - NEIGHBOURS), min(len(seen), n + NEIGHBOURS)) if seen[k][1] == form and abs(seen[k][3] - start) <= near and k != n]
            before = lines[at[id(line)] - 1] if at[id(line)] else None
            running = before is not None and not _END.search(before.words[0 if self.right else -1].text) and before.right - before.left > 0.85 * wide and abs(self._start(before) - start) < near \
                and line.top - before.bottom < 0.3 * line.size and id(before) not in sure
            if form == "bullet":
                good = True
            elif form.startswith("dash"):
                after = lines[at[id(line)] + 1] if at[id(line)] + 1 < len(lines) else None
                good = bool(others) or form != "dash o" and after is not None and self._start(after) > start + near and after.top - line.bottom < 0.4 * line.size or before is not None and id(before) in sure and self._start(before) < start - near
            else:
                follows = any(v is not None and value is not None and (v == value - 1 and k < n or v == value + 1 and k > n) for v, k in others)
                good = follows or form.startswith("number") and not running and (value == 1 or before is None and value is not None and value > 1)
            if good and not (running and form.startswith("number") and not any(v == (value or 0) - 1 for v, _ in others)):
                sure[id(line)] = form, value
        return sure

    def _paragraphs(self, lines: list[Line], marks: dict[int, tuple[str, int | None]], left: float, right: float) -> list[Block]:
        if not lines:
            return []
        wraps = [round((b.base - a.base) / a.size, 1) for a, b in zip(lines, lines[1:]) if not a.rough and abs(a.size - b.size) < 0.12 * a.size and a.base < b.base < a.base + 2.5 * a.size
                 and (a.left - left if self.right else right - a.right) < 3 * a.size and not _END.search(a.words[0 if self.right else -1].text)]
        usual = median_low(wraps) if wraps else _pitch(lines) or self.pitch  # A line that is full and ends within a sentence goes on for sure.
        near = 0.8 * self.unit
        groups: list[list[Line]] = []
        for line in lines:
            if not groups or id(line) in marks or _leads(line) or _leads(groups[-1][-1]) or self._parts(groups[-1], line, usual, near, marks):
                groups.append([line])
            else:
                groups[-1].append(line)
        found: list[Block] = []
        for group in groups:
            marked = id(group[0]) in marks
            for part in self._ended(group, left, right, marked):
                item = marked and part[0] is group[0]
                lean = self._leans(part)
                form = "list_item" if item else "code" if all(x.code for x in part) and (len(part) > 1 or len(group) == 1) else "paragraph"
                block = Block(form, self.number, part, lean, self.sheet.turned, self._start(part[0]), right - left)
                if item:
                    block.mark, block.number = marks[id(group[0])]
                    self._unmark(block)
                last = part[-1]
                block.room = last.left - left if self.right else right - last.right
                block.lone = 2 * (last.right - last.left) < right - left
                found.append(block)
        return found

    def _unmark(self, block: Block) -> None:
        """The mark of a list is notation. A tick stays, because it says something."""
        block.whole = line = block.lines[0]
        word = self._begin(line)
        mark, _, rest = word.text.partition(" ")
        if mark in _CHECKS:
            return
        words = [replace(w, text=rest, drawn=()) if w is word and rest else w for w in line.words if w is not word or rest]
        if words:
            block.lines[0] = Line(words)

    def _parts(self, group: list[Line], line: Line, usual: float, near: float, marks: dict[int, tuple[str, int | None]]) -> bool:
        """Whether a line begins something new, as its shape and its place show."""
        last = group[-1]
        loose = 0.3 if line.rough else 0.1
        if abs(line.size - last.size) > loose * max(last.size, line.size) and not (line.rough and len(line.words) < 3 and abs(line.size - last.size) < 0.45 * last.size):
            return True
        step = (line.base - last.base) / max(1e-6, last.size)
        if line.code and last.code:  # An empty line does not end it.
            return step > 2.3 * usual
        if step > usual + (0.45 if line.rough else max(0.2, 0.22 * usual)) or step < 0.3:
            return True
        if line.bold != last.bold and not line.rough and (last.bold and all(x.bold for x in group) or line.bold and len(group) and not any(w.bold for w in last.words)):
            return True
        if line.code != last.code and (line.code or all(x.code for x in group)) and not self._no_room(last, line, max(x.right for x in group), group):
            return True
        for y, a, b in self.flat[bisect_left(self.flat, (last.bottom - 0.05 * last.size,)):]:
            if y > line.top + 0.05 * line.size:
                break
            if a < last.right and b > last.left:
                return True
        moved = self._start(line) - self._start(last)
        if abs((line.left + line.right) - (last.left + last.right)) < 0.8 * line.size:
            return False
        item = id(group[0]) in marks
        if len(group) == 1:
            return moved > near and not item and not last.code and not line.words[0].confidence and moved > 6 * near
        return abs(moved) > near and (moved > 0 or item or moved < -near)

    @staticmethod
    def _no_room(last: Line, line: Line, far: float, group: Sequence[Line]) -> bool:
        return last.right > far - 6 * last.size

    def _ended(self, group: list[Line], left: float, right: float, item: bool) -> list[list[Line]]:
        """Divide lines where one of them ends although the next word had room on it."""
        if len(group) < 2 or group[0].code and group[-1].code:
            return [group]
        flush = max(abs(self._start(x) - self._start(group[1])) for x in group[1:]) < 0.8 * self.unit
        wide = max(x.right - x.left for x in group)
        edge = min(x.left for x in group) if self.right else max(x.right for x in group)
        full = sum((x.left - edge if self.right else edge - x.right) < 2.5 * x.size for x in group)
        found = [[group[0]]]
        for last, line in zip(group, group[1:]):
            room = (last.left - edge if self.right else edge - last.right) if flush else wide - (last.right - last.left)
            free = last.left - left if self.right else right - last.right
            ended = bool(_END.search((last.words[0] if self.right else last.words[-1]).text))
            if len(group) == 2 or full < 2 or ended and free > 0.4 * (right - left):  # Few lines say little about the width of their column, so the column itself counts, unless the sentence clearly goes on.
                following = "".join(w.text for w in (reversed(line.words) if self.right else line.words))[:1]
                if ended or following.isupper() and not self.right:
                    room = max(room, free - 3 * last.size)
            if room > _need(line, self.right) and not last.words[0 if self.right else -1].text.endswith(_HYPHENS):
                found.append([line])
            else:
                found[-1].append(line)
        return found


def _opening(line: Line, right: bool) -> Sequence[Word]:
    """The words among which the first one is. Foreign words at the right end of a line to the left begin with the one on their left."""
    if not right:
        return line.words[:1]
    start = len(line.words) - 1
    while start and not RIGHT.search(line.words[start].text) and not RIGHT.search(line.words[start - 1].text):
        start -= 1
    return line.words[start:]


def _need(line: Line, right: bool) -> float:
    """The room that the first word of a line and the blank before it would have needed on the line before."""
    return max((w.box[2] - w.box[0]) * len(w.text.split(" ")[0]) / len(w.text) for w in _opening(line, right)) + (0.8 if line.rough else 0.45) * line.size


def leans(lines: Sequence[Line], right: bool) -> bool:
    """Whether a block is read to the left. `right` says it of what is around it."""
    words = [w for x in lines for w in x.words]
    text = "".join(w.text for w in words)
    leftward, letters = len(RIGHT.findall(text)), len(_LETTER.findall(text))
    if 0 < leftward < letters and (side := _hugs(lines)) is not None:
        return side
    if not words or not right and 2 * leftward <= letters:
        return False
    if 0 < leftward < letters and (side := _straight(lines)) is not None:
        return side
    # The full stop shows where the sentence ends. Foreign words can stand on a page that is read to the left, and a sentence can only quote such words.
    last = lines[-1].words
    begin, end = "".join(last[0].drawn).lstrip(_QUOTES)[:1], ("".join(last[-1].drawn) or last[-1].text).rstrip(_QUOTES)[-1:]
    if 2 * leftward > letters:
        return not (end and end in _TERMINAL and len("".join(last[-1].drawn)) > 1 and begin not in _TERMINAL and not _starts_mark(last[-1].text))
    drawn = ["".join(w.drawn) or w.text for w in words]
    if begin and begin in _TERMINAL and not (end and end in _TERMINAL) or _crossed(["".join("".join(w.drawn) or w.text for w in x.words) for x in lines]):
        return True
    if all(w.code for w in words) or end and end in _TERMINAL and last[-1].drawn or not leftward and len(words) > 1 and all(w.tied == 3 and not w.loose for x in lines for w in x.words[1:]):
        return False
    commas = sum(x[-1:] in _PAUSES for x in drawn) - sum(x[:1] in _PAUSES for x in drawn)
    if commas:  # They stand at the end of a word, and that is on its right only if the line runs to the right.
        return commas < 0
    return bool(leftward) or sum(bool(_LETTER.search(w.text)) for w in words) < FEW


def _hugs(lines: Sequence[Line]) -> bool | None:
    """On which side a comma or colon hugs a word where the direction changes. There it obeys the block. Nothing if there is none."""
    found = 0
    for n, line in enumerate(lines):
        for i, word in enumerate(line.words):
            drawn = "".join(word.drawn)
            if len(drawn) < 2:
                continue
            if not RIGHT.search(drawn):
                if _FOREIGN.search(drawn):
                    if drawn[-1] in _PAUSES and RIGHT.match(next((x[0] for w in line.words[i + 1:] for x in [_LETTER.search(w.text)] if x), "")):
                        # Foreign words that go on in the next line can end this one with a comma of their own.
                        found -= any(RIGHT.search(w.text) for w in line.words[:i]) or n + 1 == len(lines) or not _FOREIGN.search(lines[n + 1].words[-1].text)
                    elif drawn[0] in _PAUSES and i and RIGHT.search(line.words[i - 1].text):
                        found += 1
                continue
            before, after = line.words[i - 1].text if i else "", line.words[i + 1].text if i + 1 < len(line.words) else ""
            if drawn[-1] in _PAUSES or drawn[-1] in ".!؟":
                found -= not after or _FOREIGN.search(after) is not None
            elif drawn[0] in _PAUSES and (not before or _FOREIGN.search(before)):
                # A foreign block can quote a passage that goes on in the next line, and then the comma belongs to the passage.
                passage = n + 1 < len(lines) and not any(_FOREIGN.search(w.text) for w in line.words[i:]) and not _FOREIGN.search(lines[n + 1].words[0].text)
                found += not passage
    return found > 0 if found else None


def _straight(lines: Sequence[Line]) -> bool | None:
    """Whether lines of different length end at the same place on the right, or begin so on the left. Nothing if neither edge tells it."""
    size = max(x.size for x in lines)
    left, right = max(x.left for x in lines) - min(x.left for x in lines), max(x.right for x in lines) - min(x.right for x in lines)
    return right < left if min(left, right) < 0.2 * size and max(left, right) > size else None


def _open(lines: Sequence[Line]) -> list[Word]:
    """The two words where the direction changes, if neither a comma, an edge nor a bracket shows on which side a block begins."""
    pairs = [(a, b) for x in lines for a, b in zip(x.words, x.words[1:]) if a.drawn and b.drawn and (RIGHT.search(a.text) and _FOREIGN.search(b.text) or _FOREIGN.search(a.text) and RIGHT.search(b.text))]
    if not pairs or _hugs(lines) is not None or _straight(lines) is not None or _crossed(["".join("".join(w.drawn) for w in x.words) for x in lines]):
        return []
    return list(pairs[0])


def leftward(lines: Sequence[Sequence[Word]]) -> bool | None:
    """Whether a page is read to the left. A manual can hold more foreign letters than its own, and then the side on which its lines begin tells it. Nothing if both sides are straight and most letters are foreign."""
    alike = all(w.code for line in lines for w in line)  # Then the kind of its letters tells nothing.
    text = "".join(w.text for line in lines for w in line if alike or not w.code)
    own, letters = len(RIGHT.findall(text)), len(_LETTER.findall(text))
    if not own or 8 * (letters - own) < letters:
        return own > 0
    spans = [(line[0].box[0], line[-1].box[2], max(w.size for w in line)) for line in lines if line and (alike or not all(w.code for w in line))]
    begin = end = 0
    for (left, right, size), (left_, right_, _) in zip(spans, spans[1:]):  # Neighbours share the edge at which reading begins, also inside of a narrow cell.
        same = abs(left - left_) < 0.3 * size, abs(right - right_) < 0.3 * size
        begin += same == (True, False)
        end += same == (False, True)
    if 8 * own < letters:  # So few letters show no page to the left. They can only leave it open.
        return False if begin > end else None
    if begin == end:
        return True if 2 * own > letters else None
    return end > begin


def _crossed(lines: Sequence[str]) -> bool:
    """Whether a pair of brackets is closed before it is opened, seen from the left. That happens only in a line to the left."""
    if lines and lines[0][-1:] == "«" and lines[-1][:1] == "»":  # Marks around all of it say nothing about what they quote.
        lines = [x[x.startswith("»") and n == len(lines) - 1:len(x) - (x.endswith("«") and not n)] for n, x in enumerate(lines)]
    for opening, closing in ("«»", "()", "[]"):
        for drawn in lines:
            at = drawn.find(closing)
            if at >= 0 and opening not in drawn[:at] and opening in drawn[at:] and drawn.count(opening) == drawn.count(closing):
                return True
    begin = next((n for n, x in enumerate(lines) if x.endswith("«") and x.count("«") > x.count("»")), len(lines))
    return any(x.startswith("»") and x.count("»") > x.count("«") for x in lines[begin + 1:])


def _leads(line: Line) -> bool:
    """Whether dots lead from the text of a line to the number of a page."""
    alone = [w.text in (".", "·", "…") for w in line.words]
    return any(_DOTS.search(w.text) for w in line.words) or any(all(alone[n:n + 4]) for n in range(len(alone) - 3))


def _roman(text: str) -> int:
    values = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
    found = [values[x] for x in text]
    return sum(-a if a < b else a for a, b in zip(found, [*found[1:], 0]))


def _pitch(lines: Sequence[Line]) -> float:
    """The usual distance from line to line, in heights of the letters. Few lines say nothing about it. A line beside another one is not the next one."""
    pairs = []
    for n, a in enumerate(lines):
        below = next((b for b in lines[n + 1:n + 4] if 2 * (min(a.right, b.right) - max(a.left, b.left)) > min(a.right - a.left, b.right - b.left)), None)
        if below:
            pairs.append((a, below))
    steps = [x for a, b in pairs if abs(a.size - b.size) < 0.12 * a.size and 0.9 <= (x := round((b.base - a.base) / a.size, 1)) <= 2.5]
    if len(steps) < 3:
        return 0.0
    common = Counter(steps)
    return median_low(steps) if lines[0].rough else min(x for x, n in common.items() if n >= 0.3 * max(common.values()))


def _around(boxes: Sequence[Area]) -> Box:
    return round(min(b[0] for b in boxes)), round(min(b[1] for b in boxes)), round(max(b[2] for b in boxes)), round(max(b[3] for b in boxes))


# Words into text ------------------------------------------------------------------------------------------------------


def _signs(words: Sequence[Word]) -> list[Sign]:
    """Code runs to the right as a whole, so it counts as drawn in one go."""
    found: list[Sign] = []
    part = 1
    code = [w.code and bool(w.drawn) and not RIGHT.search(w.text) for w in words]
    for n, word in enumerate(words):
        if code[n]:
            if n and code[n - 1] and word.tied in (0, 3):
                found.append(Sign(" ", "WS", n, -part)) if not word.glued else None
            else:
                part += 1
                if n and not word.glued:
                    found.append(Sign(" ", "WS", n))
            found += [Sign(sign, kind(sign), n, -part) for piece in word.drawn for sign in piece]
            continue
        if n:
            if not word.glued:
                own = 0
                if word.tied == 4:
                    part += 1
                    own = part
                elif word.tied:
                    own = part if word.tied & 1 else part + 1
                own = 0 if word.loose or code[n - 1] else own
                found.append(Sign(" ", "WS", n, own))
            if word.tied != 3:
                part += 1
        if word.drawn:
            for k, piece in enumerate(word.drawn):
                part += k > 0
                found += [Sign(sign, kind(sign), n, 0 if word.loose else part) for sign in piece]
        else:
            found.append(Sign(word.text, nature(word.text), n, 0, True))
    return found


def _against(line: Line, right: bool) -> bool:
    """Whether a line begins with a word that runs against the direction of its block."""
    for word in reversed(line.words) if right else line.words:
        letters = [x for x in ("".join(word.drawn) or word.text) if x.isalpha()]
        if letters:
            return bool(RIGHT.match(letters[-1 if right else 0])) != right
    return False


def _quoted(lines: Sequence[Line], right: bool, turned: bool) -> tuple[Sequence[Line], str, str]:
    """A quotation can run in another direction than its marks. Then the marks do not stand where its lines would have them, and are read on their own."""
    if not lines or not all(line.words and line.words[0].drawn and line.words[-1].drawn for line in (lines[0], lines[-1])):
        return lines, "", ""
    first, last = lines[0].words, lines[-1].words
    if right:
        begin, end, marks = first[0].drawn[0][:1], last[-1].drawn[-1][-1:], ("“", "”")
    else:
        begin, end, marks = first[-1].drawn[-1][-1:], last[0].drawn[0][:1], ("»", "«") if turned else ("«", "»")
    if (begin, end) != marks or not any(RIGHT.search(w.text) for line in lines for w in line.words) or sum(x in piece for line in lines for w in line.words for piece in w.drawn for x in marks) > 2:
        return lines, "", ""
    kept = [list(line.words) for line in lines]
    for row, at, side in ((0, 0 if right else -1, right), (-1, -1 if right else 0, not right)):
        word = kept[row][at]
        drawn = (word.drawn[0][1:], *word.drawn[1:]) if side else (*word.drawn[:-1], word.drawn[-1][:-1])
        if not "".join(drawn):
            return lines, "", ""
        kept[row][at] = replace(word, drawn=tuple(x for x in drawn if x), text=word.text.replace(marks[row], "", 1))
    found = [Line(words) for words in kept]
    for new, old in zip(found, lines):
        new.page = old.page
    return found, "«" if not right else "“", "»" if not right else "”"


def ordered(words: Sequence[Word], right: bool, turned: bool, context: str, onward: bool = False) -> tuple[list[tuple[str, Word]], str, list[int]]:
    """The words of one line in the order of reading, with their blanks. A word whose signs do not stand together is given in parts."""
    signs = _signs(words)
    if len(signs) > SIGNS:
        return [(w.text if not n else " " + w.text, w) for n, w in enumerate(words[::-1] if right else words)], context, list(range(len(words)))
    reader, come = Reader(signs, turned), context == "L" if right else context != "L"
    found, context = reader.left(0, len(signs), context, onward) if right else reader.right(0, len(signs), come, onward)
    reader.unsure += reader.doubt(found, right, come, onward)
    pieces: list[tuple[str, Word]] = []
    held, at = "", -1
    for sign in found:
        if sign.word != at and held.strip():
            pieces.append((held, words[at]))
            held = ""
        held += sign.text
        at = sign.word
    if held:
        pieces.append((held, words[at]))
    return pieces, context, reader.unsure


class Speaker:
    """Turns lines into pieces of text. It knows all words of the file, to tell a divided word from one with a hyphen of its own."""

    def __init__(self, scribe: Scribe, blocks: Sequence[Block] = ()):
        self.scribe, self.blocks = scribe, blocks
        self._known: Counter[str] | None = None

    def known(self) -> Counter[str]:
        """Every word that stands undivided on a line, and how often."""
        if self._known is None:
            self._known = Counter()
            for block in self.blocks:
                parts = [block.lines, *(lines for lines, _ in block.more)] if not block.table else [cell[2] for rows, _ in [(block.table, 0), *block.later] for row in rows for cell in row if cell]
                divided = False
                for line in (x for lines in parts for x in lines):
                    words = "".join(w.text if w.glued else " " + w.text for w in line.words).split()
                    self._known.update(_plain(x) for x in words[divided:len(words) - words[-1].endswith(_HYPHENS)])
                    divided = words[-1].endswith(_HYPHENS)
        return self._known

    def say(self, lines: Sequence[Line], page: int, right: bool, turned: bool, before: list[Piece] | None = None, guessed: bool = False) -> list[Piece]:
        """The text of lines that belong together. `before` is what they go on from, on another page or in another column. `guessed` lines are read in another direction than what is around them."""
        found = before if before is not None else []
        if guessed and (words := _open(lines)):
            self._unsure(words, lines[0].page or page, right, "nothing shows on which side the text begins")
        context = "R" if right else "L"
        lines, opened, closed = _quoted(lines, right, turned)
        for n, line in enumerate(lines):
            page = line.page or page
            words, fresh = line.words, len(found)
            if right or context != "L" or any(RIGHT.search(w.text) for w in words):
                pieces, context, unsure = ordered(words, right, turned, context, n + 1 < len(lines) and _against(lines[n + 1], right))
                if unsure:
                    self._unsure([words[k] for k in sorted(set(unsure))], page, right)
            else:
                pieces, context = [(w.text if w.glued or not k else " " + w.text, w) for k, w in enumerate(words)], "L"
            above = _raised(line) if line.rough else set()
            leads = _leads(line)
            self.scribe.leave("lines of dots before the number of a page", int(leads))
            for text, word in pieces:
                if leads:
                    text = " " if text.strip() in (".", "·", "…") else _DOTS.sub(" ", text)
                if id(word) in above:
                    text = text.translate(_RAISED)
                elif word.base is not None and word.size < 0.8 * line.size:
                    text = _small(text, word, line, found)
                box = word.place or word.box
                found.append(Piece(text, Place("", page, (round(box[0]), round(box[1]), round(box[2]), round(box[3])), word.confidence), word.code))
            if opened and not n and fresh < len(found):
                found[fresh] = replace(found[fresh], text=opened + found[fresh].text)
            if fresh and fresh < len(found):
                self._join(found, fresh)
        if closed and found:
            found[-1] = replace(found[-1], text=found[-1].text + closed)
        return found

    def _unsure(self, words: Sequence[Word], page: int, right: bool, why: str = "") -> None:
        named = " and ".join('"' + w.text + '"' for w in words[:4])
        why = why or "foreign words and numbers stand beside each other in a line that is read to the left" if right else "words that are read to the left stand beside a number"
        self.scribe.problem("unsupported", f"the order of {named} is not certain, because {why}", Place(page=page, box=_around([w.place or w.box for w in words])))

    def _join(self, found: list[Piece], at: int) -> None:
        """Put a line behind the one before. A word that was divided at the end of a line becomes whole again."""
        here, first = at - 1, found[at]
        if at > 1 and (alone := found[here].text) in _HYPHENS:  # A hyphen that was drawn on its own belongs to the word before it.
            found[here], here = replace(found[here], text=""), here - 1
            found[here] = replace(found[here], text=found[here].text + alone)
        last = found[here]
        text, following = last.text, first.text.lstrip()
        mark = text[-1:]
        if mark not in _HYPHENS or len(text.strip()) < 3 or not text[-2].isalnum() or not following[:1].isalnum():
            if mark == "\u00ad":
                found[here] = replace(last, text=text[:-1])
            found[at] = replace(first, text=" " + following)
            return
        head, tail = text.split()[-1][:-1], re.match(r"\w+", following)[0]
        drop = mark == "\u00ad"
        if not drop and _LETTER.match(text[-2]) and _LETTER.match(tail):
            start, end, known = _plain(head), tail.casefold(), self.known()
            whole, divided = known[start + end], known[f"{start}-{end}"] + known[f"{start}\u2010{end}"]
            if whole or divided:
                drop = whole >= divided
            elif tail[0].islower() and not last.code and not (known[start] and known[end]):
                drop = True
                if known[start] or known[end] or "-" in start:
                    self.scribe.problem("unsupported", f'"{head}-{tail}" is divided at the end of a line, and nothing shows whether it has a hyphen of its own', last.place)
        found[here] = replace(last, text=text[:-1] if drop else text)
        found[at] = replace(first, text=following)

    def code(self, block: Block) -> list[Piece]:
        """Code keeps its lines and the blanks before them."""
        lines = block.lines
        wide = median(w.box[2] - w.box[0] for x in lines for w in x.words) / max(1, median(len(w.text) for x in lines for w in x.words))
        advance = median((w.box[2] - w.box[0]) / len(w.text) for x in lines for w in x.words) or wide or 1.0
        left, usual = min(x.left for x in lines), min((b.base - a.base for a, b in zip(lines, lines[1:]) if b.base > a.base), default=0.0)
        found: list[Piece] = []
        for n, line in enumerate(lines):
            end = left
            spoken: list[tuple[str, Word]] = [("", w) for w in line.words]
            if any(RIGHT.search(w.text) for w in line.words):  # The order of reading counts more than the blanks.
                lean = leans([line], block.right)
                spoken, _, unsure = ordered(line.words, lean, block.turned, "R" if lean and block.right else "L")
                if unsure:
                    self._unsure([line.words[k] for k in sorted(set(unsure))], line.page or block.page, block.right)
            for k, (said, word) in enumerate(spoken):
                gap = " " * max(0 if word.glued or not k else 1, round((word.box[0] - end) / advance)) if not said or not k and not block.right else ""
                breaks = "\n" * (2 if usual and line.base - lines[n - 1].base > 1.6 * usual else 1) if n and not k else ""
                box = word.place or word.box
                found.append(Piece(breaks + gap + (said or word.text), Place("", line.page or block.page, (round(box[0]), round(box[1]), round(box[2]), round(box[3])), word.confidence), True))
                end = word.box[2]
        return found


def _plain(word: str) -> str:
    return word.strip(".,;:!?()[]{}\"'“”‘’«»،؛؟").casefold()


def _raised(line: Line) -> set[int]:
    """The raised numbers of a recognized line, by their identity. Its words have one size, so only the boxes can tell it.

    A number counts as raised if it ends above the middle of the words beside it. Letters that reach far below the line, as in Arabic, or a page that was not laid straight do not raise the others."""
    def low(word: Word) -> bool:
        return word.box[3] - word.box[1] < 0.75 * line.size
    found = set()
    for n, word in enumerate(line.words):
        if len(word.text) < 4 and low(word) and any(x.isdigit() for x in word.text) and not any(x.isalpha() for x in word.text):
            beside = [next((w for w in side if any(x.isalpha() for x in w.text) or not low(w)), None) for side in (line.words[max(0, n - 4):n][::-1], line.words[n + 1:n + 5])]
            middles = [(w.box[1] + w.box[3]) / 2 for w in beside if w]
            if middles and word.box[3] <= min(middles) + 0.1 * line.size:
                found.add(id(word))
    return found


def _small(text: str, word: Word, line: Line, before: Sequence[Piece]) -> str:
    """Raised numbers become the letters for that, so that `30` with a note behind it is not read as `301`."""
    body = text.strip()
    if not any(x.isdigit() for x in body) or any(x.isalpha() for x in body):
        return text
    moved = line.base - word.base
    if moved > 0.12 * line.size:
        return text.translate(_RAISED)
    if moved < -0.05 * line.size and before and before[-1].text[-1:].isalnum():
        return text.translate(_LOWERED)
    return text


# All pages together ---------------------------------------------------------------------------------------------------


def _numbers(text: str) -> tuple[str, tuple[int, ...]]:
    """A text without its numbers, and the numbers. A Roman number counts if it stands alone."""
    alone = text.strip("-–— ")
    if _ROMAN.fullmatch(alone):
        return "#", (_roman(alone.lower()),)
    return _COUNTS.sub("#", text), tuple(int(x) for x in _COUNTS.findall(text) if len(x) < 10)


def _edges(page: _Page, top: bool) -> list[tuple[Line, bool]]:
    """The first or last lines of a page, and whether they keep a distance from the text."""
    lines, height = page.lines, page.sheet.height
    if not top:
        lines = lines[::-1]
    gaps = [b.top - a.bottom if top else a.top - b.bottom for a, b in zip(lines, lines[1:])]
    usual = max(0.0, min(median(gaps[1:12]), lines[0].size)) if len(gaps) > 1 else 0.0
    found = 0
    for n in range(min(3, len(gaps))):
        if gaps[n] > max(0.8 * lines[n].size, 1.3 * usual):
            found = n + 1
    return [(x, n < found or not gaps) for n, x in enumerate(lines[:3]) if (x.bottom < 0.15 * height if top else x.top > 0.85 * height)]


def _repeated(pages: Sequence[_Page], body: float, alone: dict[int, float]) -> set[int]:
    """Lines that stand at the same place of several pages with the same text, apart from the number of the page."""
    seen: dict[tuple[bool, str], list[tuple[float, _Page, Line, tuple[int, ...]]]] = defaultdict(list)
    distant: set[int] = set()
    many = len({page.number for page in pages})
    for page in pages:
        for top in (True, False):
            for line, apart in _edges(page, top):
                if apart:
                    distant.add(id(line))
                if line.size <= (1.3 if line.rough else 1.15) * (alone.get(page.number) or body):
                    text, numbers = _numbers(line.raw)
                    seen[top, text].append((line.base if top else page.sheet.height - line.base, page, line, numbers))
    found: set[int] = set()
    for (_, text), entries in seen.items():
        entries.sort(key=lambda x: x[0])
        at = 0
        while at < len(entries):
            begin, near = entries[at][0], (2.0 if entries[at][2].rough else 0.6) * entries[at][2].size
            stop = at
            while stop < len(entries) and entries[stop][0] - begin <= near:
                stop += 1
            same, at = entries[at:stop], stop
            groups: dict[tuple[tuple[str, int], ...], list[tuple[_Page, Line]]] = defaultdict(list)
            for shape in _shapes(same):
                groups[shape[0]].append(shape[1])
            for group in groups.values():
                count = len({page.number for page, _ in group})
                if (count >= 3 or count == 2 == many) and 2 * sum(id(line) in distant for _, line in group) >= count:
                    found |= {id(line) for _, line in group}
    return found


def _shapes(entries: Sequence[tuple[float, _Page, Line, tuple[int, ...]]]) -> Iterable[tuple[tuple[tuple[str, int], ...], tuple[_Page, Line]]]:
    """Each line with what its numbers are: the same on many pages, or as far from the number of the page as on the others."""
    fixed: Counter[tuple[int, int]] = Counter()
    moving: Counter[tuple[int, int]] = Counter()
    for _, page, _, numbers in entries:
        fixed.update((n, value) for n, value in enumerate(numbers))
        moving.update((n, value - page.number) for n, value in enumerate(numbers))
    for _, page, line, numbers in entries:
        yield tuple(("moving", value - page.number) if moving[n, value - page.number] >= fixed[n, value] and moving[n, value - page.number] > 1 else ("fixed", value) for n, value in enumerate(numbers)), (page, line)


def _usual(sizes: Counter[float], loose: float) -> float:
    """The size of most letters. Sizes that differ little count together."""
    best, most = 0.0, 0
    values = sorted(sizes)
    low = total = 0
    weight = 0.0
    for high in values:
        total += sizes[high]
        weight += high * sizes[high]
        while high > values[low] * (1 + loose):
            total -= sizes[values[low]]
            weight -= values[low] * sizes[values[low]]
            low += 1
        if total > most:
            best, most = weight / total, total
    return best


def _body(pages: Sequence[_Page]) -> tuple[float, dict[int, float]]:
    """The size of running text in the file, and of each recognized page with enough words, because pictures differ in their scale."""
    every: Counter[float] = Counter()
    alone: dict[int, float] = {}
    rough = 0
    for page in pages:
        sizes: Counter[float] = Counter()
        for line in page.lines:
            sizes[round(line.size, 1)] += sum(len(w.text) for w in line.words)
        for grid in page.grids:
            for _, _, cell in grid.cells.values():
                for w in cell:
                    sizes[round(w.size, 1)] += len(w.text)
        every += sizes
        if any(x.rough for x in page.lines):
            rough += 1
            if sizes.total() > 400:
                alone[page.number] = _usual(sizes, 0.12)
    return _usual(every, 0.12 if 2 * rough > len(pages) else 0.04), alone


def _clusters(sizes: Iterable[float], loose: float) -> dict[float, int]:
    """Sizes from the largest down, those that differ little with one number."""
    found: dict[float, int] = {}
    level, start = 0, float("inf")
    for size in sorted(set(sizes), reverse=True):
        if size < start * (1 - loose):
            level, start = level + 1, size
        found[size] = level
    return found


def _headings(blocks: Sequence[Block], body: float, alone: dict[int, float]) -> None:
    """Give a level to every block that is clearly larger than the text, or bold and on its own."""
    def ratio(block: Block) -> float:
        return round(block.size / (alone.get(block.page) or body or 1.0), 2)

    def short(block: Block) -> bool:
        return len(block.lines) <= 3 and len(block.raw) < 200 and bool(_LETTER.search(block.raw)) and not block.guessed

    def stands_out(block: Block) -> bool:
        """The size of recognized letters is not exact, so letters that are only a little larger must also stand alone."""
        if not block.rough:
            return ratio(block) >= 1.15
        return ratio(block) >= 1.3 or ratio(block) >= 1.15 and len(block.lines) == 1 and block.lone and len(block.raw.split()) <= 8 and not _END.search(block.end.text)
    rough = any(b.rough for b in blocks)
    text = [b for b in blocks if b.form in ("paragraph", "list_item") and b.lines]
    large = [b for b in text if stands_out(b) and (b.form == "paragraph" or b.number is not None)]
    groups = _clusters((ratio(b) for b in large), 0.12 if rough else 0.04)
    brief, long = Counter(), Counter()
    for block in large:
        sentence = _END.search(block.end.text) and block.end.text[-1:] in ".۔" and len(block.raw) > 40
        (brief if short(block) and not sentence else long)[groups[ratio(block)]] += len(block.raw)
    chosen = [b for b in large if short(b) and brief[groups[ratio(b)]] >= long[groups[ratio(b)]]]
    letters = Counter()
    for block in text:
        for line in block.lines:
            letters[line.bold] += len(line.raw)
    small: list[Block] = []
    if letters[True] < 0.4 * letters.total():
        taken = {id(b) for b in chosen}
        for block, after in zip(blocks, [*blocks[1:], None]):
            if id(block) in taken or block.form != "paragraph" and block.number is None or not block.lines or not all(x.bold for x in block.lines) or len(block.lines) > 2 or not short(block) or len(block.raw) > 120:
                continue
            if after is None or block.end.text[-1:] in ".,:;،؛" or _NAMED.match(block.raw) or after.form != "table" and (not after.lines or all(x.bold for x in after.lines) and ratio(after) >= ratio(block) and after.form != "heading"):
                continue
            if block.form == "list_item" and after.form == "list_item":
                continue
            small.append(block)
    picked = {id(b) for b in chosen}
    levels = _clusters((ratio(b) for b in chosen), 0.12 if rough else 0.04)
    deepest = max(levels.values(), default=0)
    lower = _clusters((ratio(b) for b in small), 0.12 if rough else 0.04)
    for block in (*chosen, *small):
        block.level = levels[ratio(block)] if id(block) in picked else deepest + lower[ratio(block)]
        block.form = "heading"
        if block.whole:
            block.lines[0], block.whole = block.whole, None


def _notes(blocks: Sequence[Block], pages: dict[int, _Page], body: float, alone: dict[int, float]) -> None:
    """Small text with a mark at the end of a column is a footnote."""
    at = len(blocks) - 1
    while at >= 0:
        end, found = at, []
        while at >= 0 and blocks[at].page == blocks[end].page:
            block = blocks[at]
            if not block.lines or block.table or block.size > 0.93 * (alone.get(block.page) or body) or block.lines[0].top < 0.3 * pages[block.page].sheet.height:
                break
            found.append(block)
            at -= 1
            if block.first:
                break
        begun = False
        for block in reversed(found):
            line = block.lines[0]
            word = line.words[-1 if block.right else 0]
            mark = _NOTE.match(word.text) if len(line.words) > 1 and block.form == "paragraph" else None
            ruled = any(line.top - 3 * line.size < y < line.top + 0.3 * line.size for y, _, _ in pages[block.page].flat)
            small = id(word) in _raised(line) if word.base is None else word.size < 0.85 * line.size or line.base - word.base > 0.1 * line.size
            if mark and (begun or ruled or small or not word.text.isdigit()):
                begun = True
                block.attrs["note"] = word.text.strip("[]")
                block.lines[0] = Line([w for w in line.words if w is not word])
            if begun and block.form == "paragraph":
                block.form = "footnote"
        if at == end:
            at -= 1
        while at >= 0 and not blocks[at + 1].first and blocks[at].page == blocks[at + 1].page:
            at -= 1


def _goes_on(last: Block, block: Block) -> bool:
    """Whether a paragraph at the start of a page or column continues the one before."""
    if last.form not in ("paragraph", "list_item") or block.form != "paragraph" or last.right != block.right or last.lines[-1].bold != block.lines[0].bold or last.notes or block.notes:
        return False
    loose = 0.25 if last.rough else 0.08
    if abs(last.size - block.size) > loose * last.size or block.width > 1.2 * last.width or len(block.lines) > 1 and block.width < 0.8 * last.width:
        return False
    text, line = last.end.text, block.lines[0]
    if text.endswith(_HYPHENS) and (len(text) > 2 or last.end.glued):
        return True
    if _END.search(text) or _leads(last.lines[-1]):
        return False
    small = "".join(w.text for w in _opening(line, block.right)[:1])[:1].islower()
    return last.room <= _need(line, block.right) and not last.lone or small and last.room < 0.5 * last.width


def _same_columns(a: Block, b: Block) -> bool:
    if len(a.columns) != len(b.columns) or a.right != b.right or not a.lines or not b.lines:
        return False
    near = 2.5 * a.size
    return all(abs(x - y) <= near for x, y in zip(a.columns, b.columns))


def _shown(row: Sequence[tuple[int, int, list[Line]] | None]) -> list[str]:
    return [" ".join(x.raw for x in cell[2]) if cell else "" for cell in row]


def _join_table(last: Block, block: Block, left: Counter[str]) -> bool:
    """Rows on the next page belong to the table before if their columns stand at the same places. Its head is often repeated."""
    if not _same_columns(last, block) or block.title:
        return False
    heads = last.table[:last.headers]
    rows_ = block.table
    if heads and len(rows_) >= len(heads) and [_shown(r) for r in rows_[:len(heads)]] == [_shown(r) for r in heads]:
        rows_ = rows_[len(heads):]
        left["heads of tables repeated on the next page"] += 1
    else:
        def bold(row: Sequence[tuple[int, int, list[Line]] | None]) -> bool:
            said = [x.bold for cell in row if cell for x in cell[2]]
            return bool(said) and all(said)
        if bold(block.table[0]) and (heads or not bold(last.table[0])):
            return False
        if heads and not all(map(bold, heads)):
            last.notes.append(Note("the table seems to go on on the next page, but its head is not repeated there and does not stand out", Place(page=block.page, box=_around([w.place or w.box for x in block.lines for w in x.words]))))
    last.later.append((rows_, block.page))
    last.notes += block.notes
    return True


def _connected(blocks: Sequence[Block], left: Counter[str]) -> list[Block]:
    """Put together what a page or a column divided."""
    found: list[Block] = []
    for block in blocks:
        if block.first and found and not block.aside:
            last = next((b for b in reversed(found) if b.form != "footnote" and not b.aside), None)
            if last and last.pieces is None and block.pieces is None:
                page = last.later[-1][1] if last.later else last.more[-1][1] if last.more else last.page
                if block.form == last.form == "table" and page + 1 == block.page and _join_table(last, block, left):
                    continue
                if block.page - page in (0, 1) and block.lines and _goes_on(last, block):
                    last.more.append((block.lines, block.page))
                    last.room = block.room
                    continue
        found.append(block)
    return found


def _named(blocks: Sequence[Block]) -> list[Block]:
    """A line that begins with `Table 3` beside a table is its caption."""
    found: list[Block] = []
    for block in blocks:
        last = found[-1] if found else None
        if block.form == "paragraph" and len(block.raw) < 300 and _NAMED.match(block.raw if not block.right else " ".join(w.text for w in reversed(block.lines[0].words))):
            block.form = "caption"
        if block.form == "table" and not block.title and last and last.form == "caption" and last.page == block.page and block.lines and last.lines and 0 <= block.lines[0].top - last.lines[-1].bottom < 3 * last.size:
            block.title, block.title_page = last.lines, last.page
            block.notes = last.notes + block.notes
            found.pop()
        elif block.form == "caption" and last and last.form == "table" and not last.title and not last.later and last.page == block.page and block.lines[0].top - last.lines[-1].bottom < 2 * block.size:
            last.title, last.title_page = block.lines, block.page
            last.notes += block.notes
            continue
        found.append(block)
    return found


def _doubts(page: _Page) -> list[Note]:
    """Places of a recognized page whose text is not known, because the program guessed or took them for a picture."""
    photos = [x for x in page.sheet.photos if (x[2] - x[0]) * (x[3] - x[1]) >= LARGE * page.sheet.width * page.sheet.height]
    notes = [Note("the program that recognizes characters took this for a picture, so a text in it is missing", Place(page=page.number, box=_around([x]))) for x in photos]
    if not page.rough:
        return notes
    if page.untold:
        return [Note(UNTOLD, Place(page=page.number))] * all(n.detail != UNTOLD for n in page.notes) + notes
    found, group = [], []
    lines = [x for x in (*page.lines, *(Line(row) for grid in page.grids for _, _, cell in grid.cells.values() for row in rows(cell))) if x.rough]
    for line in [*sorted(lines, key=lambda x: x.top), None]:
        if line and median(w.confidence or 0 for w in line.words) < POOR:
            group.append(line)
        elif group:
            found.append(page.place(group))
            group = []
    if len(found) > 5:
        found = [Place(page=page.number, box=_around([x.box for x in found]))]
    notes[:0] = [Note("the words here were hardly recognized, so what they say is not known", place) for place in found]
    for grid in page.grids:
        if not any(w.confidence is not None for _, _, cell in grid.cells.values() for w in cell):
            continue
        names = {r: cell for (r, c), (_, wide, cell) in grid.cells.items() if (c + wide == len(grid.columns) - 1 if page.right else c == 0)}
        full = {r for (r, _), (_, _, cell) in grid.cells.items() if cell}
        missing = sum(r > 0 and r in full and not cell for r, cell in names.items())
        if missing:
            notes.append(Note(f"the first cell of {missing} row{'s' if missing > 1 else ''} of this table is empty, and the program that recognizes characters may have missed its words", Place(page=page.number, box=_around([grid.box]))))
    return notes


def arrange(scribe: Scribe, sheets: Sequence[Sheet], first: int = 1) -> list[Block]:
    """The blocks of all pages in the order of reading. What repeats on every page is counted and left out."""
    pages: list[_Page] = []
    for sheet in sheets:
        pages.append(_Page(sheet, sheet.number or (pages[-1].number + 1 if pages else first)))
    body, alone = _body(pages)
    again = _repeated(pages, body, alone)
    if again:
        scribe.leave(REPEATED, len(again))
        for page in pages:
            page.lines = [x for x in page.lines if id(x) not in again]
    scribe.leave("pictures without a description", sum(len(x.pictures) + len(x.photos) for x in sheets))
    blocks = [b for page in pages for b in page.blocks()]
    if not body:
        return blocks
    _notes(blocks, {p.number: p for p in reversed(pages)}, body, alone)
    _headings(blocks, body, alone)
    left: Counter[str] = Counter()
    blocks = _named(_connected(blocks, left))
    for kind_, count in left.items():
        scribe.leave(kind_, count)
    return blocks


def write(scribe: Scribe, blocks: Sequence[Block]) -> None:
    speaker = Speaker(scribe, blocks)
    lists: list[tuple[float, str, int | None, int, int]] = []  # of each open list: where it starts, its kind of mark, its last number, its group and its last entry
    named: dict[int, int] = {}  # lists that the file tells
    around: list[int] = []  # the entries around the next one
    for n, block in enumerate(blocks):
        for detail, place, reason in block.notes:
            scribe.problem(reason, detail, place)
        if not block.form:
            continue
        if block.form == "table":
            _write_table(scribe, speaker, block)
            lists = []
            continue
        if block.pieces is not None:
            pieces = block.pieces
        elif block.form == "code":
            pieces = speaker.code(block)
        else:
            pieces = speaker.say(block.lines, block.page, block.right, block.turned)
            for lines, page in block.more:
                pieces = speaker.say(lines, page, block.right, block.turned, pieces)
        if block.form == "heading":
            scribe.heading(block.level, pieces)
            lists = []
        elif block.form == "list_item" and block.nest:
            del around[block.nest[1] - 1:]
            group = named.get(block.nest[0]) or named.setdefault(block.nest[0], scribe.group())
            around.append(scribe.item(pieces, group=group, depth=len(around) + 1, number=block.number, within=around[-1] if around else None))
        elif block.form == "list_item" and block.mark:
            near = 0.8 * block.size
            while lists and lists[-1][0] > block.start + near:
                lists.pop()
            group = 0
            if lists and abs(lists[-1][0] - block.start) <= near:
                _, mark, number, group, _ = lists.pop()
                if mark != block.mark or block.number is not None and block.number <= (number or 0):
                    group = 0
            within = lists[-1][4] if lists else None
            group = group or scribe.group()
            at = scribe.item(pieces, group=group, depth=len(lists) + 1, number=block.number, within=within)
            lists.append((block.start, block.mark, block.number, group, at))
        else:
            scribe.add(block.form, pieces, **block.attrs)
            if block.form != "footnote" and lists and block.start <= lists[0][0] + 0.8 * block.size:
                lists = []


def _write_table(scribe: Scribe, speaker: Speaker, block: Block) -> None:
    def said(lines: list[Line], page: int) -> tuple[Piece, ...]:
        right = leans(lines, block.right)
        return tuple(speaker.say(lines, page, right, block.turned, guessed=right != block.right or block.around not in (None, right)))

    rows_ = [[None if cell is None else Cell(said(cell[2], page), cell[1], cell[0]) for cell in row] for table, page in [(block.table, block.page), *block.later] for row in table]
    title = speaker.say(block.title, block.title_page, leans(block.title, block.right), block.turned) if block.title else ()
    if any(cell and cell.pieces for row in rows_ for cell in row):
        scribe.table(rows_, headers=block.headers, caption=title)


def columns(words: Iterable[Word], right: bool) -> list[Line]:
    """The lines of one part of a text in the order of reading, although it can go on in the next column."""
    found = [Line(row) for row in rows(words)]
    if len(found) < 2:
        return found
    free = _free(found[0])
    for line in found[1:]:
        free = _shared(free, _free(line), 0.9 * WIDE * line.size)
    ends = [(a + b) / 2 for a, b in free if a > -_FAR and b < _FAR]
    if not ends or len(found) == 2 and any(_gaps(x) for x in found):
        return found
    parts: list[list[Line]] = [[] for _ in range(len(ends) + 1)]
    for line in found:
        sides: dict[int, list[Word]] = defaultdict(list)
        for word in line.words:
            sides[bisect_right(ends, (word.box[0] + word.box[2]) / 2)].append(word)
        for n, inner in sides.items():
            parts[n].append(Line(inner))
    return [x for part in (reversed(parts) if right else parts) for x in part]


CHECKS, mark, headers = _CHECKS, _Page._mark, _Page._heads


def compose(scribe: Scribe, sheets: Sequence[Sheet], first: int = 1) -> None:
    """Write the text of all pages. The number of the first page is `first`."""
    write(scribe, arrange(scribe, sheets, first))
