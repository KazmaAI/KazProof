"""Language packs. English and Arabic ship with the product, others are registered the same way."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
import re
import unicodedata

from ...domain.errors import InvalidInput

_ARABIC = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ـ": None, **{chr(c): None for c in (0x200B, 0x200E, 0x200F, 0x061C, *range(0x202A, 0x202F), *range(0x2066, 0x206A), 0xFEFF)}})  # and marks that only steer the direction


def sought(text: str) -> str:
    """A text as somebody searches it: without case, vowel marks and spelling variants of the same letter, and with single spaces."""
    return " ".join(_plain(text).split())


def _plain(word: str) -> str:
    if word.isascii():
        return word.lower()
    plain = "".join(c for c in unicodedata.normalize("NFKD", word.translate(_ARABIC)) if not unicodedata.combining(c))
    return plain.translate(_ARABIC).casefold()


@lru_cache(maxsize=65536)
def key(word: str) -> str:
    """Compare words without case, vowel marks and spelling variants of the same letter."""
    return _plain(word)


def folded(text: str) -> tuple[str, Sequence[int]]:
    """Folded text for the patterns of a pack, with the position of every character in the original."""
    if text.isascii():
        return text.lower(), range(len(text) + 1)
    return _folded(text) if len(text) < 1000 else _fold(text)  # Only sentences come again and again.


@lru_cache(maxsize=8192)
def _folded(text: str) -> tuple[str, Sequence[int]]:
    return _fold(text)


def _fold(text: str) -> tuple[str, Sequence[int]]:
    parts, places = [], []
    for index, char in enumerate(text):
        plain = "'" if char in "\u2019\u02bc" else key(char)
        parts.append(plain)
        places += [index] * len(plain)
    return "".join(parts), (*places, len(text))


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
    earlier: str = r"(?!)"  # points back to a condition in an earlier sentence, so the parser alone cannot refute this one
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
    column: Mapping[str, str] = field(default_factory=dict)  # heading of a table to what it lists: `takes` or `allowed`
    entry: Mapping[str, str] = field(default_factory=dict)  # a whole cell to `required`, `none`, `unset`, `any`, `int`, `number`, `text`, `path` or `flag`
    generic: frozenset[str] = frozenset()  # stems that say nothing about what an option does
    contrary: Mapping[str, str] = field(default_factory=dict)  # stem to its opposite, such as `older` to `newer`


Slip = tuple[int, int, str]  # where words do not agree, and what would
Grammar = Callable[[str, Iterable[tuple[str, str]]], Iterable[Slip]]  # a text and names with their gender


@dataclass(frozen=True, eq=False)
class Language:
    """Words that carry meaning for verification. Patterns match text after `key` folding."""

    tag: str
    name: str = ""  # in English
    letters: str = r"(?!)"  # a letter that shows that a text is not in a language with another script
    direction: str = "ltr"
    decimal: str = "."
    group: str = ","
    units: Mapping[str, str] = field(default_factory=dict)
    rated: str = r"(?!)"  # `per` and its like, before the unit that an amount is for
    repeated: str = r"(?!)"  # the same, but only for a time, as in `every day`
    briefly: str = r"(?!)"  # the same directly behind the amount and only for a time, as in `twice a day`
    recurring: Mapping[str, str] = field(default_factory=dict)  # `monthly` and its like
    often: Mapping[str, int] = field(default_factory=dict)  # `once` and `twice`
    tally: str = r"(?!)"  # one of them that counts the times and tells no rhythm, as in `it works once`
    moments: Mapping[str, str] = field(default_factory=dict)  # what comes again with a unit, such as the night with every day
    alternate: str = r"(?!)"  # `every other week`
    parts: Mapping[str, int] = field(default_factory=dict)  # `half` and `quarter` of a unit
    partitive: str = r"(?!)"  # what can stand between both
    lasting: str = r"(?!)"  # words before a span of time, as in `for a year`
    lone: str = r"(?!)"  # what stands before the unit if the amount is one, such as an article
    dated: str = r"(?!)"  # what makes such a span a date or a figure of speech
    article: str = ""  # attached to a word that is not counted
    weekdays: Mapping[str, int] = field(default_factory=dict)  # Monday is 0
    weekday: str = r"(?!)"  # one of them as `day`, with the words that make it one
    capital: bool = False  # names of months start with a capital, which tells them from other words
    morning: str = r"(?!)"  # behind an hour, as in `9 am`
    evening: str = r"(?!)"
    signs: tuple[str, str] = (r"(?!)", r"(?!)")  # letters for both that mean something else behind a bare number
    night: str = r"(?!)"  # late in the evening or early in the morning
    clock: str = r"(?!)"  # an hour named as `hour`, with what may follow as `more` and `part`
    spoken: str = r"(?!)"  # the same without the word for hour, which only counts with the half of the day behind it
    midnight: str = r"(?!)"
    noon: str = r"(?!)"
    ratio: str = r"(?!)"  # before or behind two numbers with a colon that are no time
    sooner: tuple[str, str] = (r"(?!)", r"(?!)")  # what puts something before a time, and the same only for a day or an hour
    later: tuple[str, str] = (r"(?!)", r"(?!)")
    reckoned: tuple[str, str] = (r"(?!)", r"(?!)")  # behind an amount of time, as in `14 days before` and `14 days from`
    parted: str = r"(?!)"  # behind an amount that the word in front of it counts from there, as if `before 14 days from the end` meant `14 days before the end`
    beside: str = ""  # what can stand between such a word and the time
    zone: str = r"(?!)"  # unfolded words that name the time zone of the times beside them, as `zone`
    ending: str = r"(?!)"  # right before a month of which only the last day is meant, as in `the end of January`
    opening: str = r"(?!)"  # the same for its first day
    nonstop: str = r"(?!)"  # at every hour, with or without its 24 hours and seven days
    aside: str = r"(?!)"  # a bound that describes a group, as in `children under 12`, so that a denial of the verb leaves it as it is
    unrated: str = r"(?!)"  # words behind such a unit that make it a date, as in `in the last month`
    per: str = r"(?!)"  # between a measure and what it refers to, as in `requests per minute`
    workdays: str = r"(?!)"  # days on which a business works
    workhours: str = r"(?!)"  # and hours
    numbers: Mapping[str, int] = field(default_factory=dict)
    ordinals: Mapping[str, int] = field(default_factory=dict)
    beyond_ten: str = r"(?!)"  # directly behind an ordinal that is ten more with it, as in the Arabic eleventh and twelfth
    before_ten: Mapping[str, int] = field(default_factory=dict)  # words that only count together with ten, as in Arabic eleven and twelve
    joint: str = ""  # `and` inside a number, a word of its own or, with prefixes, a letter before the next one
    half: str = r"(?!)"  # `and a half`
    vacant: str = r"(?!)"  # ends right before the group `said` of such a pattern if it says that nobody uses something, as in `until a table is free`
    added: tuple[tuple[str, str], ...] = ()  # behind one or more of a unit, with the part of it that comes on top, as in `an hour and a quarter`
    portion: str = r"(?!)"  # a part of a unit, as in `half an hour`, with the groups `unit` and `part`, or `three` for three quarters
    sole: str = r"(?!)"  # one of a unit before such an addition, as its group `unit`
    priced: tuple[tuple[str, str], ...] = ()  # that something costs nothing, half or all of its price, with 0, 0.5 or 1
    scales: Mapping[str, int] = field(default_factory=dict)
    duals: Mapping[str, str] = field(default_factory=dict)  # one word for two of a unit
    coupled: Mapping[str, str] = field(default_factory=dict)  # the same directly before the thing that is measured, and also words such as `daily` that look like it
    plural: frozenset[str] = frozenset()  # units that mean several without a number, so that they state no amount
    countable: Callable[[str, int, str], bool] | None = None  # whether a folded word behind this number names what is counted, with the text behind it
    paired: Callable[[str], bool] | None = None  # whether a folded word means two of a thing
    aged: str = r"(?!)"  # ends right before an ordinal that is an age
    age: str = r"(?!)"  # ends right before a number that is an age in years without a word for them, as in `children under 12`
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
    answer: str = r"(?!)"  # starts the main clause behind a condition without a comma
    resumes: Callable[[str, str], int] | None = None  # where the main clause starts behind a phrase that begins the sentence and has no comma, with the folded words of the phrase and what follows them, or 0
    subjects: frozenset[str] = frozenset()  # words that can only be the subject of a clause of their own behind a condition, as in `where it is forbidden`
    names_thing: str = r"(?!)"  # those of both that only a thing follows and no clause with a verb of its own, as `except` and `without`
    separator: str = r"(?!)"  # what may stand between two assertions of one sentence
    contrast: str = r"(?!)"  # starts a second assertion even if neither has a verb
    sequence: str = r"(?!)"
    fronted: str = r"(?!)"  # `Measured in May, ` describes the assertion behind it
    compound: tuple[tuple[str, str], ...] = ()  # units of two words
    degrees: tuple[str, str, str] | None = None  # degrees without a scale behind a number, what shows that they measure warmth, and the scale that is meant then
    numbered: Mapping[str, str] = field(default_factory=dict)  # what is told apart by a number, as in `room 12`, with its English name, and `+` if the word can have several numbers
    numbering: str = r"(?!)"  # what can stand before that number
    since: str = r"(?!)"  # ends right before the first day on which a statement applies
    until: str = r"(?!)"  # ends right before the last day on which it applies
    before: str = r"(?!)"  # ends right before the first day on which it no longer applies
    declared: tuple[tuple[str, str], ...] = ()  # labels such as `Effective date` and the end of the interval they state
    status: Mapping[str, str] = field(default_factory=dict)  # what a line such as `Status: withdrawn` says, as `archived` or `draft`
    standing: str = r"(?!)"  # the label of such a line, with the value as `value`
    speaks: tuple[tuple[str, str], ...] = ()  # sentences at the beginning of a document that say the same about it
    entitled: str = r"(?!)"  # the same in a title, as `value`
    document: str = r"(?!)"  # a sentence about the document itself, such as `This policy applies from`
    prohibition: str = r"(?!)"  # an instruction not to do something
    narrative: str = r"(?!)"  # greetings, references and descriptions of the page itself
    former: tuple[str, str, str] = (r"(?!)", r"(?!)", r"(?!)")  # words that put a sentence into the past if it also has a verb in the past, sentences that are in the past on their own, and what is true now
    was: str = r"(?!)"  # such a verb
    shows: str = r"(?!)"  # starts an example
    plans: str = r"(?!)"  # somebody thinks about it
    repeats: str = r"(?!)"  # ends right before the words of somebody else or of an old document
    ending_soon: str = r"(?!)"  # an end without a year, as in `until the end of September`, which nobody can calculate
    abstains: str = r"(?!)"  # verbs that deny what follows, as in `go without food`
    neutral: str = r"(?!)"  # phrases with a negative word that state something positive
    relatives: Callable[[str], Iterable[tuple[int, int]]] | None = None  # parts of a folded sentence whose denial belongs to a clause that describes a thing, as in `a device that nobody uses is signed out`
    notices: str = r"(?!)"  # titles that a site puts above a notice
    errors: str = r"(?!)"  # titles of error pages
    attached: str = r"(?!)"  # ends right before a date phrase that describes a thing, as in `accounts created` before a day
    measures: Measures = field(default_factory=Measures)
    usage: Usage = field(default_factory=Usage)
    offers: str = r"(?!)"  # one way in which a product is sold, with what tells it apart as `name`, as in `paid plans`
    limits: str = r"(?!)"  # `after` or `until` before a value state the value, not a condition
    verbs: frozenset[str] = frozenset()  # forms that make a clause a sentence
    verb: str = r"(?!)"  # further words that are verbs by their form
    noun: str = r"(?!)"  # `word verb word` where the verb is probably a noun, as in `relevant tests`
    apart: str = r"(?!)"  # `verb verb` that cannot share a subject, as in `drop pins`
    auxiliaries: frozenset[str] = frozenset()  # verbs that start the main clause behind a qualified subject
    imperatives: frozenset[str] = frozenset()
    stop: frozenset[str] = frozenset()
    abbreviations: frozenset[str] = frozenset()
    counted: frozenset[str] = frozenset()  # abbreviations only before a number, as in `No. 5`
    title: str = r"(?!)"  # an abbreviation with its full stop and the first two letters of the name behind it, as in `Ms. Ha`
    booleans: Mapping[str, bool] = field(default_factory=dict)
    synonyms: Mapping[str, str] = field(default_factory=dict)  # inflected or related word to one stem
    opposites: Mapping[str, str] = field(default_factory=dict)  # stem of a word that denies another, as `exclude` denies `include`
    concepts: Mapping[str, str] = field(default_factory=dict)  # word to the English stem with the same meaning, to compare languages
    endings: tuple[tuple[str, str], ...] = ()  # pattern and replacement for words without an entry
    meanings: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # word to every English word that it can stand for
    idioms: tuple[tuple[str, str], ...] = ()  # several words that stand for other English words, with `/` between alternatives, or for nothing that needs a counterpart
    filler: frozenset[str] = frozenset()  # words that another language often leaves out
    behind: Mapping[str, int] = field(default_factory=dict)  # numbers that stand behind the noun
    dual: str = r"(?!)"  # a noun that means two of something
    inflections: tuple[tuple[str, str], ...] = ()  # pattern and replacement to find the entry of another form of a word
    denials: tuple[tuple[str, str], ...] = ()  # words that can carry a denial without being one, as `fail`, by what they say
    undoes: str = r"(?!)"  # a word whose group `word` is denied, as in `not available`, where other languages have one word
    obliges: str = r"(?!)"  # a duty that leaves no choice
    bounding: str = r"(?!)"  # a denial that makes a bound, as `not more than`
    denying: str = r"(?!)"  # unfolded words that deny, although they look like an exception once their marks are gone
    unlike: str = r"(?!)"  # unfolded words that look like a denial once their marks are gone
    thereby: str = r"(?!)"  # unfolded words that look like a condition once their marks are gone, such as `then`
    continued: str = r"(?!)"  # a denial that only goes on with the one before it, as `nor`
    exclusive: str = r"(?!)"  # a denial with an exception, which is what `only` says
    strict: str = r"(?!)"  # conditions that nobody states in passing, as `if` and `unless`
    restricts: str = r"(?!)"  # restrictions beyond the words of `quantifiers`
    whose: str = r"(?!)"  # begins a clause that describes a group, as in `children who are younger than 12`
    overall: str = r"(?!)"  # no limit to a place, which contradicts one as the words for `all` do
    needs: str = r"(?!)"  # something has to be there, which is what `only with it` says
    spared: str = r"(?!)"  # what is not asked for, as the group `word` of `without registration`
    supposes: str = r"(?!)"  # a condition in other words than those of `conditions`, as in `should you` and `whoever`
    scant: str = r"(?!)"  # a word of `quantifiers` that says how little something is and restricts nothing, as in `only a few`
    plurals: tuple[str, ...] = ()  # forms that a counted text needs, as the Unicode plural rules name them
    counts: Mapping[str, int] = field(default_factory=dict)  # a number for each of them
    grammar: Grammar | None = None
    regions: Mapping[str, str] = field(default_factory=dict)  # a country or a union to its patterns, unfolded in a language with capitals
    roles: frozenset[str] = frozenset()  # English stems of people whose rights can differ
    contraries: Mapping[str, str] = field(default_factory=dict)  # English word to its opposite
    relations: tuple[tuple[str, str], ...] = ()  # words that say how something stands to what follows, by one of the names in `compare.matching`, the longest first
    states: str = r"(?!)"  # a word said about the subject, as in `the door is locked`, as the group `state`
    state: Mapping[str, str] = field(default_factory=dict)  # such a word to its English form
    switched: tuple[tuple[str, bool], ...] = ()  # that something is on, and that it is off

    def has(self, words: frozenset[str], word: str) -> bool:
        """`word` is folded already."""
        return word in words or any(word.startswith(p) and word[len(p):] in words for p in self.prefixes)

    def single(self, word: str) -> bool:
        """Whether a plural can be formed from this word, so that it stands for one thing."""
        return self.stem(word + "s") == self.stem(word)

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
        if shared := self.shared(word):
            return language("en").stem(shared)
        senses = self.senses(word) if self.meanings else ()
        return min(senses) if len(senses) == 1 else self.stem(word)

    def shared(self, word: str) -> str | None:
        """The English word that always means the same, if this pack lists one."""
        found = self.word(self.concepts, word) or self.concepts.get(self.stem(word)) if self.concepts else None
        return str(found) if found else None

    def senses(self, word: str) -> frozenset[str]:
        """Every English stem that the word can stand for, nothing if the pack does not know it."""
        return _senses(self.tag, word)

    def bases(self, word: str) -> list[str]:
        """The folded word, then its possible base forms, the most similar first."""
        found = dict.fromkeys([word])
        for _ in range(2):
            for form in list(found):
                found.update(dict.fromkeys(form[len(p):] for p in self.prefixes if form.startswith(p) and len(form) - len(p) >= 2))
        for _ in range(2):
            for form in list(found):
                found.update(dict.fromkeys(x for pattern, other in self.inflections if (x := re.sub(pattern, other, form)) != form and len(x) >= 2))
        return list(found)

    def word(self, table: Mapping[str, object], word: str) -> object | None:
        """Look a word up, also without an attached particle."""
        folded = key(word)
        if folded in table:
            return table[folded]
        for prefix in self.prefixes:
            if folded.startswith(prefix) and folded[len(prefix):] in table:
                return table[folded[len(prefix):]]
        return None


# English names of languages, also of those without a vocabulary.
NAMES = dict(x.split(":") for x in """af:Afrikaans am:Amharic az:Azerbaijani be:Belarusian bg:Bulgarian bn:Bangla bs:Bosnian ca:Catalan cs:Czech cy:Welsh da:Danish de:German el:Greek es:Spanish et:Estonian eu:Basque
    fa:Persian fi:Finnish fil:Filipino fr:French ga:Irish gl:Galician gu:Gujarati ha:Hausa he:Hebrew hi:Hindi hr:Croatian hu:Hungarian hy:Armenian id:Indonesian is:Icelandic it:Italian ja:Japanese ka:Georgian kk:Kazakh
    km:Khmer kn:Kannada ko:Korean ku:Kurdish ky:Kyrgyz lo:Lao lt:Lithuanian lv:Latvian mk:Macedonian ml:Malayalam mn:Mongolian mr:Marathi ms:Malay my:Burmese nb:Norwegian ne:Nepali nl:Dutch nn:Norwegian no:Norwegian
    pa:Punjabi pl:Polish ps:Pashto pt:Portuguese ro:Romanian ru:Russian si:Sinhala sk:Slovak sl:Slovenian so:Somali sq:Albanian sr:Serbian sv:Swedish sw:Swahili ta:Tamil te:Telugu tg:Tajik th:Thai tk:Turkmen tr:Turkish
    ug:Uyghur uk:Ukrainian ur:Urdu uz:Uzbek vi:Vietnamese yo:Yoruba zh:Chinese zu:Zulu""".split())

_PACKS: dict[str, Language] = {}


def register(pack: Language) -> Language:
    if not re.fullmatch(r"[a-z]{2,8}(-[a-z0-9]{1,8})*", pack.tag):
        raise InvalidInput("a language pack needs a lowercase language tag")
    for name in ("units", "numbers", "ordinals", "before_ten", "recurring", "often", "moments", "parts", "weekdays", "scales", "duals", "months", "booleans", "synonyms", "numbered"):
        if any(key(w) != w for w in getattr(pack, name)):
            raise InvalidInput(f"the {name} of language pack {pack.tag} must use folded words")
    _PACKS[pack.tag] = pack
    for cache in (language, _senses, vocabulary):
        cache.cache_clear()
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


@lru_cache(maxsize=65536)
def _senses(tag: str, word: str) -> frozenset[str]:
    pack, english = language(tag), language("en")
    if pack is english:
        return frozenset(english.stem(x) for x in english.bases(key(word)))
    entry = next((pack.meanings[x] for x in pack.bases(key(word)) if x in pack.meanings), ()) if pack.meanings else ()
    return frozenset(english.stem(x) for x in entry)


@lru_cache(maxsize=16)
def vocabulary(tag: str) -> frozenset[str]:
    """English stems for which the pack knows a word."""
    english, pack = language("en"), language(tag)
    return frozenset(english.stem(x) for names in (*pack.meanings.values(), *(name.replace("/", " ").split() for _, name in pack.idioms)) for x in names)


_WORDS = re.compile(r"[^\W\d_](?:[^\W\d_]|['\u2019\u0300-\u036f\u064b-\u065f\u0670-](?=\w))*[\u064b-\u065f\u0670]*")


@lru_cache(maxsize=8192)
def naming(text: str, tag: str, label: bool = False) -> Mapping[str, bool | None]:
    """Which words of a text stand there as a name, by their folded form: `Start` in `On Start you can add 1 branch` and not in `a move that has not started`.

    True for a name, False for a common word, and None where the text cannot tell it: at the beginning of a sentence, in a heading with capitals everywhere, or in a language without capitals.
    `label` says that the text is the first cell of a table row, which names what the row is about. There, and behind a word such as `plan`, a language without capitals has names too.
    A word that stands there as a name once and as a common word another time is a name.
    """
    pack = language(tag)
    found: dict[str, bool | None] = {}
    words = [*_WORDS.finditer(text)]
    plain, places = folded(text)
    offered = {plain[a:b] for m in re.finditer(pack.offers, plain) for a, b in (m.span("name"),)}
    named = {w for x in offered for w in re.split(r"[^\w'-]+", x)} - pack.stop - pack.imperatives
    long = [w[0] for w in words if len(w[0]) > 3]
    loud = len(long) > 2 and not text.rstrip().endswith((".", "!", "?")) and sum(w[0].isupper() for w in long) * 3 > len(long) * 2  # `Our Prices And Plans`
    for word in words:
        form = folded(word[0])[0]
        begins = re.search(r"(?:^|[.!?:;\u061f\u203a\u2013\u2014|\n\"\u201c\u00ab(\[])\s*$", text[:word.start()]) is not None
        if not pack.capital:
            state = True if label or form in named or any(form.startswith(p) and form[len(p):] in named for p in pack.prefixes) else None
        elif not word[0][0].isupper():
            state = None if form in offered else False  # `the gold plan` can be a plan with this name
        elif label and len(words) < 4:
            state = True
        elif begins and form not in named or loud or form == "i" or form in pack.months or re.fullmatch(pack.weekday, form):
            state = None
        else:
            state = True
        found[form] = True if True in (state, found.get(form)) else state if form not in found or found[form] is None else found[form]
    return found


def supported(tag: str) -> bool:
    return language(tag) is not GENERIC
