"""Where two statements differ, in their own words. This helps a reader to see it and decides nothing."""
from __future__ import annotations

from collections.abc import Iterable
from difflib import SequenceMatcher
import re

from ..extract.quantities import facts
from ..extract.text import find
from .values import show

ALIKE = 0.5  # share of the words that two sentences have in common at least, or marking the others would mark nearly everything
LONGEST = 2000  # characters of a sentence that is compared word by word
_WORD = re.compile(r"[^\W_]+(?:[.,:'\u2019-][^\W_]+)*")


def spans(text: str, tag: str, told: Iterable[str]) -> list[tuple[int, int]]:
    """The values and words that a difference names, as far as they stand in this text."""
    said, found = [x for x in told if x.strip()], []
    values, folded = facts(text, tag) if said else (), text.casefold()
    for words in said:
        names = lambda fact: [show(x, fact.unit) for x in (fact.value, fact.high) if x is not None]  # noqa: E731
        whole = [f for f in values if f.unit and any(_holds(words, n) for n in names(f))]
        found += [(f.start, f.end) for f in whole or [f for f in values if any(_holds(words, n) for n in (*names(f), show(f.value)))]]  # `30` alone only if nobody says 30 days.
        for start, end in find(folded, words.casefold()) if len(folded) == len(text) else find(text, words):
            if not (re.match(r"\w", text[end:end + 1]) or re.search(r"\w$", text[max(0, start - 1):start])) and (start, end) != (0, len(text)):
                found.append((start, end))
    return _joined(found)


def _holds(told: str, name: str) -> bool:
    return bool(re.search(rf"(?<![\w.]){re.escape(name)}(?!\w|[.,]\d)", told))


def apart(one: str, other: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """The words that only one of two similar sentences has. Nothing for sentences that say it in other ways."""
    if len(one) > LONGEST or len(other) > LONGEST:
        return [], []
    left, right = ([m.span() for m in _WORD.finditer(x)] for x in (one, other))
    same = SequenceMatcher(None, [one[a:b].casefold() for a, b in left], [other[a:b].casefold() for a, b in right], autojunk=False)
    if not left or not right or same.ratio() < ALIKE:
        return [], []
    steps = [x for x in same.get_opcodes() if x[0] != "equal"]
    return _joined(left[n] for _, a, b, _, _ in steps for n in range(a, b)), _joined(right[n] for _, _, _, a, b in steps for n in range(a, b))


def beside(one: str, tag: str, other: str, other_tag: str) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Two sentences for somebody who has to say whether they mean the same: every number, and in one language the words that only one of them has."""
    marks = [[(f.start, f.end) for f in facts(x, t)] if len(x) <= LONGEST else [] for x, t in ((one, tag), (other, other_tag))]
    words = apart(one, other) if tag.partition("-")[0] == other_tag.partition("-")[0] else ([], [])
    return pieces(one, _joined([*marks[0], *words[0]])), pieces(other, _joined([*marks[1], *words[1]]))


def _joined(found: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    for start, end in sorted(found):
        if result and start <= result[-1][1]:
            result[-1] = result[-1][0], max(end, result[-1][1])
        else:
            result.append((start, end))
    return result


def pieces(text: str, marks: Iterable[tuple[int, int]]) -> list[dict[str, object]]:
    """The text in parts, so that nobody has to count characters again."""
    parts, at = [], 0
    for start, end in marks:
        parts += [(text[at:start], False), (text[start:end], True)]
        at = end
    return [{"text": x, "marked": m} for x, m in (*parts, (text[at:], False)) if x]
