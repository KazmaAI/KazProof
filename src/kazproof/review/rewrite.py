"""Change the one number that a sentence states. Whatever needs more than that needs a writer, and the reason is told."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import re
import unicodedata

from ..extract.languages import language
from ..extract.plurals import form
from ..extract.quantities import CURRENCIES, NUMBER, facts, number, tidy
from ..extract.text import squash

_DIGITS = re.compile(NUMBER)
_NOUN = re.compile(r"[\s\u00a0\u202f-]+[^\W\d_]")
_LETTER = re.compile(r"[^\W\d_]")
_SYMBOL = re.compile(r"[\s\u00a0\u202f-]*(?:[KMGTP]i?B|[A-Z]{3}|k[Bgm]|m[gms]|cm|px|min|[hs])(?![^\W_])")  # written the same way behind every number
_ARTICLE = re.compile(r"(?:^|[^\w'])(?:a|an)[\s\u00a0]+$", re.I)
_VOWEL = re.compile(r"8|1[18](?:\D|$)")  # an 8, an 11, an 18,000
_MARKS = ".,'\u066b\u066c\u00a0\u202f"


@dataclass(frozen=True)
class Swap:
    """A part of a file and what replaces it. `before` and `after` are the sentence."""

    start: int
    end: int
    text: str
    before: str
    after: str


class Unwritable(Exception):
    """Why no rule can write the sentence."""


def like(token: str, value: Decimal) -> str:
    """A number with the digits and separators of the one that it replaces."""
    zero = ord(token[0]) - unicodedata.digit(token[0])
    if any(ord(c) - unicodedata.digit(c) != zero for c in token if c.isdigit()):
        raise Unwritable("the number mixes two kinds of digits")
    marks = [c for c in token if c in _MARKS]
    tail = re.split(rf"[{re.escape(_MARKS)}]", token)[-1]
    point = marks[-1] if marks and (len(tail) != 3 or len(set(marks)) == 2 and marks.count(marks[-1]) == 1) else ""
    group = next((c for c in marks if c != point), "")
    shown = tidy(value)
    needed = max(0, -shown.as_tuple().exponent)
    if needed and not point:
        raise Unwritable("the new number has a fraction")
    places = max(needed, 2 if point and len(tail) == 2 else 0)  # An amount of money keeps its two places.
    whole, _, part = f"{shown:.{places}f}".partition(".")
    if len(whole) > 4 and not group and len(token) < 4 + len(point + tail if point else ""):
        raise Unwritable("it is not known how the text separates thousands")
    digits = f"{int(whole):,}".replace(",", group) if group else whole
    return "".join(chr(zero + int(c)) if c.isdigit() else c for c in digits + (point + part if places else ""))


def _found(text: str, tag: str, value: Decimal) -> list[re.Match[str]]:
    return [m for m in _DIGITS.finditer(text) if number(m[0], language(tag)) == (value, False)]


def sentence(said: str, tag: str, old: Decimal, new: Decimal, named: tuple[str | None] | None = None) -> tuple[int, int, str]:
    """The part of the sentence that changes, and its new words. `named` holds the unit of the old value if something told which value of the sentence is wrong. Then the sentence may state others as well."""
    places, stated = _found(said, tag, old), facts(said, tag)
    if len(places) != 1:
        raise Unwritable(f"the sentence has {tidy(old)} {len(places)} times in digits" if places else "the sentence writes the number in another way")
    if named is not None and [f.unit for f in stated if f.value == old and f.kind == "number"] != [*named]:
        raise Unwritable("the sentence does not state the value that the comparison names")
    if named is None and len([f for f in stated if f.kind != "version"]) != 1:
        raise Unwritable("the sentence states more than one value")
    start, end = places[0].span()
    written, same_form = like(places[0][0], new), form(tag, old) == form(tag, new) is not None
    if _LETTER.match(said, end) and not _SYMBOL.match(said, end):
        raise Unwritable("letters follow the number directly")  # 22nd, 30er
    if _ARTICLE.search(said, 0, start) and bool(_VOWEL.match(places[0][0])) != bool(_VOWEL.match(written)):
        raise Unwritable("the word before the number needs another form")
    after, stop = f"{said[:start]}{written}{said[end:]}", start + len(written)
    pack = language(tag)
    slips = [s for s in pack.grammar(after, ()) if s[0] <= start < s[1]] if pack.grammar else []
    if slips:
        gap = re.compile(r"\s+").match(after, stop)
        noun = slips[0][2].partition(" ")[2]
        if gap is None or not noun:
            raise Unwritable("the noun behind the number needs another form")
        written, end = after[start:gap.end()] + noun, end + (slips[0][1] - stop)
        while end < len(said) and unicodedata.combining(said[end]):
            end += 1  # Marks belong to the letter that is replaced.
        after = f"{said[:start]}{written}{said[end:]}"
    elif not same_form and _NOUN.match(said, end) and not _SYMBOL.match(said, end) and not said[:start].rstrip().endswith(tuple(CURRENCIES)):
        raise Unwritable("the noun behind the number may need another form")
    now = facts(after, tag)
    same = lambda f: (f.kind, f.unit, f.operator, f.high, f.per, None if f.value in (old, new) else f.value)  # noqa: E731
    if [same(f) for f in now] != [same(f) for f in stated] or len(_found(after, tag, new)) != 1 + (len(_found(said, tag, new)) if named is not None else 0):
        raise Unwritable("the new sentence would say something else")
    return start, end, written


def swap(raw: str, start: int, end: int, said: str, tag: str, old: Decimal, new: Decimal, named: tuple[str | None] | None = None) -> Swap:
    """Find the number in the text of a file, between two positions that hold the sentence with its markup."""
    first, last, written = sentence(said, tag, old, new, named)
    after, part, target = f"{said[:first]}{written}{said[last:]}", raw[start:end], said[first:last]
    if len(places := _found(part, tag, old)) == 1:
        at = places[0].start()
    elif part.count(said) == 1:
        at = part.index(said) + first
    else:
        raise Unwritable(f"the number stands {len(places)} times in the source of the sentence")
    if part[at:at + len(target)] != target:
        raise Unwritable("the source writes the number in another way than the page shows it")
    return Swap(start + at, start + at + len(target), written, squash(said), squash(after))
