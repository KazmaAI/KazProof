"""Find statements about the same subject. An index over their words replaces comparing every pair."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache
from math import log
import re

from ..domain.scope import Scope
from ..extract.languages import folded, key, language
from ..extract.quantities import Fact, facts, label_unit, named, rhythms
from ..extract.text import squash

NEAR = 0.42  # below this, two statements are not about the same subject
SURE = 0.6
CANDIDATES = 8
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


class Index:
    """Weights depend on how common a word is among all passages that are compared with each other."""

    def __init__(self, governing: Iterable[Passage], others: Iterable[Passage] = ()):
        self.passages = sorted(governing, key=lambda p: (p.source, p.path, p.place, p.id))
        everything = [*self.passages, *others]
        seen = Counter(w for p in everything for w in p.words)
        size = max(2, len(everything))
        self._common = {w: 1 + log(size / n) / log(size) for w, n in seen.items()}
        self._postings: dict[str, list[int]] = defaultdict(list)
        for number, passage in enumerate(self.passages):
            for word in passage.words:
                self._postings[word].append(number)
        self._often = max(200, len(self.passages) // 10)

    def weight(self, word: str) -> float:
        return self._common.get(word, 2.0)

    def score(self, left: Passage, right: Passage) -> float:
        """Share of the words that both have. A word of one may also stand in the headings above the other."""
        shares = []
        for one, other in ((left, right), (right, left)):
            got = total = 0.0
            for word, value in one.words.items():
                value *= self.weight(word)
                total += value
                got += value if word in other.words else value * _CONTEXT if word in other.around else 0.0
            shares.append((got, total))
        (mine, own), (theirs, all_) = shares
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
        same = any(left.scope.dims.get(n) and left.scope.dims.get(n) == right.scope.dims.get(n) for n in _NAMED)
        return max(0.0, min(1.0, result + (0.08 if same else 0.0)))

    def nearest(self, passage: Passage, *, least: float = NEAR, limit: int = CANDIDATES) -> list[tuple[float, Passage]]:
        """Best passages first. Words that occur nearly everywhere cannot select one on their own."""
        rough: dict[int, float] = defaultdict(float)
        words = sorted(passage.words, key=lambda w: len(self._postings.get(w, ())))
        for position, word in enumerate(words):
            places = self._postings.get(word, ())
            if len(places) > self._often and position >= 2 and rough:
                break
            value = self.weight(word) * passage.words[word]
            for number in places:
                rough[number] += value
        best = sorted(rough, key=lambda n: (-rough[n], n))[:limit * 8]
        scored = [(round(self.score(self.passages[n], passage), 6), n) for n in best if self.passages[n].id != passage.id]
        return [(s, self.passages[n]) for s, n in sorted(scored, key=lambda x: (-x[0], x[1])) if s >= least][:limit]
