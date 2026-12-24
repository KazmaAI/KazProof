"""Find statements about the same subject. An index over their words replaces comparing every pair."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache
from hashlib import blake2b
from heapq import heappop, heappush
from itertools import count
from math import log
import re

from ..domain.scope import Scope
from ..extract.languages import folded, key, language
from ..extract.quantities import Fact, facts, label_unit, named, rhythms
from ..extract.text import squash

NEAR = 0.42  # below this, two statements are not about the same subject
SURE = 0.6
CANDIDATES = 8
SERIES = 4  # so many statements that differ in one word only are about different things, and this word names them
FRAME = 2  # words that they have in common at least
CROWD = 64  # a longer series does not say which of its words are alternatives
_LONG, _MANY, _STEPS, _LEAST, _PAIRS = 4000, 1000, 2000, 0.15, 10000  # places to read one by one, places worth sorting out, combinations to look at, share of the weight that has to be common, results to keep
_TOKEN = re.compile(r"[^\W_](?:[^\W_]|['\u2019\u0300-\u036f\u064b-\u065f\u0670](?=\w)|[\u064b-\u065f\u0670])*")
_QUALIFIER, _CONTEXT, _FOREIGN, _MEASURE, _APART = 0.4, 0.8, 0.5, 0.5, 0.25
_NAMED = ("plan", "edition", "version", "region", "audience", "tenant", "platform")


@lru_cache(maxsize=65536)
def stems(text: str, tag: str) -> tuple[str, ...]:
    """Folded base forms of the words that carry meaning. Numbers count, too."""
    pack = language(tag)
    return tuple(s for w in _TOKEN.findall(text) if key(w) not in pack.stop and (s := pack.stem(w)) not in pack.stop)


def likeness(left: Sequence[str], right: Sequence[str]) -> float:
    if not left or not right:
        return 0.0
    common = sum((Counter(left) & Counter(right)).values())
    return 2 * common / (len(left) + len(right))


@lru_cache(maxsize=65536)
def concepts(text: str, tag: str) -> tuple[frozenset[str], int, frozenset[str]]:
    """Words of a text as stems that several languages share, the number of denials such as `disabled`, and stems without a translation."""
    pack, found, denied, foreign = language(tag), set(), 0, set()
    for word in _TOKEN.findall(text):
        plain = key(word)
        if any(re.fullmatch(p, plain) for p in (pack.conditions, pack.exceptions, *(q for q, _ in pack.quantifiers))):
            continue
        if plain in pack.stop or plain in pack.auxiliaries or word.isdigit() or pack.word(pack.numbers, word) is not None:
            continue
        stem = pack.stem(word)
        if stem in pack.stop:
            continue
        if stem in pack.opposites or plain in pack.opposites:
            stem, denied = pack.opposites.get(stem) or pack.opposites[plain], denied + 1
        name = pack.concept(word) if stem == pack.stem(word) else pack.concepts.get(stem, stem)
        found.add(name)
        if pack.tag != "en" and name == stem:
            foreign.add(name)
    return frozenset(found), denied, frozenset(foreign)


_TIME = ("duration", "calendar", "workday")
_IMPLIED = {kind: frozenset(language("en").stem(w) for w in words.split()) for kind, words in {
    "time": "time duration long period", "money": "price fee amount sum", "data": "size space", "ratio": "rate share"}.items()}


def measure(fact: Fact) -> str:
    """Months, days and business days all measure time, although no exact conversion exists."""
    return "number" if fact.kind == "unlimited" else "time" if fact.family in _TIME else fact.family


@lru_cache(maxsize=65536)
def unvalued(text: str, tag: str) -> str:
    """The text without its values and their units, and without what it says about how often and on which day something happens."""
    for item in sorted({(x.start, x.end) for x in (*facts(text, tag), *rhythms(text, tag), *named(text, tag))}, reverse=True):
        text = text[:item[0]] + " " * (item[1] - item[0]) + text[item[1]:]
    return text


@dataclass(frozen=True)
class Passage:
    """One statement as the comparison needs it. `scope` includes what its page and source say."""

    id: str
    source: str
    path: str
    text: str
    tag: str
    said: str = ""  # the exact words, if `text` shows more
    place: int = 0
    scope: Scope = field(default_factory=Scope)
    context: tuple[str, ...] = ()
    modality: str = "is"
    polarity: str = "positive"
    quantifier: str | None = None
    conditions: tuple[str, ...] = ()
    exceptions: tuple[str, ...] = ()
    form: str = "paragraph"
    procedure: bool = False
    order: int | None = None
    codes: tuple[str, ...] = ()
    terms: Mapping[str, str] = field(default_factory=dict)  # project terms by the name used, the same in every language
    headed: Mapping[str, str] = field(default_factory=dict)  # the terms in its headings and labels
    document: str | None = None
    state: str = "current"

    @property
    def at(self) -> tuple[str, str, int, str]:
        """What puts passages in an order. The name comes last, because it depends on what a workspace saw first."""
        return self.source, self.path, self.place, self.id

    @property
    def section(self) -> tuple[str, str, tuple[str, ...]]:
        return self.source, self.path, self.context

    @cached_property
    def main(self) -> str:
        """The assertion without its conditions and exceptions. Every other character keeps its position."""
        text = self.text
        for phrase in (*self.conditions, *self.exceptions):
            text = text.replace(phrase, " " * len(phrase))
        return text if _TOKEN.search(text) else self.text

    @cached_property
    def wording(self) -> str:
        """The exact words without differences in case, spacing or the final stop."""
        return folded(squash(self.said or self.text))[0].rstrip(".")

    @cached_property
    def words(self) -> Mapping[str, float]:
        """Weight of each word. Conditions and exceptions count less, because a page may leave them out."""
        body, _, foreign = concepts(unvalued(self.main, self.tag), self.tag)
        result = {w: _FOREIGN if w in foreign else 1.0 for w in sorted(body)}
        for kind in self.measures:  # What is measured identifies a statement. How much is what gets compared.
            result = {w: v for w, v in result.items() if w not in _IMPLIED.get(kind, ())} | {f"unit:{kind}": _MEASURE}
        paced = {language("en").stem(u) for f in self.values for u in f.per}
        result = {w: _QUALIFIER if w in paced else v for w, v in result.items()}
        for phrase in (*self.conditions, *self.exceptions):
            for word in sorted(concepts(unvalued(phrase, self.tag), self.tag)[0]):
                result.setdefault(word, _QUALIFIER)
        for name in self.terms:
            for word in concepts(name, self.tag)[0]:
                result.pop(word, None)
        return result | {f"term:{t}": 1.0 for t in self.terms.values()}

    @cached_property
    def measures(self) -> tuple[str, ...]:
        paces = rhythms(self.main, self.tag)
        steady = {x.stated.start for x in paces if x.stated}  # `Every seven days` and `weekly` measure the same.
        found = {measure(f) for f in self.values if (f.unit or f.kind in ("date", "clock")) and f.start not in steady}
        return tuple(sorted(found | {x.kind for x in named(self.main, self.tag)} | ({"rhythm"} if paces else set())))

    @cached_property
    def around(self) -> frozenset[str]:
        found = {f"term:{t}" for t in self.headed.values()}
        for label in self.context:
            found |= concepts(label, self.tag)[0]
        return frozenset(found) - self.words.keys()

    def alone(self, other: Passage) -> set[str]:
        """The words that say what this statement is about and that the other one lacks, also in its headings."""
        return {w for w in self.words.keys() - other.words.keys() - other.around if self.words[w] > _QUALIFIER}

    @cached_property
    def denied(self) -> bool:
        """`not included` and `excluded` mean the same."""
        return ((self.polarity == "negative" or self.modality == "must_not") + concepts(self.main, self.tag)[1]) % 2 == 1

    @cached_property
    def values(self) -> tuple[Fact, ...]:
        """Values outside of the exceptions, in the order of the text."""
        text = self.text
        for phrase in self.exceptions:
            text = text.replace(phrase, " " * len(phrase))
        found = facts(text, self.tag)
        if self.form == "cell" and (single := [f for f in found if f.kind == "number" and f.start >= len(text) - len(self.said)]) and all(f.unit is None for f in single):
            unit = label_unit(self.context[-1], self.tag) if self.context else None
            found = [replace(f, unit=unit) if f in single else f for f in found]
        return tuple(found)


@lru_cache(maxsize=65536)
def _number(word: str) -> int:
    return int.from_bytes(blake2b(word.encode("utf-8"), digest_size=8).digest(), "big")


class Series:
    """Finds the words that name one of several things, such as the warehouse in a list of rules with one for each warehouse.

    A sentence without one of its words is a frame. Two wordings of the same rule share a frame, too, so two or three sentences in it say nothing.
    """

    def __init__(self, passages: Iterable[Passage]):
        sentences = {frozenset(p.words) for p in passages if sum(not w.startswith("unit:") for w in p.words) > FRAME}  # The same sentence at several places counts once.
        counted: Counter[int] = Counter()
        for words in sentences:
            whole = sum(map(_number, words))
            counted.update(whole - _number(w) for w in words)
        found: dict[int, set[str]] = {k: set() for k, n in counted.items() if n >= SERIES}
        del counted
        for words in sentences:
            whole = sum(map(_number, words))
            for word in words:
                if (names := found.get(whole - _number(word))) is not None:
                    names.add(word)
        self._others: dict[str, set[str]] = defaultdict(set)
        for names in found.values():
            for word in names if len(names) <= CROWD else ():
                self._others[word] |= names
        self._frames = found.keys()

    def _names(self, passage: Passage, word: str) -> bool:
        return sum(map(_number, passage.words)) - _number(word) in self._frames

    def apart(self, left: Passage, right: Passage) -> bool:
        """Whether each of them has a word that the other one lacks, and these words name different things here or in another series."""
        mine, theirs = left.alone(right), right.alone(left)
        if not mine or not theirs:
            return False
        return any(not theirs.isdisjoint(self._others.get(w, ())) for w in mine) or any(self._names(left, w) for w in mine) or any(self._names(right, w) for w in theirs)


class Index:
    """Weights depend on how common a word is among all passages that are compared with each other."""

    def __init__(self, governing: Iterable[Passage], others: Iterable[Passage] = ()):
        self.passages = sorted(governing, key=lambda p: p.at)
        everything = [*self.passages, *others]
        seen = Counter(w for p in everything for w in p.words)
        size = max(2, len(everything))
        self._common = {w: 1 + log(size / n) / log(size) for w, n in seen.items()}
        self._postings: dict[str, list[int]] = defaultdict(list)
        for number, passage in enumerate(self.passages):
            for word in passage.words:
                self._postings[word].append(number)
        self._often = max(200, len(self.passages) // 10)
        self._everything: Sequence[Passage] = everything
        self._weighed: dict[str, tuple[dict[str, float], float]] = {}
        self._sets: dict[str, frozenset[int]] = {}
        self._pairs: dict[tuple[str, str], frozenset[int]] = {}

    @cached_property
    def series(self) -> Series:
        return Series(self._everything)

    def weight(self, word: str) -> float:
        return self._common.get(word, 2.0)

    def score(self, left: Passage, right: Passage) -> float:
        """Share of the words that both have. A word of one may also stand in the headings above the other."""
        (mine, own), (theirs, all_) = self._share(left, right), self._share(right, left)
        if not own or not all_:
            return 0.0
        if (left.form == "cell") != (right.form == "cell"):  # A cell has few words, so it matters more that the sentence has them.
            cell, sentence = (mine / own, theirs / all_) if left.form == "cell" else (theirs / all_, mine / own)
            result = 0.65 * cell + 0.35 * sentence
        else:
            result = (mine + theirs) / (own + all_)
        if not set(left.measures) & set(right.measures):
            if left.measures and right.measures:
                result -= _APART
            elif left.form == "cell" and left.measures or right.form == "cell" and right.measures:
                result -= _APART  # An amount in a table needs an amount to compare it with.
        mine, theirs = left.scope.dims, right.scope.dims
        same = mine and theirs and any(mine.get(n) and mine.get(n) == theirs.get(n) for n in _NAMED)
        return max(0.0, min(1.0, result + (0.08 if same else 0.0)))

    def _share(self, one: Passage, other: Passage) -> tuple[float, float]:
        """The weight of the words that the other one has as well, and of all."""
        if one.id not in self._weighed:
            values = {w: v * self.weight(w) for w, v in one.words.items()}
            self._weighed[one.id] = values, sum(values.values())
        values, total = self._weighed[one.id]
        got, words, around = 0.0, other.words, other.around
        for word, value in values.items():
            if word in words:
                got += value
            elif word in around:
                got += value * _CONTEXT
        return got, total

    def _choose(self, passage: Passage, most: int) -> list[int]:
        """The passages that share the heaviest words. Words that occur nearly everywhere cannot select one on their own."""
        rough: dict[int, float] = defaultdict(float)
        words = sorted((w for w in passage.words if w in self._postings), key=lambda w: (len(self._postings[w]), w))
        if sum(len(self._postings[w]) for w in words[:2]) > _LONG or sum(n for w in words if (n := len(self._postings[w])) <= self._often) > _LONG:
            return self._strongest(passage, words, most)
        for position, word in enumerate(words):
            places = self._postings[word]
            if len(places) > self._often and position >= 2 and rough:
                break
            value = self.weight(word) * passage.words[word]
            for number in places:
                rough[number] += value
        return sorted(sorted(rough), key=rough.__getitem__, reverse=True)[:most]  # Of equal ones the first stays first.

    def _strongest(self, passage: Passage, words: list[str], most: int) -> list[int]:
        """The same choice for words with long lists. It looks at combinations of words, the heaviest first, so it never reads whole lists one by one."""
        values = [self.weight(w) * passage.words[w] for w in words]
        rest = [0.0] * (len(words) + 1)  # what the words from here on can add
        for at in range(len(words) - 1, -1, -1):
            rest[at] = rest[at + 1] + values[at]
        result: dict[int, None] = {}
        steps = count()
        waiting: list[tuple[float, int, int, float, frozenset[int] | None, str]] = [(-rest[0], next(steps), 0, 0.0, None, "")]  # the last entry names the word whose whole list this is
        while waiting and len(result) < most:
            bound, step, at, got, found, whole = heappop(waiting)
            if step > _STEPS or -bound < _LEAST * rest[0]:
                break
            if at == len(words):
                result.update(dict.fromkeys(sorted(found or ())[:most]))
                continue
            places = self._places(words[at])
            with_it = places if found is None else self._both(whole, words[at]) if whole else found & places
            if with_it:
                heappush(waiting, (bound, next(steps), at + 1, got + values[at], with_it, words[at] if found is None else ""))
            many = found is None or len(found) > _MANY
            without = found if found is None or many else found - places
            if without or found is None and rest[at + 1]:
                heappush(waiting, (-(got + rest[at + 1]), next(steps), at + 1, got, without, whole if many else ""))
        return [*result][:most]

    def _both(self, one: str, other: str) -> frozenset[int]:
        """The places with both words. The same two occur in many questions."""
        if (one, other) not in self._pairs:
            if len(self._pairs) >= _PAIRS:
                self._pairs.clear()
            self._pairs[one, other] = self._places(one) & self._places(other)
        return self._pairs[one, other]

    def _places(self, word: str) -> frozenset[int]:
        if word not in self._sets:
            self._sets[word] = frozenset(self._postings[word])
        return self._sets[word]

    def nearest(self, passage: Passage, *, least: float = NEAR, limit: int = CANDIDATES) -> list[tuple[float, Passage]]:
        """Best passages first."""
        best = self._choose(passage, limit * 8)
        scored = [(round(self.score(self.passages[n], passage), 6), n) for n in best if self.passages[n].id != passage.id]
        close = [(s, self.passages[n]) for s, n in sorted(scored, key=lambda x: (-x[0], x[1])) if s >= least]
        return [(s, p) for s, p in close if not self.series.apart(p, passage)][:limit]
