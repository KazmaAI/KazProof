"""Language packs. English and Arabic ship with the product, others are registered the same way."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache
import re
import unicodedata

from ...domain.errors import InvalidInput

_ARABIC = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ـ": None})


def key(word: str) -> str:
    """Compare words without case, vowel marks and spelling variants of the same letter."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", word.translate(_ARABIC)) if not unicodedata.combining(c))
    return plain.translate(_ARABIC).casefold()


@dataclass(frozen=True)
class Language:
    """Words that carry meaning for verification. Patterns match text after `key` folding."""

    tag: str
    direction: str = "ltr"
    decimal: str = "."
    group: str = ","
    units: Mapping[str, str] = field(default_factory=dict)
    numbers: Mapping[str, int] = field(default_factory=dict)
    scales: Mapping[str, int] = field(default_factory=dict)
    duals: Mapping[str, str] = field(default_factory=dict)  # one word for two of a unit
    prefixes: tuple[str, ...] = ()  # attached particles that may precede a listed word
    comparators: tuple[tuple[str, str], ...] = ()
    postfix: frozenset[str] = frozenset()  # comparators that may also follow the value
    months: Mapping[str, int] = field(default_factory=dict)
    modality: tuple[tuple[str, str], ...] = ()
    negation: str = r"(?!)"
    quantifiers: tuple[tuple[str, str], ...] = ()
    conditions: str = r"(?!)"
    exceptions: str = r"(?!)"
    conjunction: str = r"(?!)"
    sequence: str = r"(?!)"
    stop: frozenset[str] = frozenset()
    abbreviations: frozenset[str] = frozenset()
    booleans: Mapping[str, bool] = field(default_factory=dict)
    synonyms: Mapping[str, str] = field(default_factory=dict)  # inflected or related word to one stem

    def word(self, table: Mapping[str, object], word: str) -> object | None:
        """Look a word up, also without an attached particle."""
        folded = key(word)
        if folded in table:
            return table[folded]
        for prefix in self.prefixes:
            if folded.startswith(prefix) and folded[len(prefix):] in table:
                return table[folded[len(prefix):]]
        return None


_PACKS: dict[str, Language] = {}


def register(pack: Language) -> Language:
    if not re.fullmatch(r"[a-z]{2,8}(-[a-z0-9]{1,8})*", pack.tag):
        raise InvalidInput("a language pack needs a lowercase language tag")
    for name in ("units", "numbers", "scales", "duals", "months", "booleans", "synonyms"):
        if any(key(w) != w for w in getattr(pack, name)):
            raise InvalidInput(f"the {name} of language pack {pack.tag} must use folded words")
    _PACKS[pack.tag] = pack
    language.cache_clear()
    return pack


GENERIC = Language("und")


@lru_cache(maxsize=256)
def language(tag: str) -> Language:
    """The most specific registered pack. Without one only digits and symbols are understood."""
    from . import ar, en  # noqa: F401  Registration happens on first use.
    parts = tag.casefold().split("-")
    while parts:
        if pack := _PACKS.get("-".join(parts)):
            return pack
        parts.pop()
    return GENERIC


def supported(tag: str) -> bool:
    return language(tag) is not GENERIC
