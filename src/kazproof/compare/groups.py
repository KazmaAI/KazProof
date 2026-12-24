"""Groups of people that a sentence names, such as `business customers` beside `customers`.

A rule for a narrower group stands beside the general one and does not contradict it. Only pairs of words in the lists below are known as such.
A word that is not listed could be decoration (`valued customers`) or mean everybody (`registered users`), so the difference stays visible then.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import re

from ..extract.languages import folded, key, language

_BUYERS = frozenset(("customer", "buyer", "subscriber", "مشترك"))
_STAFF = frozenset(("employee", "worker"))
_PEOPLE = _BUYERS | _STAFF | {"member", "user", "guest"}


@dataclass(frozen=True)
class Kind:
    name: str
    of: frozenset[str]  # `Company employees` are all employees, so not every word narrows every group
    words: dict[str, str]  # by language, all with the same meaning
    hints: frozenset[str] = frozenset()  # what else a sentence calls them, as in `our customers are companies`


_KINDS = (
    Kind("business", _BUYERS, {"en": "business corporate commercial", "ar": "الشركات التجاريون التجاريين التجاري الأعمال"}, frozenset(("company", "firm", "trader", "b2b", "شرك", "تجار"))),
    Kind("enterprise", _BUYERS, {"en": "enterprise", "ar": "المؤسسات"}, frozenset(("company", "شرك", "موسس"))),
    Kind("private", _BUYERS, {"en": "private", "ar": "الأفراد"}, frozenset(("person", "consumer", "b2c", "مستهلك"))),
    Kind("premium", _BUYERS | {"member", "user"}, {"en": "premium", "ar": "المميزون المميزين المميز"}),
    Kind("student", _BUYERS | {"member", "user"}, {"en": "student", "ar": "الطلاب"}),
    Kind("new", _PEOPLE, {"en": "new", "ar": "الجدد الجديد"}),
    Kind("temporary", _STAFF, {"en": "temporary", "ar": "المؤقتون المؤقتين المؤقت"}),
)
_KIND = {tag: {key(w): k for k in _KINDS for w in k.words[tag].split()} for tag in ("en", "ar")}
_WORD, _NAME = re.compile(r"[^\W\d_]+"), re.compile(r"[^\W_]+")
# `New and existing customers` are all of them.
_JOINED = {"en": (re.compile(r"(?:\b(?:and|or|nor)|[,/&-])\s*\Z"), re.compile(r"\s*(?:,\s*)?(?:(?:and|or|nor)\b|[/&])")),
           "ar": (re.compile(r"(?:(?<!\w)او|[،,/])\s*\Z"), re.compile(r"\s*(?:[،,/]|و|او(?!\w))"))}
# A page can say that all of it is about one group, or whom it means with a word.
_LIMITS = {"en": re.compile(r"\b(?:appl(?:y|ies)|valid|only|solely|exclusively|means?|refers?|defined?|covers?|concerns?|governs?|intended|addressed|audience|serves?|sells?)\b|^(?:this|these)\b.*\bfor\b|\b(?:is|are) for\b"),
           "ar": re.compile(r"(?<!\w)(?:و?[تي]سري|و?[تي]نطبق|و?[تي]طبق|فقط|حصرا|[تي]قصد|نقصد|المقصود|[تين]عني|[تي]خص|موجهة?|مخصصة?|خاصة?|[تي]قتصر|هم|الجمهور|الفية|نخدم|نبيع)(?!\w)|^(?:(?:جميع|كل) )?\w+نا \w+\W*\Z")}
_IS = re.compile(r"\b(?:is|are) (?:(?:an?|all|always|only|mostly|mainly|usually) )*(\w+)(?: (\w+))?")


@dataclass(frozen=True)
class Group:
    people: str
    kind: Kind | None  # None if no known word narrows them
    stem: str = ""  # the word that does, as a comparison knows it
    joined: bool = False  # another group stands beside it


@lru_cache(maxsize=65536)
def groups(text: str, tag: str) -> tuple[Group, ...]:
    """Every mention of people, in the order of the text."""
    tag = tag.casefold().partition("-")[0]
    if tag not in _KIND:
        return ()
    pack, plain, found = language(tag), folded(text)[0], []
    words = [*_WORD.finditer(plain)]
    for at, word in enumerate(words):
        if (people := pack.concept(word[0])) not in _PEOPLE:
            continue
        beside = at - 1 if tag == "en" else at + 1  # An Arabic adjective follows.
        first, last = (beside, at) if tag == "en" else (at, beside)
        kind = _KIND[tag].get(words[beside][0]) if 0 <= beside < len(words) and not plain[words[first].end():words[last].start()].strip() else None
        if kind is None or people not in kind.of:
            found.append(Group(people, None))
        else:
            before, after = _JOINED[tag]
            found.append(Group(people, kind, pack.concept(words[beside][0]), bool(before.search(plain[:words[first].start()]) or after.match(plain[words[last].end():]))))
    return tuple(found)


def mentions(label: str, tag: str, kind: Kind) -> bool:
    """Whether a heading, a path or a sentence names this group, as `customers` do that are `business`, `corporate` or `companies`."""
    short = tag.casefold().partition("-")[0]
    return not _names(kind, short).isdisjoint(language(tag).concept(w) for w in _NAME.findall(folded(label)[0]))


def _names(kind: Kind, tag: str) -> frozenset[str]:
    return kind.hints | {kind.name} | {language(tag).concept(key(w)) for w in kind.words.get(tag, "").split()}


def limits(text: str, tag: str, kind: Kind) -> bool:
    """Whether a sentence may say that everything around it is about this group."""
    short = tag.casefold().partition("-")[0]
    if short not in _LIMITS or not mentions(text, tag, kind):
        return False
    plain = folded(text)[0].strip()
    if _LIMITS[short].search(plain):
        return True
    pack = language(tag)  # `Our customers are companies`.
    return short == "en" and any({pack.concept(w) for w in m.groups("")} & _names(kind, short) and any(pack.concept(w) in kind.of for w in _WORD.findall(plain[:m.start()])) for m in _IS.finditer(plain))
