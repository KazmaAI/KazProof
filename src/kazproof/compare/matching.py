"""Find statements about the same subject. An index over their words replaces comparing every pair."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache
from hashlib import blake2b
from heapq import heappop, heappush
from itertools import count
from math import log
import re

from ..domain.pace import each
from ..domain.scope import Scope
from ..extract.languages import folded, key, language
from ..extract.quantities import PRICE, UNITS, Fact, counted, facts, label_unit, named, numbered, rhythms
from ..extract.text import squash
from .groups import groups

NEAR = 0.42  # below this, two statements are not about the same subject
SURE = 0.6
CANDIDATES = 8
SERIES = 4  # so many statements that differ in one word only are about different things, and this word names them
FRAME = 2  # words that they have in common at least
CROWD = 64  # a longer series does not say which of its words are alternatives
_LONG, _MANY, _STEPS, _LEAST, _PAIRS = 4000, 1000, 2000, 0.15, 10000  # places to read one by one, places worth sorting out, combinations to look at, share of the weight that has to be common, results to keep
_TOKEN = re.compile(r"[^\W_](?:[^\W_]|['\u2019\u0300-\u036f\u064b-\u065f\u0670](?=\w)|[\u064b-\u065f\u0670])*")
_QUALIFIER, _CONTEXT, _FOREIGN, _MEASURE, _APART = 0.4, 0.8, 0.5, 0.5, 0.25
_NAMED = ("plan", "edition", "version", "region", "audience", "tenant", "platform")
_PAIRS_AGAINST = [frozenset(map(language("en").stem, pair.split())) for pair in ("open closed", "locked unlocked", "public private", "visible hidden", "show hide", "automatic manual", "temporary permanent", "empty full", "internal external", "begin end", "start stop", "inward outward", "increase decrease",
                                                                              "minimum maximum", "encrypt decrypt")]
_ACTIONS = [frozenset(map(language("en").stem, pair.split())) for pair in ("import export", "upload download", "send receive", "arrive depart", "buy sell", "incoming outgoing")]  # Two things that somebody does, and no contradiction.
_AGAINST = {word: frozenset(other for pair in (*_PAIRS_AGAINST, *_ACTIONS) if word in pair for other in pair - {word}) for pair_ in (*_PAIRS_AGAINST, *_ACTIONS) for word in pair_}
ACTIONS = frozenset().union(*_ACTIONS)
CONTRARY = {frozenset(x.split()) for x in ("before after", "before from", "until after", "until from", "with without", "if unless", "at unless", "above below", "inside outside")}  # Both cannot hold for the same thing.
APART = {frozenset(x.split()) for x in ("before during", "after during", "before at", "after at", "before if", "to from", "into out", "at outside", "until during")}  # They say something else, and nobody can tell whether it matters.
_TELLING = frozenset("another others again instead both few several own".split())  # Short words that change what a sentence says.
_BEFORE_NOUN = frozenset("a an the this that these those each every any no all some of for by with from in on per your our their its his her my whose".split())
_DEGREE = frozenset(key(w) for w in "enough sufficient necessary possible كاف كافية ضروري ممكن longest shortest latest earliest highest lowest largest smallest longer shorter later earlier higher lower larger smaller أطول أقصر أقصى أدنى أعلى أقل أكبر أصغر".split())  # They tell how much or how well, and not of what.
SOONER, LATER = (frozenset(key(w) for w in words.split()) for words in ("before until till up under below قبل حتى لغاية دون تحت", "after from since over above بعد من منذ فوق"))  # What stands before a value and says on which side of it something is.
FEWER, MORE = (frozenset(key(w) for w in words.split()) for words in ("less fewer lower shorter smaller cheaper earlier younger أقل أدنى أقصر أصغر أرخص أبكر", "more higher longer larger bigger dearer later older أكثر أعلى أطول أكبر أغلى"))
_IDLE = frozenset(key(w) for w in "us me him them itself themselves ourselves yourself yourselves myself anything something everything anyone someone everyone anybody somebody everybody value values date dates لنا لكم لهم إياه إياها قيمة قيم تاريخ تواريخ".split())  # Who is spoken to, and that a value or a day follows.
_BEFORE_VERB = frozenset("i you we they he she it to not never who".split())
GENERAL = frozenset(language(tag).concept(w) for tag, words in (("en", "thing item object article product goods piece amount sum file content kind type sort person people"), ("ar", "شخص أشخاص شيء أشياء غرض أغراض منتج منتجات سلعة سلع قطعة قطع مبلغ مبالغ ملف ملفات محتوى عملية عمليات نوع"))
                    for w in words.split())  # They stand for nearly every other noun.
_NOBODY = re.compile(r"\b(?:nobody|nothing|no one)\b")
# Without a price. `Pay nothing` denies no more than `free of charge` does.
_FREE = {"en": re.compile(r"(?<!feel )(?<!not )(?<!never )(?<!n't )\bfree(?: of (?:any )?charge)?\b(?! (?:of|from|to|spaces?|seats?|rooms?|places?|time|plans?|tiers?|editions?|versions?|accounts?)\b)|\b(?:at|for) no (?:extra |additional )?(?:cost|charge)\b|\bwithout (?:any |a |an )?(?:extra |additional )?(?:charge|costs?|fee)\b"
                          r"|\b(?:pays?|costs?|charges?) nothing\b|\bnothing is charged\b|\bno (?:fee|charge|costs?)\b"),
         "ar": re.compile(r"(?<!غير )(?<!ليس )(?<!ليست )(?<!\w)(?:[وبف]?(?:ال)?مجان\w*|[وف]?(?:بلا|بدون|من دون|دون) (?:اي )?(?:مقابل|رسوم?|تكلف[هة])|[وف]?لا (?:[تين]دفع\w*|[ين]كلف\w*) (?:اي )?شي\w*)(?!\w)")}
# `Tell customers that they can…` says what follows.
_FRAMED = {"en": re.compile(r"^(?:please )?(?P<word>tell|inform|remind|remember|note|explain)\b(?: [\w'-]+){0,4}? that\b"), "ar": re.compile(r"^(?P<word>اخبر\w*|ابلغ\w*|ذكر\w*|تذكر\w*|لاحظ\w*|اعلم\w*)(?: \w+){0,3}? (?:ب?ان|ب?انه|ب?انها|ب?انهم)(?!\w)")}
# A denial that belongs to a thing, as in `a booking that was not paid is kept`, and none of what is said about it.
_PART = {"en": re.compile(r"(?P<noun>[\w'-]+),? (?:that|which|who|whom|whose)(?: (?:is|are|was|were|be|been|has|have|had|do|does|did|can|could|will|would|may|must|should|i|you|we|they|he|she|it|nobody))*? (?:not|never|cannot|nobody|[\w]+n't)\b"),
         "ar": re.compile(r"(?<!\w)(?:الذي|التي|الذين|اللذان|اللتان|ممن)(?: \w+){0,2}? (?:لا|لم|لن|ليست?)(?!\w)|(?<!\w)غير (?=ال\w)")}
_REFERS = {"en": (re.compile(r"\b(?:it|they|them|these|those)\b"), re.compile(r"^(?:which|who|whose)\b|^(?:(?:on|with|in|for|at) [^,.;]{1,40}?,? )?(?:it|they)\b(?! (?:is|was)(?: \w+){1,3} (?:to|that)\b)"), re.compile(r"\bthen\b")),
           "ar": (re.compile(r"(?<!\w)(?:من|ل|في|ب|عن|علي)(?:ها|هم|هما|هن)(?!\w)|(?<!\w)(?:هي|هم|هما|هن)(?!\w)"), re.compile(r"^(?:و|ف)?(?:هو|هي|هم)(?!\w)"), re.compile(r"(?<!\w)(?:عندئذ|حينئذ|حينها|بعدئذ)(?!\w)|(?<!\w)ف[ت]صبح(?!\w)"))}
ENDING, LASTING = (frozenset(map(language("en").stem, words.split())) for words in ("delete remove discard destroy erase expire end close lose dispose stop leave depart empty", "keep stay remain hold store last continue valid"))
PRICED = frozenset(language("en").stem(w) for w in "free fee price pay cost charge money".split()) | {"unit:money", f"unit:{PRICE}"}  # What says no more than that something has a price, or none.
_COSTS = frozenset(("free", "unit:money", f"unit:{PRICE}"))
HAVING = frozenset(language("en").stem(w) for w in "include cover contain comprise offer provide give get allow permit bring".split())  # What a table says without a verb.
DENYING = frozenset(("without", "except", "unless"))


@lru_cache(maxsize=65536)
def stems(text: str, tag: str) -> tuple[str, ...]:
    """Folded base forms of the words that carry meaning. Numbers count, too."""
    pack = language(tag)
    return tuple(s for w in _TOKEN.findall(text) if key(w) not in pack.stop and (s := pack.stem(w)) not in pack.stop)


def likeness(left: Sequence[str], right: Sequence[str]) -> float:
    if not left or not right:
        return 0.0
    common = sum((Counter(left) & Counter(right)).values())
    return 2 * common / (len(left) + len(right))


@lru_cache(maxsize=65536)
def concepts(text: str, tag: str) -> tuple[frozenset[str], int, frozenset[str]]:
    """Words of a text as stems that several languages share, the number of denials such as `disabled`, and stems without a sure translation."""
    pack, english, found, denied, foreign = language(tag), language("en"), set(), 0, set()
    prohibited = next((p for p, name in pack.modality if name == "must_not"), r"(?!)")
    plain, places = folded(text)
    for pattern, on in pack.switched:
        for match in re.finditer(pattern, plain):
            found.add("enable")
            denied += not on
            text = _blank(text, places[match.start()], places[match.end() - 1] + 1)
    for state, start, end in states(text, tag):
        found.add(state)
        text = _blank(text, start, end)
    for word in _TOKEN.findall(text):
        plain = key(word)
        if any(re.fullmatch(p, plain) for p in (pack.conditions, pack.exceptions, *(q for q, _ in pack.quantifiers))):
            continue
        if plain in pack.stop or plain in pack.auxiliaries or word.isdigit() or pack.word(pack.numbers, word) is not None:
            continue
        stem = pack.stem(word)
        if stem in pack.stop:
            continue
        if stem in pack.opposites or plain in pack.opposites:
            stem = pack.opposites.get(stem) or pack.opposites[plain]
            denied += re.fullmatch(prohibited, plain) is None  # These words make the whole sentence a prohibition already.
        name = pack.concept(word) if stem == pack.stem(word) else english.stem(str(pack.concepts.get(stem, stem)))
        if pack is not english and name in english.opposites:
            name, denied = english.opposites[name], denied + 1
        found.add(name)
        if pack is not english and not pack.shared(word):
            foreign.add(name)
    return frozenset(found), denied, frozenset(foreign)


def _grouped(words: frozenset[str], text: str, tag: str) -> frozenset[str]:
    """`Corporate customers` and `business customers` are the same people."""
    found = [g for g in groups(text, tag) if g.kind]
    names, idle = {g.stem: g.kind.name for g in found if g.kind}, {g.sector for g in found if g.sector}
    return frozenset(names.get(w, w) for w in words if w not in idle)


def _blank(text: str, start: int, end: int) -> str:
    return text[:start] + " " * (end - start) + text[end:]


@lru_cache(maxsize=65536)
def states(text: str, tag: str) -> tuple[tuple[str, int, int], ...]:
    """What is said about the subject in one word, as in `the door is locked`, as a stem with its place."""
    pack, (plain, places) = language(tag), folded(text)
    found = [(m[name], *m.span(name)) for m in re.finditer(pack.states, plain) for name in m.groupdict() if m[name]]
    return tuple((language("en").stem(pack.state.get(word, word)), places[start], places[end - 1] + 1) for word, start, end in found)


_SECTION = re.compile(r"\s*\d+(?:[.\u066b-]\d+)+[.)]?\s+|\s*\d+[.)]\s+")


def leading(text: str) -> int:
    """Where a text begins behind the number of its section, as in `1.2 Visitors…`."""
    return found.end() if (found := _SECTION.match(text)) else 0


@lru_cache(maxsize=65536)
def ordinals(text: str, tag: str) -> tuple[tuple[str, int], ...]:
    """Places in an order, such as `the third day`, with the stem of what is counted."""
    pack, result = language(tag), []
    stated = [f for f in facts(text, tag)]
    words = [*_TOKEN.finditer(text)]
    for at, word in enumerate(words):
        if (number := pack.word(pack.ordinals, word[0])) is None or any(f.start < word.end() and word.start() < f.end for f in stated):
            continue
        beside = words[at - 1:at] if pack.article and key(word[0]).startswith(pack.article) else words[at + 1:at + 2]  # `اليوم الثالث`, but `ثالث يوم`.
        result.append((min(concepts(beside[0][0], tag)[0], default="") if beside else "", int(str(number))))
    return tuple(result)


@dataclass(frozen=True)
class Link:
    """How a part of a sentence stands to the thing that it names first, as in `before every rental`."""

    name: str
    head: str
    text: str


@lru_cache(maxsize=256)
def _linking(tag: str) -> re.Pattern:
    return re.compile(r"(?<![\w-])(?:" + "|".join(f"(?P<{name}_>{words})" for name, words in language(tag).relations) + r")(?![\w-])" if language(tag).relations else r"(?!)")


@lru_cache(maxsize=65536)
def links(text: str, tag: str) -> tuple[Link, ...]:
    """Every such part. What stands before a value belongs to the value."""
    plain, places = folded(text)
    marks = [*_linking(tag).finditer(plain)]
    stated = {f.start for f in facts(text, tag)}
    result, waiting = [], []
    either = {"with", "without"} <= {str(m.lastgroup)[:-1] for m in marks}  # `With or without a password` asks for nothing.
    for mark, following in zip(marks, [*(m.start() for m in marks[1:]), len(plain)]):
        stop = next((m.start() for m in re.finditer(r"[,;:!?\u060c\u061b\u061f]|\.(?=\s|$)", plain[:following]) if m.start() >= mark.end()), following)
        words = [m for m in _TOKEN.finditer(plain, mark.end(), stop)][:5]
        name = str(mark.lastgroup)[:-1]
        if either and name in ("with", "without"):
            continue
        if stop == following < len(plain) and not any(concepts(w[0], tag)[0] for w in words):
            waiting.append((name, mark.start()))  # `Before and after lunch`.
            continue
        if words and places[words[0].start()] not in stated:
            for word in words:
                if heads := concepts(word[0], tag)[0]:
                    result += [Link(n, min(heads), squash(text[places[at]:places[stop - 1] + 1])) for n, at in (*waiting, (name, mark.start()))]
                    break
        waiting = []
    return tuple(result)


_TIME = ("duration", "calendar", "workday", "workhour")
_IMPLIED = {kind: frozenset(language("en").stem(w) for w in words.split()) for kind, words in {
    "time": "time duration long period", "clock": "hour time clock", "money": "price fee amount sum", "data": "size space", "ratio": "rate share"}.items()}


def measure(fact: Fact) -> str:
    """Months, days and business days all measure time, although no exact conversion exists."""
    return "number" if fact.kind == "unlimited" else "time" if fact.family in _TIME else fact.family


@lru_cache(maxsize=65536)
def unvalued(text: str, tag: str) -> str:
    """The text without its values and their units, and without what it says about how often and on which day something happens."""
    for item in sorted({*((x.start, x.end) for x in (*facts(text, tag), *rhythms(text, tag), *named(text, tag))), *((x.at, x.end) for x in numbered(text, tag))}, reverse=True):
        text = text[:item[0]] + " " * (item[1] - item[0]) + text[item[1]:]
    return text


def nothing(fact: Fact) -> bool:
    """Whether it is the price of what costs nothing. `Passage.gratis` says that too, so it counts as an amount only beside another part of a price, such as the half."""
    return fact.unit == PRICE and fact.value == 0


@dataclass(frozen=True)
class Passage:
    """One statement as the comparison needs it. `scope` includes what its page and source say."""

    id: str
    source: str
    path: str
    text: str
    tag: str
    said: str = ""  # the exact words, if `text` shows more
    place: int = 0
    scope: Scope = field(default_factory=Scope)
    context: tuple[str, ...] = ()
    modality: str = "is"
    polarity: str = "positive"
    quantifier: str | None = None
    conditions: tuple[str, ...] = ()
    exceptions: tuple[str, ...] = ()
    form: str = "paragraph"
    procedure: bool = False
    order: int | None = None
    codes: tuple[str, ...] = ()
    terms: Mapping[str, str] = field(default_factory=dict)  # project terms by the name used, the same in every language
    headed: Mapping[str, str] = field(default_factory=dict)  # the terms in its headings and labels
    document: str | None = None
    state: str = "current"

    @property
    def at(self) -> tuple[str, str, int, str]:
        """What puts passages in an order. The name comes last, because it depends on what a workspace saw first."""
        return self.source, self.path, self.place, self.id

    @property
    def section(self) -> tuple[str, str, tuple[str, ...]]:
        return self.source, self.path, self.context

    @cached_property
    def main(self) -> str:
        """The assertion without its conditions and exceptions. Every other character keeps its position."""
        text = self.text
        for phrase in (*self.conditions, *self.exceptions):
            text = text.replace(phrase, " " * len(phrase))
        return text if _TOKEN.search(text) else self.text

    @cached_property
    def wording(self) -> str:
        """The exact words without differences in case, spacing or the final stop."""
        return folded(squash(self.said or self.text))[0].rstrip(".")

    @cached_property
    def words(self) -> Mapping[str, float]:
        """Weight of each word. Conditions and exceptions count less, because a page may leave them out."""
        text = self.main if not self.gratis or self._short not in _FREE else _FREE[self._short].sub(lambda m: " " * len(m[0]), folded(self.main)[0])
        body, _, foreign = concepts(unvalued(text, self.tag), self.tag)
        body |= {"free", *(("fee",) if any(re.search(r"fee|charge|رسوم|رسم", m[0]) for m in _FREE[self._short].finditer(folded(self.text)[0])) else ())} if self.gratis else {"free"} if any(map(nothing, self.values)) else set()
        body = _grouped(body, self.main, self.tag)
        result = {w: _FOREIGN if w in foreign else 1.0 for w in sorted(body)}
        for kind in self.measures:  # What is measured identifies a statement. How much is what gets compared.
            result = {w: v for w, v in result.items() if w not in _IMPLIED.get(kind, ())} | {f"unit:{kind}": 1.0 if kind == PRICE else _MEASURE}
        paced = {language("en").stem(u) for f in self.values for u in f.per}
        result = {w: _QUALIFIER if w in paced else v for w, v in result.items()}
        for phrase in (*self.conditions, *self.exceptions):
            for word in sorted(concepts(unvalued(phrase, self.tag), self.tag)[0]):
                result.setdefault(word, _QUALIFIER)
        for name in self.terms:
            for word in concepts(name, self.tag)[0]:
                result.pop(word, None)
        return result | {f"term:{t}": 1.0 for t in self.terms.values()} | {f"{kind} {name}": 1.0 for kind, names in self.numbers.items() for name in sorted(names)}

    @cached_property
    def numbers(self) -> Mapping[str, frozenset[str]]:
        """Things that are told apart by a number, such as `room 12`."""
        result: dict[str, frozenset[str]] = {}
        for item in numbered(self.text, self.tag):
            result[item.kind] = result.get(item.kind, frozenset()) | item.names
        return result

    @cached_property
    def topics(self) -> frozenset[str]:
        """The kinds of such things that the sentence is about, because nothing is said before them."""
        pack = language(self.tag)
        said = lambda text: sum(pack.has(pack.verbs, key(w)) for w in _TOKEN.findall(text))  # noqa: E731
        return frozenset(x.kind for x in numbered(self.text, self.tag) if said(self.text[:x.start]) == 0 or pack.verb_first and len(self.text[:x.start].split()) < 2)

    @cached_property
    def amounts(self) -> Mapping[str, Fact]:
        """How many of which things, for each that is counted once."""
        found = [(min(names), fact) for word, fact in counted(self.main, self.tag) if (names := concepts(word, self.tag)[0])]
        if self.form == "cell" and len(single := [f for f in self.values if f.kind == "number" and (f.unit is None or f.family.startswith("count:"))]) == 1 and not found:
            found = [(name, single[0]) for label in self.context[-2:] for name in sorted(concepts(unvalued(label, self.tag), self.tag)[0])]  # The column says what is counted.
        often = Counter(name for name, _ in found)
        return {name: fact for name, fact in found if often[name] == 1}

    @cached_property
    def states(self) -> frozenset[str]:
        return frozenset(name for name, _, _ in states(self.text, self.tag))

    @cached_property
    def links(self) -> Mapping[str, tuple[Link, ...]]:
        """The parts of the sentence by what they name."""
        result: dict[str, tuple[Link, ...]] = {}
        for link in links(self.text, self.tag):
            result[link.head] = (*result.get(link.head, ()), link)
        return result

    def against(self, other: Passage) -> list[tuple[str, str]]:
        """Words of which one says the opposite of the other, such as `opens` and `closes`, if no side has both."""
        lacking = self.words.keys() - other.words.keys()
        return [(w, x) for w in sorted(lacking) for x in sorted(_AGAINST.get(w, ())) if x in other.words and x not in self.words]

    @cached_property
    def measures(self) -> tuple[str, ...]:
        paces = rhythms(self.main, self.tag)
        steady = {x.stated.start for x in paces if x.stated}  # `Every seven days` and `weekly` measure the same.
        found = {measure(f) for f in self.values if (f.unit or f.kind in ("date", "clock")) and f.start not in steady and not nothing(f)}
        return tuple(sorted(found | {x.kind for x in named(self.main, self.tag)} | ({"rhythm"} if paces else set())))

    @cached_property
    def around(self) -> frozenset[str]:
        found = {f"term:{t}" for t in self.headed.values()}
        for label in self.context:
            found |= _grouped(concepts(label, self.tag)[0], label, self.tag)
        return frozenset(found) - self.words.keys()

    def alone(self, other: Passage) -> set[str]:
        """The words that say what this statement is about and that the other one lacks, also in its headings."""
        return {w for w in self.words.keys() - other.words.keys() - other.around if self.words[w] > _QUALIFIER}

    @cached_property
    def named(self) -> frozenset[str]:
        """The words of `words` that name a thing or a property. A verb says what happens to it."""
        pack, english = language(self.tag), language("en")
        acts, names = set(), set()
        words = [key(w) for w in _TOKEN.findall(self.main)]
        verbal = [pack.has(pack.verbs, w) or re.fullmatch(pack.verb, w) is not None for w in words]
        for at, word in enumerate(words):
            before, behind = words[at - 1] if at else "", words[at + 1:at + 2]
            noun = pack is english and word not in pack.auxiliaries and (before in _BEFORE_NOUN or at > 0 and verbal[at - 1] and before not in pack.auxiliaries or before not in _BEFORE_VERB and before not in pack.auxiliaries and (verbal[at + 1:at + 2] == [True] or behind in (["that"], ["which"], ["of"])))
            leads = at == 0 and pack.verb_first and self.form != "cell" and not word.startswith(pack.article) and bool(behind) and any(behind[0].startswith(p) for p in pack.prefixes if p.endswith(pack.article) or p == "لل")  # `أعد الكتاب`
            act = verbal[at] and not noun or leads or word in _DEGREE or pack is english and word.endswith("ly")  # `The export` and `exports are kept`, but `we export`.
            (acts if act else names).update(concepts(word, self.tag)[0])
        for phrase in (*self.conditions, *self.exceptions):
            names |= concepts(unvalued(phrase, self.tag), self.tag)[0] if phrase not in self.main else set()
        return frozenset(w for w in self.words if not w.startswith("unit:") and (w not in acts or w in names or w in self.proper)) - spans()

    @cached_property
    def home(self) -> frozenset[str]:
        """Proper names that the title of the page has as well, such as the station that the page is about. A language without capitals shows them only as words that nobody translated."""
        pack = language(self.tag)
        if not self.context or self.form == "cell":
            return frozenset()
        title = {key(w) for w in _TOKEN.findall(self.context[0])}
        words = [m[0] for m in _TOKEN.finditer(self.main)]
        foreign = concepts(self.main, self.tag)[2]
        return frozenset(name for at, word in enumerate(words) if key(word) in title and (at and word[:1].isupper() if pack.capital else True) for name in concepts(word, self.tag)[0] if pack.capital or name in foreign)

    @cached_property
    def proper(self) -> frozenset[str]:
        """Names with a capital letter inside of the sentence."""
        words = [m[0] for m in _TOKEN.finditer(self.main)]
        return frozenset(name for word in words[1:] if language(self.tag).capital and word[:1].isupper() for name in concepts(word, self.tag)[0])

    @cached_property
    def refers(self) -> bool:
        """Whether the thing that the sentence is about stands in an earlier one, as in `it costs 3 dollars there` or `we keep them for 35 days`."""
        if self.form == "cell" or self._short not in _REFERS:
            return False
        (anywhere, first, later), plain = _REFERS[self._short], folded(self.main)[0].strip()
        return anywhere.search(plain) is not None and not self.named - self.light or first.search(plain) is not None or later.search(plain) is not None and not self.conditions

    @cached_property
    def light(self) -> frozenset[str]:
        """Words that tell nothing of their own: those without a meaning by themselves, those that make a value a bound, and those of a duty, which are compared as such."""
        pack, (plain, places) = language(self.tag), folded(self.main)
        marks = [m.span() for pattern in (pack.negation, *(p for p, _ in (*pack.modality, *pack.quantifiers))) for m in re.finditer(pattern, plain) if m[0]]
        found = {(places[a], places[b - 1] + 1) for a, b in (*marks, *(m.span() for m in _linking(self.tag).finditer(plain) if m[0]))}
        words = [*_TOKEN.finditer(self.main)]
        if (framed := _FRAMED.get(self._short)) and (m := framed.match(plain)):
            found.add((places[m.start("word")], places[m.end("word") - 1] + 1))
        for fact in self.values:
            if fact.kind == "version" and (before := [w.span() for w in words if w.end() <= fact.start]):
                found.add(before[-1])  # What stands before its number.
            if fact.operator != "eq" and fact.start:
                near, at = folded(self.main[:fact.start])
                for pattern in (*(p for p, _ in pack.bounds), *(re.escape(p) for p, _ in pack.comparators)):
                    if m := re.search(rf"(?:{pattern})\s*\Z", near):  # `ألا يزيد وزن الحقيبة على` holds a noun. A word that the bound does without says something of its own.
                        parts = [*re.finditer(r"\S+", m[0])]
                        found |= {(at[m.start() + x.start()], at[m.start() + x.end() - 1] + 1) for x in parts if len(parts) == 1 or not re.fullmatch(rf"(?:{pattern})\s*", squash(m[0][:x.start()] + m[0][x.end():]))}
        often, seldom = Counter(), Counter()
        for word in words:
            plain = key(word[0])
            forms = (plain, *(plain[len(p):] for p in pack.prefixes if plain.startswith(p)))
            idle = plain == "مقابل" and self.gratis or plain in pack.filler and plain not in _TELLING or any(x in _IDLE for x in forms) or any(x in pack.stop for x in forms[1:]) or any(a <= word.start() < b for a, b in found)
            for name in concepts(word[0], self.tag)[0]:
                (often if idle else seldom)[name] += 1
        return frozenset(often.keys() - seldom.keys())

    @property
    def _short(self) -> str:
        return self.tag.casefold().partition("-")[0]

    @cached_property
    def gratis(self) -> bool:
        """Whether something has no price."""
        pattern = _FREE.get(self._short)
        return pattern is not None and pattern.search(folded(self.said if self.form == "cell" else self.text)[0]) is not None  # `Free` can be the name of a row. In `not free of charge` the value is there as well, and denied.

    def priced(self, phrase: str) -> bool:
        """Whether a condition such as `without a fee` only says that something has no price."""
        return self.gratis and _FREE[self._short].search(folded(phrase)[0]) is not None

    @cached_property
    def refused(self) -> bool:
        """Whether its conditions deny something, as in `if the first key is not broken`. `Unless it is broken` says the same."""
        pack, times = language(self.tag), len(self.exceptions)
        for phrase in (*self.conditions, *self.exceptions):
            plain = re.sub(rf"{pack.neutral}|^ما لم ", " ", folded(phrase)[0])  # `ما لم` is `unless`.
            times += len(re.findall(pack.negation, plain)) + len(_NOBODY.findall(plain)) + concepts(phrase, self.tag)[1]
        return times % 2 == 1

    @cached_property
    def lacking(self) -> bool:
        """Whether it speaks of a thing that something is denied of, such as a booking that was not paid."""
        return self._parts()[1]

    def _parts(self) -> tuple[str, bool]:
        """The folded assertion without the denials that belong to a thing or a price, and whether there was one of a thing."""
        plain, pack, found = folded(self.main)[0], language(self.tag), False
        if self.gratis:
            plain = _FREE[self._short].sub(" ", plain)
        if (pattern := _PART.get(self._short)) is None:
            return plain, False
        for match in reversed([*pattern.finditer(plain)]):
            if (noun := match.groupdict().get("noun")) and pack.has(pack.verbs, noun) and not self._names(noun):  # `We promise that data is not sold`.
                continue
            plain, found = plain[:match.start()] + " " + plain[match.end():], True
        return plain, found

    def _names(self, word: str) -> bool:
        return not concepts(word, self.tag)[0].isdisjoint(self.named)

    def acts(self) -> tuple[bool, bool]:
        """Whether something ends or lasts, as in `we remove` and `it may stay`."""
        return not ENDING.isdisjoint(self.words), not LASTING.isdisjoint(self.words)

    def ends(self, other: Passage) -> bool:
        """Whether one tells how long something lasts and the other one when it ends."""
        (mine, kept), (theirs, stays) = self.acts(), other.acts()
        return mine and stays and not theirs or theirs and kept and not mine

    @cached_property
    def denied(self) -> bool:
        """`not included` and `excluded` mean the same."""
        plain, part = self._parts()
        said = self.polarity == "negative" or self.modality == "must_not"
        if said and (part or self.gratis):  # Then the denial may be the one that was taken out.
            pack = language(self.tag)
            rest = re.sub(pack.neutral, " ", plain)
            said = re.search(pack.negation, rest) is not None or any(name == "must_not" and re.search(pattern, rest) for pattern, name in pack.modality)
        return ((said or _NOBODY.search(plain) is not None) + concepts(plain if part or self.gratis else self.main, self.tag)[1]) % 2 == 1

    @cached_property
    def values(self) -> tuple[Fact, ...]:
        """Values outside of the exceptions, in the order of the text."""
        text = self.text
        for phrase in self.exceptions:
            text = text.replace(phrase, " " * len(phrase))
        found = [f for f in facts(text, self.tag) if f.start >= leading(text)]  # The number of a section is no amount.
        if self.form == "cell" and (single := [f for f in found if f.kind == "number" and f.start >= len(text) - len(self.said)]) and all(f.unit is None for f in single):
            unit = label_unit(self.context[-1], self.tag) if self.context else None
            found = [replace(f, unit=unit) if f in single else f for f in found]
        return tuple(found)


@lru_cache(maxsize=1)
def spans() -> frozenset[str]:
    """Stems of the units of time, which name nothing."""
    pack = language("en")
    return frozenset(pack.stem(w) for w, unit in pack.units.items() if UNITS.get(unit, ("",))[0] in _TIME)


@lru_cache(maxsize=65536)
def _number(word: str) -> int:
    return int.from_bytes(blake2b(word.encode("utf-8"), digest_size=8).digest(), "big")


class Series:
    """Finds the words that name one of several things, such as the warehouse in a list of rules with one for each warehouse.

    A sentence without one of its words is a frame. Two wordings of the same rule share a frame, too, so two or three sentences in it say nothing.
    """

    def __init__(self, passages: Iterable[Passage]):
        sentences = {frozenset(p.words) for p in passages if sum(not w.startswith("unit:") for w in p.words) > FRAME}  # The same sentence at several places counts once.
        counted: Counter[int] = Counter()
        for words in sentences:
            whole = sum(map(_number, words))
            counted.update(whole - _number(w) for w in words)
        found: dict[int, set[str]] = {k: set() for k, n in counted.items() if n >= SERIES}
        del counted
        for words in sentences:
            whole = sum(map(_number, words))
            for word in words:
                if (names := found.get(whole - _number(word))) is not None:
                    names.add(word)
        self._others: dict[str, set[str]] = defaultdict(set)
        for names in found.values():
            for word in names if len(names) <= CROWD else ():
                self._others[word] |= names
        self._frames = found.keys()

    def _names(self, passage: Passage, word: str) -> bool:
        return sum(map(_number, passage.words)) - _number(word) in self._frames

    def apart(self, left: Passage, right: Passage) -> bool:
        """Whether each of them has a word that the other one lacks, and these words name different things here or in another series."""
        mine, theirs = left.alone(right), right.alone(left)
        if not mine or not theirs:
            return False
        return self.differ(mine, theirs) or any(self._names(left, w) for w in mine) or any(self._names(right, w) for w in theirs)

    def differ(self, mine: Iterable[str], theirs: Iterable[str]) -> bool:
        """Whether a list anywhere has one of these words where it has one of the others."""
        theirs = frozenset(theirs)
        return any(not theirs.isdisjoint(self._others.get(w, ())) for w in mine)


class Frames:
    """Finds the same sentence on several pages, each about its own thing, such as `There are 12 platforms` on the page of every station. The titles tell the things apart.

    Two or three such pages may as well speak of the same thing, so they say nothing.
    """

    def __init__(self, passages: Iterable[Passage]):
        self._passages = [p for p in passages if p.context]
        self._titles = {p.context[0]: frozenset(map(key, _TOKEN.findall(p.context[0]))) for p in self._passages}
        self._told: dict[str, tuple[str, tuple[str, ...]]] = {}
        pages: dict[tuple[str, tuple[str, ...]], dict[tuple[str, str], str]] = defaultdict(dict)
        for passage in self._passages:
            if frame := self._frame(passage):
                pages[frame][passage.at[:2]] = passage.context[0]
        self._usual: dict[tuple[str, tuple[str, ...]], frozenset[str]] = {}  # what most titles of the pages with this sentence have
        for frame, titles in pages.items():
            names = Counter(w for t in titles.values() for w in self._titles[t])
            usual = frozenset(w for w, n in names.items() if n * 2 >= len(titles))
            if len({self._titles[t] - usual for t in titles.values()}) >= SERIES:
                self._usual[frame] = usual
        self._pages: dict[tuple[str, str], list[Passage]] = defaultdict(list)
        for passage in self._passages if self._usual else ():
            self._pages[passage.at[:2]].append(passage)
        self._title = {page: self._titles[members[0].context[0]] for page, members in self._pages.items()}
        self._places: dict[str, set[tuple[str, str]]] = defaultdict(set)
        folders: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
        for page, title in self._title.items():
            folders[self._folder(page)].append(page)
            for word in title:
                self._places[word].add(page)
        self._folders = {folder: (pages_, frozenset.intersection(*(self._title[p] for p in pages_))) for folder, pages_ in folders.items()}  # with the words that all titles in it have
        self._often: dict[frozenset[str], bool] = {}  # whether more than a few titles have all of these words
        self._related: dict[tuple[tuple[str, str], frozenset[str]], list[tuple[str, str]]] = {}

    @staticmethod
    def _folder(page: tuple[str, str]) -> tuple[str, str]:
        return page[0], page[1].rpartition("/")[0]

    def _frame(self, passage: Passage) -> tuple[str, tuple[str, ...]] | None:
        if not passage.context:
            return None
        if passage.id not in self._told:
            title = self._titles[passage.context[0]]
            self._told[passage.id] = passage.tag, tuple(w for w in map(key, _TOKEN.findall(unvalued(passage.text, passage.tag))) if w not in title and not w.isdigit())
        frame = self._told[passage.id]
        return frame if len(frame[1]) > FRAME else None

    def spread(self, passage: Passage) -> bool:
        """Whether many pages have this sentence, each for its own thing."""
        return self._frame(passage) in self._usual

    def beside(self, passage: Passage) -> list[Passage]:
        """What can be about the same thing as such a sentence: pages of its folder and pages that share a name, unless they are about another thing."""
        page, usual = passage.at[:2], self._usual[self._frame(passage)]
        if (page, usual) not in self._related:
            near = {*self._folders[self._folder(page)][0], *(x for w in self._title[page] - usual for x in self._places[w])}
            self._related[page, usual] = sorted(x for x in near if not self._other(page, x, usual)) if self._title[page] - usual else []
        return [p for x in self._related[page, usual] for p in self._pages[x] if p.id != passage.id]

    def apart(self, left: Passage, right: Passage) -> bool:
        """Whether one of them stands on many pages, and the page of the other one is about something else."""
        usual = next((self._usual[f] for f in (self._frame(left), self._frame(right)) if f in self._usual), None)
        return usual is not None and bool(left.context and right.context) and self._other(left.at[:2], right.at[:2], usual)

    def _other(self, one: tuple[str, str], far: tuple[str, str], usual: frozenset[str]) -> bool:
        """Whether the title of each page has a name that the other one lacks, and nothing says that both are about one thing."""
        mine, theirs = self._title[one] - usual, self._title[far] - usual
        if one == far or not mine - theirs or not theirs - mine:
            return False
        both = mine & theirs
        if not both or all(any(c.isdigit() for w in x for c in w) for x in (mine - theirs, theirs - mine)):  # `Line 101 to the harbour` and `line 102 to the harbour`.
            return True
        if (folder := self._folder(one)) == self._folder(far) and both <= self._folders[folder][1]:
            return False  # The folder of one station.
        if both not in self._often:
            self._often[both] = len(set.intersection(*(self._places[w] for w in both))) > SERIES
        return self._often[both]


class Index:
    """Weights depend on how common a word is among all passages that are compared with each other."""

    def __init__(self, governing: Iterable[Passage], others: Iterable[Passage] = ()):
        self.passages = sorted(governing, key=lambda p: p.at)
        everything = [*self.passages, *others]
        seen = Counter(w for p in each(everything, "Looking at the words of every statement") for w in p.words)
        size = max(2, len(everything))
        self._common = {w: 1 + log(size / n) / log(size) for w, n in seen.items()}
        self._postings: dict[str, list[int]] = defaultdict(list)
        for number, passage in enumerate(self.passages):
            for word in passage.words:
                self._postings[word].append(number)
        self._often = max(200, len(self.passages) // 10)
        self._everything: Sequence[Passage] = everything
        self._weighed: dict[str, tuple[dict[str, float], float]] = {}
        self._sets: dict[str, frozenset[int]] = {}
        self._pairs: dict[tuple[str, str], frozenset[int]] = {}

    @cached_property
    def series(self) -> Series:
        return Series(self._everything)

    @cached_property
    def named(self) -> Mapping[str, frozenset[str]]:
        """Words that are a name here and a common word elsewhere, such as a plan called `Start`, with their stems. The name stands alone in a table and has its capital letter inside of a sentence."""
        labels = {key(x): concepts(x, p.tag)[0] for p in self.passages if p.form == "cell" and language(p.tag).capital for x in p.context[-2:-1] if _TOKEN.fullmatch(x) and x[:1].isupper()}
        result = {}
        for passages in (self.passages, self._everything) if labels else ():  # What decides knows its own names best.
            told: Counter[str] = Counter()
            for passage in passages:
                if passage.form not in ("cell", "heading", "title") and language(passage.tag).capital:
                    for word in _TOKEN.findall(passage.said)[1:]:
                        if (plain := key(word)) in labels:
                            told[plain] += 1 if word[:1].isupper() else -1
            result |= {w: labels[w] for w, n in told.items() if n > 0}
            labels = {w: x for w, x in labels.items() if w not in told}
        return result

    def _misnamed(self, rule: Passage, passage: Passage) -> bool:
        """Whether a sentence has the name in the table only as a common word, as in `it has not started`."""
        if rule.form != "cell" or passage.form == "cell" or not self.named:
            return False
        pack = language(passage.tag)
        for label in rule.context[-2:-1]:
            if stems := self.named.get(key(label)):
                same = [w[0] for w in _TOKEN.finditer(passage.text) if not concepts(w[0], passage.tag)[0].isdisjoint(stems)]
                if same and not any(w[:1].isupper() if pack.capital else re.match(r"[وفبك]?(?:ال|لل)", key(w)) for w in same):  # An Arabic name of a plan has its article.
                    return True
        return False

    def weight(self, word: str) -> float:
        return self._common.get(word, 2.0)

    def score(self, left: Passage, right: Passage) -> float:
        """Share of the words that both have. A word of one may also stand in the headings above the other."""
        (mine, own), (theirs, all_) = self._share(left, right), self._share(right, left)
        if not own or not all_:
            return 0.0
        if (left.form == "cell") != (right.form == "cell"):  # A cell has few words, so it matters more that the sentence has them.
            cell, sentence = (mine / own, theirs / all_) if left.form == "cell" else (theirs / all_, mine / own)
            result = 0.65 * cell + 0.35 * sentence
        else:
            result = (mine + theirs) / (own + all_)
        if not set(left.measures) & set(right.measures):
            if left.measures and right.measures:
                result -= _APART
            elif left.form == "cell" and left.measures or right.form == "cell" and right.measures:
                result -= _APART  # An amount in a table needs an amount to compare it with.
        mine, theirs = left.scope.dims, right.scope.dims
        same = mine and theirs and any(mine.get(n) and mine.get(n) == theirs.get(n) for n in _NAMED)
        return max(0.0, min(1.0, result + (0.08 if same else 0.0)))

    def _share(self, one: Passage, other: Passage) -> tuple[float, float]:
        """The weight of the words that the other one has as well, and of all."""
        if one.id not in self._weighed:
            values = {w: v * self.weight(w) for w, v in one.words.items()}
            self._weighed[one.id] = values, sum(values.values())
        values, total = self._weighed[one.id]
        got, words, around = 0.0, other.words, other.around
        for word, value in values.items():
            if word in words:
                got += value
            elif word in around or word in _AGAINST and not _AGAINST[word].isdisjoint(words) or word in _COSTS and one.gratis != other.gratis and not _COSTS.isdisjoint(words):  # `Free of charge` answers what something costs.
                got += value * _CONTEXT
        return got, total

    def _choose(self, passage: Passage, most: int) -> list[int]:
        """The passages that share the heaviest words. Words that occur nearly everywhere cannot select one on their own."""
        rough: dict[int, float] = defaultdict(float)
        words = sorted((w for w in passage.words if w in self._postings), key=lambda w: (len(self._postings[w]), w))
        if sum(len(self._postings[w]) for w in words[:2]) > _LONG or sum(n for w in words if (n := len(self._postings[w])) <= self._often) > _LONG:
            return self._strongest(passage, words, most)
        for position, word in enumerate(words):
            places = self._postings[word]
            if len(places) > self._often and position >= 2 and rough:
                break
            value = self.weight(word) * passage.words[word]
            for number in places:
                rough[number] += value
        return sorted(sorted(rough), key=rough.__getitem__, reverse=True)[:most]  # Of equal ones the first stays first.

    def _strongest(self, passage: Passage, words: list[str], most: int) -> list[int]:
        """The same choice for words with long lists. It looks at combinations of words, the heaviest first, so it never reads whole lists one by one."""
        values = [self.weight(w) * passage.words[w] for w in words]
        rest = [0.0] * (len(words) + 1)  # what the words from here on can add
        for at in range(len(words) - 1, -1, -1):
            rest[at] = rest[at + 1] + values[at]
        result: dict[int, None] = {}
        steps = count()
        waiting: list[tuple[float, int, int, float, frozenset[int] | None, str]] = [(-rest[0], next(steps), 0, 0.0, None, "")]  # the last entry names the word whose whole list this is
        while waiting and len(result) < most:
            bound, step, at, got, found, whole = heappop(waiting)
            if step > _STEPS or -bound < _LEAST * rest[0]:
                break
            if at == len(words):
                result.update(dict.fromkeys(sorted(found or ())[:most]))
                continue
            places = self._places(words[at])
            with_it = places if found is None else self._both(whole, words[at]) if whole else found & places
            if with_it:
                heappush(waiting, (bound, next(steps), at + 1, got + values[at], with_it, words[at] if found is None else ""))
            many = found is None or len(found) > _MANY
            without = found if found is None or many else found - places
            if without or found is None and rest[at + 1]:
                heappush(waiting, (-(got + rest[at + 1]), next(steps), at + 1, got, without, whole if many else ""))
        return [*result][:most]

    def _both(self, one: str, other: str) -> frozenset[int]:
        """The places with both words. The same two occur in many questions."""
        if (one, other) not in self._pairs:
            if len(self._pairs) >= _PAIRS:
                self._pairs.clear()
            self._pairs[one, other] = self._places(one) & self._places(other)
        return self._pairs[one, other]

    def _places(self, word: str) -> frozenset[int]:
        if word not in self._sets:
            self._sets[word] = frozenset(self._postings[word])
        return self._sets[word]

    def nearest(self, passage: Passage, *, least: float = NEAR, limit: int = CANDIDATES, every: bool = False) -> list[tuple[float, Passage]]:
        """Best passages first. `every` keeps those about another thing of a list."""
        best = self._choose(passage, limit * 8)
        scored = [(round(self.score(self.passages[n], passage), 6), n) for n in best if self.passages[n].id != passage.id]
        close = [(s, self.passages[n]) for s, n in sorted(scored, key=lambda x: (-x[0], x[1])) if s >= least]
        return [(s, p) for s, p in close if (every or not self.series.apart(p, passage)) and not self._misnamed(p, passage)][:limit]
