"""What the documents that decide say today about the place of an old finding. It only points at pairs that the comparison found, judges nothing and closes nothing."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from functools import cached_property
import re
from typing import Any

from ..domain import records as r
from ..evidence import judged
from ..evidence.stated import METHOD, NEEDS_EVIDENCE
from ..extract.languages import language, sought
from ..extract.quantities import convert, facts
from . import comparing, present

SAME, AGAINST, WORDS = "same", "against", "words"
APART = ("conflict", "outdated")
MOST = 3  # pairs that are told of one place
TOLD = {
    (SAME, True): "A document that decides says the same as this sentence. So the earlier audit may be wrong here, or it rested on something else",
    (SAME, False): "A document that decides says the same as the page says there now",
    (AGAINST, True): "A document that decides says something else than this sentence", (AGAINST, False): "A document that decides says something else than the page says there now",
    (WORDS, False): "Another sentence of the page has the old value, and a document that decides has another one. It can be the old mistake in other words"}


class Ruling:
    """`store` is read as a whole once. Only what stands on the page of an old finding is decoded. With the `judge` on, a pair that only the rules found is no fact."""

    def __init__(self, store: Any, judge: bool = False):
        self.store, self.judge = store, judge

    @cached_property
    def _pairs(self) -> dict[str, list[str]]:
        """Comparisons with a document that decides, by the statement of the page."""
        found = defaultdict(list)
        for ident, other, governing, rule, status in self.store.values("comparison", "other", "governing", "rule", "status", relation=(*comparing.AGREES, *APART, "unclear"), status=("open", "accepted")):
            if rule and other and governing:
                found[other].append(ident)
        return found

    @cached_property
    def _there(self) -> dict[tuple[str, str], list[tuple[int, int, str]]]:
        """The statements that KazProof read itself, by source and page."""
        found = defaultdict(list)
        for ident, source, path, place, start, end, state, status in self.store.values("occurrence", "source", "path", "locator.path", "locator.start_byte", "locator.end_byte", "state", "status", method=METHOD) if self._pairs else ():
            if start is not None and state != "removed" and status == "resolved":
                found[source, place or path].append((start, end, ident))
        return found

    def of(self, item: r.Occurrence, said: str, now: present.Now) -> dict[str, Any] | None:
        """`same` or `against` is about the sentence that stands at the place today, and `words` about another sentence of the page that has the old value. Nothing if no document that decides speaks of it."""
        there = self._there.get((item.source, now.path), ()) if now.became not in (present.GONE, present.UNREAD) or now.text else ()
        if not there:
            return None
        here = {i for a, b, i in there if now.at.start_byte is not None and a < now.at.end_byte and now.at.start_byte < b} if now.at else set()
        apart = [x for x in self._chosen(here, APART) if not self._equal(x) or self._opposite(x)]
        if apart:
            return self._wire(AGAINST, now, apart)
        asked = [i for i in here if self.store.get(self.store.get(i).claim).disposition in NEEDS_EVIDENCE]
        if asked and all(any(self._equal(x, True) for x in self._chosen([i], comparing.AGREES)) for i in asked):  # Of a row or a sentence with several values each one has to be the same.
            return self._wire(SAME, now, self._chosen(asked, comparing.AGREES))
        if now.became != present.STANDS and (value := present.values(said, item.language)):
            return self._wire(WORDS, now, [x for x in self._chosen([i for _, _, i in there if i not in here], (*APART, "unclear")) if any(d.aspect == "value" for d in x.differences) and present.shares(value, present.values(self._text(x.other), item.language))])
        return None

    def _equal(self, pair: r.Comparison, bare: bool = False) -> bool:
        """Whether the document that decides has every value of the page. A pair of two such sentences can still differ in a word, and that is for the person who looks at the pair. `bare` is the answer for a sentence without a value."""
        page, governing = (_values(self._text(i), self.store.get(i).language) for i in (pair.other, pair.governing))
        return all(any(kind == of and convert(value, unit, to) == amount for amount, to, of in governing) for value, unit, kind in page) if page else bare  # One year and 12 months are the same.

    def _opposite(self, pair: r.Comparison) -> bool:
        """Whether two sentences with the same values say the opposite, and nothing else keeps them apart: only one of them has a word that denies, or one has as the least what the other one has as the most."""
        if len(pair.differences) != 1:
            return False
        (one,) = pair.differences
        if one.aspect == "polarity":  # With such a word in both, one of them can stand in a condition, and then both say the same. `Within 21 days it can be returned` and `after 21 days it cannot` do so too.
            limits = [sorted(f.operator for f in facts(self._text(i), self.store.get(i).language)) for i in (pair.other, pair.governing)]
            return limits[0] == limits[1] and len({re.search(language(self.store.get(i).language).negation, sought(self._text(i))) is None for i in (pair.other, pair.governing)}) == 2
        limits = [{f.operator[0] for f in facts(x, "en")} for x in (one.other, one.governing)] if one.aspect == "value" else []
        return limits in ([{"l"}, {"g"}], [{"g"}, {"l"}])

    def _text(self, ident: str) -> str:
        return self.store.get(self.store.get(ident).claim).text

    def _chosen(self, places: Iterable[str], relations: Iterable[str]) -> list[r.Comparison]:
        found = [self.store.get(c) for i in places for c in self._pairs.get(i, ())]
        return sorted((x for x in found if x.relation in relations), key=lambda x: (x.relation not in APART, x.id))

    def _wire(self, kind: str, now: present.Now, found: list[r.Comparison]) -> dict[str, Any] | None:
        pairs = [{"comparison": x.id, "relation": x.relation, "page": comparing.place(self.store, x.other), "governing": comparing.place(self.store, x.governing)} for x in found]
        for pair in pairs:
            for side in ("page", "governing"):
                one = pair[side]
                pair[side] = {"place": comparing.at(one), "text": one["text"], "language": one["language"], "source": one["source"], "path": one["path"]}
        return {"says": kind, "old": now.became == present.STANDS, "who": judged.RULES if self.judge and any(x.role is None and x.status == "open" for x in found) else None, "pairs": pairs[:MOST], "more": max(0, len(pairs) - MOST)} if pairs else None


def _values(text: str, tag: str) -> set[tuple[Any, Any]]:
    """Everything that a sentence states as a number, a date or a time."""
    return {(f.value, f.unit, f.kind) for f in facts(text, tag)}


def told(found: dict[str, Any] | None) -> list[str]:
    """The same for a console."""
    if not found:
        return []
    lines = [TOLD[found["says"], found["old"]] + (". Found by rules, not judged yet:" if found["who"] == judged.RULES else ":")]
    for pair in found["pairs"]:
        lines += [f"  “{' '.join(pair['page']['text'].split())[:300]}” ({pair['page']['place']})"] if found["says"] == WORDS else []
        lines.append(f"  “{' '.join(pair['governing']['text'].split())[:300]}” ({pair['governing']['place']})")
    return lines
