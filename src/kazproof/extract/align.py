"""Map line ranges of an old text to a new one."""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from difflib import SequenceMatcher

Op = tuple[str, int, int, int, int]
EXACT = 4_000_000


def _anchors(old: list[str], new: list[str]) -> list[tuple[int, int]]:
    """Longest ordered set of lines that occur once on both sides."""
    left, right = Counter(old), Counter(new)
    place = {line: j for j, line in enumerate(new) if right[line] == 1}
    pairs = [(i, place[line]) for i, line in enumerate(old) if left[line] == 1 and line in place and line.strip()]
    tails: list[int] = []
    best: list[int] = []
    back = [-1] * len(pairs)
    for index, (_, j) in enumerate(pairs):
        at = bisect_left(tails, j)
        back[index] = best[at - 1] if at else -1
        if at == len(tails):
            tails.append(j)
            best.append(index)
        else:
            tails[at], best[at] = j, index
    chain, index = [], best[-1] if best else -1
    while index >= 0:
        chain.append(pairs[index])
        index = back[index]
    return chain[::-1]


def align(old: list[str], new: list[str]) -> list[Op]:
    """Edit steps as difflib reports them. Long files are first split at unique common lines."""
    head = 0
    while head < min(len(old), len(new)) and old[head] == new[head]:
        head += 1
    tail = 0
    while tail < min(len(old), len(new)) - head and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    a, b = old[head:len(old) - tail], new[head:len(new) - tail]
    ops: list[Op] = [("equal", 0, head, 0, head)] if head else []
    if len(a) * len(b) <= EXACT:
        blocks = [(0, 0, a, b)]
    else:
        blocks, i0, j0 = [], 0, 0
        for i, j in [*_anchors(a, b), (len(a), len(b))]:
            blocks.append((i0, j0, a[i0:i], b[j0:j]))
            if i < len(a):
                blocks.append((i, j, a[i:i + 1], b[j:j + 1]))
            i0, j0 = i + 1, j + 1
    for i0, j0, x, y in blocks:
        if len(x) * len(y) > EXACT:
            ops.append(("replace", head + i0, head + i0 + len(x), head + j0, head + j0 + len(y)))
            continue
        ops += [(t, i1 + head + i0, i2 + head + i0, j1 + head + j0, j2 + head + j0)
                for t, i1, i2, j1, j2 in SequenceMatcher(None, x, y, autojunk=False).get_opcodes()]
    if tail:
        ops.append(("equal", len(old) - tail, len(old), len(new) - tail, len(new)))
    return ops


def carry(ops: list[Op], start: int, end: int) -> tuple[int, int, bool] | None:
    """New half-open range of an old one and whether its text is unchanged. None when all of it was deleted."""
    low, high, same, before = None, None, True, None
    for tag, i1, i2, j1, j2 in ops:
        if i2 <= start or i1 >= end:
            if tag == "insert" and start < i1 < end:
                same = False
            continue
        if tag == "equal":
            first, last = j1 + max(start, i1) - i1, j1 + min(end, i2) - i1
        elif tag == "replace":
            first, last, same = j1, j2, False
        else:
            same = False
            continue
        if before is not None and first != before:
            same = False
        low, high, before = first if low is None else low, last, last
    return None if low is None else (low, high, same)
