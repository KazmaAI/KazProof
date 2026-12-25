"""The places that speak most of what a sentence speaks of, for somebody who has to judge it. A proposal where to look, and no evidence."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from math import log, sqrt
import re

from ..compare.matching import concepts
from ..domain import records as r
from ..domain.errors import InvalidInput
from ..evidence.links import PAIRED, TRANSLATED
from ..evidence.view import View
from ..extract.languages import language
from ..project import Project
from ..storage.store import Store
from .capture import current_view

DECIDING = ("obligation", "behavior", "measurement")  # roles of sources that can show whether a page is right
LARGEST, MOST = 400_000, 120_000  # bytes of one file and lines of all files that are searched
HEADED, CARRIED = 0.4, 0.7  # weight of a word in a heading, and of one that only the page in the other language has
LEAST = 0.18  # share of the weight that has to be common
_PARTS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+|[^\W\d_A-Za-z]+")


@dataclass(frozen=True)
class Place:
    source: str
    path: str
    line: int | None
    text: str
    language: str = ""
    occurrence: str = ""
    at: str = ""
    inner: int | None = None  # the line in the text that was read out of a file without lines
    under: tuple[str, ...] = ()


@dataclass
class _Entry:
    place: Place
    words: Mapping[str, float]


@lru_cache(maxsize=65536)
def _stem(word: str) -> str:
    pack = language("en")
    stem = pack.stem(word)
    return "" if word in pack.stop or stem in pack.stop else stem


def _code(line: str) -> dict[str, float]:
    return {s: 1.0 for w in _PARTS.findall(line) if len(w) > 1 or w.isdigit() if (s := _stem(w.lower()))}


def numbers(text: str) -> set[str]:
    return {str(int(x)) for x in re.findall(r"\d+", text) if len(x) < 12}


def _words(claim: r.Claim) -> dict[str, float]:
    found = {w: HEADED for label in claim.context for w in concepts(label, claim.language)[0]}
    return found | {w: 1.0 for w in concepts(claim.text, claim.language)[0]} | {n: 0.6 for n in numbers(claim.text)}


def deciding(project: Project) -> set[str]:
    """Sources that can show whether a page is right."""
    ruling = {n for rule in project.rules for n in rule.authority}
    return {s.id for s in project.sources if s.role in DECIDING or s.id in ruling}


@dataclass
class Nearby:
    store: Store
    project: Project
    cut: list[str] = field(default_factory=list)  # what was too large to be searched
    leave: frozenset[str] = frozenset()  # sources that the reader sees whole, so nobody has to look for places in them

    def __post_init__(self) -> None:
        self.deciding = deciding(self.project)
        self._entries: list[_Entry] | None = None
        self._views: dict[str, View | None] = {}
        self._holding: dict[str, list[int]] = defaultdict(list)
        self._pages: dict[tuple[str, str], list[tuple[r.Occurrence, r.Claim]]] = {}
        self._versions: dict[tuple[str, str], list[tuple[str, str]]] | None = None

    def view(self, source: str) -> View | None:
        if source not in self._views:  # One question after another reads the same files.
            self._views[source] = current_view(self.store, r.named_id("source", source))
        return self._views[source]

    # What is searched ----------------------------------------------------------------------------------------------

    def _index(self) -> list[_Entry]:
        if self._entries is not None:
            return self._entries
        found: list[_Entry] = []
        for name in sorted(self.deciding - self.leave):
            ident, read = r.named_id("source", name), set()
            for item in self.store.referrers(ident, kind="occurrence", role="source"):
                if item.state in ("removed", "draft", "archived") or item.method in PAIRED or item.status != "resolved":
                    continue
                claim, path = self.store.get(item.claim), item.locator.path or item.path
                read.add(path)
                found.append(_Entry(Place(name, path, item.locator.line, claim.text, claim.language, item.id, item.locator.inside, item.locator.start_line, claim.context), _words(claim)))
            view, lines = self.view(name), 0
            for path in view.entries if view else ():
                if path in read:
                    continue
                try:
                    if len(view.body(path)) > LARGEST or lines > MOST:
                        self.cut.append(f"{name}/{path}")
                        continue
                    text = view.text(path)
                    whole = view.transcript(path) is None
                    for n in range(1, text.line_count + 1):
                        if words := _code(line := text.line(n)):
                            found.append(_Entry(Place(name, path, n if whole else None, line.strip()[:400], inner=n), words))
                    lines += text.line_count
                except InvalidInput:
                    continue  # What cannot be read is told by the check.
        for n, entry in enumerate(found):
            for word in entry.words:
                self._holding[word].append(n)
        self._entries = found
        return found

    def _rank(self, words: Mapping[str, float], besides: tuple[str, str]) -> list[tuple[float, _Entry]]:
        entries = self._index()
        rare = {w: log(1 + len(entries) / len(held)) for w in words if (held := self._holding.get(w))}
        whole = sum(rare[w] * words[w] for w in rare) or 1.0
        scores: Counter[int] = Counter()
        for word, weight in rare.items():
            if len(self._holding[word]) * 3 > len(entries) > 30:
                continue  # It stands nearly everywhere.
            for n in self._holding[word]:
                scores[n] += weight * min(words[word], entries[n].words[word])
        result = []
        for n, score in scores.items():
            entry = entries[n]
            if (entry.place.source, entry.place.path) == besides or score / whole < LEAST:
                continue
            result.append((score / sqrt(1 + 0.15 * len(entry.words)), entry))
        return sorted(result, key=lambda x: (-x[0], x[1].place.source, x[1].place.path, x[1].place.line or 0))

    # Two languages -------------------------------------------------------------------------------------------------

    def versions(self, source: str, path: str) -> list[tuple[str, str]]:
        """The same page in other languages, by source and path."""
        if self._versions is None:
            pages: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
            for item in self.store.heads("occurrence", method=TRANSLATED):
                for binding in self.store.referrers(r.split_ref(item.claim)[0], kind="binding"):
                    selector = self.store.get(binding.selector)
                    if item.state != "removed" and selector.form == "counterpart":
                        one, other = (item.source.partition(":")[2], item.path), (selector.source.partition(":")[2], selector.path)
                        pages[one].append(other)
                        pages[other].append(one)
            self._versions = pages
        return self._versions.get((source, path), [])

    def on_page(self, source: str, path: str) -> list[tuple[r.Occurrence, r.Claim]]:
        """The statements of a page in the order of reading."""
        if (source, path) not in self._pages:
            ident = r.named_id("source", source)
            found = [self.store.get(i) for i in dict.fromkeys((*self.store.lookup("path", f"{ident} {path}", kind="occurrence"), *self.store.lookup("place", path, kind="occurrence")))]
            there = [o for o in found if o.source == ident and o.state != "removed" and o.method not in PAIRED and (o.locator.path or o.path) == path]
            self._pages[source, path] = [(o, self.store.get(o.claim)) for o in sorted(there, key=lambda o: o.locator.start_byte or 0)]
        return self._pages[source, path]

    def counterparts(self, occurrence: r.Occurrence, claim: r.Claim) -> list[tuple[r.Occurrence, r.Claim]]:
        """The sentence that stands for this one on each page in another language, as far as numbers, known words and the order can tell."""
        source, path = occurrence.source.partition(":")[2], occurrence.locator.path or occurrence.path
        if not (versions := self.versions(source, path)):
            return []
        mine = self.on_page(source, path)
        at = next((n for n, (o, _) in enumerate(mine) if o.id == occurrence.id), 0) / max(1, len(mine) - 1)
        words, figures, result = concepts(claim.text, claim.language)[0], numbers(claim.text), []
        for page in versions:
            theirs = self.on_page(*page)
            scored = []
            for n, (item, other) in enumerate(theirs):
                known, said = concepts(other.text, other.language)[0], numbers(other.text)
                same = 2 * len(words & known) / max(1, len(words) + len(known)) + (0.5 * len(figures & said) / len(figures | said) if figures | said else 0)
                scored.append((same - 0.8 * abs(at - n / max(1, len(theirs) - 1)), -n, item, other))
            if scored and (best := max(scored, key=lambda x: x[:2]))[0] > -0.05:
                result.append((best[2], best[3]))
        return result

    def about(self, texts: Iterable[tuple[str, str]], most: int) -> list[Place]:
        """The best places for words of two languages, each with its language."""
        words: dict[str, float] = {}
        for text, tag in texts:
            words |= {w: 1.0 for w in concepts(text, tag)[0]} | {n: 0.6 for n in numbers(text)}
        return self._best(words, ("", ""), most, set())

    # Answers -------------------------------------------------------------------------------------------------------

    def near(self, occurrence: r.Occurrence, claim: r.Claim, most: int, known: Iterable[tuple[str, str, int | None]] = ()) -> list[Place]:
        """The best places of the sources that decide, not more than two of one file."""
        words = _words(claim)
        for _, other in self.counterparts(occurrence, claim):
            words = {w: v * CARRIED for w, v in _words(other).items()} | words
        return self._best(words, (occurrence.source.partition(":")[2], occurrence.locator.path or occurrence.path), most, set(known))

    def _best(self, words: Mapping[str, float], besides: tuple[str, str], most: int, taken: set[tuple[str, str, int | None]]) -> list[Place]:
        files, result = Counter(), []
        for _, entry in self._rank(words, besides):
            place = entry.place
            if (place.source, place.path, place.line) in taken or files[place.source, place.path] == 2:
                continue
            files[place.source, place.path] += 1
            result.append(place)
            if len(result) == most:
                break
        return result
