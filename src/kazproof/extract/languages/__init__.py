"""Language packs. English and Arabic ship with the product, others are registered the same way."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache
import re
import unicodedata

from ...domain.errors import InvalidInput

_ARABIC = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ـ": None})


@lru_cache(maxsize=65536)
def key(word: str) -> str:
    """Compare words without case, vowel marks and spelling variants of the same letter."""
    if word.isascii():
        return word.lower()
    plain = "".join(c for c in unicodedata.normalize("NFKD", word.translate(_ARABIC)) if not unicodedata.combining(c))
    return plain.translate(_ARABIC).casefold()


def folded(text: str) -> tuple[str, list[int]]:
    """Folded text for the patterns of a pack, with the position of every character in the original."""
    if text.isascii():
        return text.lower(), list(range(len(text) + 1))
    parts, places = [], []
    for index, char in enumerate(text):
        plain = "'" if char in "\u2019\u02bc" else key(char)
        parts.append(plain)
        places += [index] * len(plain)
    return "".join(parts), [*places, len(text)]


@dataclass(frozen=True)
class Measures:
    """How a language states measured results, and what they rest on. Patterns match folded text."""

    share: str = r"(?!)"  # ends right before the group, as in `82% of`
    skipped: str = r"(?!)"  # words between a share and its group
    group: str = r"(?!)"  # a word that names a group of countable things
    things: str = r"(?!)"  # words that name an amount, such as a price or a limit
    change: str = r"(?!)"  # `40% faster`, `reduced by 35%`
    score: str = r"(?!)"
    performance: str = r"(?!)"  # makes a time or a rate a measured one
    promised: str = r"(?!)"  # targets, thresholds, prices and settings that nobody measures
    reference: str = r"(?!)"  # what a change is compared with
    basis: str = r"(?!)"  # a sentence that says how something was measured
    environment: str = r"(?!)"
    asof: str = r"(?!)"  # ends right before the date on which a statement was true
    ends: str = r"(?!)"  # ends right before the last date of an offer or a period, beyond the words of `until`
    past: str = r"(?!)"  # the sentence tells history


@dataclass(frozen=True)
class Usage:
    """How a language describes the options of a program. Patterns match folded text."""

    default: str = r"(?!)"
    omitted: str = r"(?!)"  # what happens without the option
    required: str = r"(?!)"
    optional: str = r"(?!)"
    accepts: str = r"(?!)"  # ends right before the possible values
    closed: str = r"(?!)"  # no other value is possible
    over: str = r"(?!)"  # the name in front wins over the name behind it
    under: str = r"(?!)"  # the name behind wins
    repeats: str = r"(?!)"
    apart: str = r"(?!)"  # two options exclude each other
    joint: str = r"(?!)"  # two options are used together
    once: str = r"(?!)"  # it cannot be repeated
    alias: str = r"(?!)"  # two names of one option
    kind: str = r"(?!)"  # its group `kind` is a word of `kinds` that names what is expected, as in `needs a date`
    kinds: Mapping[str, str] = field(default_factory=dict)  # to `path`, `date`, `text` or `number`
    most: str = r"(?!)"  # the value behind it is the largest one
    least: str = r"(?!)"
    counted: str = r"(?!)"  # its group `unit` names what a value counts, as in `number of days`
    other: str = r"(?!)"  # `for all others`, the condition that is left
    joins: tuple[str, ...] = ()  # words between the last two entries of a list
    generic: frozenset[str] = frozenset()  # stems that say nothing about what an option does
    contrary: Mapping[str, str] = field(default_factory=dict)  # stem to its opposite, such as `older` to `newer`


@dataclass(frozen=True)
class Language:
    """Words that carry meaning for verification. Patterns match text after `key` folding."""

    tag: str
    direction: str = "ltr"
    decimal: str = "."
    group: str = ","
    units: Mapping[str, str] = field(default_factory=dict)
    per: str = r"(?!)"  # between a measure and what it refers to, as in `requests per minute`
    workdays: str = r"(?!)"  # days on which a business works
    numbers: Mapping[str, int] = field(default_factory=dict)
    scales: Mapping[str, int] = field(default_factory=dict)
    duals: Mapping[str, str] = field(default_factory=dict)  # one word for two of a unit
    prefixes: tuple[str, ...] = ()  # attached particles that may precede a listed word
    comparators: tuple[tuple[str, str], ...] = ()
    postfix: frozenset[str] = frozenset()  # comparators that may also follow the value
    bounds: tuple[tuple[str, str], ...] = ()  # patterns that end right before the value, longest meaning first
    unlimited: str = r"(?!)"
    nominal: bool = False  # sentences may have no verb
    verb_first: bool = False  # a verb at the start of a clause has its own subject behind it, no shared one before it
    months: Mapping[str, int] = field(default_factory=dict)
    modality: tuple[tuple[str, str], ...] = ()
    negation: str = r"(?!)"
    quantifiers: tuple[tuple[str, str], ...] = ()
    conditions: str = r"(?!)"
    exceptions: str = r"(?!)"
    separator: str = r"(?!)"  # what may stand between two assertions of one sentence
    contrast: str = r"(?!)"  # starts a second assertion even if neither has a verb
    sequence: str = r"(?!)"
    fronted: str = r"(?!)"  # `Measured in May, ` describes the assertion behind it
    compound: tuple[tuple[str, str], ...] = ()  # units of two words
    since: str = r"(?!)"  # ends right before the first day on which a statement applies
    until: str = r"(?!)"  # ends right before the last day on which it applies
    before: str = r"(?!)"  # ends right before the first day on which it no longer applies
    declared: tuple[tuple[str, str], ...] = ()  # labels such as `Effective date` and the end of the interval they state
    document: str = r"(?!)"  # a sentence about the document itself, such as `This policy applies from`
    prohibition: str = r"(?!)"  # an instruction not to do something
    narrative: str = r"(?!)"  # greetings, references and descriptions of the page itself
    neutral: str = r"(?!)"  # phrases with a negative word that state something positive
    notices: str = r"(?!)"  # titles that a site puts above a notice
    errors: str = r"(?!)"  # titles of error pages
    attached: str = r"(?!)"  # ends right before a date phrase that describes a thing, as in `accounts created` before a day
    measures: Measures = field(default_factory=Measures)
    usage: Usage = field(default_factory=Usage)
    limits: str = r"(?!)"  # `after` or `until` before a value state the value, not a condition
    verbs: frozenset[str] = frozenset()  # forms that make a clause a sentence
    verb: str = r"(?!)"  # further words that are verbs by their form
    noun: str = r"(?!)"  # `word verb word` where the verb is probably a noun, as in `relevant tests`
    apart: str = r"(?!)"  # `verb verb` that cannot share a subject, as in `drop pins`
    auxiliaries: frozenset[str] = frozenset()  # verbs that start the main clause behind a qualified subject
    imperatives: frozenset[str] = frozenset()
    stop: frozenset[str] = frozenset()
    abbreviations: frozenset[str] = frozenset()
    booleans: Mapping[str, bool] = field(default_factory=dict)
    synonyms: Mapping[str, str] = field(default_factory=dict)  # inflected or related word to one stem
    opposites: Mapping[str, str] = field(default_factory=dict)  # stem of a word that denies another, as `exclude` denies `include`
    concepts: Mapping[str, str] = field(default_factory=dict)  # word to the English stem with the same meaning, to compare languages
    endings: tuple[tuple[str, str], ...] = ()  # pattern and replacement for words without an entry

    def has(self, words: frozenset[str], word: str) -> bool:
        """`word` is folded already."""
        return word in words or any(word.startswith(p) and word[len(p):] in words for p in self.prefixes)

    def stem(self, word: str) -> str:
        """Folded base form for retrieval. Unknown words only lose an attached particle that leaves a real word."""
        found = self.word(self.synonyms, word)
        if found:
            return str(found)
        folded = key(word)
        for prefix in self.prefixes:
            if folded.startswith(prefix) and len(folded) - len(prefix) >= 3:
                folded = folded[len(prefix):]
                break
        for pattern, shorter in self.endings:
            plain = re.sub(pattern, shorter, folded)
            if plain != folded:
                return self.synonyms.get(plain, plain)
        return folded

    def concept(self, word: str) -> str:
        """Stem that is the same in every language, if this pack knows one."""
        found = self.word(self.concepts, word) if self.concepts else None
        stem = self.stem(word)
        shared = found or self.concepts.get(stem)
        return language("en").stem(str(shared)) if shared else stem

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
