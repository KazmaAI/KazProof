"""From the runs of letters on a PDF page to its words. One word can be drawn in many parts, and one part can hold many words."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from math import cos, radians, sin
import re
from statistics import median
from typing import Any
import unicodedata

from .direction import RIGHT
from .layout import Word
from .pdf_content import Area, Drawn, Run

GAP = 0.13  # between two words without a blank, in heights of the letters
TOLD_GAP = 0.2  # the same in a line whose other blanks are drawn
ANGLES = 12  # directions of text on one page
MARKS = 5000  # drawn apart from their letters on one page
_ACCENTS = dict(zip("`´ˆ˜¯˘˙¨˚˝ˇ¸˛", "\u0300\u0301\u0302\u0303\u0304\u0306\u0307\u0308\u030a\u030b\u030c\u0327\u0328"))
_COUNTED = re.compile(r"\d[\d.,:/\-]*\d")


@dataclass(slots=True)
class Level:
    """The words of one page that run in one direction. The page is turned so that they are level."""

    angle: int
    left: float = 0.0  # what was added so that the turned page begins at zero
    top: float = 0.0
    width: float = 0.0
    height: float = 0.0
    words: list[Word] = field(default_factory=list)
    marks: list[Any] = field(default_factory=list)  # which part of the structure each word belongs to

    def turn(self, box: Area) -> Area:
        """A box of the page that a reader sees, on the turned page."""
        a, b, c, d = around(box, -self.angle)
        return a + self.left, b + self.top, c + self.left, d + self.top


def seen(x: float, y: float, angle: int) -> tuple[float, float]:
    """A place of the turned page on the page that a reader sees."""
    if not angle:
        return x, y
    c, s = cos(radians(angle)), sin(radians(angle))
    return x * c - y * s, x * s + y * c


def around(box: Area, angle: int) -> Area:
    if not angle:
        return box
    corners = [seen(x, y, angle) for x in (box[0], box[2]) for y in (box[1], box[3])]
    return min(x for x, _ in corners), min(y for _, y in corners), max(x for x, _ in corners), max(y for _, y in corners)


def _visible(drawn: Drawn) -> list[Run]:
    """Letters in the colour of the paper are only seen on something that was painted before."""
    kept = []
    for run in drawn.runs:
        if run.white >= 0:
            x, y = seen((run.start + run.end) / 2, run.base - 0.3 * run.size, run.angle)
            if not any(a <= x <= c and b <= y <= d for a, b, c, d in drawn.paints[:run.white]):
                drawn.left["words in the colour of the paper"] += run.text != " "
                continue
        kept.append(run)
    return kept


_ENDED = re.compile(r"[.,:;!?،؛؟…]?[)\]]\w|»[A-Za-z0-9]|\S*[A-Za-z0-9.!?]«$")  # `10).` and `«Yes»` in a line to the left, whose signs nobody would draw together otherwise


def blind(drawn: Drawn) -> bool:
    """Whether one command draws letters of both directions. Then its program put whole lines in order before, and what it drew in one go says nothing about their order."""
    ways: dict[int, int] = defaultdict(int)
    for run in drawn.runs:
        if _ENDED.match(run.text):
            return True
        if RIGHT.search(run.text):
            ways[run.go] |= 1
        if not run.whole and any(x.isalnum() and not RIGHT.match(x) for x in run.text):
            ways[run.go] |= 2
    return 3 in ways.values()


def words(drawn: Drawn, width: float, height: float) -> list[Level]:
    """The direction with the most letters comes first."""
    angles: dict[int, list[Run]] = defaultdict(list)
    for run in _visible(drawn):
        angles[run.angle].append(run)
    found = []
    for angle in sorted(angles, key=lambda a: -sum(len(r.text) for r in angles[a])):
        if len(found) == ANGLES:
            drawn.faults.append(f"its text runs in more than {ANGLES} directions, and the others were not read")
            break
        level = Level(angle, width=width, height=height)
        if angle:
            a, b, c, d = around((0.0, 0.0, width, height), -angle)
            level.left, level.top, level.width, level.height = -a, -b, c - a, d - b
        _Joiner(level).join(angles[angle])
        if level.words:
            found.append(level)
    return found


class _Joiner:
    def __init__(self, level: Level):
        self.level = level
        self.order: dict[int, int] = {}

    def join(self, runs: list[Run]) -> None:
        runs = self._marked(runs)
        self.order = {id(run): n for n, run in enumerate(runs)}
        lines = sorted(runs, key=lambda r: r.base)
        at = 0
        above: list[Word] = []
        while at < len(lines):
            stop, near = at + 1, lines[at].base + 0.12 * lines[at].size
            while stop < len(lines) and lines[stop].base <= near:
                stop += 1
            count = len(self.level.words)
            self._line(sorted(lines[at:stop], key=lambda r: r.start))
            line = self.level.words[count:]
            self._touch(above, line)
            above, at = line, stop

    @staticmethod
    def _marked(runs: list[Run]) -> list[Run]:
        """Some programs draw a word and then its marks above it. Each mark goes to the letter below it."""
        marks = [r for r in runs if len(r.text) < 4 and not r.text.isascii() and all(map(unicodedata.combining, r.text))]
        if not marks:
            return runs
        near: dict[tuple[int, int], list[Run]] = defaultdict(list)
        for run in runs:
            if run.signs and run.end - run.start < 2000 and run.text != " " and not all(map(unicodedata.combining, run.text)):
                for x in range(int(run.start // 32), int(run.end // 32) + 1):
                    near[int(run.base // 16), x].append(run)
        hosts: dict[int, tuple[Run, list[Run]]] = {}
        gone = set()
        for mark in marks[:MARKS]:
            row, x = int(mark.base // 16), int(mark.start // 32)
            found = [r for y in (row - 1, row, row + 1) for r in near.get((y, x), ())[:MARKS // 10] if r.start - 0.02 * r.size <= mark.start < r.end and abs(r.base - mark.base) < 0.7 * r.size]
            if found:
                host = min(found, key=lambda r: abs(r.base - mark.base))
                hosts.setdefault(id(host), (host, []))[1].append(mark)
                gone.add(id(mark))
        for host, over in hosts.values():
            letters, wide = host.font.letters, host.font.wide
            total = sum(wide[x] for x in host.signs) or 1.0
            at, text, over = host.start, [], sorted(over, key=lambda r: r.start)
            leftward = RIGHT.search(host.text)
            for n, sign in enumerate(host.signs, 1):
                at += wide[sign] / total * (host.end - host.start)
                said = letters[ord(sign)]
                while over and (over[0].start < at - 0.02 * host.size or n == len(host.signs)):
                    mark = over.pop(0).text
                    said = mark + said if leftward else said + mark
                text.append(said)
            host.text = "".join(text)
        return [r for r in runs if id(r) not in gone]

    @staticmethod
    def _touch(above: list[Word], line: list[Word]) -> None:
        """Raised and lowered signs stand on a line of their own, but nothing is between them and their word."""
        if not above or not line or line[0].base - above[0].base > 0.8 * max(above[0].size, line[0].size):
            return
        both = sorted(above + line, key=lambda w: w.box[0])
        for a, b in zip(both, both[1:]):
            size, moved = max(a.size, b.size), abs(a.base - b.base)
            near = 0 < moved < (0.5 if min(a.size, b.size) < 0.85 * size else 0.35) * size  # Farther away, it is only another line that ends or begins there.
            if near and not b.glued and -0.2 * size < b.box[0] - a.box[2] < 0.8 * GAP * size:
                b.glued = True

    @staticmethod
    def _least(line: Sequence[Run], size: float) -> float:
        """The smallest gap between two words. Letters that were set apart to look nice are no words."""
        told = any(r.before or r.after or r.text == " " for r in line)
        least = (TOLD_GAP if told else GAP) * size
        gaps = [b.start - a.end for a, b in zip(line, line[1:]) if not (a.after or b.before)]
        if len(gaps) < 4 or sum(len(r.text) == 1 for r in line) < 0.8 * len(line) or sum(g > least for g in gaps) < 0.6 * len(gaps):
            return least
        return max(least, 1.6 * median(gaps))

    def _line(self, line: list[Run]) -> None:
        size = max(r.size for r in line)
        least, order = self._least(line, size), self.order
        logical = any(RIGHT.search(a.text) and RIGHT.search(b.text) and order[id(b)] < order[id(a)] for a, b in zip(line, line[1:]))  # The words were drawn as they are read.
        parts: list[Run] = []
        blank: Run | None = None
        tied, glued = 0, False
        for run in line:
            if run.text == " ":
                blank = run
                continue
            last = parts[-1] if parts else None
            if last:
                gap = run.start - last.end
                if run.text == last.text and gap < 0 and run.start - last.start < 0.12 * run.size and -gap > 0.6 * (run.end - run.start):
                    last.white = -2  # It was drawn twice to look bold.
                    continue
                apart = blank is not None or last.after or run.before or gap > least
                if apart or run.font.code != last.font.code or run.mark != last.mark or run.unseen != last.unseen or run.whole or last.whole or abs(run.size - last.size) > 0.1 * size or gap < -0.6 * size:
                    self._put(parts, tied, glued)
                    parts, tied, glued = [], 0, not apart
                    if apart:
                        tied = self._tied(last, blank, run, logical)
            parts.append(run)
            blank = None
        self._put(parts, tied, glued)

    def _tied(self, last: Run, blank: Run | None, run: Run, logical: bool) -> int:
        """How the blank between two words was drawn, as `Word.tied` tells it."""
        before, after = last.after or blank is not None and blank.go == last.go, run.before or blank is not None and blank.go == run.go
        if before and after:
            return 3 if last.go == run.go else 0
        if before or after or blank is not None:
            return 1 if before else 2 if after else 4
        if logical and not RIGHT.search(last.text) and not RIGHT.search(run.text):
            return 4 if self.order[id(run)] < self.order[id(last)] else 3
        return 0

    def _put(self, parts: list[Run], tied: int, glued: bool) -> None:
        if not parts:
            return
        drawn: list[str] = []
        go = -1
        leftward = any(RIGHT.search(r.text) for r in parts)
        said = [r.text for r in parts]
        for n, text in enumerate(said[:-1]):  # Accents that were drawn over the next letter.
            if text in _ACCENTS and parts[n].end - parts[n + 1].start > 0.5 * (parts[n].end - parts[n].start) > 0:
                said[n], said[n + 1] = "", unicodedata.normalize("NFC", said[n + 1][:1] + _ACCENTS[text]) + said[n + 1][1:]
        if leftward:  # A mark is read behind its letter, so it stands before it from the left.
            for n in range(1, len(parts)):
                if said[n] and all(unicodedata.combining(x) for x in said[n]) and parts[n].start < parts[n - 1].end:
                    said[n - 1], said[n] = said[n], said[n - 1]
        for run, text in zip(parts, said):
            if text:
                if run.go == go:
                    drawn[-1] += text
                else:
                    drawn.append(text)
                go = run.go
        if not leftward:
            drawn = [x if x.isascii() else unicodedata.normalize("NFC", x) for x in drawn]
        text = "".join(drawn)
        if not text:
            return
        if leftward:
            text = _COUNTED.sub(lambda m: m[0][::-1], text[::-1])
        level, large = self.level, max(parts, key=lambda r: r.end - r.start)
        whole = parts[0].whole
        box = (min(r.start for r in parts), min(r.base - r.font.above * r.size for r in parts), max(r.end for r in parts), max(r.base - r.font.below * r.size for r in parts))
        place = None
        if level.angle or parts[0].more:
            place = around(box, level.angle)
            for run in parts[0].more or ():
                other = around((run.start, run.base - run.font.above * run.size, run.end, run.base - run.font.below * run.size), run.angle)
                place = min(place[0], other[0]), min(place[1], other[1]), max(place[2], other[2]), max(place[3], other[3])
            box = box[0] + level.left, box[1] + level.top, box[2] + level.left, box[3] + level.top
        bold = 2 * sum(r.end - r.start for r in parts if r.font.bold or r.white == -2) > sum(r.end - r.start for r in parts)
        if whole:
            text = parts[0].text
        level.words.append(Word(text, box, large.size, 0 if parts[0].unseen else None, parts[0].font.code, bold, glued, large.base + level.top, () if whole else tuple(drawn), tied, place))
        level.marks.append(parts[0].mark)
