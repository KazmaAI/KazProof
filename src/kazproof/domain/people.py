"""Names of people. Nobody proves who they are here, but a slip or a trick in the spelling must not turn one person into two."""
from __future__ import annotations

import unicodedata

# Characters that no reader sees, besides those of the category Cf.
_BLANK = {0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x3164, 0xFFA0, *range(0x180B, 0x1810), *range(0xFE00, 0xFE10), *range(0xE0100, 0xE01F0)}


def unseen(text: str) -> bool:
    """Whether it holds a character that nobody sees and that Python still counts as printable."""
    return any(ord(c) in _BLANK for c in text)


def person(name: str) -> str:
    """What is compared instead of the name as it was typed. Spaces, letter case, the width or composition of letters and invisible characters make no difference."""
    seen = "".join(c for c in name if ord(c) not in _BLANK and (unicodedata.category(c) not in ("Cf", "Cc") or c.isspace()))
    return " ".join(unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", seen).casefold()).split())


def same_person(one: str, other: str) -> bool:
    return person(one) == person(other)
