"""The order in which signs stand on a line that mixes directions (Unicode Annex 9), and the joined shapes of Arabic letters.

Texts for paper are drawn sign by sign, so what a browser does for HTML has to be done here. Marks that a source could use to reorder a text never get this far,
see `visible`. The only isolates are those that the writer puts around foreign words.
"""
from __future__ import annotations

from collections.abc import Iterator, Sequence
import re
import unicodedata

LRI, RLI, FSI, PDI = "\u2066", "\u2067", "\u2068", "\u2069"
_STARTS = ("LRI", "RLI", "FSI")
_NEUTRAL = ("B", "S", "WS", "ON", "LRI", "RLI", "FSI", "PDI")
_RIGHT = re.compile("[\u0590-\u08ff\u200f\ufb1d-\ufdff\ufe70-\ufeff\U00010800-\U00010fff\U0001e800-\U0001efff]")


def _pairs() -> tuple[dict[str, str], dict[str, str]]:
    """Brackets that belong together, and every sign that turns round in a text to the left."""
    brackets = {}
    for code in range(0x10000):
        sign = chr(code)
        if unicodedata.category(sign) == "Ps" and unicodedata.mirrored(sign):
            other = next((x for x in map(chr, (code + 1, code + 2)) if unicodedata.category(x) == "Pe" and unicodedata.mirrored(x)), None)
            if other:
                brackets[sign] = other
    brackets |= {"\u298d": "\u2990", "\u298f": "\u298e"}  # the only two that do not stand side by side
    turned = {**brackets, **dict(zip("<≤≪≦≨≺⊂⊆⊏⊑∈⋜«‹⋘", ">≥≫≧≩≻⊃⊇⊐⊒∋⋝»›⋙"))}
    return brackets, {**turned, **{b: a for a, b in turned.items()}}


BRACKETS, MIRRORED = _pairs()
_CLOSING = {b: a for a, b in BRACKETS.items()}
_SAME = {"\u2329": "\u3008", "\u232a": "\u3009"}


def _matches(types: Sequence[str]) -> dict[int, int]:
    """The end of each isolate."""
    found, waiting = {}, []
    for n, kind in enumerate(types):
        if kind in _STARTS:
            waiting.append(n)
        elif kind == "PDI" and waiting:
            found[waiting.pop()] = n
    return found


def _first(types: Sequence[str], start: int, end: int, ends: dict[int, int]) -> int | None:
    """0 or 1 for the first letter with a direction, without what stands in inner isolates."""
    n = start
    while n < end:
        if types[n] in ("L", "R", "AL"):
            return int(types[n] != "L")
        n = ends.get(n, end) + 1 if types[n] in _STARTS else n + 1
    return None


def levels(text: str, base: int) -> list[int]:
    """How deep each sign is nested. Even levels run to the right, odd ones to the left. `base` is 0 or 1."""
    if base == 0 and not _RIGHT.search(text) and RLI not in text:
        return [0] * len(text)
    types = [unicodedata.bidirectional(x) or "L" for x in text]
    types = ["BN" if t in ("LRE", "RLE", "LRO", "RLO", "PDF") else t for t in types]
    ends = _matches(types)
    closing = set(ends.values())
    found, stack = [0] * len(text), [base]
    for n, kind in enumerate(types):
        if kind == "PDI" and n in closing:
            stack.pop()
        found[n] = stack[-1]
        if kind in _STARTS:
            odd = kind == "RLI" or kind == "FSI" and _first(types, n + 1, ends.get(n, len(types)), ends) == 1
            stack.append(stack[-1] + (1 if (stack[-1] % 2 == 0) == odd else 2))
    for chain in _chains(types, found, ends):
        before = found[chain[0] - 1] if chain[0] else base
        last = chain[-1]
        after = base if types[last] in _STARTS or last + 1 == len(types) else found[last + 1]
        _resolve(text, types, found, chain, before, after)
    return found


def _chains(types: Sequence[str], found: Sequence[int], ends: dict[int, int]) -> Iterator[list[int]]:
    """The signs that are resolved together: one level, continued behind each isolate."""
    runs, start = [], 0
    for n in range(1, len(found) + 1):
        if n == len(found) or found[n] != found[start]:
            runs.append((start, n))
            start = n
    at = {a: (a, b) for a, b in runs}
    closing = set(ends.values())
    for a, b in runs:
        if a in closing and types[a] == "PDI":
            continue
        chain = list(range(a, b))
        while chain[-1] in ends and types[chain[-1]] in _STARTS and ends[chain[-1]] in at:
            chain += range(*at[ends[chain[-1]]])
        yield chain


def _resolve(text: str, types: Sequence[str], found: list[int], chain: list[int], before: int, after: int) -> None:
    level = found[chain[0]]
    chain = [n for n in chain if types[n] != "BN"]
    if not chain:
        return
    around = lambda other: "R" if max(level, other) % 2 else "L"  # noqa: E731
    start, end = around(before), around(after)
    kinds = [types[n] for n in chain]
    size = len(kinds)
    # Numbers and what stands with them (W1 to W7).
    last = start
    for n in range(size):
        if kinds[n] == "NSM":
            kinds[n] = last  # Behind an isolate that is a sign without a direction, like the isolate itself.
        last = kinds[n]
    strong = start
    for n in range(size):
        if kinds[n] in ("L", "R", "AL"):
            strong = kinds[n]
        elif kinds[n] == "EN" and strong == "AL":
            kinds[n] = "AN"
    kinds = ["R" if k == "AL" else k for k in kinds]
    for n in range(1, size - 1):
        if kinds[n] in ("ES", "CS") and kinds[n - 1] == kinds[n + 1] == "EN":
            kinds[n] = "EN"
        elif kinds[n] == "CS" and kinds[n - 1] == kinds[n + 1] == "AN":
            kinds[n] = "AN"
    n = 0
    while n < size:
        if kinds[n] != "ET":
            n += 1
            continue
        stop = n
        while stop < size and kinds[stop] == "ET":
            stop += 1
        if n and kinds[n - 1] == "EN" or stop < size and kinds[stop] == "EN":
            kinds[n:stop] = ["EN"] * (stop - n)
        n = stop
    kinds = ["ON" if k in ("ES", "ET", "CS") else k for k in kinds]
    strong = start
    for n in range(size):
        if kinds[n] in ("L", "R"):
            strong = kinds[n]
        elif kinds[n] == "EN" and strong == "L":
            kinds[n] = "L"
    # Brackets, then everything else without a direction (N0 to N2).
    own = "R" if level % 2 else "L"
    side = lambda k: "R" if k in ("R", "EN", "AN") else "L" if k == "L" else None  # noqa: E731
    for a, b in _brackets(text, chain, kinds):
        inside = {side(k) for k in kinds[a + 1:b]} - {None}
        if own in inside:
            chosen = own
        elif inside:
            chosen = next((x for x in map(side, reversed(kinds[:a])) if x), start)
        else:
            continue
        kinds[a] = kinds[b] = chosen
        for at in (a, b):
            for later in range(at + 1, size):
                if types[chain[later]] != "NSM":
                    break
                kinds[later] = chosen
    n = 0
    while n < size:
        if kinds[n] not in _NEUTRAL:
            n += 1
            continue
        stop = n
        while stop < size and kinds[stop] in _NEUTRAL:
            stop += 1
        left, right = side(kinds[n - 1]) if n else start, side(kinds[stop]) if stop < size else end
        kinds[n:stop] = [left if left == right else own] * (stop - n)
        n = stop
    for place, kind in zip(chain, kinds):
        found[place] = level + (kind != "L" if level % 2 == 0 and kind == "R" else 2 if level % 2 == 0 and kind in ("AN", "EN") else level % 2 and kind != "R")


def _brackets(text: str, chain: Sequence[int], kinds: Sequence[str]) -> list[tuple[int, int]]:
    waiting: list[tuple[str, int]] = []
    found = []
    for n, place in enumerate(chain):
        if kinds[n] != "ON":
            continue
        sign = _SAME.get(text[place], text[place])
        if sign in BRACKETS:
            if len(waiting) == 63:
                return []
            waiting.append((BRACKETS[sign], n))
        elif sign in _CLOSING:
            at = next((i for i in range(len(waiting) - 1, -1, -1) if waiting[i][0] == sign), None)
            if at is not None:
                found.append((waiting[at][1], n))
                del waiting[at:]
    return sorted(found)


def order(found: Sequence[int]) -> list[int]:
    """The places of a line from left to right."""
    places = list(range(len(found)))
    if not places:
        return places
    odd = [x for x in found if x % 2]
    for level in range(max(found), min(odd, default=max(found) + 1) - 1, -1):
        n = 0
        while n < len(places):
            if found[places[n]] < level:
                n += 1
                continue
            stop = n
            while stop < len(places) and found[places[stop]] >= level:
                stop += 1
            places[n:stop] = reversed(places[n:stop])
            n = stop
    return places


# Arabic ----------------------------------------------------------------------------------------------------------------


def _shapes() -> dict[str, dict[str, str]]:
    """The four shapes of each letter, and those of lam with alef, as Unicode lists them for old programs."""
    found: dict[str, dict[str, str]] = {}
    for code in (*range(0xFB50, 0xFDFC), *range(0xFE80, 0xFEFD)):
        kind, _, rest = unicodedata.decomposition(chr(code)).partition(" ")
        letters = "".join(chr(int(x, 16)) for x in rest.split())
        if kind in ("<isolated>", "<final>", "<initial>", "<medial>") and (len(letters) == 1 or letters[0] == "ل" and letters[1:] in "آأإا"):
            found.setdefault(letters, {}).setdefault(kind[1:-1], chr(code))
    return found


SHAPES = _shapes()
_BOTH = {x for x, kinds in SHAPES.items() if len(x) == 1 and "initial" in kinds} | {"\u0640", "\u200d"}  # these join on both sides
_JOINS = _BOTH | {x for x, kinds in SHAPES.items() if len(x) == 1 and "final" in kinds}  # and these at least with the letter before
_ARABIC = re.compile("[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff]")


def through(sign: str) -> bool:
    """Whether letters join as if this sign were not there."""
    return unicodedata.category(sign) in ("Mn", "Me") or unicodedata.category(sign) == "Cf" and sign not in "\u200c\u200d" and sign not in (LRI, RLI, FSI, PDI)


def shaped(text: str) -> list[str]:
    """What to draw for each sign. The alef of a joined lam and alef becomes empty, the lam stands for both."""
    signs = list(text)
    if not _ARABIC.search(text):
        return signs
    solid = [n for n, x in enumerate(text) if not through(x)]
    for at, n in enumerate(solid):
        if signs[n] == "" or text[n] not in SHAPES:
            continue
        before = at > 0 and text[solid[at - 1]] in _BOTH
        letter, after = text[n], at + 1 < len(solid) and text[solid[at + 1]] in _JOINS
        if after and letter == "ل" and letter + text[solid[at + 1]] in SHAPES:
            signs[solid[at + 1]] = ""
            letter, after = letter + text[solid[at + 1]], False
        kinds = SHAPES[letter]
        wanted = ("medial" if before and "final" in kinds else "initial") if after and "initial" in kinds else "final" if before and "final" in kinds else "isolated"
        signs[n] = kinds.get(wanted) or kinds.get("isolated") or signs[n]
    return signs
