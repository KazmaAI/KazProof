"""Compare a page with its version in another language: figures, duties, denials, conditions, names, code, links and grammar.

Sentences are aligned first, also if one became two or their order changed. Rules then look for what a careful reader of
both languages would notice. They cannot tell whether a sentence is well written, and they say what they could not check.
"""
from __future__ import annotations

from bisect import bisect_left
from calendar import monthrange
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from difflib import SequenceMatcher
from functools import cached_property, lru_cache
from math import ceil, floor, log
import re
import unicodedata

from ..extract.languages import GENERIC, NAMES, Language, folded, key, language, vocabulary
from ..extract.quantities import _comparator as comparator
from ..extract.quantities import UNITS, Fact, Rhythm, convert, counted, facts, named, numerals, opposed, pace, rhythms, same_clock, told_rate, told_side
from ..extract.regions import Document
from ..extract.statements import analyse, sentences
from ..extract.text import blanked, spots, squash
from .matching import _TOKEN as WORD
from .matching import measure
from .published import SEVERE, Compared, Point, Unit, duty, gravity, lost_points, quote, tidy, written
from .values import show

VERSION = "4"
KINDS = ("page", "draft", "missing", "section", "untranslated", "added", "value", "meaning", "scope", "term", "label", "code", "placeholder", "plural", "agreement", "order", "notice",
         "direction", "language", "title", "description", "image", "link", "stale", "twice")  # differences that a project can declare as intended
MERGED = ((1, 1), (1, 2), (2, 1), (2, 2))  # how many sentences can stand for how many
WEAK = 0.25  # share of passages matched by nothing but their place, above which the comparison proves too little
NAMED = 5  # passages that a report names one by one
NEAR = 400  # signs beside a value in which its clause is looked for
WORDS = 5  # words on each side from which on a pair without common ones is a question
MERGE = {2: 0.0, 3: 0.05, 4: 0.6}  # what it costs, so that single pairs are preferred
NEUTRAL = 0.3  # what two sentences without any known word have in common
ALIKE = 0.36  # what two sentences need in common beyond their place
LENGTH = 0.22  # how much another length counts against merged passages
BARE = 0.1  # what a section with text and one without have in common apart from their headings
LIKELY = 0.25  # what sections need in common if nothing fits them better
BETWEEN = 0.2  # what they need if everything around them belongs together
SAME = 0.45  # what they need in common without their figures, or if they stand elsewhere in the same section
MOVED = 0.6  # what they need in another section
PAIRS, BESIDE = 10_000, 10  # pairs of names that are all compared, and how many places apart the names of a pair can stand if there are more
BAND = 12  # how far the place of a sentence in its section can shift, beyond the difference in length
_MARKS = "\u200b\u200c\u200d\u200e\u200f\u061c\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"
_NUMBER = re.compile(r"\d+(?:[.,:/-]\d+)*")
_CODE = re.compile(r"(?<![\w\ufffc-])--?[a-z][\w-]*|(?<![\w/.])(?:[\w-]+/)*[\w-]+\.(?:json|toml|ya?ml|md|txt|csv|pdf|xlsx?|py|js|ts|sh|exe|zip|log|ini|cfg|conf|env|html?|xml|sql)\b"
                   r"|\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b|\$\{?[A-Za-z_]\w*\}?|\{\{?\s*[\w.]+\s*\}?\}|%\(\w+\)[sd]|(?<!\w)%[sd]\b|https?://[^\s<>()\"'\u060c]+[\w/]|[\w.+-]+@[\w-]+\.[\w.-]*\w")
_STRESSED = re.compile(r"\*\*(?P<a>[^*\n]{1,80}?)\*\*|__(?P<b>[^_\n]{1,80}?)__|<(?P<tag>strong|b|kbd|button)\b[^>]*>(?P<c>[^<]{1,80})</(?P=tag)>|\"(?P<d>[^\"\n]{1,60})\"|\u201c(?P<e>[^\u201d\n]{1,60})\u201d|\u00ab(?P<f>[^\u00bb\n]{1,60})\u00bb")
_COMMENT = {"python": r"#.*", "py": r"#.*", "bash": r"(?<!\S)#.*", "sh": r"(?<!\S)#.*", "shell": r"(?<!\S)#.*", "console": r"(?<!\S)#.*", "yaml": r"(?<!\S)#.*", "yml": r"(?<!\S)#.*", "toml": r"(?<!\S)#.*", "ini": r"^\s*[;#].*",
            "ruby": r"#.*", "sql": r"--.*", "json": r"//.*", "html": r"<!--.*?-->", "xml": r"<!--.*?-->", "": r"(?<!\S)(?:#|//).*"}
_SLASHES = r"(?<!:)//.*|/\*.*?\*/"
_STRING = re.compile(r"\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'")
_GENERAL = frozenset({"user", "customer"})  # words that often stand for the same reader


# A page in one language ------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Reference:
    """A link or a picture."""

    start: int
    line: int
    text: str
    target: str


@dataclass
class Version:
    """What the comparison needs of a page. `marked` holds stressed or quoted words by the place of their passage."""

    tag: str
    units: list[Unit]
    links: list[Reference] = field(default_factory=list)
    pictures: list[Reference] = field(default_factory=list)
    settings: dict[str, tuple[str, int]] = field(default_factory=dict)
    marked: dict[int, tuple[str, ...]] = field(default_factory=dict)
    raw: dict[int, dict[str, str]] = field(default_factory=dict)  # code with characters that nobody sees, by place and what readers see


@dataclass(frozen=True)
class Labels:
    """Texts of the program that both versions mention, by key."""

    original: Mapping[str, str] = field(default_factory=dict)
    version: Mapping[str, str] = field(default_factory=dict)

    @cached_property
    def named(self) -> dict[str, list[str]]:
        found = defaultdict(list)
        for name, text in self.original.items():
            found[tidy(text).rstrip(":.\u2026").casefold()].append(name)
        return found


@dataclass
class Context:
    """`find` names the terms of the project in a text, `avoided` the words that it does not want. `same` tells whether two links lead to the same place."""

    find: Callable[[str, str], list[tuple[int, int, str, str]]] = lambda text, tag: []
    avoided: Callable[[str, str], list[tuple[int, int, str, str]]] = lambda text, tag: []
    preferred: Mapping[str, str] = field(default_factory=dict)  # term to its name in the language of the version
    scoped: frozenset[str] = frozenset()  # terms that say for whom a passage applies
    genders: tuple[tuple[str, str], ...] = ()  # names in the language of the version with their gender
    labels: Labels = field(default_factory=Labels)
    target: Callable[[str, bool], tuple[str, bool]] = lambda href, version: (href, False)  # where a link leads, and whether to a page in the original language that has a version


def read_version(document: Document, tag: str, variables: Mapping[str, str] | None = None, units: list[Unit] | None = None) -> Version:
    """`units` replaces the passages of the page, for example with those that readers of a rendered page see."""
    text = document.text
    found = Version(tag, written(document, variables or {}) if units is None else units)
    inside = lambda b: units is None or any(u.start <= b.start < u.end for u in units)  # noqa: E731
    for block in document.blocks:
        if block.status != "parsed":
            continue
        line = text.line_of(block.start)
        if unseen := {squash(code): code for a, b in block.codes if _visible(code := block.text[a:b]) != code}:
            found.raw[block.start] = unseen
        if block.form == "link" and block.attrs.get("href") and inside(block):
            found.links.append(Reference(block.start, line, block.text, block.attrs["href"]))
        elif block.form == "alt" and (units is None or units and units[0].start <= block.start <= units[-1].end):
            found.pictures.append(Reference(block.start, line, squash(block.text), block.attrs.get("src", "")))
        elif block.form in ("title", "description", "metadata") and isinstance(block.text, str) and block.text.strip():
            found.settings.setdefault(str(block.attrs.get("key") or block.attrs.get("name") or block.form), (squash(block.text), line))
    for unit in found.units:
        if unit.form != "code" and (marked := tuple(squash(next(x for k, x in m.groupdict().items() if k != "tag" and x)) for m in _STRESSED.finditer(text.text, unit.start, max(unit.end, unit.start)))):
            found.marked[unit.start] = marked
    return found


# What a text says -----------------------------------------------------------------------------------------------

def _visible(text: str) -> str:
    return text.translate(dict.fromkeys(map(ord, _MARKS)))


def _western(text: str) -> str:
    return "".join(str(unicodedata.digit(c)) if not c.isascii() and c.isdecimal() else c for c in text)


def _idioms(text: str, pack: Language) -> list[tuple[int, int, str]]:
    """Several words that stand for one, with their place."""
    plain, places = folded(text)
    found: list[tuple[int, int, str]] = []
    for name, pattern in _phrases(pack.tag):
        for match in pattern.finditer(plain):
            start, end = places[match.start()], places[match.end() - 1] + 1
            if not any(a < end and start < b for a, b, _ in found):
                found.append((start, end, name))
    return sorted(found)


def _dial(fact: Fact) -> str:
    """A time as a clock face shows it. `1:15` can leave out that it is in the afternoon."""
    return f"{int(str(fact.value)[:2]) % 12}{str(fact.value)[2:]}" if fact.kind == "clock" else ""


class Sense:
    """Everything in a text that another language has to say as well. `known` words have a counterpart in the other vocabulary."""

    def __init__(self, text: str, tag: str, other: str, codes: Iterable[str] = (), terms: Iterable[str] = ()):
        self.text, self.tag, self.other, self.terms = text, tag, other, frozenset(terms)
        pack, far = language(tag), language(other)
        self.codes = list(dict.fromkeys(codes))
        plain = _visible(text)
        for code in sorted(self.codes, key=len, reverse=True):
            plain = blanked(plain, _visible(code), " ")
        self.loose = [m[0] for m in _CODE.finditer(plain)]  # code that nobody marked
        self.plain = _CODE.sub(" ", plain)
        self.known: list[frozenset[str]] = []
        self.timed: list[frozenset[str]] = []  # the same for words that are compared as times
        self.names: set[str] = set()
        self.unknown = 0
        both = None if pack is far else vocabulary(tag if tag.partition("-")[0] != "en" else other)
        latin = re.search(pack.letters, "a") is None and pack is not GENERIC
        self.ideas: list[tuple[str, frozenset[str]]] = []  # every word, also those that carry little meaning
        idioms = _idioms(self.plain, pack)
        times = [(x.start, x.end) for x in (*self.rhythms, *named(self.plain, tag))]  # These are compared like figures.
        for start, stop, names in idioms:
            for name in names.split():
                stems = frozenset(language("en").stem(x) for x in name.split("/"))
                self.ideas.append((squash(self.plain[start:stop]), stems))
                if (shared := stems if both is None else stems & both) and not any(a <= start < b for a, b in times):
                    self.known.append(shared)
                elif shared:
                    self.timed.append(shared)
        for found in WORD.finditer(self.plain):
            word, low = found[0], key(found[0])
            if any(c.isdigit() for c in word) or any(a <= found.start() < b for a, b, _ in idioms):
                continue
            if word.isascii() and (latin or word[:1].isupper() and found.start() and not re.search(r"[.!?:]\s*$|^\W*$", self.plain[:found.start()]) or len(word) > 1 and any(c.isupper() for c in word[1:])):
                self.names.add(low)
                if latin:
                    continue
            senses = pack.senses(word) if pack.meanings else frozenset({pack.stem(word)}) if pack is not GENERIC else frozenset()
            shared = senses if both is None else senses & both
            self.ideas.append((word, senses))  # as it is written, because messages quote it
            if any(a <= found.start() < b for a, b in times):
                if shared:
                    self.timed.append(shared)
                continue
            if low in pack.stop or low in pack.filler or pack.word(pack.numbers, word) is not None or pack.word(pack.units, word) is not None and not shared:
                continue
            if shared:
                self.known.append(shared)
            else:
                self.unknown += 1
        self.facts = facts(self.plain, tag)
        taken = [(f.start, f.end) for f in self.facts]
        digits = _western(self.plain)
        self.numbers = Counter(m[0] for m in _NUMBER.finditer(digits) if len(digits) == len(self.plain) and not any(a < m.end() and m.start() < b for a, b in taken))
        self.length = sum(not c.isspace() for c in self.plain)

    @cached_property
    def values(self) -> Counter[str]:
        """Figures without their unit, only to find the counterpart of a sentence."""
        return Counter(_dial(f) or str(f.base) for f in self.facts) + self.numbers

    @cached_property
    def times(self) -> frozenset[object]:
        """Rhythms, weekdays and months."""
        return frozenset(x.pace for x in self.rhythms if not x.stated) | frozenset(x.name for x in named(self.plain, self.tag))

    @cached_property
    def days(self) -> frozenset[object]:
        """Weekdays and months."""
        return frozenset(x.name for x in named(self.plain, self.tag))

    @cached_property
    def rhythms(self) -> tuple[Rhythm, ...]:
        return rhythms(self.plain, self.tag)

    @cached_property
    def digits(self) -> Counter[str]:
        """The same without knowing any unit."""
        return Counter(str(f.value) for f in self.facts) + self.numbers


def _joined(parts: Sequence[Sense]) -> Sense:
    """Several sentences read as one."""
    if len(parts) == 1:
        return parts[0]
    whole = Sense.__new__(Sense)
    whole.text = " ".join(p.text for p in parts)
    whole.plain = "\n".join(p.plain for p in parts)
    whole.tag, whole.other = parts[0].tag, parts[0].other
    whole.terms = frozenset().union(*(p.terms for p in parts))
    whole.codes, whole.loose = [c for p in parts for c in p.codes], [c for p in parts for c in p.loose]
    whole.known, whole.ideas = [w for p in parts for w in p.known], [w for p in parts for w in p.ideas]
    whole.timed = [w for p in parts for w in p.timed]
    whole.names = set().union(*(p.names for p in parts))
    whole.unknown, whole.length = sum(p.unknown for p in parts), sum(p.length for p in parts)
    whole.numbers = sum((p.numbers for p in parts), Counter())
    whole.facts, at = [], 0
    for part in parts:
        whole.facts += [replace(f, start=f.start + at, end=f.end + at) for f in part.facts]
        at += len(part.plain) + 1
    return whole


@lru_cache(maxsize=1)
def _contraries() -> dict[str, str]:
    english = language("en")
    return {english.stem(a): english.stem(b) for a, b in english.contraries.items()}


class Scale:
    """How much two texts have in common. Words that stand everywhere on a page count less."""

    def __init__(self, senses: Iterable[Sense], blind: bool = False, usual: float = 0.0):
        self.blind, self.usual = blind, usual  # no vocabulary, and how much longer the version is then as a rule
        seen = Counter(x for s in senses for x in set().union(*s.known, frozenset()))
        self.weights = {w: 1 / (1 + log(n)) for w, n in seen.items()}

    def _words(self, left: Sense, right: Sense) -> tuple[float, float]:
        shared = total = 0.0
        for one, other in ((left, right), (right, left)):
            pool = Counter(x for w in other.known for x in w)
            for senses in one.known:
                weight = max(self.weights.get(x, 1.0) for x in senses)
                total += weight
                if hit := min((x for x in senses if pool[x] > 0), default=None):
                    shared += weight
                    pool[hit] -= 1
        return shared, total

    def alike(self, left: Sense, right: Sense, figures: bool = True) -> float:
        """From 0 to 1. A text without any common ground is neither similar nor different."""
        if left.text and left.text == right.text:
            return 1.0
        shared, total = self._words(left, right)
        amounts = [(left.digits, right.digits, 1.5)] if figures else []
        if figures and sum((left.values & right.values).values()) >= sum((left.digits & right.digits).values()):
            amounts = [(left.values, right.values, 1.5)]  # A day is 24 hours. But `sixteen` can stand without its years.
        for mine, theirs, weight in (*amounts, (Counter(left.codes + left.loose), Counter(right.codes + right.loose), 2.0), (Counter(left.names), Counter(right.names), 1.5), (Counter(left.terms), Counter(right.terms), 1.5)):
            if mine or theirs:
                if mine == Counter(left.names) and weight == 1.5 and not theirs:
                    continue  # A capital letter alone makes no name.
                shared += 2 * weight * sum((mine & theirs).values())
                total += weight * (sum(mine.values()) + sum(theirs.values()))
        same = 2 * len(left.times & right.times) if figures else 0  # Another day speaks against a pair no more than another word does.
        shared, total = shared + same, total + same
        doubt = 1 + min(1.5, 0.15 * (left.unknown + right.unknown))
        return (shared + 0.6 * doubt) / (total + 2 * doubt)

    def gain(self, left: Sense, right: Sense, parts: int = 2) -> float:
        ratio = abs(log((right.length + 6) / (left.length + 6)) - self.usual)
        if self.blind:  # Only figures, code and the length tell something.
            return (self.alike(left, right) - NEUTRAL + 0.1 - 0.3 * max(0.0, ratio - 0.2)) * parts / 2 - MERGE[parts]
        apart = LENGTH * max(0.0, ratio - 0.35) if parts > 2 else 0.0  # A sentence that is merged by mistake makes one side too long.
        return (self.alike(left, right) - ALIKE - apart) * parts / 2 - MERGE[parts]


# Alignment ------------------------------------------------------------------------------------------------------

@dataclass
class Piece:
    """One sentence, example or heading."""

    unit: int
    text: str
    sense: Sense
    start: int = 0  # in the passage
    foreign: bool = False  # still in the language of the original


@dataclass
class Group:
    left: list[Piece]
    right: list[Piece]
    moved: bool = False
    weak: bool = False  # nothing but the place says that they belong together


def _pieces(version: Version, other: str, context: Context, units: Iterable[int]) -> list[Piece]:
    found = []
    pack = language(version.tag)
    for index in units:
        unit = version.units[index]
        guarded = sorted((a, b, n) for n, c in enumerate(unit.codes) for a, b in spots(unit.text, c))
        for start, end in sentences(unit.text, pack, [(a, b) for a, b, _ in guarded]) or [(0, len(unit.text))]:
            text = unit.text[start:end]
            here = {n for a, b, n in guarded[bisect_left(guarded, (start,)):bisect_left(guarded, (end,))] if b <= end}
            codes = [version.raw.get(unit.start, {}).get(c, c) for c in (unit.codes[n] for n in sorted(here))]
            found.append(Piece(index, text, Sense(text, version.tag, other, codes, [t for _, _, t, _ in context.find(text, version.tag)]), start))
    return found


def _path(rows: int, columns: int, score: Callable[[int, int, int, int], float], steps: Sequence[tuple[int, int]], band: float) -> list[tuple[int, int, int, int]]:
    """Best way through both lists. What stays out belongs to nothing.

    Two parts only belong together near the diagonal, at most `band` away from it. The table holds nothing else, or a page with thousands of sentences would need more memory than there is."""
    slope = columns / rows if rows else 0
    first = [max(0, ceil(i * slope - band)) for i in range(rows + 1)]
    last = [min(columns, floor(i * slope + band)) for i in range(rows + 1)]
    best: list[list[float]] = []
    back: list[list[tuple[int, int]]] = []

    def near(i: int, j: int) -> tuple[int, int]:
        """The place in the table that is as good as this one, because nothing between them belongs together."""
        while j < first[i]:
            i -= 1
        return i, min(j, last[i])

    def value(i: int, j: int) -> float:
        i, j = near(i, j)
        return best[i][j - first[i]]
    for i in range(rows + 1):
        best.append([])
        back.append([])
        for j in range(first[i], last[i] + 1):
            top, way = -1.0, (0, 0)
            for a, b in ((1, 0), (0, 1)):
                if i >= a and j >= b and (kept := value(i - a, j - b)) > top:
                    top, way = kept, (a, b)
            for a, b in steps:
                if i >= a and j >= b:
                    gain = score(i - a, a, j - b, b)
                    if gain > 0 and value(i - a, j - b) + gain > top + 1e-9:
                        top, way = value(i - a, j - b) + gain, (a, b)
            best[i].append(max(top, 0.0))
            back[i].append(way)
    found, (i, j) = [], near(rows, columns)
    while i or j:
        a, b = back[i][j - first[i]]
        if a and b:
            found.append((i - a, a, j - b, b))
        i, j = near(i - a, j - b)
    return found[::-1]


def _few(left: Piece, right: Piece, blind: bool) -> bool:
    """Whether there are not enough known words to tell two sentences apart. Then only their place and length tell."""
    few = blind and not right.foreign or min(len(left.sense.known), len(right.sense.known)) < 3
    return few and abs(log((right.sense.length + 6) / (left.sense.length + 6))) < 1.1


def _between(left: list[Piece], right: list[Piece], groups: Iterable[Group], fits: Callable[[Piece, Piece], bool]) -> Iterable[tuple[Piece, Piece]]:
    """Sentences at the same place between two pairs, if as many stand there on both sides."""
    where = [{id(p): n for n, p in enumerate(side)} for side in (left, right)]
    fixed = sorted((where[0][id(p)], where[1][id(q)]) for g in groups for p in g.left for q in g.right if id(p) in where[0] and id(q) in where[1])
    taken = {id(p) for g in groups for p in (*g.left, *g.right)}
    i = j = 0
    for a, b in [*fixed, (len(left), len(right))]:
        if a >= i and b >= j:
            gaps = [p for p in left[i:a] if id(p) not in taken], [q for q in right[j:b] if id(q) not in taken]
            if len(gaps[0]) == len(gaps[1]):
                yield from ((p, q) for p, q in zip(*gaps) if fits(p, q))
        i, j = max(i, a + 1), max(j, b + 1)


def _match(left: list[Piece], right: list[Piece], scale: Scale, version: tuple[Version, Version]) -> list[Group]:
    """Groups of sentences of one section that say the same."""
    if not left or not right:
        return []
    shape = lambda x, side: "code" if (form := version[side].units[x.unit].form) == "code" else "label" if form == "label" else "text"  # noqa: E731
    kinds = [[shape(x, side) for x in pieces] for side, pieces in enumerate((left, right))]
    cache: dict[tuple[int, int, int, int], float] = {}

    def score(i: int, a: int, j: int, b: int) -> float:
        name = (i, a, j, b)
        if name not in cache:
            forms = {*kinds[0][i:i + a], *kinds[1][j:j + b]}
            if len(forms) > 1 or forms == {"code"} and a + b > 2:
                return 0.0  # Examples are never merged.
            if forms == {"code"}:
                cache[name] = 0.1 + SequenceMatcher(None, left[i].text.split(), right[j].text.split(), autojunk=False).ratio()
            else:
                value = scale.gain(_joined([x.sense for x in left[i:i + a]]), _joined([x.sense for x in right[j:j + b]]), a + b)
                same = a == b == 1 and version[0].units[left[i].unit].form == version[1].units[right[j].unit].form
                cache[name] = value + (0.03 if same else 0.0)
        return cache[name]
    if len(left) == len(right) and all(score(n, 1, n, 1) > 0.25 for n in range(len(left))):
        return [Group([a], [b]) for a, b in zip(left, right)]  # The usual case needs no search.
    steps = _path(len(left), len(right), score, MERGED, BAND + abs(len(left) - len(right)))
    found = [Group(left[i:i + a], right[j:j + b]) for i, a, j, b in steps]
    same = {id(p): kind for side, pieces in enumerate((left, right)) for p, kind in zip(pieces, kinds[side])}
    if GENERIC not in (language(version[0].tag), language(version[1].tag)):
        found += [Group([p], [q], weak=same[id(p)] != "code" and scale.alike(p.sense, q.sense) < NEUTRAL + 0.01) for p, q in _between(left, right, found, lambda p, q: same[id(p)] == same[id(q)] and scale.alike(p.sense, q.sense) >= BETWEEN)]
    return found


def _sections(units: Sequence[Unit]) -> list[tuple[int | None, list[int]]]:
    """Each heading with the passages up to the next one. Tables are compared by their cells."""
    found: list[tuple[int | None, list[int]]] = [(None, [])]
    for index, unit in enumerate(units):
        if unit.form == "heading":
            found.append((index, []))
        elif not unit.attrs.get("table"):
            found[-1][1].append(index)
    return found if found[0][1] or len(found) == 1 else found[1:]


def _content(one: Sense) -> list[tuple[str, frozenset[str]]]:
    """Words that carry meaning, with what they stand for."""
    pack = language(one.tag)
    return [(w, x) for w, x in one.ideas if x != {""} and (" " in w or key(w) not in pack.stop and key(w) not in pack.filler and all(pack.word(t, w) is None for t in (pack.numbers, pack.units, pack.ordinals, pack.months)))]


def _apart(left: Sense, right: Sense) -> bool:
    """Whether two texts surely speak of different things. Another word proves little, because a vocabulary does not know every meaning. Figures of other kinds do."""
    pools = [frozenset().union(*x.known, *x.timed, frozenset()) for x in (left, right)]
    if pools[0] & pools[1] or left.values & right.values or left.times & right.times:
        return False
    kinds = [{*(measure(f) for f in x.facts), *(["time"] if x.times else [])} for x in (left, right)]
    return all(kinds) and not kinds[0] & kinds[1] or all(len(x.known) > 3 and 2 * x.unknown <= len(x.known) for x in (left, right))


def _long(left: Sense, right: Sense) -> bool:
    return abs(log((right.length + 6) / (left.length + 6))) < 1.1


def _room(piece: Sense, before: Sense, other: Sense) -> tuple[float, float]:
    """How much of a sentence can stand on the other side beside what stands for its neighbour already: the share of its words that is found there, and how many words are left over for each of its own."""
    if piece.values - (other.values - before.values) or set(piece.codes) - set(other.codes):
        return 0.0, 0.0
    pool, words = frozenset().union(*(x for _, x in before.ideas), frozenset()), _content(piece)
    every, there = list({x or w: (w, x) for w, x in _content(other)}.values()), frozenset().union(*(y for _, y in other.ideas), frozenset())
    free = [x for _, x in every if not x & pool]
    clauses = [len(re.findall(r"[,;:\u060c\u061b]\s", x.plain)) for x in (other, before)]
    known = 1.0 if clauses[0] > clauses[1] else 0.5  # A known word says something else, as far as the vocabulary goes. But another part of the sentence says something.
    spare = sum(known if x else 1.0 for x in free) - sum(known if x else 1.0 for _, x in _content(before) if not x & there)
    return sum(bool(x & frozenset().union(*free, frozenset())) for _, x in words) / max(1, len(words)), max(0, spare) / max(1, len(words))


# Pairs of sentences ---------------------------------------------------------------------------------------------

def _equal(a: Fact, b: Fact) -> bool:
    if a.kind == b.kind == "number" and a.unit and b.unit:
        if (value := convert(a.value, a.unit, b.unit)) is not None:
            return value == b.value and (a.high is None or b.high is None or convert(a.high, a.unit, b.unit) == b.high)
        return a.family.startswith("count:") and b.family.startswith("count:") and a.value == b.value
    if a.kind == b.kind == "clock":
        return same_clock(a, b)
    if "clock" in (a.kind, b.kind):  # `At nine` and `9 am`
        time, count = (a, b) if a.kind == "clock" else (b, a)
        return count.kind == "number" and count.unit is None and count.high is None and str(time.value)[3:] == "00" and count.value <= 24 and int(count.value) % 12 == int(str(time.value)[:2]) % 12
    return a.value == b.value and a.high == b.high


_LOWER, _UPPER = ("le", "lt"), ("ge", "gt")


_FLIPPED = {"gt": "le", "ge": "lt", "lt": "ge", "le": "gt"}
_CLAUSE = r"[.:;,\n\u060c\u061b](?!\d)"


def _turned(fact: Fact, sense: Sense) -> bool:
    """`Not more than five` is a bound and no denial. `Children under five are not seen` is both."""
    pack = language(sense.tag)
    before = re.sub(pack.neutral, " ", folded(re.split(r"[.:;,\n\u060c\u061b]", sense.plain[:fact.start])[-1])[0])
    if fact.operator not in ("gt", "lt") or not (denials := list(re.finditer(pack.negation, before))):
        return False
    if any(m.end() > denials[-1].start() for p, _ in pack.bounds if (m := re.search(rf"(?<!\w)(?:{p})\s*$", before)) and re.search(pack.negation, m[0])):
        return False  # The bound was read together with its denial.
    if re.search(rf"(?<!\w)(?:{pack.whose})(?!\w)", before[denials[-1].end():]):
        return False
    group = re.search(rf"(?<!\w)(?:[وف]?(?:{pack.aside}))\s*$", before)
    return group is None or not re.search(r"\w+\s+\w", before[denials[-1].end():group.start()])  # It has to stand right before such a word.


def _sign(fact: Fact, sense: Sense) -> str:
    """The bound of a value, also if its words stand behind the counted noun."""
    pack = language(sense.tag)
    if fact.operator == "le" and fact.side[1] == "before" and re.search(rf"(?<!\w)(?:{pack.sooner[1]}|(?:{pack.sooner[0]})(?<!before))\s+$", folded(sense.plain[:fact.start])[0]):
        return "ge"  # Whoever can come until two hours before has to come at least two hours before.
    if fact.operator != "eq":
        return fact.operator
    after = folded(re.split(r"[.;\n\u061b]|\d", sense.plain[fact.end:fact.end + 40])[0])[0]
    return next((op for phrase, op in pack.comparators if phrase in pack.postfix and re.match(rf"\s*(?:\S+\s+){{0,2}}{re.escape(phrase)}(?!\w)", after)), "eq")


def _refused(fact: Fact, sense: Sense, whole: bool = True) -> bool:
    """Whether the clause of a value denies or forbids something, before the value or anywhere."""
    pack = language(sense.tag)
    clause = re.split(_CLAUSE, sense.plain[max(0, fact.start - NEAR):fact.start])[-1] + (" 0 " + re.split(_CLAUSE, sense.plain[fact.end:fact.end + NEAR])[0] if whole else "")
    plain = folded(clause)[0]
    return any(re.match(pack.denying, w) for w in WORD.findall(clause)) or any(re.search(p, plain) for p, name in pack.modality if name == "must_not") or re.search(pack.negation, plain) is not None


def _bound_of(fact: Fact, sense: Sense) -> tuple[bool, bool, bool] | None:
    """Whether the words of a value reach upwards, whether something denies them, and whether that denial surely belongs to them. `No more than five` reaches upwards and is denied."""
    if (sign := _sign(fact, sense)) not in _FLIPPED:
        return None
    pack, before = language(sense.tag), folded(sense.plain[max(0, fact.start - NEAR):fact.start])[0]
    alone = any(op == sign and re.search(rf"(?<!\w){re.escape(phrase)}\s*$", before) and not re.search(pack.negation, phrase) for phrase, op in pack.comparators)
    if sign in ("ge", "le") and fact.operator == sign and not alone and _refused(fact, sense, whole=False):
        return sign == "le", True, True
    return sign in _UPPER, (sign in ("gt", "lt") or sign == "le" and fact.family in _SPANS) and _refused(fact, sense), False  # `You cannot cancel within five days` leaves the days before them.


def _against(a: Fact, left: Sense, b: Fact, right: Sense) -> bool:
    """Whether two bounds of one value say the opposite.

    `Files over 10 MB cannot be sent` and `send files up to 10 MB` are one rule. If only one side denies something, nobody can tell from the bound alone, unless the denial belongs to it."""
    one, two = _bound_of(a, left), _bound_of(b, right)
    if one is None or two is None:
        return False
    if one[1] == two[1]:
        return one[0] != two[0]
    denied, plain = (one, two) if one[1] else (two, one)
    return denied[2] and denied[0] == plain[0]


def _beside(one: Sense, two: Sense) -> list[bool]:
    """What denials say that only the first text has beside a bound. True if both have the same bound, so it changes the meaning. False if the other text has the opposite bound instead."""
    mine = [(f, x) for f in one.facts if (x := _bound_of(f, one)) and x[1] and not x[2]]
    theirs = [(f, x) for f in two.facts if (x := _bound_of(f, two)) and not x[1]] if mine else []
    return [x[0] == y[0] for a, x in mine for b, y in theirs if _equal(a, b)]


def _tell(fact: Fact) -> str:
    return "unlimited" if fact.kind == "unlimited" else (show(fact.value, fact.unit) if fact.high is None else f"{show(fact.value)} to {show(fact.high, fact.unit)}") + told_rate(fact)


@dataclass
class Gap:
    """A figure or a piece of code that only one side has. It can turn up in another sentence."""

    point: Point
    lost: str = ""
    extra: str = ""


def _single(fact: Fact, other: Sense) -> bool:
    """Whether the other text says `a day` for one day or for 24 hours."""
    if fact.kind != "number" or fact.unit is None:
        return False
    pack = language(other.tag)
    units = {str(u) for w in WORD.findall(other.plain) if (u := pack.word(pack.units, w))}
    return any(convert(fact.value, fact.unit, u) == 1 for u in units)


@dataclass(frozen=True)
class Spoken:
    """A number that a text writes with words and that is no measure, such as `three people`, `the first` or `at nine`. Each one can stand for one number of the other text."""

    value: Decimal
    text: str
    noun: str = ""  # what it counts
    clock: str = ""  # the time, if the words around it say that it is one
    sure: bool = False  # `One`, `second` and other ordinals are often no numbers
    rank: bool = False  # an ordinal
    fact: Fact | None = None  # the amount with its bound, if it counts something


def _spoken(sense: Sense) -> list[Spoken]:
    pack, plain = language(sense.tag), sense.plain
    for fact in sense.facts:
        plain = plain[:fact.start] + " " * (fact.end - fact.start) + plain[fact.end:]
    found, taken = [], []
    denial = lambda w: re.fullmatch(pack.negation, key(w)) is not None  # noqa: E731  In Arabic `I am not` looks like `for six`.
    for noun, fact in counted(plain, sense.tag):
        if not re.search(r"\d", text := plain[fact.start:fact.end]) and not denial(text) and not (pack.article and key(text).startswith(key(pack.article)) and pack.word(pack.scales, text)):  # `In the hundred` is a share.
            before = WORD.findall(plain[:fact.start])[-1:]  # `Twelfth` is written as `second ten` in some languages.
            found.append(Spoken(fact.value, squash(text), noun, sure=(fact.value > 2 or squash(text) == noun) and not any(pack.word(pack.ordinals, w) for w in before), fact=replace(fact, operator=comparator(sense.plain, fact, pack))))
            taken.append((fact.start, fact.end))
    for word in WORD.finditer(plain):
        if denial(word[0]) or any(a < word.end() and word.start() < b for a, b in taken):
            continue
        if pack.article and key(word[0]).startswith(key(pack.article)) and pack.word(pack.scales, word[0]):
            taken.append(word.span())
            continue
        value = (rank := pack.word(pack.ordinals, word[0])) or pack.behind.get(key(word[0]))
        if value is None and not (values := numerals(word[0], sense.tag)):
            continue
        hour = int(str(value or min(values)))
        half = next((h for h, pattern in (("am", pack.morning), ("pm", pack.evening)) if re.match(rf"\s+(?:{pattern})(?!\w)", folded(plain[word.end():word.end() + 30])[0])), "") if hour <= 12 else ""
        found.append(Spoken(Decimal(hour), word[0], clock=f"{hour % 12 + 12 * (half == 'pm'):02}:00" if half else "", sure=bool(half), rank=bool(rank)))
    known = {x.value for x in found}
    return found + [Spoken(Decimal(n), str(n)) for n in sorted(numerals(plain, sense.tag)) if n not in known and not taken and not any(denial(w) for w in WORD.findall(plain))]


def _digits_of(sense: Sense, fact: Fact) -> str:
    return next(iter(_NUMBER.findall(_western(sense.plain)[fact.start:fact.end])), "")


def _pairs_of(sense: Sense) -> int:
    """How many words can mean two of something."""
    return sum(re.fullmatch(language(sense.tag).dual, key(w)) is not None for w in WORD.findall(sense.plain))


def _zones(sense: Sense) -> set[tuple[str, str]]:
    """Time zones that a text names. A place can be written in many ways, a zone cannot."""
    found = set()
    for hit in re.finditer(language(sense.tag).zone, sense.plain):
        groups = hit.groupdict()
        name = groups.get("zone") or groups.get("code")
        found.add(("zone", name if name in ("CET", "CEST", "EST", "EDT", "CST", "CDT", "PST", "PDT", "BST", "AST") else "UTC") if name else ("place", groups["place"]))
    return found


def _nonstop(sense: Sense) -> list[tuple[int, int]]:
    """Where a text says that something goes on at every hour."""
    plain, places = folded(_western(sense.plain))
    return [(places[m.start()], places[m.end() - 1] + 1) for m in re.finditer(language(sense.tag).nonstop, plain)]


def _readings(fact: Fact) -> frozenset[str]:
    """Every day that a date can mean. `03/04/2026` is in March or in April."""
    year, _, rest = str(fact.value).partition("-")
    return frozenset((str(fact.value), f"{year}-{rest[3:]}-{rest[:2]}")) if fact.kind == "date" and fact.ambiguous else frozenset((str(fact.value),))


def _within_month(day: Fact, month: Fact, other: Sense, words: list[Spoken]) -> bool:
    """Whether `the end of January` or `the first of October` is this day."""
    if (day.kind, month.kind) != ("date", "period") or str(day.value)[:7] != str(month.value):
        return False
    pack, number = language(other.tag), int(str(day.value)[8:])
    before = folded(other.plain[:month.start])[0]
    if number == monthrange(*map(int, str(month.value).split("-")))[1] and re.search(rf"(?<!\w)(?:{pack.ending})\s+$", before):
        return True
    hit = next((x for x in words if x.value == number), None)
    if hit is not None:
        words.remove(hit)
    return hit is not None or number == 1 and re.search(rf"(?<!\w)(?:{pack.opening})\s+$", before) is not None


def _as_word(fact: Fact, word: Spoken, other: Sense) -> bool:
    """Whether a word can stand for this value."""
    if fact.kind == "clock":
        return str(fact.value).endswith(":00") and word.value <= 24 and int(word.value) % 12 == int(str(fact.value)[:2]) % 12 and word.clock in ("", str(fact.value))
    if fact.kind != "number" or fact.high is not None or fact.value != word.value:
        return False
    if fact.unit is None or fact.family.startswith("count:") or not word.noun:
        return True
    pack = language(other.tag)  # `The last six months`, where the number can stand behind its noun.
    return any(pack.word(pack.units, w) == fact.unit for w in WORD.findall(other.plain))


def _alike(a: Fact, one: Sense, b: Fact, two: Sense) -> bool:
    """`48.000` and `48,000` can be the same figure, because languages swap both marks. A name such as `4K` is the same if it looks the same."""
    sides = [_western(s.plain)[f.start:f.end] for f, s in ((a, one), (b, two))]
    if all(len(_western(s.plain)) == len(s.plain) for s in (one, two)):
        digits = [re.sub(r"[.,\u066b\u066c\u060c'\u00a0]", "", x) for x in sides]
        if digits[0] == digits[1] and any(re.search(r"\d[.,\u066b\u066c\u060c]\d{3}(?!\d)", x) for x in sides):
            return True
    return bool(names := _tokens(one, a) & _tokens(two, b)) and any(re.search(r"[^\W\d_]", n) for n in names)


def _tokens(sense: Sense, fact: Fact) -> set[str]:
    return {m[0] for m in re.finditer(r"\w+", sense.plain) if m.start() < fact.end and fact.start < m.end()}


def _implied(fact: Fact, words: str, other: Sense) -> bool:
    """Whether the other text can say this without any number."""
    if re.fullmatch(r"\d+(?:st|nd|rd|th)", words.strip(), re.I) or _single(fact, other):
        return True
    if fact.kind != "number":
        return False
    pack = language(other.tag)
    if fact.value == 0 and any(re.search(rf"(?<!\w)(?:{p})(?!\w)", folded(other.plain)[0]) for p, name in pack.denials if name in ("without", "lack", "none")):
        return True
    return fact.value == 1 and (fact.unit is None or fact.family.startswith("count:") or any(pack.word(pack.units, w) == fact.unit for w in WORD.findall(other.plain)))


def _nouns(sense: Sense) -> dict[int, frozenset[str]]:
    """What each number of a text counts, by its place, in words that both languages share."""
    pack = language(sense.tag)
    found = {f.start: pack.senses(noun) for noun, f in counted(sense.plain, sense.tag)}
    return {f.start: found.get(f.start, frozenset()) | ({language("en").stem(f.unit)} if f.unit and f.family.startswith("count:") else frozenset()) for f in sense.facts} | found


def _recurring(left: Sense, right: Sense, mine: list[Fact], theirs: list[Fact]) -> list[tuple[str, str]]:
    """What happens at another pace. Amounts that belong to a pace, such as seven days for `weekly`, are taken off the lists."""
    one, two = ({x.pace: x for x in sense.rhythms} for sense in (left, right))
    both = one.keys() & two.keys()
    pairs = [(one[p], two[p]) for p in one if p in both]
    apart = [(a, b) for a, b in zip([x for p, x in one.items() if p not in both], [x for p, x in two.items() if p not in both]) if not (a.stated and b.stated)]
    for rest, side in ((mine, 0), (theirs, 1)):
        settled = {x[side].stated.start for x in pairs + apart if x[side].stated}
        rest[:] = [f for f in rest if f.start not in settled]
    return [(str(a), str(b)) for a, b in apart]


def _timed(sense: Sense, unit: str) -> bool:
    """Whether a text names this unit of time in any way."""
    pack = language(sense.tag)
    return any(unit in (pack.word(pack.units, w), pack.word(pack.moments, w), pack.word(pack.recurring, w)) for w in WORD.findall(sense.plain)) or any(f.unit == unit or unit in f.per for f in sense.facts)


@dataclass
class Figures:
    """What two texts say in numbers. `doubts` names what could not be compared, `days` a date with its two readings, `zones` two time zones."""

    wrong: list[tuple[str, str]]  # pairs that differ
    alone: list[tuple[str, str, str]]  # values without a counterpart as name, value and side
    doubts: list[str]
    days: list[tuple[str, str, str]] = field(default_factory=list)
    zones: tuple[str, str] | None = None
    alike: int = 0  # how many of the pairs that differ are two values of the same kind


_SPANS = ("duration", "calendar")
_BOUNDS = {"le": "at most", "lt": "less than", "ge": "at least", "gt": "more than"}


def _figures(left: Sense, right: Sense) -> Figures:
    """Each number, also a word, stands for one number of the other text only."""
    texts, words = (left, right), [_spoken(left), _spoken(right)]
    rest = [list(left.facts), list(right.facts)]
    always = [_nonstop(x) for x in texts]
    if all(always):  # `24/7` and `around the clock`
        rest = [[f for f in x if not any(a <= f.start < b for a, b in y)] for x, y in zip(rest, always)]
    found = Figures(_recurring(left, right, *rest), [], [])
    zones = [_zones(x) for x in texts]
    if all(zones) and {k for x in zones for k, _ in x} != {"place"} and zones[0] != zones[1]:
        clocks = [[f for f in x if f.kind == "clock"] for x in rest]
        said = [[w for w in x if w.clock] for x in words]
        if all(a or b for a, b in zip(clocks, said)):
            found.zones = tuple(" ".join(sorted(n for _, n in x)) for x in zones)
            rest = [[f for f in x if f.kind != "clock"] for x in rest]
            words = [[] if n else x for x, n in zip(words, clocks[::-1])]  # Hours that nobody could read as times stand among them.
    mine, theirs = rest
    nouns = [_nouns(x) for x in texts]
    used: list[list[Fact]] = [[], []]

    def take(a: Fact, b: Fact) -> None:
        """Both are the same value. Their bounds and what they are for can still differ."""
        for side, fact in enumerate((a, b)):
            rest[side].remove(fact)
            used[side].append(fact)
        signs = _sign(a, left), _sign(b, right)
        if _against(a, left, b, right):
            found.wrong.append((f"{_BOUNDS[signs[0]]} {_tell(a)}", f"{_BOUNDS[signs[1]]} {_tell(b)}"))
        elif opposed(a, b):
            found.wrong.append((told_side(a, _tell(a)), told_side(b, _tell(b))))
        elif pace(a, b) == "other":
            found.wrong.append((_tell(a), _tell(b)))
    def bounded(a: Fact | None, b: Fact | None) -> None:
        """The same amount, of which at least one side writes the number as a word."""
        if a is not None and b is not None and _against(a, left, b, right):
            found.wrong.append((f"{_BOUNDS[_sign(a, left)]} {_tell(a)}", f"{_BOUNDS[_sign(b, right)]} {_tell(b)}"))
    for a in list(mine):
        if a.kind == "date" or any(b.kind == "date" for b in theirs):
            if (b := next((x for x in theirs if x.kind == "date" and a.kind == "date" and _readings(a) & _readings(x)), None)) is not None:
                take(a, b)
                if a.ambiguous != b.ambiguous and len(both := _readings(a) | _readings(b)) > 1:
                    sense, day = (left, a) if a.ambiguous else (right, b)
                    found.days.append((quote(sense.plain[day.start:day.end]), *sorted(both)))
            elif (b := next((x for x in theirs if _within_month(a, x, right, words[1]) or _within_month(x, a, left, words[0])), None)) is not None:
                take(a, b)
    for a in list(mine):
        if same := [x for x in theirs if _equal(a, x)]:
            b = min(same, key=lambda x: (pace(a, x) == "other", opposed(a, x), not nouns[0].get(a.start, frozenset()) & nouns[1].get(x.start, frozenset())))
            take(a, b)
    twos, loose = [_pairs_of(x) for x in texts], [Counter(x.numbers) for x in texts]
    for side in (0, 1):
        for fact in list(rest[side]):
            other = 1 - side
            hit = next((w for w in sorted(words[other], key=lambda w: w.clock != str(fact.value)) if _as_word(fact, w, texts[other])), None)
            ends = [n for n in (fact.value, fact.high) if fact.kind == "number" and fact.high is not None]
            there = [next((x for x in (*words[other], *rest[other]) if x.value == n), None) for n in ends]
            if hit is not None:
                words[other].remove(hit)
                bounded(*((hit.fact, fact) if side else (fact, hit.fact)))
            elif fact.kind == "number" and fact.high is None and loose[other][plain := _digits_of(texts[side], fact)] > 0:
                loose[other][plain] -= 1  # `Room 8` names a room. Only one of both texts can look like that.
            elif fact.kind == "number" and fact.value == 2 and twos[other] and (fact.unit is None or fact.family.startswith("count:") or _timed(texts[other], fact.unit)):
                twos[other] -= 1
            elif any(there):
                for x in filter(None, there):
                    (words if isinstance(x, Spoken) else rest)[other].remove(x)
                if None in there:
                    found.doubts += [f"“{_tell(fact)}”", f"“{next(x.text if isinstance(x, Spoken) else _tell(x) for x in there if x)}”"]
            else:
                continue
            rest[side].remove(fact)
    for word in list(words[0]):
        if (same := next((w for w in words[1] if w.value == word.value and (not w.clock or not word.clock or w.clock == word.clock)), None)) is not None:
            words[0].remove(word)
            words[1].remove(same)
            bounded(word.fact, same.fact)
    kind = lambda f: "money" if f.unit == "price" or f.family == "money" else "number" if (name := measure(f)).startswith("count:") else name  # noqa: E731  `Free` and `half the price` are prices.
    near = lambda a, b: (not nouns[0].get(a.start, frozenset()) & nouns[1].get(b.start, frozenset()), a.family != b.family, bool(a.unit) != bool(b.unit))  # noqa: E731
    apart = lambda a, b: a.family.startswith("count:") and b.family.startswith("count:") and a.unit and b.unit and a.unit != b.unit  # noqa: E731  A file is no row.
    for _, _, a, b in sorted(((near(a, b), n * len(theirs) + m, a, b) for n, a in enumerate(mine) for m, b in enumerate(theirs) if kind(a) == kind(b) and not apart(a, b)), key=lambda x: x[:2]):
        if a in mine and b in theirs:
            mine.remove(a)
            theirs.remove(b)
            if not _alike(a, left, b, right):
                found.wrong.append((_tell(a), _tell(b)))
                found.alike += 1
    loose = [loose[0] - loose[1], loose[1] - loose[0]]
    bare: dict[tuple[str, str, str], str] = {}  # what can be the same thing without the same unit. `Under 6` is an age as well as `under 6 years`
    for side, (sense, other) in enumerate((texts, texts[::-1])):
        digits = Counter(_NUMBER.findall(_western(other.plain)))
        for fact in rest[side]:
            text = sense.plain[fact.start:fact.end]
            spelled = not re.search(r"\d", text)
            if fact.unit == "price" and any(language(sense.tag).senses(w) & s for w in WORD.findall(text) for _, s in other.ideas):
                continue
            if spelled and fact.kind == "number" and (fact.value == 2 and fact.unit in UNITS or fact.unit == "price"):
                found.doubts.append(f"“{squash(text)}”")
                continue
            if spelled and (fact.unit is None or fact.kind == "number" and fact.value <= 2) or fact.kind == "unlimited" and spelled:
                continue  # `one of them` or `twice` can be said without a number.
            if re.match(r"-?[dD]\b", sense.plain[fact.end:]):
                continue  # `3D` has its own word in many languages.
            if digits[str(fact.value)] or any(_equal(fact, x) for x in used[1 - side]) or _implied(fact, text, other):
                continue  # What a text says twice, the other one can say once.
            found.alone.append((_tell(fact), str(fact.base), "right" if side else "left"))
            if fact.kind in ("date", "period") or fact.kind == "number" and (fact.unit is None or fact.family in _SPANS):
                bare[found.alone[-1]] = "number" if fact.kind == "number" else "date"
        for text, count in loose[side].items():
            for _ in range(count):
                hit = next((w for w in words[1 - side] if text.isdigit() and w.value == int(text)), None)
                if hit is not None:
                    words[1 - side].remove(hit)
                elif not any(text.replace(",", "") == str(f.value) for f in other.facts):
                    found.alone.append((text, text, "right" if side else "left"))
                    bare[found.alone[-1]] = "number"
    for name in ("weekday", "month"):
        one, two = (list(dict.fromkeys(x.name for x in named(s.plain, s.tag) if x.kind == name)) for s in texts)
        lost, new = [x for x in one if x not in two], [x for x in two if x not in one]
        found.wrong += zip(lost, new)
        if one and two:  # A day that only one side names at all can be said in another way.
            found.alone += [(x, x, side) for side, more in (("left", lost[len(new):]), ("right", new[len(lost):])) for x in more]
    pairs = {"left": [x for x in found.alone if x[2] == "left"], "right": [x for x in found.alone if x[2] == "right"]}
    while pairs["left"] and pairs["right"]:
        a, b = pairs["left"].pop(0), pairs["right"].pop(0)
        found.alike += a in bare and bare[a] == bare.get(b)
        found.wrong.append((a[0], b[0]))
    found.alone = pairs["left"] + pairs["right"]
    _words_left(found, words)
    return found


def _words_left(found: Figures, words: list[list[Spoken]]) -> None:
    """Numbers in words that nothing stands for. Two that surely count or time something differ. Everything else is a question."""
    sure = [[w for w in x if w.sure] for x in words]
    told = lambda w: w.clock or str(w.value)  # noqa: E731
    while sure[0] and sure[1] and bool(sure[0][0].clock) == bool(sure[1][0].clock):
        a, b = sure[0].pop(0), sure[1].pop(0)
        words[0].remove(a)
        words[1].remove(b)
        found.wrong.append((told(a), told(b)))
    for side, name in enumerate(("left", "right")):
        for value in [x for x in found.alone if x[2] != name]:
            hits = [w for w in words[side] if w.sure] or [w for w in words[side] if w.value > 2]
            if hits:  # A number is left on both sides.
                words[side].remove(hits[0])
                found.alone.remove(value)
                if hits[0].sure and bool(hits[0].clock) == (":" in value[0]) or ":" in value[0] and not hits[0].noun and hits[0].value <= 12:
                    found.wrong.append((told(hits[0]), value[0]) if not side else (value[0], told(hits[0])))
                else:
                    found.doubts += [f"“{value[0].strip('“”')}”", f"“{hits[0].text}”"]
    found.doubts += [f"“{w.text}”" for x in words for w in x if w.sure and (w.value > 2 or w.clock)]
    ranks = [[w for w in x if w.rank] for x in words]  # `The fifth floor` and `the third floor`. One that only one text has is often no number.
    found.doubts += [f"“{w.text}”" for pair in zip(*ranks) for w in pair]


@dataclass(frozen=True)
class Force:
    """What a text demands, denies and restricts."""

    counts: Counter[str]
    denials: int  # how often it says that something is not so
    carriers: Counter[str]  # what words say that can carry a denial
    obliges: bool
    allows: bool
    advises: bool
    restricts: bool
    conditions: tuple[tuple[str, bool], ...]  # with whether nobody says it in passing
    only: bool  # with a word that says it, and not of a small amount
    scant: bool  # it says how little something is, as in `only a part`, which others say with the same word as a restriction
    needs: bool
    bounds: bool  # what it allows or demands is the most or the least of something
    supposes: int  # conditions that no word such as `if` starts
    spent: int = 0  # denials that belong to a bound

    @property
    def denies(self) -> bool:
        return self.denials > 0


def _force(sense: Sense, other: Sense) -> Force:
    pack = language(sense.tag)
    plain = folded(sense.plain)[0]
    said = sense.plain
    for fact in sense.facts:
        if fact.kind == "unlimited":  # `No limit` is a value and denies nothing.
            said = said[:fact.start] + " " * (fact.end - fact.start) + said[fact.end:]
    counts = duty(said, sense.tag)
    counts["only"] -= len(re.findall(pack.scant, plain))
    signals = {name for pattern, name in pack.modality if name in ("may", "can", "should") and re.search(pattern, plain)}
    counts["not"] -= len(re.findall(pack.unlike, sense.plain))
    bounds = len(re.findall(pack.bounding, plain))
    beside = _beside(sense, other)
    spent = 0 if any(beside) else min(max(bounds, len(beside), sum(_turned(f, sense) for f in sense.facts)), sum(max(0, counts[x]) for x in ("not", "must_not")))
    for _ in range(spent):
        counts["not" if counts["not"] else "must_not"] -= 1  # `Not more than five` denies nothing.
    ideas = frozenset().union(*(s for _, s in other.ideas), frozenset())
    ideas |= {x for word in (key(w) for w, _ in other.ideas) if word.startswith(("un", "in")) for x in language(other.tag).senses(word[2:]) | {language("en").stem(word[2:])}}
    ideas |= {b for a, b in _contraries().items() if a in ideas}
    lacking = sum(not (pack.senses(m["word"]) & ideas) for m in re.finditer(pack.undoes, plain))  # `Not suitable` can stand for one word that denies nothing.
    counts["not"] -= max(0, lacking)
    told = len(re.findall(pack.undoes, plain)) - len(re.findall(pack.undoes, re.sub(pack.neutral, " ", plain)))  # `The unpaid booking` only describes it, where others say `a booking that was not paid`.
    denials = max(0, counts["not"]) + max(0, counts["must_not"])
    denials = max(min(denials, 1), denials - len(re.findall(pack.continued, plain)))
    rest = re.sub("|".join((rf"(?<!\w)(?:{pack.aside})(?=\s+\d)", *(p for p, name in pack.modality if name == "must_not"))), " ", plain)  # `Prohibited` is no second denial, and `under 18` denies nothing in any language.
    whole = [analyse(squash(re.sub(pack.thereby, " ", line)), sense.tag) for line in sense.plain.splitlines() if line.strip()]
    phrases = tuple(dict.fromkeys((x, re.match(rf"\s*(?:{pack.strict})", folded(x)[0]) is not None) for item in whole for leaf in item.leaves for x in (*leaf.conditions, *leaf.exceptions)))
    limited = bool(bounds or counts["only"] > 0 or re.search(pack.restricts, plain) or re.search(pack.exclusive, plain) or denials and (counts["except"] or phrases))
    carriers = Counter(name for name, pattern in _carried(sense.tag) for _ in pattern.finditer(rest)) + Counter({"un": lacking + told} if lacking + told > 0 else {})
    return Force(counts, denials, carriers, re.search(pack.obliges, plain) is not None and not counts["must_not"], bool(signals & {"may", "can"}), "should" in signals, limited, phrases,
                 counts["only"] > 0, re.search(pack.scant, plain) is not None, re.search(pack.needs, plain) is not None, bool(bounds) or any(_sign(f, sense) in (*_LOWER, *_UPPER) for f in sense.facts), len(re.findall(pack.supposes, plain)), spent)


def _instructs(sense: Sense) -> bool:
    pack = language(sense.tag)
    first = WORD.search(sense.plain)
    return first is not None and (key(first[0]) in pack.imperatives or bool(re.search(pack.sequence, folded(sense.plain)[0])))


def _spare(one: Sense, other: Sense) -> list[str]:
    """Words of a text that nothing in the other text stands for, as far as the vocabulary tells."""
    pack, pool = language(one.tag), frozenset().union(*(s for _, s in other.ideas), *other.known, frozenset())
    quiet = lambda w: key(w) in pack.stop or key(w) in pack.filler or any(pack.word(x, w) is not None for x in (pack.numbers, pack.units, pack.ordinals, pack.months))  # noqa: E731
    return [w for w, senses in one.ideas if not senses & pool and not (" " not in w and quiet(w)) and senses != {""}]


def _covered(phrase: str, tag: str, other: Sense) -> tuple[int, int, float]:
    """How many words of a condition are known, how many are not, and the share of the known ones that the other text has."""
    pack, (plain, places) = language(tag), folded(phrase)
    if marker := re.match(rf"\s*(?:{pack.conditions}|{pack.exceptions})", plain):
        phrase = phrase[places[marker.end() - 1] + 1:]
    sense = Sense(phrase, tag, other.tag)
    pool = frozenset().union(*other.known, *(s for _, s in other.ideas), frozenset())
    known = sense.known + sense.timed
    return len(known), sense.unknown, sum(bool(w & pool) for w in known) / len(known) if known else float(not sense.unknown)


def shared(text: str, tag: str, other: str, far: str) -> float:
    """The share of the words of a text that another one has as well. In another language only of those that the vocabulary knows."""
    one, two = Sense(text, tag, far), Sense(other, far, tag)
    words, pool = _content(one), frozenset().union(*(s for _, s in two.ideas), *two.known, frozenset())
    words = [w for w in words if tag.partition("-")[0] == far.partition("-")[0] or w[1]]
    return sum(bool(s & pool) for _, s in words) / len(words) if words else 1.0


def _behind(sense: Sense, stem: str) -> frozenset[str]:
    """What the next words after `before` or `after` say."""
    at = next((n for n, (_, senses) in enumerate(sense.ideas) if stem in senses), None)
    found = [s for word, s in sense.ideas[at + 1:] if s and key(word) not in language(sense.tag).stop][:3] if at is not None else []
    return frozenset().union(*found, frozenset())


def _day_behind(sense: Sense, word: str) -> tuple[frozenset[object], bool]:
    """The day without a year that stands right behind `before` or `after`, as in `after 31 May`, and whether the text denies something."""
    tail = _western(sense.plain[sense.plain.find(word) + len(word):])[:30]
    found = {x.name for x in named(tail, sense.tag)[:1]}
    return frozenset(found | set(_NUMBER.findall(tail)[:1])) if found else frozenset(), re.search(language(sense.tag).negation, folded(sense.plain)[0]) is not None


def _opposites(left: Sense, right: Sense) -> list[tuple[str, str]]:
    """Words of the version that say the opposite of a word of the original."""
    pairs, before, after = _contraries(), *map(language("en").stem, ("before", "after"))
    mine, theirs = (frozenset().union(*(s for _, s in x.ideas), frozenset()) for x in (left, right))
    turned = any(opposed(a, b) and _equal(a, b) for a in left.facts for b in right.facts)  # This is told with the value.
    found = []
    for word, senses in left.ideas:
        for stem in senses:
            other = pairs.get(stem)
            if other is None or senses & theirs or other in mine or other not in theirs:
                continue
            hit = next((w for w, s in right.ideas if other in s and stem not in s), None)
            days = [_day_behind(left, word), _day_behind(right, hit)] if hit is not None and stem in (before, after) else []
            if hit is None or stem in (before, after) and (turned or not _behind(left, stem) & _behind(right, other) and not (days[0][0] and days[0] == days[1])):
                continue  # `Save it before you close it` can become `close it after you saved it`.
            found.append((word, hit))
            break
    return list(dict.fromkeys(found))


def _people(left: Sense, right: Sense) -> tuple[list[str], list[str]]:
    """Roles that only one side names."""
    roles = language("en").roles
    sides = [[(w, s & roles) for w, s in x.ideas if s & roles] for x in (left, right)]
    pools = [frozenset().union(*(s for _, s in side), frozenset()) for side in sides]
    return ([w for w, s in sides[0] if not s & pools[1]], [w for w, s in sides[1] if not s & pools[0]])


@lru_cache(maxsize=16)
def _lands(tag: str) -> tuple[tuple[str, re.Pattern], ...]:
    return tuple((name, re.compile(pattern)) for name, pattern in language(tag).regions.items())


@lru_cache(maxsize=16)
def _carried(tag: str) -> tuple[tuple[str, re.Pattern], ...]:
    """Words that can carry a denial, by what they say."""
    pack = language(tag)
    return tuple((name, re.compile(rf"(?<!\w)[وفبل]?(?:{pattern})(?!\w)" if pack.prefixes else rf"\b(?:{pattern})\b")) for pattern, name in pack.denials)


@lru_cache(maxsize=16)
def _phrases(tag: str) -> tuple[tuple[str, re.Pattern], ...]:
    return tuple((name, re.compile(rf"(?<!\w)(?:{pattern})(?!\w)")) for pattern, name in language(tag).idioms)


def _regions(sense: Sense) -> dict[str, str]:
    """Countries and unions of them that a text names, with the words on the page."""
    text, places = (sense.plain, range(len(sense.plain) + 1)) if language(sense.tag).capital else folded(sense.plain)
    found = ((name, pattern.search(text)) for name, pattern in _lands(sense.tag))
    return {name: squash(sense.plain[places[m.start()]:places[m.end() - 1] + 1]) for name, m in found if m}


def _offered(sense: Sense) -> str:
    """The plans or editions that a text names, as it writes them. `Whatever plan` names none."""
    pack, (plain, places) = language(sense.tag), folded(sense.plain)
    for hit in re.finditer(pack.offers, plain):
        name = (WORD.findall(hit["name"]) or [""])[-1]
        if key(name) not in pack.stop and key(name) not in pack.filler and not re.search("|".join((pack.supposes, *(p for p, _ in pack.quantifiers))), name):
            return squash(sense.plain[places[hit.start()]:places[hit.end() - 1] + 1])
    return ""


def _limits(text: str, tag: str) -> bool:
    """Whether a text speaks of a limit."""
    return any(language(tag).senses(w) & {language("en").stem(x) for x in ("limit", "unlimited")} for w in WORD.findall(text))


_CLASSES = {"must": 3, "should": 2, "may": 1}


def _understood(one: Sense, other: Sense) -> bool:
    """Whether the words of a text are explained by the other one, so that nothing in it can say what seems to be missing."""
    spare, words = _spare(one, other), sum(1 for w, _ in one.ideas if key(w) not in language(one.tag).stop)
    pack = language(one.tag)
    told = "|".join((pack.negation, pack.neutral, *(p for p, _ in (*pack.modality, *pack.quantifiers))))
    return sum(not re.search(told, folded(w)[0]) for w in spare) <= max(1, 0.34 * words)


def _denied(text: Sense, other: Sense, force: Force) -> bool:
    """Whether the other text allows, with a word for it, what this one forbids."""
    pack, pool = language(text.tag), frozenset().union(*(s for _, s in other.ideas), frozenset())
    banned = [w for p, name in pack.modality if name == "must_not" for m in re.finditer(p, folded(text.plain)[0]) for w in m[0].split()]
    if any(pack.senses(w) & pool for w in (*banned, *(m["word"] for m in re.finditer(pack.undoes, folded(text.plain)[0]))) if key(w) not in pack.stop):
        return True  # `Allowed` and `not allowed`
    return bool(force.counts["must_not"] > 0 and {name for p, name in language(other.tag).modality if name in ("may", "can") and re.search(p, folded(other.plain)[0])})


def _spared(text: Sense, other: Sense, theirs: Force) -> str:
    """What this text does without and the other one asks for, as in `without registration` and `only after registration`."""
    pack, far, mine = language(text.tag), language(other.tag), folded(text.plain)
    if re.search(far.spared, folded(other.plain)[0]):
        return ""
    asked = [other.plain] if (theirs.only or theirs.needs or theirs.obliges) and not theirs.denies else [x for x, _ in theirs.conditions if not re.search(far.negation, folded(x)[0])]
    pool = frozenset().union(*(far.senses(w) for x in asked for w in WORD.findall(x) if key(w) not in far.stop), frozenset())
    return next((squash(text.plain[mine[1][m.start()]:mine[1][m.end() - 1] + 1]) for m in re.finditer(pack.spared, mine[0]) if pack.senses(m["word"] or m["other"]) & pool), "")


def _answers(sense: Sense) -> bool:
    """`No, if ...` says with a word of its own what `not if ...` says."""
    first = WORD.search(sense.plain)
    return first is not None and re.fullmatch(language(sense.tag).negation, key(first[0])) is not None and re.match(r"\s*[,\u060c:.]", sense.plain[first.end():]) is not None


STATED = 2  # both texts say it, each the opposite


def _meaning(left: Sense, right: Sense) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
    """Reasons why the meaning differs, and why it holds for others or under other conditions. Each with how certain it is.

    What both texts state is certain. What only one of them seems to state is certain only if every word of the other one is understood."""
    if GENERIC in (language(left.tag), language(right.tag)):
        return [], []
    a, b = _force(left, right), _force(right, left)
    clear = {id(left): _understood(left, right), id(right): _understood(right, left)}
    meaning, scope = [], []
    for one, other, told in ((left, right, "is missing"), (right, left, "was added")):
        meaning += [(f"“{x}” {told}", False) for x in one.rhythms if not other.rhythms and not _timed(other, x.unit)][:1]
    for one, other, told in ((left, right, "is missing"), (right, left, "was added")):
        free = next((one.plain[f.start:f.end] for f in one.facts if f.kind == "unlimited"), None)
        if free is not None and not other.facts and _limits(free, one.tag):  # `Forever` can be said in many ways.
            meaning.append((f"“{squash(free)}” {told}", _limits(other.plain, other.tag)))
    for one, other, force, told in ((left, right, b, "is missing"), (right, left, a, "was added")):
        if (without := _spared(one, other, force)):
            meaning.append((f"“{without}” {told}", STATED))
    spared = bool(meaning)  # That tells what a restriction or a condition of the other text says as well.
    opposites = _opposites(left, right)
    meaning += [(f"“{x}” became “{y}”", True) for x, y in opposites]
    if a.denies != b.denies and len(opposites) == 1:  # `Disabled` and `not enabled` are the same.
        meaning, opposites = [], [("", "")]
    same = spared or a.needs and b.restricts or b.needs and a.restricts  # `Only with an adult` is what `needs an adult` says.
    if not opposites and not (a.denies != b.denies and a.restricts and b.restricts) and not same:  # `Nobody except the owner` is `only the owner`.
        for one, other, mine, theirs, told in ((left, right, a, b, "the denial is missing"), (right, left, b, a, "a denial was added")):
            if mine.denials > theirs.denials + max(0, theirs.spent - mine.spent) + sum((theirs.carriers - mine.carriers).values()) and not _answers(other):
                meaning.append((told, 0 if theirs.denials or theirs.carriers - mine.carriers else STATED if _denied(one, other, mine) else clear[id(other)] and clear[id(one)]))
    if a.bounds and b.bounds:
        pass  # `May weigh at most 20` and `must not weigh more than 20` are one bound.
    elif a.obliges and not a.denies and not a.allows and not b.obliges and not b.denies:
        if b.allows or b.advises:
            meaning.append((f"a duty became a {'recommendation' if b.advises else 'possibility'}", True))
        elif not _instructs(right):
            meaning.append(("no word says that this is a duty", False))
    elif b.obliges and not b.denies and a.allows and not b.allows and not a.conditions and not a.obliges and not a.denies and not a.advises and not same:
        meaning.append(("a possibility became a duty", not a.only and not a.restricts))
    lost, gained = _people(left, right)
    if lost and gained and not {x for w in (*lost, *gained) for x in (language(left.tag).senses(w) | language(right.tag).senses(w))} <= _GENERAL:
        scope.append((f"“{lost[0]}” became “{gained[0]}”", all(clear.values())))
    sizes = [{name for pattern, name in (*language(x.tag).quantifiers, (language(x.tag).overall, "all")) if name in ("all", "some") and re.search(pattern, re.sub(language(x.tag).scant, " ", folded(x.plain)[0]))} for x in (left, right)]
    lands = _regions(left), _regions(right)
    if (gone := [w for k, w in lands[0].items() if k not in lands[1]]) and (new := [w for k, w in lands[1].items() if k not in lands[0]]):
        scope.append((f"“{gone[0]}” became “{new[0]}”", STATED))
    offers = _offered(left), _offered(right)
    for one, two, told in ((0, 1, "is missing"), (1, 0, "was added")):
        if offers[one] and not offers[two] and "all" in sizes[two] and "all" not in sizes[one]:  # `Everybody` and `customers of the large plan`
            scope.append((f"“{offers[one]}” {told}", 0))
    if a.only and not b.restricts and not b.scant and not same:
        scope.append(("the restriction is missing", STATED if sizes[1] == {"all"} else clear[id(right)]))
    elif b.only and not a.restricts and not a.scant and not same:
        scope.append(("a restriction was added", STATED if sizes[0] == {"all"} else clear[id(left)]))
    if a.denies or b.denies:
        pass  # `Not always` is `sometimes`.
    elif sizes[0] == {"some"} and sizes[1] == {"all"} or sizes[0] == {"all"} and sizes[1] == {"some"}:
        scope.append(("“some” became “all”" if sizes[1] == {"all"} else "“all” became “some”", all(clear.values())))
    for mine, theirs, tag, other, told in ((a, b, left.tag, right, "is missing"), (b, a, right.tag, left, "was added")):
        if same:
            break
        spare = len(mine.conditions) - len(theirs.conditions) - theirs.supposes
        firm = sum(x for _, x in mine.conditions) - sum(x for _, x in theirs.conditions) - theirs.supposes
        for phrase, strict in sorted(mine.conditions, key=lambda x: not x[1]):
            if theirs.restricts and re.match(rf"\s*(?:{language(tag).exceptions})", folded(phrase)[0]) and mine.denies:
                continue  # `Not except for administrators` is what others call `only`.
            if len(WORD.findall(phrase)) < 7 and squash(phrase).strip(" .:!?\u061f") == squash((left if mine is a else right).plain).strip(" .:!?\u061f"):
                continue  # Nothing depends on a condition that stands for itself, such as a heading.
            if re.match(rf"\s*(?:{language(tag).bounding})", folded(phrase)[0]) or _bound(phrase, tag, other):
                continue  # The value tells whether both say the same.
            known, unknown, share = _covered(phrase, tag, other)
            if share >= 0.75 and known > 1 and not theirs.conditions:
                continue  # `Whoever has an account` says it without an `if`.
            if strict and firm > 0 and (not theirs.conditions or share < (0.5 if spare > 0 else 0.34)):
                scope.append((f"the condition “{squash(phrase)}” {told}", spare > 0 and known >= unknown and not share and clear[id(other)]))
                firm, spare = firm - 1, spare - 1
            elif not strict and spare > 0 and known > 1 and known >= unknown and not share and clear[id(other)]:  # `At checkout` can become `when you pay`.
                scope.append((f"the condition “{squash(phrase)}” {told}", False))
                spare -= 1
    return meaning, scope


def _bound(phrase: str, tag: str, other: Sense) -> bool:
    """Whether a condition is about a value that the other text has as well, as in `if you are older than 60`."""
    values = facts(phrase, tag)
    return bool(values) and all(any(_equal(f, x) for x in other.facts) for f in values)


# Code -----------------------------------------------------------------------------------------------------------

def _local(address: str) -> str:
    """An address without the part that names a language or country."""
    path, _, query = address.partition("?")
    rest = "&".join(x for x in query.split("&") if not re.match(r"(?:lang|language|locale|hl)=", x))
    return "/".join(x for n, x in enumerate(path.rstrip("/").split("/")) if n < 3 or not re.fullmatch(r"[a-zA-Z]{2}(?:[-_][a-zA-Z]{2,4})?", x)) + ("?" + rest if rest else "")


def _codes(left: Sense, right: Sense, everywhere: frozenset[str]) -> list[tuple[str, str, str]]:
    """Kind, original and version of every piece of code that differs. An empty version means that it is missing."""
    mine, theirs = [*left.codes, *left.loose], [*right.codes, *right.loose]
    text = right.text
    linked = [{_local(c) for c in side if "://" in c} for side in (mine, theirs)]
    mine, theirs = ([c for c in side if "://" not in c or _local(c) not in linked[1 - n]] for n, side in enumerate((mine, theirs)))  # Each language can have its own page.
    known = frozenset(mine), frozenset(theirs)
    new = [c for c in dict.fromkeys(theirs) if c not in known[0] and c not in left.text]
    seen: dict[str, list[str]] = {}
    turned: dict[tuple[str, ...], list[str]] = {}
    for code in new:
        seen.setdefault(_visible(code), []).append(code)
        turned.setdefault(tuple(sorted(code.split())), []).append(code)
    lost = [c for c in dict.fromkeys(mine) if c not in known[1] and (c not in text or c in seen)]
    found, free = [], dict.fromkeys(new)
    for code in lost:
        if other := next((c for c in (*seen.get(code, ()), *turned.get(tuple(sorted(code.split())), ())) if c in free), None):
            found.append(("direction", code, other))
            del free[other]
    done = {a for _, a, _ in found}
    lost, new = dict.fromkeys(c for c in lost if c not in done), free
    for ratio, a, b in sorted(_likeness(list(lost), list(new))):
        if a in lost and b in new and (-ratio >= 0.5 or len(lost) == len(new) == 1):
            found.append(("code", a, b))
            del lost[a], new[b]
    return found + [("code", c, "") for c in lost if c not in everywhere]


def _likeness(lost: list[str], new: list[str]) -> Iterator[tuple[float, str, str]]:
    """How much alike two names are, with the most alike ones first when it is sorted. Of very many only those are compared that stand at about the same place, because every name with every other one would take minutes."""
    many = len(lost) * len(new) > PAIRS
    for n, b in enumerate(new):
        middle = n * len(lost) // len(new)
        for a in lost[max(0, middle - BESIDE):middle + BESIDE + 1] if many else lost:
            yield -SequenceMatcher(None, a, b).ratio(), a, b


def _lines(text: str, info: str) -> list[tuple[str, str]]:
    """Lines of an example with what counts of them, without comments and texts that readers see."""
    name = info.split(" ")[0].strip("{}.").casefold()
    comment = re.compile(_COMMENT.get(name) or _SLASHES)
    kept = []
    for line in text.splitlines():
        plain = comment.sub("", line).rstrip()
        plain = _STRING.sub(lambda m: m[0][0] + "…" + m[0][0] if " " in m[0] or re.search(r"[^\W\d_a-zA-Z]", m[0]) else m[0], plain)
        if plain.strip():
            kept.append((line.strip(), squash(plain)))
    return kept


def _example(left: Unit, right: Unit) -> list[tuple[str, str, str]]:
    """Changed, missing and added lines as kind, original and version."""
    mine, theirs = _lines(left.text, left.attrs.get("info", "") or ""), _lines(right.text, right.attrs.get("info", "") or "")
    words = re.compile(r"\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'")
    found = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, [x for _, x in mine], [x for _, x in theirs], autojunk=False).get_opcodes():
        if op == "equal":
            continue
        for n in range(max(i2 - i1, j2 - j1)):
            a, b = (side[k + n] if k + n < end else ("", "") for side, k, end in ((mine, i1, i2), (theirs, j1, j2)))
            plain = [words.sub("''", x[1]) for x in (a, b)]
            quoted = [words.findall(x[1]) for x in (a, b)]
            if plain[0] == plain[1] and all("…" in y or "…" in x and " " not in y for x, y in zip(*quoted) if x != y) and all("…" in x for x, y in zip(*quoted) if x != y):
                continue  # Only a text for readers differs.
            found.append(("direction" if a[1] and _visible(b[1]) == _visible(a[1]) else "code", a[0], b[0]))
    return found


# Whole pages ----------------------------------------------------------------------------------------------------

def name_of(tag: str) -> str:
    """The English name, with the region if the tag has one."""
    main, _, rest = tag.replace("_", "-").partition("-")
    name = language(tag).name or NAMES.get(main.casefold(), main)
    return f"{name} ({rest})" if rest else name


def _usual(text: str, tag: str) -> int:
    """How many words of a text are ordinary words of this language and no names."""
    pack = language(tag)
    return sum(key(w) in pack.stop or key(w) in pack.filler or any(pack.word(t, w) is not None for t in (pack.synonyms, pack.units, pack.numbers)) or key(w) in pack.verbs for w in WORD.findall(_CODE.sub(" ", text)))


def foreign(text: str, tag: str, other: str, original: str = "") -> bool:
    """Whether a text that should be in one language is still in `other`. Names and code need no translation."""
    pack, far = language(tag), language(other)
    letters = [bool(re.search(p.letters, text)) for p in (pack, far)]
    words = [w for w in WORD.findall(_CODE.sub(" ", text)) if len(w) > 1 and not w.isdigit()]
    if pack is not GENERIC and re.search(pack.letters, "a") is None:  # Another script.
        if letters[0]:
            return False
        usual = [w for w in words if key(w) in far.stop or key(w) in far.synonyms or key(w) in far.verbs or key(w) in far.units]
        return bool(words) and (len(usual) >= max(1, 0.4 * len(words)) or _usual(text, other) >= max(3, 0.34 * len(words)))
    if far is not GENERIC and re.search(far.letters, "a") is None:
        return letters[1] and sum(bool(re.search(far.letters, w)) for w in words) > len(words) / 2
    if original and tidy(text).casefold() == tidy(original).casefold():
        usual = [w for w in words if key(w) in far.stop or key(w) in far.synonyms or key(w) in far.verbs] if far is not GENERIC else words
        return len(words) >= 3 and len(usual) >= 0.4 * len(words)
    return False


class Comparison:
    def __init__(self, left: Version, right: Version, context: Context):
        self.left, self.right, self.context = left, right, context
        self.result = Compared(written=len(left.units))
        self.blind = GENERIC in (language(left.tag), language(right.tag))
        self.gaps: list[Gap] = []
        self.usual = 0.0  # how much longer a sentence of the version is as a rule
        self.unmatched: list[tuple[list[Piece], list[Piece]]] = []  # sentences at the same place that nothing pairs
        self.kept = False  # whether the whole page is still in the original language
        self.foreign: set[int] = set()  # units of the version that nobody translated
        self.stands: dict[int, int] = {}  # unit of the original to a unit of the version
        self.everywhere = frozenset(c for u in right.units for c in u.codes) | frozenset(m[0] for u in right.units for m in _CODE.finditer(u.text))

    def add(self, kind: str, severity: str, told: str, left: Unit | None, right: Unit | None, text: str = "", shown: str = "", **more: object) -> Point:
        point = Point(kind, severity, text or (left.text if left else ""), told, left.line if left else None, shown or (right.text if right else ""), right.line if right else None,
                      left.heading if left else right.heading if right else (), **more)  # type: ignore[arg-type]
        self.result.points.append(point)
        return point

    # Alignment ----------------------------------------------------------------------------------------------

    def _mark(self) -> None:
        for index, unit in enumerate(self.right.units):
            text = unit.text
            for code in unit.codes:
                text = blanked(text, code, " ")
            if unit.form != "code" and foreign(text, self.right.tag, self.left.tag, next((u.text for u in self.left.units if u.plain == unit.plain), "")):
                self.foreign.add(index)

    def _left_out(self, piece: Piece) -> bool:
        """Whether nobody translated this sentence of a passage in the other language. A quotation has its translation beside it."""
        unit = self.right.units[piece.unit]
        words = [w for w in WORD.findall(piece.text) if w.isascii()]
        return unit.form not in ("code", "label") and len(words) > 3 and unit.text[:piece.start].rstrip()[-1:] not in ("\"", "\u201c", "\u00ab", "\u2018", "'", "(", ":") and piece.text[:1] not in ("\"", "\u201c", "\u00ab", "\u2018", "'", "(") and \
            foreign(piece.text, self.right.tag, self.left.tag) and _usual(piece.text, self.left.tag) > 2

    def _align(self) -> tuple[list[Group], list[Piece], list[Piece]]:
        sides = _sections(self.left.units), _sections(self.right.units)
        versions = (self.left, self.right)
        parts: list[list[tuple[Piece | None, list[Piece]]]] = []
        for side, sections in enumerate(sides):
            version, other = versions[side], versions[1 - side].tag
            rows = []
            for head, members in sections:
                pieces = _pieces(version, other, self.context, members)
                title = _pieces(version, other, self.context, [head]) if head is not None else []
                rows.append((title[0] if title else None, pieces))
            parts.append(rows)
        for title, pieces in parts[1]:  # A passage in the original language is compared in that language.
            for piece in [*([title] if title else []), *pieces]:
                if piece.unit in self.foreign or self._left_out(piece):
                    piece.foreign = True
                    piece.sense = Sense(piece.text, self.left.tag, self.right.tag, piece.sense.codes, piece.sense.terms)
        every = [p.sense for rows in parts for title, pieces in rows for p in (*([title] if title else []), *pieces)]
        lengths = [[p.sense.length for title, pieces in rows for p in pieces if versions[side].units[p.unit].form != "code"] or [1] for side, rows in enumerate(parts)]
        scale = Scale(every, self.blind, max(-1.2, min(0.4, log((sum(lengths[1]) / len(lengths[1]) + 6) / (sum(lengths[0]) / len(lengths[0]) + 6)))) if self.blind else 0.0)
        empty = Sense("", self.left.tag, self.right.tag)
        wholes = [[(_joined([title.sense]) if title else empty, _joined([p.sense for p in pieces]) if pieces else empty) for title, pieces in rows] for rows in parts]
        levels = [[versions[side].units[h].attrs.get("level", 0) if h is not None else 0 for h, _ in sides[side]] for side in (0, 1)]
        same = levels[0] == levels[1]

        def like(i: int, j: int) -> float:
            (head, body), (title, text) = wholes[0][i], wholes[1][j]
            value = 0.5 * scale.alike(head, title) + 0.5 * scale.alike(body, text)
            if not body.length or not text.length:
                value = 0.7 * scale.alike(head, title) + 0.3 * (0.5 if body.length == text.length else BARE)
            return value

        def score(i: int, _a: int, j: int, _b: int) -> float:
            if len(wholes[0]) == len(wholes[1]) == 1:
                return 1.0
            value = like(i, j)
            return value - ALIKE + (0.05 if levels[0][i] == levels[1][j] else -0.05) + (0.12 if same and i == j and (value >= LIKELY or self.blind) else 0.0)
        groups: list[Group] = []
        rest: list[list[Piece]] = [[], []]
        used: list[set[int]] = [set(), set()]
        paired: list[tuple[list[Piece], list[Piece], list[Group]]] = []
        rows = [(i, j) for i, _, j, _ in _path(len(wholes[0]), len(wholes[1]), score, ((1, 1),), BAND + abs(len(wholes[0]) - len(wholes[1])))]
        for i, j in rows if len(rows) == len(wholes[0]) == 1 else self._turned(rows, len(wholes[0]), len(wholes[1]), like):
            used[0].add(i)
            used[1].add(j)
            (head, left), (title, right) = parts[0][i], parts[1][j]
            if head and title:
                groups.append(Group([head], [title]))
            else:
                rest[0] += [head] if head else []
                rest[1] += [title] if title else []
            found = _match(left, right, scale, versions)
            taken = {id(p) for g in found for p in (*g.left, *g.right)}
            alone = [[p for p in side if id(p) not in taken] for side in (left, right)]
            found += self._moved(alone, scale, SAME)
            groups += found
            paired.append((left, right, found))
            rest[0] += alone[0]
            rest[1] += alone[1]
        for side in (0, 1):
            for n, (title, pieces) in enumerate(parts[side]):
                if n not in used[side]:
                    rest[side] += [*([title] if title else []), *pieces]
        blocks = self._unpaired(parts, used, rows)
        moved = self._moved(rest, scale, MOVED)
        groups += moved
        self._part(groups, rest)
        moved += self._split(groups, rest, scale)
        self._crossed(groups, scale)
        code = lambda side, p: versions[side].units[p.unit].form == "code"  # noqa: E731
        few = lambda p, q: code(0, p) == code(1, q) and (_few(p, q, self.blind) or not self.blind and scale.alike(p.sense, q.sense) >= BETWEEN)  # noqa: E731
        near = lambda p, q: not self.blind and not code(0, p) and self._shape(0, p) == self._shape(1, q) and not _apart(p.sense, q.sense) and _long(p.sense, q.sense)  # noqa: E731
        placed = lambda p: any(p is x for side in rest for x in side)  # noqa: E731

        def between(fits: Callable[[Piece, Piece], bool]) -> None:
            for left, right, found in paired:
                here = [g for g in [*found, *moved] if not any(placed(p) for p in (*g.left, *g.right))]
                weak = [Group([p], [q], weak=not code(0, p) and scale.alike(p.sense, q.sense) < NEUTRAL + 0.01) for p, q in _between(left, right, here, lambda p, q: placed(p) and placed(q) and fits(p, q))]
                groups.extend(weak)
                found.extend(weak)
                taken = {id(p) for g in weak for p in (*g.left, *g.right)}
                rest[:] = [[p for p in side if id(p) not in taken] for side in rest]
        between(few)
        grown = sorted(log((_joined([p.sense for p in g.right]).length + 6) / (_joined([p.sense for p in g.left]).length + 6)) for g in groups if not g.weak and len(g.left) == len(g.right) == 1 and not code(0, g.left[0]))
        self.usual = grown[len(grown) // 2] if len(grown) > 4 else 0.0
        self._absorb(groups, rest, scale)
        self._share(groups, rest, scale)
        between(near)
        for heads, left, right in blocks:  # Sections that nothing pairs, at the same place and with as many others.
            still = [[p for p in side if placed(p)] for side in (left, right)]
            if not all(still) or self.blind or _apart(*(_joined([p.sense for p in side]) for side in still)):
                continue
            if heads and all(map(placed, heads)):
                groups.append(Group([heads[0]], [heads[1]], weak=True))
                rest[:] = [[p for p in side if p is not heads[n]] for n, side in enumerate(rest)]
            paired.append((left, right, []))
        between(few)
        between(near)
        self._heads(parts, groups, rest)
        for left, right, _ in paired:
            self._leave(left, right, groups, rest, scale)
        self._heads(parts, groups, rest)
        for heads, left, right in blocks:  # Their passages went to other places, and nothing else is left for them.
            if heads and all(map(placed, heads)) and not any(map(placed, (*left, *right))):
                groups.append(Group([heads[0]], [heads[1]], weak=True))
                rest[:] = [[p for p in side if p is not heads[n]] for n, side in enumerate(rest)]
        return groups, rest[0], rest[1]

    def _share(self, groups: list[Group], rest: list[list[Piece]], scale: Scale) -> None:
        """A short sentence that was joined with its neighbour although its counterpart stands alone."""
        for side in (0, 1) if not self.blind else ():
            order = self._places(1 - side, groups, rest[1 - side])
            row = [p for unit in sorted(order) for p in order[unit]]
            for piece in list(rest[1 - side]):
                if not any(piece is p for p in rest[1 - side]):
                    continue
                at = next(n for n, p in enumerate(row) if p is piece)
                for near, edge in ((at - 1, -1), (at + 1, 0)):
                    group = next((g for g in groups if 0 <= near < len(row) and not g.moved and any(p is row[near] for p in (g.left if side else g.right))), None)
                    mine = [] if group is None else group.right if side else group.left
                    if len(mine) < 2:
                        continue
                    other, alone = _joined([p.sense for p in (group.left if side else group.right)]), mine[edge]
                    if (_room(alone.sense, _joined([p.sense for p in mine if p is not alone]), other)[0] < 0.34 or scale.alike(alone.sense, piece.sense) > scale.alike(alone.sense, other) + 0.1) and _long(alone.sense, piece.sense):
                        waits, step, n = [], 1 if edge else -1, at
                        while 0 <= n < len(row) and len(waits) < BAND and any(row[n] is p for p in rest[1 - side]):
                            waits.append(row[n])
                            n += step
                        kind = lambda n, p: ((unit := (self.left, self.right)[n].units[p.unit]).form, unit.attrs.get("notice"))  # noqa: E731
                        same = [p for p in waits if kind(1 - side, p) == kind(side, alone) and _long(alone.sense, p.sense)]  # Several stand there without a counterpart. A warning stands for no ordinary passage beside it.
                        chosen = piece if piece in same or not same else max(same, key=lambda p: scale.alike(alone.sense, p.sense))
                        mine.remove(alone)
                        rest[1 - side].remove(chosen)
                        groups.append(Group([chosen], [alone], weak=True) if side else Group([alone], [chosen], weak=True))
                        break

    def _heads(self, parts: list[list[tuple[Piece | None, list[Piece]]]], groups: list[Group], rest: list[list[Piece]]) -> None:
        """Headings whose passages belong together."""
        heads = [{id(p): title for title, pieces in rows for p in pieces if title is not None} for rows in parts]
        for title in [p for p in rest[0] if self.left.units[p.unit].form == "heading"]:
            under = [heads[1].get(id(q)) for g in groups if any(heads[0].get(id(p)) is title for p in g.left) for q in g.right]
            other = under[0] if under and all(x is under[0] for x in under) else None
            if other is not None and any(other is q for q in rest[1]):
                groups.append(Group([title], [other], weak=True))
                rest[:] = [[p for p in side if p is not (title, other)[n]] for n, side in enumerate(rest)]

    def _shape(self, side: int, piece: Piece) -> str:
        form = (self.left, self.right)[side].units[piece.unit].form
        return form if form in ("heading", "code", "label") else "text"

    @staticmethod
    def _unpaired(parts: list[list[tuple[Piece | None, list[Piece]]]], used: list[set[int]], rows: list[tuple[int, int]]) -> list[tuple[tuple[Piece, Piece] | None, list[Piece], list[Piece]]]:
        """Sections of both sides without a counterpart that stand between the same two pairs, one by one if there are as many of them. Each with both headings and all sentences."""
        found, before = [], (-1, -1)
        for i, j in [*sorted(rows), (len(parts[0]), len(parts[1]))]:
            if i in used[0] and j in used[1] or i == len(parts[0]):
                gaps = [[k for k in range(a + 1, b) if k not in done] for a, b, done in ((before[0], i, used[0]), (before[1], j, used[1]))]
                if len(gaps[0]) == len(gaps[1]):
                    for x, y in zip(*gaps):
                        (head, left), (title, right) = parts[0][x], parts[1][y]
                        found.append(((head, title) if head and title else None, left if head and title or not head else [head, *left], right if head and title or not title else [title, *right]))
                elif all(gaps):
                    found.append((None, *([p for k in gap for p in (*([rows_[k][0]] if rows_[k][0] else []), *rows_[k][1])] for gap, rows_ in zip(gaps, parts))))
                before = i, j
        return found

    def _nearest(self, gaps: tuple[list[Piece], list[Piece]], scale: Scale) -> list[Group]:
        """Sentences between two pairs of which one side has more. What fits best belongs together, alone or with its neighbour, if nothing else fits nearly as well."""
        small = 0 if len(gaps[0]) <= len(gaps[1]) else 1
        few, many, last, found = gaps[small], gaps[1 - small], -1, []
        if len(many) == 1 or len(many) > 12 or any(self._shape(n, p) == "code" or p.foreign for n, side in enumerate(gaps) for p in side):
            return []
        entries = all((self.left, self.right)[n].units[p.unit].form == "list_item" for n, side in enumerate(gaps) for p in side)
        whole = lambda run: not entries or {p.unit for p in run}.isdisjoint(p.unit for p in many if not any(p is x for x in run)) and len({p.unit for p in run}) == 1  # noqa: E731  Nobody splits an entry.
        for piece in few:
            options = []
            for n in range(last + 1, len(many)):
                for size in (1, 2):
                    run = many[n:n + size]
                    if len(run) == size and whole(run) and all(self._shape(1 - small, p) == self._shape(small, piece) for p in run):
                        other = _joined([p.sense for p in run])
                        away = abs(log((other.length + 6) / (piece.sense.length + 6)) * (-1 if small else 1) - self.usual)
                        like = scale.alike(*((other, piece.sense) if small else (piece.sense, other)))
                        options.append((like - LENGTH * max(0.0, away - 0.1) - 0.02 * (size - 1) + (0.1 if piece.sense.values and piece.sense.values == other.values else 0.0), n, size, like))
            best = max(options, default=None)
            others = [x for x in options if best and (x[1] >= best[1] + best[2] or x[1] + x[2] <= best[1])]
            if best is None or best[0] < (0.15 if entries else LIKELY) or best[0] - max((x[0] for x in others), default=0.0) < 0.05 or best[3] - max((x[3] for x in others), default=0.0) < 0.02:  # The length alone proves nothing.
                continue
            run, last = many[best[1]:best[1] + best[2]], best[1] + best[2] - 1
            found.append(Group(*((run, [piece]) if small else ([piece], run)), weak=best[0] < NEUTRAL + 0.01))
        return found

    def _whole(self, gaps: tuple[list[Piece], list[Piece]], most: float = 0.35) -> bool:
        """Whether both sides of a gap are as long as one text and its translation are, so that sentences were only joined or split."""
        if any(self._shape(n, p) != "text" or p.foreign for n, side in enumerate(gaps) for p in side):
            return False
        one, two = (_joined([p.sense for p in side]) for side in gaps)
        return not _apart(one, two) and abs(log((two.length + 6) / (one.length + 6)) - self.usual) < most

    def _leave(self, left: list[Piece], right: list[Piece], groups: list[Group], rest: list[list[Piece]], scale: Scale) -> None:
        """What stands on both sides at the same place and could not be matched is one question. A sentence is only missing if nothing there can be its counterpart."""
        where = [{id(p): n for n, p in enumerate(side)} for side in (left, right)]
        fixed = sorted((where[0][id(p)], where[1][id(q)]) for g in groups if not g.moved for p in g.left for q in g.right if id(p) in where[0] and id(q) in where[1])
        open_ = [{id(p) for p in side} for side in rest]
        i = j = 0
        for a, b in [*fixed, (len(left), len(right))]:
            if a >= i and b >= j:
                gaps = [p for p in left[i:a] if id(p) in open_[0]], [q for q in right[j:b] if id(q) in open_[1]]
                if all(gaps) and not self.blind and not (min(map(len, gaps)) == 1 and self._whole(gaps, 0.3)) and (near := self._nearest(gaps, scale)):
                    groups += near
                    taken = {id(p) for g in near for p in (*g.left, *g.right)}
                    for side in (0, 1):
                        rest[side][:] = [p for p in rest[side] if id(p) not in taken]
                    self._leave(left[i:a], right[j:b], groups, rest, scale)
                elif all(gaps) and not self.blind and max(map(len, gaps)) < 4 and self._whole(gaps):
                    groups.append(Group(*gaps, weak=True))
                    taken = {id(p) for p in (*gaps[0], *gaps[1])}
                    for side in (0, 1):
                        rest[side][:] = [p for p in rest[side] if id(p) not in taken]
                elif all(gaps) and not any(p.foreign for p in gaps[1]) and not self.blind and not _apart(*(_joined([p.sense for p in side]) for side in gaps)):
                    self.unmatched.append(gaps)
                    for side in (0, 1):
                        gone = {id(p) for p in gaps[side]}
                        rest[side][:] = [p for p in rest[side] if id(p) not in gone]
            i, j = max(i, a + 1), max(j, b + 1)

    @staticmethod
    def _turned(rows: list[tuple[int, int]], left: int, right: int, like: Callable[[int, int], float]) -> list[tuple[int, int]]:
        """Pairs of sections or tables, also of those that stand in another order. What fits better comes first, then what stands in the same place."""
        found: dict[int, int] = {}
        taken: set[int] = set()
        values = {(i, j): like(i, j) for i in range(left) for j in range(right)}
        every = sorted(values, key=lambda x: (-round(values[x], 6), x))
        for pairs, least in ((every, SAME), (rows, 0.0), (every, LIKELY)):
            for i, j in pairs:
                if values[i, j] >= least and i not in found and j not in taken:
                    found[i] = j
                    taken.add(j)
        return sorted(found.items())

    def _absorb(self, groups: list[Group], rest: list[list[Piece]], scale: Scale) -> None:
        """A sentence that others joined with its neighbour. It makes the lengths of both sides more alike."""
        units = self.left.units, self.right.units
        where = [{id(p): g for g in groups for p in side(g)} for side in (lambda g: g.left, lambda g: g.right)]
        order = [self._places(side, groups, rest[side]) for side in (0, 1)]
        for side in (0, 1):
            for piece in list(rest[side]):
                row = order[side][piece.unit]
                at = next(n for n, p in enumerate(row) if p is piece)
                for near in (row[k] for k in (at + 1, at - 1) if 0 <= k < len(row)):
                    group = where[side].get(id(near))
                    if group is None or units[side][piece.unit].form == "code":
                        continue
                    mine, theirs = (group.left, group.right) if not side else (group.right, group.left)
                    longer = sorted([*mine, piece], key=lambda p: next(n for n, q in enumerate(row) if q is p)) if all(p.unit == piece.unit for p in mine) else [*mine, piece]
                    before, after, other = _joined([p.sense for p in mine]), _joined([p.sense for p in longer]), _joined([p.sense for p in theirs])
                    ratios = [abs(log((x.length + 6) / (other.length + 6))) for x in (before, after)]
                    if not group.moved and (ratios[1] < ratios[0] - 0.2 and not self._strange(piece, other) or self._open(piece, before, other)) and scale.alike(after, other) >= scale.alike(before, other) - 0.06 or not self.blind and self._joins(piece.sense, before, after, other, side):
                        mine[:] = longer
                        where[side][id(piece)] = group
                        rest[side].remove(piece)
                        break

    def _joins(self, piece: Sense, before: Sense, after: Sense, other: Sense, side: int) -> bool:
        """Whether the other side says two sentences in one."""
        away = [abs(log((x.length + 6) / (other.length + 6)) * (-1 if side else 1) + self.usual) for x in (before, after)]
        open_ = lambda x: sum(map(len, (y.wrong, y.alone, y.doubts, y.days))) if (y := _figures(*((other, x) if side else (x, other)))) else 0  # noqa: E731
        if away[1] < away[0] + 0.25 and other.facts and open_(after) < open_(before):
            return True  # It has the number that its neighbour lacks.
        found, spare = _room(piece, before, other)
        return found >= 0.5 and away[1] < away[0] + 0.25 or spare >= 0.6 and away[1] < away[0] + 0.05 and (found > 0 or len(piece.known) < 2)

    @staticmethod
    def _open(piece: Piece, before: Sense, other: Sense) -> bool:
        """Whether the other side has the words of a sentence and nothing yet that they stand for."""
        used = frozenset().union(*before.known, frozenset())
        free = frozenset().union(*(w for w in other.known if not w & used), frozenset())
        known = piece.sense.known
        return bool(known) and sum(bool(w & free) for w in known) >= 0.6 * len(known)

    def _strange(self, piece: Piece, other: Sense) -> bool:
        """Whether hardly any known word of a sentence stands on the other side."""
        known, pool = piece.sense.known, frozenset().union(*other.known, frozenset())
        return not self.blind and bool(known) and sum(bool(w & pool) for w in known) <= 0.34 * len(known) and not piece.sense.values & other.values and not set(piece.sense.codes) & set(other.codes)

    def _part(self, groups: Iterable[Group], rest: list[list[Piece]]) -> None:
        """A sentence that was joined with another one although the other side does not have it."""
        for group in groups:
            for side, mine, theirs in ((0, group.left, group.right), (1, group.right, group.left)):
                other = _joined([p.sense for p in theirs])
                for piece in list(mine):
                    if len(mine) < 2 or not self._strange(piece, other):
                        continue
                    ratios = [abs(log((x.length + 6) / (other.length + 6))) for x in (_joined([p.sense for p in mine if p is not piece]), _joined([p.sense for p in mine]))]
                    if ratios[0] < ratios[1]:
                        mine.remove(piece)
                        rest[side].append(piece)

    def _crossed(self, groups: list[Group], scale: Scale) -> None:
        """Two sentences whose figures changed places. The figures alone would pair each one with the wrong counterpart, and nobody would see it."""
        same = lambda p, q: scale.alike(p.sense, q.sense, False) + (0.3 if p.sense.days & q.sense.days else 0.0)  # noqa: E731
        clear = lambda p, y, x, q: min(same(p, y), same(x, q)) > max(SAME, same(p, q) + 0.1, same(x, y) + 0.1)  # noqa: E731
        for group in [g for g in groups if len(g.left) == len(g.right) == 2] if not self.blind else ():
            (p, x), (y, q) = group.left, group.right
            if p.sense.values != y.sense.values and x.sense.values != q.sense.values and clear(p, y, x, q):  # Together they have the same figures.
                group.left, group.right = [p], [y]
                groups.append(Group([x], [q]))
        single = [g for g in groups if len(g.left) == len(g.right) == 1 and g.left[0].sense.values and g.left[0].sense.values == g.right[0].sense.values] if not self.blind else []
        near: dict[int, list[Group]] = defaultdict(list)
        for group in single:
            near[group.left[0].unit].append(group)
        for one in (g for g in single if g.moved):
            (p,), (q,) = one.left, one.right
            for two in (g for n in range(p.unit - NAMED, p.unit + NAMED + 1) for g in near.get(n, ())):
                (x,), (y,) = two.left, two.right
                if two is not one and p.sense.values != x.sense.values and clear(p, y, x, q):
                    one.right, two.right = [y], [q]
                    one.moved = two.moved = False
                    break

    def _split(self, groups: list[Group], rest: list[list[Piece]], scale: Scale) -> list[Group]:
        """A figure that moved to another sentence pulls sentences together that do not belong together."""
        found: list[Group] = []
        same = lambda p, q: scale.alike(p.sense, q.sense, False)  # noqa: E731
        for group in groups if not self.blind else ():
            if len(group.left) + len(group.right) != 3:
                continue
            side = 1 if len(group.right) == 2 else 0
            many, one = (group.right, group.left[0]) if side else (group.left, group.right[0])
            for piece in many:
                near = max(rest[1 - side], key=lambda p: (same(p, piece), -p.unit, -p.start), default=None)
                if near is not None and same(near, piece) >= max(SAME, same(one, piece)):
                    many.remove(piece)
                    rest[1 - side].remove(near)
                    found.append(Group([near], [piece]) if side else Group([piece], [near]))
                    break
        groups += found
        return found

    @staticmethod
    def _places(side: int, groups: Iterable[Group], rest: Iterable[Piece]) -> dict[int, list[Piece]]:
        """The sentences of each passage in order."""
        found: dict[int, list[Piece]] = defaultdict(list)
        for piece in [p for g in groups for p in (g.right if side else g.left)] + list(rest):
            found[piece.unit].append(piece)
        return {k: sorted(v, key=lambda p: p.start) for k, v in found.items()}

    def _moved(self, rest: list[list[Piece]], scale: Scale, least: float) -> list[Group]:
        """Sentences that stand at another place. They need more in common than neighbours do, above all in another section."""
        form = lambda side, p: (self.left, self.right)[side].units[p.unit].form  # noqa: E731
        places: dict[str, list[int]] = defaultdict(list)
        for n, piece in enumerate(rest[1]):
            for mark in {x for w in piece.sense.known for x in w} | set(piece.sense.codes) | set(piece.sense.values):
                places[mark].append(n)
        pairs = []
        for m, piece in enumerate(rest[0]):
            near = Counter(n for mark in {x for w in piece.sense.known for x in w} | set(piece.sense.codes) | set(piece.sense.values) for n in places.get(mark, ()))
            for n, _ in sorted(near.items(), key=lambda x: (-x[1], x[0]))[:12]:
                other = rest[1][n]
                if (form(0, piece) == "heading") != (form(1, other) == "heading") or (form(0, piece) == "code") != (form(1, other) == "code"):
                    continue
                if (value := scale.gain(piece.sense, other.sense) + ALIKE) >= least:
                    pairs.append((-value, m, n))
        found, taken = [], [set(), set()]
        for _, m, n in sorted(pairs):
            if m not in taken[0] and n not in taken[1]:
                found.append(Group([rest[0][m]], [rest[1][n]], moved=True))
                taken[0].add(m)
                taken[1].add(n)
        for side in (0, 1):
            rest[side][:] = [p for n, p in enumerate(rest[side]) if n not in taken[side]]
        return found

    # Checks -------------------------------------------------------------------------------------------------

    def _pair(self, group: Group) -> None:
        """Everything that two aligned texts have to say alike."""
        left, right = _joined([p.sense for p in group.left]), _joined([p.sense for p in group.right])
        one, two = self.left.units[group.left[0].unit], self.right.units[group.right[0].unit]
        self.compare(left, right, one, two, weak=group.weak)
        kinds = one.attrs.get("notice"), two.attrs.get("notice")
        first = not any(self.left.units[k].attrs.get("notice") == kinds[0] for k in (group.left[0].unit - 1,) if k >= 0 and self.left.units[k].form != "label")
        if kinds[0] != kinds[1] and kinds[0] in SEVERE and kinds[1] not in SEVERE and one.form != "label" and first:
            self.add("notice", "High" if kinds[1] else "Medium", f"The {kinds[0]} {quote(one.text)} is {f'only a {kinds[1]}' if kinds[1] else 'ordinary text'} in the {name_of(self.right.tag)} version", one, two)

    def compare(self, left: Sense, right: Sense, one: Unit | None, two: Unit | None, what: str = "The passage", weak: bool = False) -> None:
        """`weak` tells that nothing but their place says that both belong together. Then only as many values of the same kinds on both sides are a sure difference."""
        if tidy(left.text) == tidy(right.text):
            return
        told = f"{what} {quote(left.text)}"
        said = dict(left=one, right=two, text=left.text, shown=right.text)
        figures = _figures(left, right)
        doubt = dict(severity="Medium", open=True) if weak and (len(figures.wrong) != figures.alike or figures.alone) else dict(severity="High")
        for before, after in figures.wrong:
            self.add("value", told=f"{told} says {before}, the {name_of(self.right.tag)} version says {after}", **doubt, **said)
        for text, base, side in figures.alone:
            point = self.add("value", told=f"{told} says {text}, which the {name_of(self.right.tag)} version leaves out" if side == "left" else f"The {name_of(self.right.tag)} version of {quote(left.text)} adds {text}", **doubt, **said)
            self.gaps.append(Gap(point, **{"lost" if side == "left" else "extra": f"value {base}"}))
        if figures.doubts:
            self.add("value", "Medium", f"{told} has a number that could not be compared: {', '.join(figures.doubts)}", open=True, **said)
        for day, first, second in figures.days:
            self.add("value", "Medium", f"{told} has a date that can be read in two ways, {first} or {second}: {day}", open=True, **said)
        if figures.zones:
            self.add("value", "Medium", f"{told} and its {name_of(self.right.tag)} version name times in two time zones, {figures.zones[0]} and {figures.zones[1]}. They were not converted", open=True, **said)
        meaning, scope = _meaning(left, right)
        for kind, reasons in (("meaning", meaning), ("scope", scope)):
            sure = [x for x, certain in reasons if certain > weak]
            if sure:
                self.add(kind, "High", f"{told} differs: {', '.join(sure)}", opposed=all(certain == STATED for _, certain in reasons if certain > weak), **said)
            elif reasons:
                self.add(kind, "Medium", f"{told} may differ: {', '.join(x for x, _ in reasons)}", open=True, **said)
        for name in sorted(left.terms & self.context.scoped - right.terms):
            if not any(p.kind == "scope" and p.text == left.text and not p.open for p in self.result.points):
                self.add("scope", "High", f"{told} applies to {name}, which the {name_of(self.right.tag)} version does not say", **said)
        for kind, before, after in _codes(left, right, self.everywhere):
            if kind == "direction":
                self.add(kind, "High", f"{quote(before)} contains characters that nobody sees, so a copy of it does not work" if _visible(after) == _visible(before) else f"{quote(before)} reads {quote(after)}, its parts changed places", **said)
            elif after:
                self.add(kind, "High", f"{quote(before)} became {quote(after)}", **said)
            else:
                self.add(kind, "Medium", f"{told} mentions {quote(before)}, the {name_of(self.right.tag)} version does not", **said)
        self._labels(left, right, one, two)

    def _labels(self, left: Sense, right: Sense, one: Unit | None, two: Unit | None) -> None:
        labels = self.context.labels
        if not labels.original or one is None or two is None:
            return
        shown = folded(tidy(right.text))[0]
        for text in dict.fromkeys(x for x in self.left.marked.get(one.start, ()) if x in left.text):
            names = labels.named.get(tidy(text).rstrip(":.\u2026").casefold(), [])
            wanted = [labels.version[n] for n in names if labels.version.get(n, "").strip()]
            if wanted and not any(folded(tidy(w).rstrip(":.\u2026"))[0] in shown for w in wanted):
                names = " or ".join(quote(w) for w in dict.fromkeys(wanted))
                called = "shows" if names == quote(text) else f"calls {quote(text)}"  # A program without texts in this language shows the original ones.
                self.add("label", "Medium", f"The program {called} {names}, which this passage does not name", one, two, text=text, shown=right.text)

    def _language(self, unit: Unit) -> None:
        """Words of the version that do not fit together, and names that the project does not want."""
        tag, pack = self.right.tag, language(self.right.tag)
        text = unit.text
        for code in unit.codes:
            text = blanked(text, code, " " * len(code))
        for _, _, term, name in self.context.avoided(text, tag):
            wanted = self.context.preferred.get(term)
            self.add("term", "Medium", f"{quote(name)} is not the agreed name{f', use {quote(wanted)}' if wanted else ''}", None, unit, text=name)
        if pack.grammar is not None:
            for start, end, right in pack.grammar(text, self.context.genders):
                self.add("agreement", "Low", f"{quote(text[start:end])} does not agree, {quote(right)} would", None, unit, text=text[start:end])

    def _tables(self) -> None:
        """Cells at the same place of the same table."""
        sides = []
        for version in (self.left, self.right):
            tables: dict[object, dict[int, list[int]]] = {}
            for index, unit in enumerate(version.units):
                if unit.attrs.get("table"):
                    tables.setdefault(unit.attrs["table"], {}).setdefault(unit.attrs["row"], []).append(index)
            sides.append([[row for _, row in sorted(t.items())] for t in tables.values()])
        senses: list[dict[int, Sense]] = [{}, {}]
        versions = (self.left, self.right)
        for side, version in enumerate(versions):
            for table in sides[side]:
                for index in (i for row in table for i in row):
                    unit = version.units[index]
                    tag = self.left.tag if side and index in self.foreign else version.tag
                    senses[side][index] = Sense(unit.text, tag, versions[1 - side].tag, unit.codes, [t for _, _, t, _ in self.context.find(unit.text, version.tag)])
        scale = Scale([*senses[0].values(), *senses[1].values()], self.blind)
        whole = [[_joined([senses[side][i] for row in table for i in row]) for table in sides[side]] for side in (0, 1)]
        pairs = [(i, j) for i, _, j, _ in _path(len(whole[0]), len(whole[1]), lambda i, _a, j, _b: scale.alike(whole[0][i], whole[1][j]) - ALIKE + (0.1 if i == j else 0.0), ((1, 1),), BAND)] if all(whole) else []
        lost = set(senses[0])
        alone = set(range(len(sides[1])))
        for i, j in self._turned(pairs, len(whole[0]), len(whole[1]), lambda i, j: scale.alike(whole[0][i], whole[1][j])):
            alone.discard(j)
            mine, theirs = sides[0][i], sides[1][j]
            joined = [[_joined([senses[side][k] for k in row]) for row in table] for side, table in ((0, mine), (1, theirs))]
            rows = [(n, n) for n in range(len(mine))] if len(mine) == len(theirs) else [(a, b) for a, _, b, _ in _path(
                len(mine), len(theirs), lambda a, _x, b, _y: (scale.alike(joined[0][a], joined[1][b]) - ALIKE if a and b else 1.0 if a == b else 0.0), ((1, 1),), BAND + abs(len(mine) - len(theirs)))]
            wide = max(map(len, mine)), max(map(len, theirs))
            columns = [(n, n) for n in range(wide[0])] if wide[0] == wide[1] else self._columns(mine, theirs, senses, scale)
            matched = {a for a, _ in columns}
            for a, b in rows:
                for x, y in columns:
                    if x < len(mine[a]) and y < len(theirs[b]):
                        self._cell(mine[a][x], theirs[b][y], senses)
                lost -= set(mine[a]) if len(matched) == wide[0] else {mine[a][x] for x in range(len(mine[a]))}
            for x in range(wide[0]):
                if x not in matched and x < len(mine[0]):
                    self.add("missing", "Medium", f"The column {quote(self.left.units[mine[0][x]].text)} is missing in the {name_of(self.right.tag)} version", self.left.units[mine[0][x]], None)
            for b in sorted(set(range(len(theirs))) - {b for _, b in rows}):
                self._gained("row", theirs[b])
            for y in sorted(set(range(wide[1])) - {y for _, y in columns}):
                self._gained("column", [row[y] for row in theirs if y < len(row)])
        for j in sorted(alone):
            self._gained("table", [i for row in sides[1][j] for i in row])
        self.lost |= lost

    def _gained(self, what: str, cells: Sequence[int]) -> None:
        """A part of a table that only the version has."""
        cells = [i for i in cells if i not in self.foreign]
        shown = " | ".join(self.right.units[i].text for i in cells if self.right.units[i].text.strip())
        if shown:
            sense = Sense(shown, self.right.tag, self.left.tag)
            grave = sense.facts or sense.numbers or duty(shown, self.right.tag)
            self.add("added", "Medium" if grave else "Low", f"The {what} {quote(shown)} has no original", None, self.right.units[cells[0]], shown=shown)

    def _columns(self, mine: list[list[int]], theirs: list[list[int]], senses: list[dict[int, Sense]], scale: Scale) -> list[tuple[int, int]]:
        columns = [[_joined([senses[side][row[n]] for row in table if n < len(row)]) for n in range(max(map(len, table)))] for side, table in ((0, mine), (1, theirs))]
        return [(a, b) for a, _, b, _ in _path(len(columns[0]), len(columns[1]), lambda a, _x, b, _y: scale.alike(columns[0][a], columns[1][b]) - ALIKE + 0.02, ((1, 1),), BAND)]

    def _cell(self, left: int, right: int, senses: list[dict[int, Sense]]) -> None:
        self.stands[left] = right
        one, two = self.left.units[left], self.right.units[right]
        if right in self.foreign:
            return
        answers = [language(tag).booleans.get(key(text.strip(" ."))) for tag, text in ((self.left.tag, one.text), (self.right.tag, two.text))]
        if None not in answers:
            if answers[0] != answers[1]:
                place = " in ".join(quote(x) for x in (one.attrs.get("row_name"), one.attrs.get("column_name")) if x)
                self.add("meaning", "High", f"The cell {quote(one.text)}{f' of {place}' if place else ''} says {quote(two.text)} in the {name_of(self.right.tag)} version", one, two)
            return
        self.compare(senses[0][left], senses[1][right], one, two, "The cell")

    def _order(self, groups: Sequence[Group]) -> None:
        """Steps that stand in another order."""
        lists: dict[object, list[int]] = defaultdict(list)
        for group in groups:
            for piece in group.left[:1]:
                unit = self.left.units[piece.unit]
                if unit.form == "list_item" and unit.attrs.get("ordered") and self.right.units[group.right[0].unit].form == "list_item" and piece.unit not in lists[unit.attrs.get("list")]:
                    lists[unit.attrs.get("list")].append(piece.unit)
        for members in lists.values():
            members.sort()
            places = [self.stands[i] for i in members]
            wrong = next((n for n in range(1, len(places)) if places[n] < places[n - 1]), None)
            if wrong is not None:
                one, before = self.left.units[members[wrong]], self.left.units[members[wrong - 1]]
                self.add("order", "High", f"The step {quote(before.text)} comes after {quote(one.text)} in the {name_of(self.right.tag)} version", before, self.right.units[places[wrong]], text=before.text)

    def _untranslated(self) -> None:
        """Passages in the original language. A whole section or page is one point."""
        units, name = self.right.units, name_of(self.left.tag)
        spoken = [i for i, u in enumerate(units) if u.form != "code" and re.search(r"[^\W\d_]{2}", _CODE.sub("", u.text))]
        if self.foreign and len(self.foreign) >= 0.8 * len(spoken):
            self.add("untranslated", "Medium", f"The page is still in {name}", None, units[min(self.foreign)])
            self.kept = True
            return
        done: set[int] = set()
        for index in sorted(self.foreign):
            if index in done:
                continue
            unit, members = units[index], [index]
            if unit.form == "heading":
                end = next((k for k in range(index + 1, len(units)) if units[k].form == "heading" and units[k].attrs["level"] <= unit.attrs["level"]), len(units))
                inner = [k for k in range(index + 1, end) if k in spoken]
                members += inner if all(k in self.foreign for k in inner) else []
            elif unit.attrs.get("table"):
                members = [k for k in self.foreign if units[k].attrs.get("table") == unit.attrs["table"] and units[k].attrs["row"] == unit.attrs["row"]]
            done.update(members)
            what = f"The section {quote(unit.text)} with {len(members) - 1} passage{'s' if len(members) != 2 else ''} is" if len(members) > 1 and unit.form == "heading" else f"{quote(' | '.join(units[k].text for k in sorted(members)))} is"
            source = next((self.left.units[i] for i, j in self.stands.items() if j == index), None)
            self.add("untranslated", "High" if unit.attrs.get("notice") in SEVERE else "Medium", f"{what} still in {name}", source, unit)

    def _kept(self, piece: Piece, source: Unit | None) -> None:
        """A sentence in the original language among translated ones."""
        unit = self.right.units[piece.unit]
        self.add("untranslated", "High" if unit.attrs.get("notice") in SEVERE else "Medium", f"{quote(piece.text)} is still in {name_of(self.left.tag)}", source, unit, shown=piece.text)

    def _links(self) -> None:
        """Links and pictures. One that stands in a missing passage is no further defect."""
        kept = lambda ref: next((i for i, u in enumerate(self.left.units) if u.start <= ref.start < max(u.end, u.start + 1)), None)  # noqa: E731
        there = Counter()
        name = name_of(self.right.tag)
        for ref in self.right.links:
            target, other = self.context.target(ref.target, True)
            there[target] += 1
            if other:
                self.result.points.append(Point("link", "Low", ref.text, f"{quote(ref.text)} leads to {ref.target}, the {name_of(self.left.tag)} page, although there is one in {name}", None, ref.target, ref.line))
        for ref in self.left.links:
            target = self.context.target(ref.target, False)[0]
            if there[target] > 0:
                there[target] -= 1
                continue
            if not target or there[""] > 0:  # One of the two leads to a file that could not be read.
                there[""] -= bool(target)
                continue
            unit = kept(ref)
            if unit is None or unit in self.lost or self.stands.get(unit) in self.foreign:
                continue
            place = self.right.units[self.stands[unit]] if unit in self.stands else None
            self.result.points.append(Point("link", "Medium", ref.text, f"The link {quote(ref.text)} to {ref.target} is missing in the {name} version", ref.line, place.text if place else "", place.line if place else None))
        used: set[int] = set()
        base = lambda src: re.sub(r"[?#].*", "", src).rpartition("/")[2]  # noqa: E731
        for number, ref in enumerate(self.left.pictures):
            free = [n for n in range(len(self.right.pictures)) if n not in used]
            hit = next((n for n in free if base(self.right.pictures[n].target) == base(ref.target)), None)
            if hit is None and len(self.left.pictures) == len(self.right.pictures) and number in free:
                hit = number  # A picture for each language has its own file.
            if hit is None and next((n for n in range(len(self.left.units) - 1, -1, -1) if self.left.units[n].start <= ref.start), -1) in self.lost:
                continue
            if hit is None:
                self.result.points.append(Point("image", "Medium", ref.text or ref.target, f"The picture {quote(ref.text or ref.target)} is missing in the {name} version", ref.line))
                continue
            used.add(hit)
            other = self.right.pictures[hit]
            if ref.text and not other.text:
                self.result.points.append(Point("image", "Low", ref.text, f"The picture {quote(ref.text)} has no description in the {name} version", ref.line, other.target, other.line))
            elif ref.text and foreign(other.text, self.right.tag, self.left.tag, ref.text):
                self.result.points.append(Point("image", "Low", ref.text, f"The description {quote(other.text)} of a picture is still in {name_of(self.left.tag)}", ref.line, other.text, other.line))

    def _settings(self) -> None:
        """Title, description and other texts in the settings of the page."""
        name = name_of(self.right.tag)
        for key_, (text, line) in self.left.settings.items():
            kind = "title" if key_ in ("title", "sidebar_label", "nav_title", "linkTitle", "short_title", "og:title") else "description" if key_ in ("description", "summary", "og:description") else ""
            if not kind:
                continue
            severity = "Medium" if key_ == "title" else "Low"
            other = self.right.settings.get(key_)
            if other is None:
                self.result.points.append(Point(kind, severity, text, f"The {key_} {quote(text)} is missing in the {name} version", line))
            elif foreign(other[0], self.right.tag, self.left.tag, text):
                if not self.kept:
                    self.result.points.append(Point(kind, severity, text, f"The {key_} {quote(other[0])} is still in {name_of(self.left.tag)}", line, *other))
            else:
                unit = Unit(kind, text, text, line, 0)
                self.compare(Sense(text, self.left.tag, self.right.tag), Sense(other[0], self.right.tag, self.left.tag), unit, Unit(kind, other[0], other[0], other[1], 0), f"The {key_}")

    def run(self) -> Compared:
        self.lost: set[int] = set()  # passages of the original without a counterpart
        left, right = self.left.units, self.right.units
        self._mark()
        groups, missing, extra = self._align()
        for group in groups:
            for piece in group.left:
                self.stands.setdefault(piece.unit, group.right[0].unit)
        self.lost = {p.unit for p in missing if p.unit not in self.stands} - {p.unit for x, _ in self.unmatched for p in x}
        for group in groups:
            one, two = left[group.left[0].unit], right[group.right[0].unit]
            if one.form == "code":
                for kind, before, after in _example(one, two):
                    told = f"The example line {quote(before)} became {quote(after)}" if before and after else f"The example line {quote(before)} is missing" if before else f"The example has the additional line {quote(after)}"
                    self.add(kind, "High", told, one, two, text=before or after, shown=after)
            elif not any(p.foreign for p in group.right):
                self._pair(group)
            else:
                for piece in group.right:
                    if piece.foreign and piece.unit not in self.foreign:
                        self._kept(piece, one)
        self._tables()
        asked = [p for p in missing if not self.foreign and not self.blind and p.unit not in self.lost and self._doubtful(p, 0, groups)]
        for piece in asked:
            self._wonder(piece, left[piece.unit], right[self.stands[piece.unit]])
        for piece in missing:
            if piece.unit not in self.lost and not self.foreign and not any(piece is x for x in asked):
                self.add("missing", gravity(piece.text, self.left.tag, left[piece.unit].attrs.get("notice", "")), f"The sentence {quote(piece.text)} is missing in the {name_of(self.right.tag)} version", left[piece.unit], right[self.stands[piece.unit]], text=piece.text)
        for lost, more in self.unmatched:
            self._ask(lost, more)
        self.result.points += lost_points(left, {i for i in self.lost if left[i].form != "label"}, "", self.left.tag, f"is missing in the {name_of(self.right.tag)} version")
        self._order(groups)
        for piece in extra:
            if piece.foreign and piece.unit not in self.foreign:
                self._kept(piece, None)
        self._added([p for p in extra if p.unit in self.foreign or not p.foreign if self.blind or not self._doubtful(p, 1, groups)])
        for index, unit in enumerate(right):
            if index not in self.foreign and unit.form != "code":
                self._language(unit)
        self._untranslated()
        self._links()
        self._settings()
        self._settle()
        if self.blind:
            other = self.right.tag if language(self.right.tag) is GENERIC else self.left.tag
            self.result.points = [replace(p, open=True) if p.kind in ("missing", "section", "added") else p for p in self.result.points]
            self.result.points.append(Point("unread", "Medium", other, f"There is no vocabulary for {name_of(other)}, so only figures, code, links and the number of passages were compared", open=True, cause=f"unread {other}"))
        weak = sorted((g for g in groups if g.weak), key=lambda g: (g.left[0].unit, g.left[0].start))
        weak = weak if len(weak) > max(2, WEAK * len(groups)) else [g for g in weak if self._unproven(g)]
        weak = sorted([*weak, *(x for g in groups if not g.weak for x in self._silent(g))], key=lambda g: (g.left[0].unit, g.left[0].start))
        if not self.blind and weak:
            quoted = ", ".join(quote(" ".join(p.text for p in g.left), 80) for g in weak[:NAMED])
            self.result.points.append(Point("unread", "Medium", "place", f"KazProof compared the numbers, denials and conditions here, not the words. {len(weak)} of {len(groups)} passages share too few words to tell whether both say the same: {quoted}",
                                            left[weak[0].left[0].unit].line, open=True))
        self.result.found = sum(1 for i in range(len(left)) if i in self.stands)
        return self.result

    def _silent(self, group: Group) -> list[Group]:
        """Sentences that were joined with others and share no word with the other side."""
        if len(group.left) < 2 or self.left.units[group.left[0].unit].form == "code" or any(p.foreign for p in group.right):
            return []
        other = _joined([p.sense for p in group.right])
        pool = frozenset().union(*(x for _, x in other.ideas), *other.known, frozenset())
        return [Group([p], group.right, weak=True) for p in group.left if len(words := _content(p.sense)) > 2 and not any(x & pool for _, x in words) and not p.sense.values & other.values and not set(p.sense.codes) & set(other.codes)]

    @staticmethod
    def _unproven(group: Group) -> bool:
        """Whether a pair has enough words that somebody would have to compare. A short one says little beside its figures."""
        return min(len(_content(_joined([p.sense for p in side]))) for side in (group.left, group.right)) >= WORDS

    def _doubtful(self, piece: Piece, side: int, groups: Iterable[Group]) -> bool:
        """Whether the sentence that stands for a neighbour can say this as well. Nobody can tell without knowing its words."""
        near = [g for g in groups if any(p.unit == piece.unit for p in (g.right if side else g.left))]
        for group in near:
            mine, theirs = (_joined([p.sense for p in x]) for x in ((group.right, group.left) if side else (group.left, group.right)))
            if max(_room(piece.sense, mine, theirs)) >= 0.34:
                if side:
                    self._wonder(piece, self.left.units[group.left[0].unit], self.right.units[piece.unit], added=True)
                return True
        return False

    def _wonder(self, piece: Piece, one: Unit, two: Unit, added: bool = False) -> None:
        name = name_of(self.right.tag)
        if added:
            self.add("added", "Low", f"The sentence {quote(piece.text)} of the {name} version could not be found in the original. A sentence beside it can say the same", None, two, shown=piece.text, open=True)
        else:
            self.add("missing", "Medium", f"The sentence {quote(piece.text)} could not be found in the {name} version. A sentence beside it can say the same", one, two, text=piece.text, open=True)

    def _ask(self, lost: list[Piece], more: list[Piece]) -> None:
        """Sentences of both sides at the same place. If each side has one value of the same kind there, these are compared."""
        one, two = _joined([p.sense for p in lost]), _joined([p.sense for p in more])
        units = self.left.units[lost[0].unit], self.right.units[more[0].unit]
        said = dict(left=units[0], right=units[1], text=squash(one.text), shown=squash(two.text))
        name = name_of(self.right.tag)
        figures = _figures(one, two)
        if len(figures.wrong) == figures.alike == 1 and not figures.alone:
            self.add("value", "High", f"The passage {quote(one.text)} says {figures.wrong[0][0]}, the {name} version says {figures.wrong[0][1]}", **said)
            return
        self.add("missing", "Medium", f"The passage {quote(one.text)} could not be matched. At its place the {name} version says {quote(two.text)}", open=True, **said)

    def _added(self, extra: Sequence[Piece]) -> None:
        for index in dict.fromkeys(p.unit for p in extra):
            unit = self.right.units[index]
            text = squash(" ".join(p.text for p in extra if p.unit == index))
            if index in self.foreign or unit.form == "label":
                continue
            sense = Sense(text, self.right.tag, self.left.tag, unit.codes)
            grave = bool(sense.facts or sense.numbers or duty(text, self.right.tag)) or unit.attrs.get("notice") in SEVERE
            point = self.add("added", "Medium" if grave else "Low", f"{'The heading' if unit.form == 'heading' else 'The passage'} {quote(text)} has no original", None, unit, shown=text)
            self.gaps += [Gap(point, extra=f"value {f.base}") for f in sense.facts]

    def _settle(self) -> None:
        """A figure that one sentence lost and another one has. It can belong to something else now, so a person has to look."""
        gone: set[int] = set()
        for gap in self.gaps:
            there = next((g for g in self.gaps if g.extra == gap.lost and id(g.point) not in gone and g.point.shown), None) if gap.lost else None
            if there is not None:
                gone |= {id(gap.point), *([id(there.point)] if there.point.kind == "value" else [])}
                self.result.points.append(replace(gap.point, severity="Medium", open=True, shown=there.point.shown, shown_line=there.point.shown_line,
                                                  told=gap.point.told.replace("which the", "the").replace("version leaves out", f"version says it in {quote(there.point.shown)}")))
        self.result.points = [p for p in self.result.points if id(p) not in gone]


def compare(left: Version, right: Version, context: Context | None = None) -> Compared:
    """`left` is the original, `right` its version in another language."""
    return Comparison(left, right, context or Context()).run()
