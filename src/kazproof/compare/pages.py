"""Alignment and numeric review hints adapted from the original page mapper."""
from __future__ import annotations

from collections import Counter
from difflib import SequenceMatcher
import re

from ..domain.ledger import Row

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٪٫٬", "01234567890123456789%.,")
NUMBER = re.compile(r"(?<!\w)\d+(?:[.,]\d+)*(?:%|٪)?")


def numbers(text: str) -> Counter[str]:
    return Counter(NUMBER.findall(text.translate(DIGITS)))


def compare(left: str, right: str) -> Row:
    """Line numbers are one-based. Equal numeric tokens never establish equivalence."""
    before, after = left.splitlines(), right.splitlines()
    edits = []
    matches = 0
    for op, lo, hi, start, end in SequenceMatcher(None, before, after).get_opcodes():
        if op == "equal":
            matches += hi - lo
        else:
            edits.append(dict(operation=op, source_start=lo + 1, source_length=hi - lo,
                              target_start=start + 1, target_length=end - start))
    x, y = numbers(left), numbers(right)
    return dict(edits=edits, equal_lines=matches, left_only=dict(x - y), right_only=dict(y - x))
