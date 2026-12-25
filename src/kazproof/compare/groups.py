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
    against: frozenset[str] = frozenset()  # names of those who are left if this group is not meant, as `private` for `business`


_PRIVATE = frozenset(("private", "person", "individual", "consumer", "b2c", "الأفراد", "فرد", "مستهلك"))
_KINDS = (
    Kind("business", _BUYERS, {"en": "business corporate commercial", "ar": "الشركات التجاريون التجاريين التجاري الأعمال"}, frozenset(("company", "firm", "trader", "b2b", "شرك", "تجار")), _PRIVATE),
    Kind("enterprise", _BUYERS, {"en": "enterprise", "ar": "المؤسسات"}, frozenset(("company", "شرك", "موسس")), _PRIVATE),
    Kind("private", _BUYERS, {"en": "private", "ar": "الأفراد"}, frozenset(("person", "consumer", "b2c", "مستهلك")), frozenset(("business", "corporate", "commercial", "enterprise", "company", "firm", "trader", "b2b", "شرك", "تجار", "موسس"))),
    Kind("premium", _BUYERS | {"member", "user"}, {"en": "premium", "ar": "المميزون المميزين المميز"}),
    Kind("student", _BUYERS | {"member", "user"}, {"en": "student", "ar": "الطلاب"}),
    Kind("new", _PEOPLE, {"en": "new", "ar": "الجدد الجديد"}, against=frozenset(("existing", "current", "الحاليين", "الحالي", "الحاليون"))),
    Kind("temporary", _STAFF, {"en": "temporary", "ar": "المؤقتون المؤقتين المؤقت"}, against=frozenset(("permanent", "الدائمون", "الدائمين", "الدائم"))),
)
_KIND = {tag: {key(w): k for k in _KINDS for w in k.words[tag].split()} for tag in ("en", "ar")}
_WORD, _NAME = re.compile(r"[^\W\d_]+"), re.compile(r"[^\W_]+")
# `New and existing customers` are all of them.
_JOINED = {"en": (re.compile(r"(?:\b(?:and|or|nor)|[,/&-])\s*\Z"), re.compile(r"\s*(?:,\s*)?(?:(?:and|or|nor)\b|[/&])")),
           "ar": (re.compile(r"(?:(?<!\w)او|[،,/])\s*\Z"), re.compile(r"\s*(?:[،,/]|و|او(?!\w))"))}
# A page can say that all of it is about one group, or whom it means with a word.
_LIMITS = {"en": re.compile(r"\b(?:appl(?:y|ies)|valid|only|solely|exclusively|means?|refers?|defined?|covers?|concerns?|governs?|intended|addressed|audience|serves?|sells?)\b|^(?:this|these)\b.*\bfor\b|\b(?:is|are) for\b"),
           "ar": re.compile(r"(?<!\w)(?:و?[تي]سري|و?[تي]نطبق|و?[تي]طبق|فقط|حصرا|[تي]قصد|نقصد|المقصود|[تين]عني|[تي]خص|موجهة?|مخصصة?|خاصة?|[تي]قتصر|هم|الجمهور|الفية|نخدم|نبيع)(?!\w)|^(?:(?:جميع|كل) )?\w+نا \w+\W*\Z")}
# What is said about whom a page does not serve. `Private customers cannot return sale items` is only a rule for them.
_LEFT_OUT = {"en": (re.compile(r"\b(?:served?|serving|sell|sold|sales?|accept(?:s|ed)?|suppl(?:y|ies|ied)|deliver(?:s|ed|y|ies)?|orders?|buy|use|open to|available|with|here|except\w*|exclud\w*|without|not for|for you|no (?:private|individual|person|consumer|business|corporate|commercial|enterprise|compan|firm|trader|b2)\w*)\b"), re.compile(r"\b(?:except|exclud\w*|without)\b")),
             "ar": (re.compile(r"(?<!\w)(?:نقبل|[تي]قبل|نتعامل|نورد|نوصل|الطلب|الشراء|التسوق|البيع|المبيعات|هنا|لسنا|مشمول\w*|[تي]شمل|باستثناء|عدا|ماعدا|(?:ال)?مستثن\w*|ليست? (?:موجهه? |مخصصه? )?ل\w+)(?!\w)"), re.compile(r"(?<!\w)(?:باستثناء|عدا|ماعدا|(?:ال)?مستثن\w*)(?!\w)"))}
# `Company-wide` means everybody in the company and no company among the customers.
_WIDE = re.compile(r"\b(?:company|enterprise|business|firm|corporate)[- ]?wide\b|(?<!\w)عل[يى] مستو[يى] (?:الشرك[هة]|الموسس[هة])(?!\w)")
_SECTOR = "قطاع"  # `عملاء قطاع الأعمال` are business customers.
_IS = re.compile(r"\b(?:is|are) (?:(?:an?|all|always|only|mostly|mainly|usually) )*(\w+)(?: (\w+))?")


@dataclass(frozen=True)
class Group:
    people: str
    kind: Kind | None  # None if no known word narrows them
    stem: str = ""  # the word that does, as a comparison knows it
    joined: bool = False  # another group stands beside it
    last: int = 0  # where its words end in the folded text
    sector: str = ""  # a word between them that says nothing of its own, as a comparison knows it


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
        sector = tag == "ar" and beside + 1 < len(words) and words[beside][0] == _SECTOR
        beside += sector
        first, last = (beside, at) if tag == "en" else (at, beside)
        kind = _KIND[tag].get(words[beside][0]) if 0 <= beside < len(words) and not plain[words[first].end():words[last].start()].replace(_SECTOR, "", sector).strip() else None
        if kind is None or people not in kind.of:
            found.append(Group(people, None, last=word.end()))
        else:
            before, after = _JOINED[tag]
            found.append(Group(people, kind, pack.concept(words[beside][0]), bool(before.search(plain[:words[first].start()]) or after.match(plain[words[last].end():])), words[last].end(), pack.concept(_SECTOR) if sector else ""))
    return tuple(found)


def mentions(label: str, tag: str, kind: Kind) -> bool:
    """Whether a heading, a path or a sentence names this group, as `customers` do that are `business`, `corporate` or `companies`."""
    return _named(label, tag, _names(kind, tag.casefold().partition("-")[0]))


def _named(label: str, tag: str, names: frozenset[str]) -> bool:
    return not names.isdisjoint(language(tag).concept(w) for w in _NAME.findall(_WIDE.sub(" ", folded(label)[0])))


def _names(kind: Kind, tag: str) -> frozenset[str]:
    return kind.hints | {kind.name} | {language(tag).concept(key(w)) for w in kind.words.get(tag, "").split()}


def limits(text: str, tag: str, kind: Kind) -> bool:
    """Whether a sentence may say that everything around it is about this group."""
    short = tag.casefold().partition("-")[0]
    if short not in _LIMITS:
        return False
    if _leaves_out(text, tag, kind, short):
        return True
    if not mentions(text, tag, kind):
        return False
    plain = folded(text)[0].strip()
    if _LIMITS[short].search(plain):
        return True
    pack = language(tag)  # `Our customers are companies`.
    return short == "en" and any({pack.concept(w) for w in m.groups("")} & _names(kind, short) and any(pack.concept(w) in kind.of for w in _WORD.findall(plain[:m.start()])) for m in _IS.finditer(plain))


def _leaves_out(text: str, tag: str, kind: Kind, short: str) -> bool:
    """`We do not serve private customers`. Who is left then are companies, although no word says so."""
    pack, plain = language(tag), folded(text)[0]
    about, without = _LEFT_OUT[short]
    if not kind.against or not (re.search(pack.negation, plain) or without.search(plain)) or not (about.search(plain) or _LIMITS[short].search(plain)):
        return False
    names = frozenset(pack.concept(key(w)) for w in kind.against)
    apart = {"private"} if not any(g.kind and g.kind.name == "private" for g in groups(text, tag)) else set()  # `Private data` are no people.
    return _named(text, tag, names - apart)


def bounded(text: str, tag: str) -> bool:
    """Whether `only` stands behind the group and belongs to something else, as in `business customers can only return it within 14 days`. `Only business customers` and `business customers only` say that nobody else may."""
    named, plain = groups(text, tag), folded(text)[0]
    marks = [m for pattern, name in language(tag).quantifiers if name == "only" for m in re.finditer(pattern, plain)]
    return len(named) == 1 and bool(marks) and all(m.start() > named[0].last and _WORD.search(plain[named[0].last:m.start()]) is not None for m in marks)
