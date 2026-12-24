"""The numbers that Word shows in front of paragraphs. The file only stores rules, every number has to be counted."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import re

from .office import Node, on, whole

LEVELS = 9
_PLACE = re.compile(r"%([1-9])")
_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()
_ORDINALS = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}
_ALPHA = "\u0623\u0628\u062a\u062b\u062c\u062d\u062e\u062f\u0630\u0631\u0632\u0633\u0634\u0635\u0636\u0637\u0638\u0639\u063a\u0641\u0642\u0643\u0644\u0645\u0646\u0647\u0648\u064a"
_ABJAD = "\u0623\u0628\u062c\u062f\u0647\u0648\u0632\u062d\u0637\u064a\u0643\u0644\u0645\u0646\u0633\u0639\u0641\u0635\u0642\u0631\u0634\u062a\u062b\u062e\u0630\u0636\u0638\u063a"


def roman(number: int) -> str:
    result = ""
    for value, sign in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        times, number = divmod(number, value)
        result += sign * times
    return result


def letters(number: int, alphabet: str) -> str:
    """After the last letter of the alphabet Word doubles them: z, aa, bb. After 780 it starts again."""
    times, at = divmod((number - 1) % 780, len(alphabet))
    return alphabet[at] * (times + 1)


def _words(number: int) -> str:
    if number < 20:
        return _ONES[number]
    if number < 100:
        return _TENS[number // 10] + (f"-{_ONES[number % 10]}" if number % 10 else "")
    size, name = (100, "hundred") if number < 1000 else (1000, "thousand")
    return f"{_words(number // size)} {name}" + (f" {_words(number % size)}" if number % size else "")


def _ordinal(words: str) -> str:
    head, sep, last = words.rpartition("-") if "-" in words.rpartition(" ")[2] else words.rpartition(" ")
    return head + sep + (_ORDINALS.get(last) or (last[:-1] + "ieth" if last.endswith("y") else last + "th"))


def written(number: int, form: str) -> str | None:
    """A number in the form that a level of a list names. None if this form is not known here."""
    if form == "decimal":
        return str(number)
    if form == "decimalZero":
        return f"{number:02d}"
    if number <= 0 and form in ("upperRoman", "lowerRoman", "upperLetter", "lowerLetter", "arabicAlpha", "arabicAbjad"):
        return ""
    if form in ("upperRoman", "lowerRoman"):
        return roman(number) if form == "upperRoman" else roman(number).lower()
    if form in ("upperLetter", "lowerLetter"):
        return letters(number, "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if form == "upperLetter" else "abcdefghijklmnopqrstuvwxyz")
    if form == "arabicAlpha":
        return letters(number, _ALPHA)
    if form == "arabicAbjad":
        return letters(number, _ABJAD)
    if form == "ordinal":
        return f"{number}{'th' if number % 100 in (11, 12, 13) else {1: 'st', 2: 'nd', 3: 'rd'}.get(number % 10, 'th')}"
    if form in ("cardinalText", "ordinalText") and 0 <= number < 10_000:
        words = _words(number) if form == "cardinalText" else _ordinal(_words(number))
        return words[0].upper() + words[1:]
    return "" if form in ("none", "bullet") else None


@dataclass(frozen=True)
class Level:
    start: int = 1
    form: str = "decimal"
    text: str = ""
    restart: int | None = None  # the level whose use lets this one start again, counted from 1. 0 for never
    legal: bool = False  # all numbers as 1, 2, 3
    style: str = ""  # the paragraph style that uses this level
    unseen: bool = False
    picture: bool = False


@dataclass(frozen=True)
class Mark:
    """What stands in front of a paragraph."""

    key: str  # the list
    depth: int
    number: int | None  # None for a sign such as a bullet
    label: str | None  # as shown. None if the form of the numbers is not known
    fresh: bool  # the numbers start here
    form: str = ""
    doubt: bool = False  # a level with rules of its own was skipped before. Word counts such lists in ways that are not settled here

    @property
    def shown(self) -> bool:
        return self.label != ""


@dataclass
class _Count:
    """How far a list has counted. All numbers that belong to one list share it."""

    values: list[int]
    fresh: list[bool] = field(default_factory=lambda: [True] * LEVELS)  # the value was not used yet
    doubt: set[int] = field(default_factory=set)
    stale: set[int] = field(default_factory=set)  # levels that go on although a higher one was used since
    used: set[tuple[str, int]] = field(default_factory=set)  # numbers that already used their own first value


def _level(node: Node) -> Level:
    value = lambda name, default="": (x.attrs.get("w:val", default) if (x := node.first(name)) else default)  # noqa: E731
    restart = node.first("w:lvlRestart")
    hidden = node.first("w:rPr", "w:vanish")
    legal = node.first("w:isLgl")
    return Level(whole(value("w:start"), 0), value("w:numFmt", "decimal"), value("w:lvlText"), whole(restart.attrs.get("w:val"), 0, 0, LEVELS) if restart else None, bool(legal and on(legal.attrs.get("w:val"), True)),
                 value("w:pStyle"), bool(hidden and on(hidden.attrs.get("w:val"), True)), node.first("w:lvlPicBulletId") is not None)


class Numbering:
    """The lists of one document. `styled` names the list behind each style of a list."""

    def __init__(self, root: Node | None, styled: Mapping[str, str]):
        self.styled = styled
        self.shapes: dict[str, dict[int, Level]] = {}
        self.links: dict[str, str] = {}
        self.uses: dict[str, tuple[str, dict[int, Level], dict[int, int]]] = {}  # number: its list, its own levels and its own first values
        self.counts: dict[tuple[str, str], _Count] = {}
        for node in root.nodes if root else ():
            ident = node.attrs.get("w:abstractNumId", "")
            if node.tag == "w:abstractNum":
                self.shapes[ident] = {whole(x.attrs.get("w:ilvl"), -1): _level(x) for x in node.all("w:lvl")}
                if link := node.first("w:numStyleLink"):
                    self.links[ident] = link.attrs.get("w:val", "")
            elif node.tag == "w:num" and (shape := node.first("w:abstractNumId")):
                levels, starts = {}, {}
                for change in node.all("w:lvlOverride"):
                    depth = whole(change.attrs.get("w:ilvl"), -1)
                    first, own = change.first("w:startOverride"), change.first("w:lvl")
                    if own is not None:
                        levels[depth] = _level(own)
                    if first is not None:  # If both are there, Word takes the first value from the level and only starts again because of the other.
                        starts[depth] = levels[depth].start if own is not None else whole(first.attrs.get("w:val"), 0)
                self.uses[node.attrs.get("w:numId", "")] = shape.attrs.get("w:val", ""), levels, starts

    def _shape(self, num: str) -> str | None:
        """The list that a number stands for. A list can be the one of a style, which names another number."""
        seen = set()
        while num in self.uses and num not in seen:
            seen.add(num)
            shape = self.uses[num][0]
            if shape not in self.links:
                return shape if shape in self.shapes else None
            num = self.styled.get(self.links[shape], "")
        return None

    def level(self, num: str, depth: int) -> Level | None:
        shape = self._shape(num)
        return None if shape is None else self.uses[num][1].get(depth) or self.shapes[shape].get(depth)

    def depth(self, num: str, style: str) -> int | None:
        """The level that names this paragraph style as its own."""
        shape = self._shape(num)
        return None if shape is None else next((n for n in range(LEVELS) if (x := self.level(num, n)) and x.style == style), None)

    def count(self, num: str, depth: int, story: str = "") -> Mark | None:
        """The next number of a list. None if the file does not define it, then Word shows nothing. The text, the notes and the text boxes count for themselves."""
        shape, level = self._shape(num), self.level(num, depth)
        if shape is None or level is None or not 0 <= depth < LEVELS:
            return None
        levels, (own, starts) = self.shapes[shape], self.uses[num][1:]
        first = lambda n: levels[n].start if n in levels else 1  # noqa: E731
        count = self.counts.setdefault((story, shape), _Count([first(n) for n in range(LEVELS)]))
        fresh = count.fresh[depth]
        if depth in starts and (num, depth) not in count.used:  # The first use of a number starts its list again, and only the first.
            count.values[depth], fresh = starts[depth], True
            count.used.update((num, n) for n in range(LEVELS))
        elif not fresh:
            count.values[depth] += 1
        count.fresh[depth] = False
        shown = list(count.values)
        skipped = [n for n in range(depth) if count.fresh[n]]
        for upper in skipped:  # A level that was skipped counts as used once.
            count.fresh[upper] = False
            shown[upper] = count.values[upper] = starts[upper] if upper in starts and (num, upper) in count.used else first(upper)
            if upper in own and upper not in starts:
                count.values[upper] = own[upper].start
            if upper in levels and levels[upper].restart == 0:
                count.values[upper] -= 1
                count.doubt.add(upper)
        doubt = bool(count.doubt & set(range(depth + 1)) or count.stale & set(range(depth)) or any(n in own or n in starts for n in skipped))
        count.stale.discard(depth)
        for lower in range(depth + 1, LEVELS):
            limit = levels[lower].restart if lower in levels and levels[lower].restart is not None else lower
            if depth < min(limit, lower):
                count.values[lower] = starts[lower] if lower in starts else own[lower].start if lower in own else first(lower)
                count.fresh[lower] = True
            else:
                count.stale.add(lower)
        if level.form == "bullet" or level.picture:
            return Mark(f"{story} {shape}", depth, None, None if level.picture or level.text.strip() else "", fresh, level.form)
        return Mark(f"{story} {shape}", depth, shown[depth], "" if level.unseen else self._label(num, level, shown), fresh, level.form, doubt)

    def _label(self, num: str, level: Level, values: list[int]) -> str | None:
        parts, at = [], 0
        for found in _PLACE.finditer(level.text):
            depth = int(found[1]) - 1
            of = self.level(num, depth)
            said = "" if of is None else written(values[depth], "decimal" if level.legal and of.form not in ("none", "bullet", "decimalZero") else of.form)
            if said is None:
                return None
            parts += [level.text[at:found.start()], said]
            at = found.end()
        return "".join([*parts, level.text[at:]]).strip()
