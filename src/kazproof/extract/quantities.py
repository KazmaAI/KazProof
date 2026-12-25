"""Numbers with units, prices, dates and versions as stated in prose. Values are exact, positions are kept."""
from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache
import re
import unicodedata

from .languages import GENERIC, Language, folded, key, language

# Family and factor to the base of the family. Calendar months never convert to days.
UNITS: dict[str, tuple[str, Decimal]] = {
    **{n: ("duration", Decimal(f)) for n, f in (("millisecond", "0.001"), ("second", "1"), ("minute", "60"), ("hour", "3600"), ("day", "86400"), ("week", "604800"))},
    "month": ("calendar", Decimal(1)), "quarter": ("calendar", Decimal(3)), "year": ("calendar", Decimal(12)),
    **{n: ("data", Decimal(f)) for n, f in (("byte", 1), ("kilobyte", 10**3), ("megabyte", 10**6), ("gigabyte", 10**9), ("terabyte", 10**12),
                                            ("kibibyte", 2**10), ("mebibyte", 2**20), ("gibibyte", 2**30), ("tebibyte", 2**40))},
    **{n: ("mass", Decimal(f)) for n, f in (("milligram", "0.001"), ("gram", "1"), ("kilogram", "1000"), ("oz", "28.349523125"), ("lb", "453.59237"))},
    **{n: ("length", Decimal(f)) for n, f in (("millimeter", "0.001"), ("centimeter", "0.01"), ("meter", "1"), ("kilometer", "1000"), ("inch", "0.0254"), ("foot", "0.3048"), ("mile", "1609.344"))},
    **{n: ("volume", Decimal(f)) for n, f in (("milliliter", "0.001"), ("liter", "1"))},
    "celsius": ("temperature", Decimal("1.8")), "fahrenheit": ("temperature", Decimal(1)),
    "workday": ("workday", Decimal(1)), "workhour": ("workhour", Decimal(1)),
    "percent": ("ratio", Decimal("0.01")), "ratio": ("ratio", Decimal(1)),
}
_ZERO = {"celsius": Decimal(32)}  # where a scale begins on the one of its base
_TIMES = ("duration", "calendar", "workday", "workhour")  # families of time spans
CURRENCIES = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR", "﷼": "SAR", "ر.س": "SAR", "د.إ": "AED", "د.ك": "KWD", "د.ب": "BHD", "د.أ": "JOD", "ر.ق": "QAR", "ر.ع": "OMR"}
# Names that several countries use for their money. The word alone does not say which one is meant, so it fits each of them.
SHARED = {"dinar": frozenset({"KWD", "BHD", "JOD", "IQD", "LYD", "TND", "DZD"}), "riyal": frozenset({"SAR", "QAR", "OMR", "YER"}), "dirham": frozenset({"AED", "MAD"}), "pound": frozenset({"GBP", "EGP", "LBP", "SYP", "SDG"})}
_CODES = {"USD", "EUR", "GBP", "JPY", "INR", "SAR", "AED", "CAD", "AUD", "CHF", "CNY", "EGP", "KWD", "QAR", "BHD", "OMR"}.union(*SHARED.values())
_MONEY = {*_CODES, *SHARED}
PRICE = "price"  # the unit of `free of charge` with 0, `half price` with 0.5 and `the full price` with 1
WORD = r"[^\W\d_](?:[^\W\d_]|[\u0300-\u036f\u0610-\u061a\u064b-\u065f\u0670])*"
NUMBER = r"\d(?:[\d]|[.,\u066b\u066c\u00a0\u202f'](?=\d))*"
_TOKEN = re.compile(rf"""(?P<iso>(?<![\w.])\d{{4}}-\d{{2}}-\d{{2}}(?![\w-]))
    |(?P<slash>(?<![\w./])\d{{1,2}}[/.]\d{{1,2}}[/.]\d{{4}}(?![\w/]))
    |(?P<version>(?<![\w.])[vV]\d+(?:\.\d+)*(?![\w])|(?<![\w.])\d+\.\d+\.\d+(?:\.\d+)*(?![\w]))
    |(?P<number>(?:(?<![\w.])|(?<=\b[وبلف])|(?<=ل\u0640)|(?<=\bال))(?P<sign>[-\u2212+](?=[\d$€£]))?(?:(?P<symbol>[$€£¥₹﷼])\s?)?(?P<digits>{NUMBER}))
    |(?P<word>{WORD}(?:-{WORD})?)""", re.X)
_AFTER = re.compile(r"[\s\u00a0-]*(?:(?P<mark>[%٪]|[$€£¥₹﷼]|[رد]\.[سإكبأقع](?!\w))|(?P<word>" + WORD + "))")
_RANGE = re.compile(rf"\s*(?:[-\u2013\u2014]|to|إلى|الى)\s*(?P<symbol>[$€£¥₹﷼])?(?P<digits>{NUMBER})")
_BETWEEN = re.compile(r"(?:\bbetween|\bfrom|(?:^|\s)بين|(?:^|\s)من)\s+$", re.I)
_YEAR = re.compile(r"(?:\b(?:in|since|until|during|from|by|year|of|before|after)|(?:^|\s)(?:في|منذ|عام|سنة|حتى|خلال|قبل|بعد))\s+$", re.I)
_AND = re.compile(rf"\s*(?:and|to|و|إلى|الى)\s*(?P<symbol>[$€£¥₹﷼])?(?P<digits>{NUMBER})")


@dataclass(frozen=True)
class Fact:
    """`operator` is the relation the sentence states between its subject and the value."""

    kind: str  # number, date, period (a month or year), clock (a time of day), version or unlimited
    value: Decimal | str
    unit: str | None
    start: int
    end: int
    operator: str = "eq"
    high: Decimal | None = None
    ambiguous: bool = False
    per: tuple[str, ...] = ()  # units that the amount is for, as in `10 GB per user and month`
    side: tuple[str, str] = ("", "")  # `before`, `until`, `after` or `from` this time, and whether this amount of time is counted before or after something

    @property
    def family(self) -> str:
        if self.kind != "number":
            return self.kind
        if self.unit in _MONEY:
            return "money"
        if self.unit == PRICE:
            return PRICE
        return UNITS[self.unit][0] if self.unit in UNITS else f"count:{self.unit or ''}"

    @property
    def base(self) -> Decimal | str:
        return self.value * UNITS[self.unit][1] + _ZERO.get(self.unit, 0) if self.kind == "number" and self.unit in UNITS else self.value


@dataclass(frozen=True)
class Rhythm:
    """How often something happens, as in `every hour`, `weekly`, `every 90 days` or `twice a day`."""

    times: Decimal
    span: Decimal
    unit: str
    start: int
    end: int
    stated: Fact | None = None  # the amount behind it, which counts as a value of its own

    @property
    def pace(self) -> tuple[str, Fraction]:
        family, factor = UNITS[self.unit]
        return family, Fraction(self.times) / (Fraction(self.span) * Fraction(factor))

    def __str__(self) -> str:
        often = "every" if self.times == 1 else f"{self.times} times per"
        return f"{often} {self.unit}" if self.span == 1 else f"{often} {self.span} {self.unit}s"


def pace(first: Fact, second: Fact) -> str:
    """Whether two amounts are for the same thing: `equal`, `other`, or `unknown` if only one of them says what it is for."""
    result = "equal" if first.per == second.per else "unknown"
    for timed in (True, False):
        mine, theirs = ({u for u in f.per if (UNITS.get(u, ("",))[0] in ("duration", "calendar", "workday")) == timed} for f in (first, second))
        if mine and theirs and mine != theirs:
            return "other"
    return result


def told_rate(fact: Fact) -> str:
    return "".join(f" per {u}" for u in sorted(fact.per, key=lambda u: u in UNITS))


def convert(value: Decimal, unit: str | None, target: str | None) -> Decimal | None:
    """Exact conversion inside one family, otherwise None. 5 dinars and KWD 5 can be the same money."""
    if unit == target or unit in SHARED.get(target or "", ()) or target in SHARED.get(unit or "", ()):
        return value
    if unit in UNITS and target in UNITS and UNITS[unit][0] == UNITS[target][0]:
        return (value * UNITS[unit][1] + _ZERO.get(unit, 0) - _ZERO.get(target, 0)) / UNITS[target][1]
    return None


@lru_cache(maxsize=4096)
def unit_name(text: str, tag: str = "en") -> str | None:
    """Canonical unit for a word, symbol or code."""
    if text in CURRENCIES:
        return CURRENCIES[text]
    if text.upper() in _CODES and text.isupper():
        return text
    if text in ("%", "٪"):
        return "percent"
    if text in UNITS:
        return text
    for pack in (language(tag), language("en")):
        found = pack.word(pack.units, text)
        if found:
            return str(found)
    return None


@lru_cache(maxsize=4096)
def label_unit(label: str, tag: str = "en") -> str | None:
    """The unit that a column or setting name gives to its values, such as `Requests per minute`, `Storage (GB)` or `Rows`."""
    pack = language(tag)
    inside = re.search(r"\(([^()]+)\)", label)
    counted = re.split(pack.per, folded(inside[1] if inside else label)[0])[0]
    found = [u for w in re.findall(WORD + r"|[%$€£¥₹٪]", counted) if (u := unit_name(w, tag) or unit_name(w.upper(), tag)) and u not in ("time", "version")]
    return found[-1] if found else None


def number(text: str, pack: Language) -> tuple[Decimal, bool]:
    """Read digits of any script. Returns whether the separator could mean something else."""
    digits = "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in text)
    digits = digits.translate({0xA0: None, 0x202F: None, ord("'"): None, 0x066C: ",", 0x066B: "."})
    comma, dot = digits.count(","), digits.count(".")
    if pack.group == ".":
        digits = digits.translate({ord(","): ".", ord("."): ","})
        comma, dot = dot, comma
    if comma and not re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{1,3}(?:,\d{2})*,\d{3}(?:\.\d+)?", digits):
        # A single comma before other than three digits is a decimal comma in many locales.
        return Decimal(digits.replace(",", ".")) if comma == 1 and not dot else Decimal(digits.replace(",", "")), True
    if dot > 1:
        return Decimal(digits.replace(".", "")), True
    unknown = pack is GENERIC and bool(re.fullmatch(r"\d{1,3}[.,]\d{3}", digits))
    return Decimal(digits.replace(",", "")), unknown


def tidy(value: Decimal) -> Decimal:
    """Drop trailing zeros that arithmetic leaves behind."""
    whole = value.to_integral_value()
    return whole if whole == value else value.normalize()


def _comparator(text: str, fact: Fact, pack: Language) -> str:
    """Words directly before or after a value that turn it into a bound."""
    before = key(re.sub(r"\s+", " ", text[max(0, fact.start - 60):fact.start])).replace("\u2019", "'").rstrip()
    after = key(re.sub(r"\s+", " ", text[fact.end:fact.end + 20])).lstrip()
    behind = next((op for phrase, op in pack.comparators if phrase in pack.postfix and re.match(rf"{re.escape(phrase)}(?!\w| \d)", after)), None)
    if behind is not None:  # `اقتباس محدد واحد على الأقل`: the word before it only describes the thing.
        return behind
    for pattern, operator in pack.bounds:
        if re.search(rf"(?:^|[^\w])(?:{pattern})(?: (?:a|the))?$", before):
            return operator
    for phrase, operator in pack.comparators:
        if re.search(rf"(?:^|[^\w])(?:[وفبل]|[وفبك]?ال|لل)?{re.escape(phrase)}(?: (?:a|the|of))?$", before):
            return operator
    return "eq"


@lru_cache(maxsize=64)
def _paces(pack: Language, first: bool) -> tuple[tuple[re.Pattern, bool | None], ...]:
    """What can stand between an amount and the unit it is for, and whether only a time fits. `None` marks words like `monthly`."""
    gap = r"(?P<gap>(?:\s+[^\W\d]+){0,3}?)" if first else r"(?P<gap>(?:\s+[^\W\d]+)?)"
    behind = r"(?!\s+(?:" + pack.unrated + r")(?!\w))"
    return tuple((re.compile(pattern), timed) for pattern, timed in (
        (rf"{gap}\s*[(,]?\s*(?:/|(?<!\w)(?:{pack.rated})\s)\s*(?P<unit>{WORD}){behind}", False), (rf"{gap}\s+(?:{pack.repeated})\s+(?P<unit>{WORD}){behind}", True),
        (rf"\s+(?:{pack.briefly})\s+(?P<unit>{WORD}){behind}", True), (rf"\s+(?P<unit>{WORD})", None)))


def _rates(text: str, at: int, pack: Language, *, bare: bool = False) -> tuple[str, ...]:
    """The units behind an amount that say what it is for. In `4 monthly instalments` it counts the instalments, which only a number without a unit of its own can do."""
    rest = folded(re.split(r"[.;:\n\u061b]", text[at:at + 90])[0])[0]
    found: list[str] = []
    while True:
        for pattern, timed in _paces(pack, not found):
            if match := pattern.match(rest):
                unit = pack.recurring.get(match["unit"]) if timed is None else pack.word(pack.units, match["unit"])
                if timed is None and bare and not found and not pack.prefixes and (thing := _FOLLOWED.match(rest, match.end())) and thing[1] not in pack.stop:
                    continue
                between = match.groupdict().get("gap") or ""
                if unit and unit not in ("time", "version", "percent") and not (timed and UNITS.get(str(unit), ("",))[0] not in ("duration", "calendar")) and not any(w in pack.auxiliaries for w in between.split()):
                    break
        else:
            return tuple(sorted(set(found)))
        found.append(str(unit))
        rest = rest[match.end():]


def _more(plain: str, at: int, unit: str, pack: Language) -> tuple[Decimal, int] | None:
    """The part of a unit that comes on top of what stands before, as in `an hour and a half`, and where it ends. Arabic can repeat the unit behind it."""
    for pattern, share in pack.added:
        if found := re.compile(pattern).match(plain, at):
            again = re.compile(rf"\s+({WORD})").match(plain, found.end())
            return Decimal(share), again.end() if again and pack.prefixes and pack.word(pack.units, again[1]) == unit else found.end()
    return None


def _halved(text: str, fact: Fact, pack: Language) -> Fact:
    """`Three hours and a half`."""
    if fact.kind == "number" and fact.unit and fact.high is None and fact.value == int(fact.value) and (_measures(fact.unit) or fact.unit in _MONEY):
        rest, places = folded(text[fact.end:fact.end + 60])
        if more := _more(rest, 0, fact.unit, pack):
            return replace(fact, value=fact.value + more[0], end=fact.end + places[more[1] - 1] + 1)
    return fact


def _paced(plain: str, at: int, pack: Language) -> bool:
    """Whether `once` goes on as a rhythm, as in `once a year`. In `once a season` nobody knows how long that is, so the number has to stay."""
    behind = re.compile(rf"\s+(?:{pack.briefly}|{pack.rated}|{pack.repeated})\s+(?P<first>{WORD}|\d+)(?:\s+(?P<next>{WORD}))?").match(plain, at)
    if behind is None:
        return False
    first, after = behind.group("first", "next")
    unit = after if after and (first.isdigit() or pack.word(pack.numbers, first) is not None or re.fullmatch(pack.alternate, first)) else first  # `once every six months`, and not `once a school year`
    return unit in pack.moments or unit in pack.parts or UNITS.get(str(pack.word(pack.units, unit)), ("",))[0] in _TIMES


def _measures(unit: str | None) -> bool:
    return unit in UNITS and UNITS[unit][0] not in ("ratio", "temperature")


@lru_cache(maxsize=64)
def _portions(pack: Language) -> tuple[re.Pattern, re.Pattern, re.Pattern, re.Pattern]:
    return re.compile(pack.portion), re.compile(pack.sole), re.compile(rf"(?<!\w)(?:{pack.repeated})\s+$"), re.compile(rf"\s+(?:{pack.unrated})(?!\w)")


_MARKED = re.compile(r"\s*(?:\u00a7\s*)?(?:\(\d{1,3}\)|\d{1,3}(?:[.\u2013-]\d{1,3}){0,4}[.)])\s+(?=\S)")
_PLAIN = re.compile(r"\s*(?P<sign>\u00a7\s*)?(?P<parts>\d{1,3}(?:[.\u2013-]\d{1,3}){1,4})\s+(?=[^\W\d_\u066a]|[\"'\u201c\u00ab(])")


def label(text: str, tag: str) -> int:
    """Where the number of a paragraph or heading ends that stands at its beginning, as in `8. Changes` and `8.2 A certificate`, or 0. It is the name of the paragraph and no value.

    `2.5 litres`, `3-5 days` and `3 people` begin with an amount. Where only the words behind it can tell, the number stays a value unless they start like a sentence.
    """
    pack = language(tag)
    if found := _MARKED.match(text):
        return 0 if _measured(text, found.end() - 1, pack) and not re.match(r"[A-Z]", text[found.end():]) else found.end()
    if not (found := _PLAIN.match(text)) or found["sign"]:
        return found.end() if found else 0
    if _measured(text, found.end("parts"), pack):
        return 0
    after = _FOLLOWED.match(text, found.end("parts"))
    word = key(after[1]) if after else ""
    if word and (pack.word(pack.scales, word) or pack.word(pack.months, word) or re.match(pack.weekday, folded(text[after.start(1):after.end()])[0])):
        return 0
    if after and re.fullmatch(r"(?!.*[aeiouy])\w{2,4}", after[1], re.I) and pack.capital:
        return 0  # `2.4 GHz` and `2.5 Mbps`: letters without a vowel can be a unit that nobody listed.
    numbers = [_digits(x) for x in re.split(r"[.\u2013-]", found["parts"])]
    down = "." not in found["parts"] and numbers != sorted(numbers)  # No range runs from 8 to 2.
    if pack.capital:
        return found.end() if down or not after or after[1][0].isupper() else 0
    like = word.startswith(pack.article) if pack.article else False
    return found.end() if down or not after or len(numbers) > 2 or like or word in pack.stop or pack.has(pack.verbs, word) or re.fullmatch(pack.verb, word) else 0


def _portion(text: str, plain: str, places: Sequence[int], pack: Language) -> Iterator[Fact]:
    """`Half an hour`, `three quarters of an hour` and `an hour and a half`. The half of something that happens every half hour belongs to its rhythm."""
    part, sole, repeated, dated = _portions(pack)
    for match in part.finditer(plain):
        word, end = match["unit"], places[match.end() - 1] + 1
        share = Decimal("0.75") if match["three"] else 1 / Decimal(pack.parts[match["part"]])
        scale, unit = pack.word(pack.scales, word), pack.word(pack.units, word)
        before = re.search(rf"({WORD})\s+$", plain[max(0, match.start() - 40):match.start()]) if pack.joint and match[0].startswith(pack.joint) else None
        if repeated.search(plain[:match.start()]) or before and (pack.word(pack.units, before[1]) or pack.word(pack.duals, before[1])):  # What comes on top of a unit is read with it.
            continue
        if scale:
            value, counted_, end = _suffix(text, end, tidy(share * int(str(scale))), None, pack)
            yield Fact("number", value, counted_, places[match.start()], end)
        elif unit and (_measures(str(unit)) or unit in _MONEY) and word not in pack.recurring and word not in pack.plural and not (pack.article and word.startswith(pack.article) and dated.match(plain, match.end())):
            size, smaller = _PARTS.get((str(unit), 4), (0, ""))  # Half an hour is told as 30 minutes.
            yield Fact("number", tidy(4 * share * size) if size else share, smaller or str(unit), places[match.start()], end)
    for match in sole.finditer(plain):
        word, unit = match["unit"], pack.word(pack.units, match["unit"])
        if (many := re.search(rf"(?:\d|(?<!\w)({WORD}))\s+$", plain[max(0, match.start() - 40):match.start()])) and (not many[1] or pack.word(pack.numbers, many[1]) is not None or pack.word(pack.scales, many[1])):
            continue  # `عشرون دينارا ونصف` has a number of its own, and the half comes on top of all of it.
        if unit and (_measures(str(unit)) or unit in _MONEY) and word not in pack.plural and not (pack.article and word.startswith(pack.article)) and not repeated.search(plain[:match.start()]) and (more := _more(plain, match.end(), str(unit), pack)):
            yield Fact("number", 1 + more[0], str(unit), places[match.start()], places[more[1] - 1] + 1)


@lru_cache(maxsize=64)
def _prices(pack: Language) -> tuple[tuple[tuple[re.Pattern, Decimal], ...], re.Pattern]:
    return tuple((re.compile(pattern), Decimal(value)) for pattern, value in pack.priced), re.compile(pack.vacant)


def _priced(plain: str, places: Sequence[int], pack: Language) -> Iterator[Fact]:
    """What costs nothing, half or all of its price. In `until a table is free` nothing is said about money."""
    patterns, vacant = _prices(pack)
    for pattern, value in patterns:
        for match in pattern.finditer(plain):
            if not (match.groupdict().get("said") and vacant.search(plain[:match.start()])):
                named = next((x for x in ("worth", "said") if match.groupdict().get(x)), 0)  # Without the `not` of `is not free`, which still has to deny.
                yield Fact("number", value, PRICE, places[match.start(named)], places[match.end(named) - 1] + 1)


@dataclass(frozen=True)
class Ordinal:
    """A place in an order that a text writes with words or digits, such as `the twelfth` and `the 21st`."""

    value: int
    start: int
    end: int


@lru_cache(maxsize=8192)
def ordinals(text: str, tag: str) -> tuple[Ordinal, ...]:
    pack = language(tag)
    plain, places = folded(text)
    found, at = [], 0
    while word := _SPOKEN.search(plain, at):
        at = word.end()
        value, rest = pack.word(pack.ordinals, word[0]), _NEXT.match(plain, at)
        if value and re.compile(pack.beyond_ten).match(plain, at):
            value, at = int(str(value)) + 10, re.compile(pack.beyond_ten).match(plain, at).end()
        elif value and pack.prefixes and int(str(value)) < 10 and rest and rest[1].startswith(pack.joint) and (tens := pack.word(pack.numbers, rest[1][1:])) in range(20, 100, 10):  # `الحادي والعشرون`
            value, at = int(str(value)) + int(str(tens)), rest.end()
        elif value is None and not pack.prefixes and pack.numbers.get(word[0], 0) in range(20, 100, 10) and rest and (ones := pack.ordinals.get(rest[1], 10)) < 10:  # `twenty first`
            value, at = pack.numbers[word[0]] + ones, rest.end()
        if value:
            found.append(Ordinal(int(str(value)), places[word.start()], places[at - 1] + 1))
    found += [Ordinal(_digits(m[1]), places[m.start()], places[m.end() - 1] + 1) for m in _PLACED.finditer(plain)]
    return tuple(sorted(found, key=lambda x: x.start))


_PLACED = re.compile(r"(?<![\w.,])(\d{1,3})(?:st|nd|rd|th)(?!\w)")


def _years(text: str, plain: str, places: Sequence[int], fact: Fact, pack: Language) -> Fact:
    """The 12 of `children under 12` counts years, unless another thing is counted behind it."""
    if fact.kind != "number" or fact.unit is not None or fact.per or fact.value > 120 or not re.search(pack.age, plain[:bisect_left(places, fact.start)][-60:]):
        return fact
    return fact if _counts(plain, bisect_left(places, fact.end), int(fact.value), pack) else replace(fact, unit="year")


_AMONG = re.compile(r"(?:\bbetween|(?:^|\s)بين)\s+$", re.I)


def _spans(text: str, found: list[Fact]) -> list[Fact]:
    """`Between two and eight days` as one range, also if a number is a word."""
    result: list[Fact] = []
    for fact in found:
        last = result[-1] if result else None
        if (last and last.kind == fact.kind == "number" and last.high is fact.high is None and last.unit == fact.unit and last.operator == fact.operator == "eq" and Decimal(last.value) < Decimal(fact.value)
                and re.fullmatch(r"\s*(?:and|و)?\s*", text[last.end:fact.start], re.I) and _AMONG.search(text[:last.start])):
            result[-1] = replace(last, high=Decimal(fact.value), end=fact.end, per=fact.per)
        else:
            result.append(fact)
    return result


def _warm(text: str, pack: Language) -> Iterator[Fact]:
    """`درجتين مئويتين` and `ثماني درجات`, where the sentence speaks of warmth."""
    assert pack.degrees is not None
    for word in re.finditer(WORD, text):
        if re.fullmatch(r"درجت(?:ين|ان)", key(word[0])):
            scale = re.match(r"\s+مئويت(?:ين|ان)(?!\w)", text[word.end():])
            yield Fact("number", Decimal(2), pack.degrees[2], word.start(), word.end() + (scale.end() if scale else 0))
        elif (spoken := _numeral(text, word.start(), pack)) and (m := re.match(pack.degrees[0], text[spoken[1]:spoken[1] + 20])):
            yield Fact("number", spoken[0], pack.degrees[2], word.start(), spoken[1] + m.end())


def _aged(text: str, plain: str, places: Sequence[int], pack: Language) -> Iterator[Fact]:
    """`دون سن الثانية عشرة` says the same as `under 12`."""
    if pack.aged and re.search(pack.aged.removesuffix(r"\s+$"), plain):
        for item in ordinals(text, pack.tag):
            before = folded(text[max(0, item.start - 20):item.start])[0]
            if re.search(pack.aged, before) and (item.value != 2 or not pack.word(pack.units, folded(text[item.start:item.end])[0])  or re.search(r"\w*سن\s+$", before)):
                yield Fact("number", Decimal(item.value), "year", item.start, item.end)


def facts(text: str, tag: str) -> list[Fact]:
    """Every stated value in order. Ambiguous notation is kept and marked."""
    return list(_facts(text, language(tag)))


def _ones(text: str, plain: str, places: Sequence[int], pack: Language) -> Iterator[Fact]:
    """`For a year` and `within a business day` state an amount of one."""
    for match in re.finditer(rf"(?<!\w)(?:{pack.lasting})\s+(?P<one>{pack.lone})", plain):
        start = places[match.start("one")]
        if pack.article and plain.startswith(pack.article, match.end()) or pack.plural and (first := re.compile(WORD).match(plain, match.end())) and first[0] in pack.plural:
            continue  # `Within the day` is a date, and `خلال أيام` says nothing about how many.
        value, unit, end = _suffix(text, places[match.end() - 1], Decimal(1), None, pack)
        named = _FOLLOWED.match(text, end)
        if value == 1 and unit in UNITS and UNITS[unit][0] in _TIMES and not re.match(pack.dated, folded(text[start:end + 40])[0]) and not (named and pack.word(pack.months, named[1])):
            fact = Fact("number", value, unit, start, end)
            yield replace(fact, operator=_comparator(text, fact, pack))


@lru_cache(maxsize=64)
def _hours(pack: Language) -> tuple[re.Pattern, ...]:
    half = rf"\s*(?:(?P<am>{pack.morning})|(?P<pm>{pack.evening})|(?P<night>{pack.night}))(?!\w)"
    timed = rf"\s*(?:(?P<am>{pack.morning}|{pack.signs[0]})|(?P<pm>{pack.evening}|{pack.signs[1]})|(?P<night>{pack.night}))(?!\w)"
    return (re.compile(rf"(?<![\w:.,/$€£])(?P<hour>\d{{1,2}}):(?P<minute>\d\d)(?![\d:])(?:{timed})?"), re.compile(rf"(?<![\w:.,/$€£])(?P<hour>\d{{1,2}})(?:\.(?P<minute>\d\d))?{half}"),
            re.compile(rf"(?<!\w){pack.clock}(?!\w)(?:{timed})?"), re.compile(rf"(?<!\w){pack.spoken}{half}"), re.compile(rf"(?<!\w)(?:(?P<midnight>{pack.midnight})|(?P<noon>{pack.noon}))(?!\w)"),
            re.compile(rf"(?:{pack.ratio})(?:\W+\w+)?\W*$"), re.compile(rf"\s*(?:{pack.ratio})(?!\w)"))


_SINCE_SAID = re.compile(rf"(?<=من )({WORD})( عشرة)?\s*(?:الي|حتي)\s*$")  # `من الثامنة إلى`
_SINCE = re.compile(r"(?<![\d:.,])(\d{1,2})\s*(?:[-\u2013\u2014]|to|and|until|till|الي|حتي|و)\s*$")


def _clocks(text: str, plain: str, places: Sequence[int], pack: Language) -> list[Fact]:
    """Times of day as HH:MM. One that does not say which half of the day it means is ambiguous, unless the text writes a time in 24 hours."""
    full, short, spoken, bare, fixed, ratio, behind = _hours(pack)
    found: list[Fact] = []

    def add(hour: int, minute: int, start: int, end: int, half: str | None = "") -> None:
        if hour > 24 or minute > 59 or any(f.start < places[end - 1] + 1 and places[start] < f.end for f in found):
            return
        if half and 1 <= hour <= 12:
            hour = hour % 12 + (12 if half == "pm" or half == "night" and 6 <= hour < 12 else 0)
        found.append(Fact("clock", f"{hour % 24:02}:{minute:02}", None, places[start], places[end - 1] + 1, ambiguous=not half and 1 <= hour <= 12))

    def part(match: re.Match[str]) -> str | None:
        return next((h for h in ("am", "pm", "night") if match[h]), None)
    military = False
    for match in full.finditer(plain):
        if part(match) or not ratio.search(plain[:match.start()]) and not behind.match(plain, match.end()):
            hour = _digits(match["hour"])
            military |= not part(match) and (hour > 12 or not _digits(match["hour"][0]))
            add(hour, _digits(match["minute"]), *match.span(), part(match))
    for match in short.finditer(plain):
        add(_digits(match["hour"]), _digits(match["minute"] or "0"), *match.span(), part(match))
    for match in (*spoken.finditer(plain), *bare.finditer(plain)):  # `الساعة التاسعة` and `التاسعة صباحا`
        word = match["hour"]
        hour = _digits(word) if word.isdigit() else int(pack.word(pack.numbers, word) or pack.word(pack.ordinals, word) or 0) + (10 if match["more"] else 0)
        if hour > 1 or pack.word(pack.numbers, word) or word.isdigit():  # `The first hour` is no time of day.
            share = pack.word(pack.parts, match["part"].strip()) if match["part"] else None
            add(hour, 60 // int(share) if share else 0, *match.span(), part(match))
    for match in fixed.finditer(plain):
        add(0 if match["midnight"] else 12, 0, *match.span(), "am" if match["midnight"] else "pm")
    for later in list(found):  # `From 9 to 5 pm`
        before = plain[:next(n for n, p in enumerate(places) if p == later.start)]
        if first := _SINCE.search(before):
            add(_digits(first[1]), 0, *first.span(1))
        elif pack.prefixes and (first := _SINCE_SAID.search(before)) and (hour := pack.word(pack.ordinals, first[1])):
            add(int(str(hour)) + (10 if first[2] else 0), 0, *first.span(1))
    return [replace(f, ambiguous=False) for f in found] if military else found


@lru_cache(maxsize=64)
def _sides(pack: Language, exact: bool) -> tuple[tuple[str, re.Pattern], ...]:
    words = (("before", pack.sooner[0]), ("after", pack.later[0]), *((("until", pack.sooner[1]), ("from", pack.later[1])) if exact else ()))
    return tuple((name, re.compile(rf"(?<!\w)(?:{x})\s+(?:{pack.beside})?$")) for name, x in words)


def _side(text: str, fact: Fact, pack: Language) -> tuple[str, str]:
    """`Before 2 pm`, `from 1 July`, `after 14 days` and `14 days before`."""
    exact = fact.kind in ("date", "period", "clock")
    if not exact and not (fact.kind == "number" and UNITS.get(fact.unit or "", ("",))[0] in _TIMES):
        return "", ""
    start, behind = folded(text[max(0, fact.start - 40):fact.start])[0], folded(text[fact.end:fact.end + 20])[0]
    first = next((name for name, words in _sides(pack, exact) if words.search(start)), "")
    if first and not exact and re.match(rf"\s+(?:{pack.parted})(?!\w)", behind):
        return "", first
    return first, "" if exact else next((name for name, words in zip(("before", "after"), pack.reckoned) if re.match(rf"\s+(?:{words})(?!\w)", behind)), "")


_SOONER = ("before", "until")


def opposed(a: Fact, b: Fact) -> bool:
    """Whether one text means the time before what the other one means the time after."""
    return any(x and y and (x in _SOONER) != (y in _SOONER) for x, y in zip(a.side, b.side))


def told_side(fact: Fact, told: str) -> str:
    return " ".join(filter(None, (fact.side[0], told, fact.side[1])))


def same_clock(a: Fact, b: Fact) -> bool:
    """`5:30` can be meant in the morning and in the evening."""
    if a.value == b.value:
        return True
    hours = [(int(str(x.value)[:2]) % 12, str(x.value)[2:]) for x in (a, b)]
    return (a.ambiguous or b.ambiguous) and hours[0] == hours[1]


PIECE = 600  # characters that are read at once, because the search for a value looks at the text around it


def _parts(text: str) -> Iterator[tuple[int, str]]:
    """A long text in pieces with their places. They end where a sentence or a line ends, or else between two words without a digit nearby."""
    start = 0
    while len(text) - start > 2 * PIECE:
        room = text[start + PIECE:start + 2 * PIECE]
        cut = next((m.end() for m in (re.search(p, room) for p in (r"[.!?\u061f]\s+(?=[^\W\d_])|\n", r"[^\W\d_]\s+[^\W\d_]+\s+(?=[^\W\d_])", r"\s+")) if m), PIECE)
        yield start, text[start:start + PIECE + cut]
        start += PIECE + cut
    yield start, text[start:]


@lru_cache(maxsize=8192)
def _facts(text: str, pack: Language) -> tuple[Fact, ...]:
    if len(text) > 2 * PIECE:
        return tuple(replace(f, start=f.start + at, end=f.end + at) for at, part in _parts(text) for f in _facts(part, pack))
    plain, places = folded(text)
    clocks = _clocks(text, plain, places, pack)
    found = [replace(f, operator=_comparator(text, f, pack)) for f in clocks]
    names, begins = numbered(text, pack.tag), label(text, pack.tag)
    prices = [*_priced(plain, places, pack)]
    said = [replace(f, operator=_comparator(text, f, pack), per=_rates(text, f.end, pack) if f.kind == "number" else ()) for f in (*_portion(text, plain, places, pack), *_aged(text, plain, places, pack))]
    taken = [(0, begins), *((x.start, x.end) for x in (*clocks, *prices, *said)), *((n.at, n.end) for n in names)]
    found += [replace(f, operator=_comparator(text, f, pack), per=_rates(text, f.end, pack, bare=f.unit is None) if f.kind == "number" else ()) for f in (_halved(text, x, pack) for x in _scan(text, pack))
              if not any(start < f.end and f.start < end for start, end in taken)]
    found += [f for f in (*prices, *said) if not any(c.start < f.end and f.start < c.end for c in clocks)]
    found += [Fact("unlimited", "unlimited", None, places[m.start()], places[m.end() - 1] + 1) for m in re.finditer(pack.unlimited, plain)]
    found += [replace(f, operator=_comparator(text, f, pack)) for f in (Fact("number", Decimal(pack.often[m[0]]), "time", places[m.start()], places[m.end() - 1] + 1) for m in re.finditer(pack.tally, plain) if not _paced(plain, m.end(), pack))]
    found += [f for f in _ones(text, plain, places, pack) if not any(x.start < f.end and f.start < x.end for x in found)]
    if pack.degrees and re.search(pack.degrees[1], plain):
        found = [replace(f, unit=pack.degrees[2], end=f.end + m.end()) if f.kind == "number" and f.unit is None and (m := re.match(pack.degrees[0], text[f.end:f.end + 20])) else f for f in found]
        found += [replace(f, operator=_comparator(text, f, pack)) for f in _warm(text, pack) if not any(x.start < f.end and f.start < x.end for x in found)]
    found = _spans(text, sorted((_years(text, plain, places, f, pack) for f in found), key=lambda f: f.start))
    if re.search(pack.ending_soon, plain):  # Nobody can calculate when this ends, so its amounts may hold no more.
        found = [replace(f, ambiguous=True) if f.kind == "number" else f for f in found]
    return tuple(sorted((replace(f, side=side) if (side := _side(text, f, pack)) != ("", "") else f for f in found), key=lambda f: f.start))


_PARTS = {("year", 4): (3, "month"), ("year", 2): (6, "month"), ("hour", 4): (15, "minute"), ("hour", 2): (30, "minute")}


@lru_cache(maxsize=64)
def _recurrences(pack: Language) -> tuple[re.Pattern, re.Pattern]:
    """`every week` and `twice a week`."""
    often = "|".join(sorted(map(re.escape, pack.often), key=len, reverse=True)) or r"(?!)"
    joined = "(?:" + "|".join(p for p in pack.prefixes if len(p) == 1) + ")?" if pack.prefixes else ""
    dated = rf"(?!\s+(?:{pack.unrated})(?!\w))"
    return (re.compile(rf"(?<!\w){joined}(?:(?P<often>{often})\s+)?(?:{pack.repeated})\s+(?P<other>(?:{pack.alternate})\s+)?(?P<unit>{WORD})"),
            re.compile(rf"(?<!\w){joined}(?P<often>{often})\s+(?:{pack.briefly}|{pack.rated})\s+(?P<unit>{WORD}){dated}"))


@lru_cache(maxsize=8192)
def rhythms(text: str, tag: str) -> tuple[Rhythm, ...]:
    """Everything that is said to happen again and again. What an amount is for, as in `5 GB a month`, belongs to the amount."""
    pack = language(tag)
    plain, places = folded(text)
    stated = [f for f in _facts(text, pack) if f.kind == "number"]
    found = [Rhythm(Decimal(f.value), Decimal(1), f.per[0], f.start, f.end, f) for f in stated if f.unit == "time" and len(f.per) == 1 and UNITS.get(f.per[0], ("",))[0] in _TIMES and f.high is None and f.value]

    def unit(word: str) -> str | None:
        name = pack.moments.get(word) or pack.word(pack.units, word)
        return str(name) if name and UNITS.get(str(name), ("",))[0] in _TIMES else None

    def add(times: int, span: Decimal, name: str, start: int, end: int, fact: Fact | None = None) -> None:
        start, end = places[start], places[end - 1] + 1
        if not any(x.start < end and start < x.end for x in found) and not any(name in f.per and 0 <= start - f.end < 45 for f in stated):
            found.append(Rhythm(Decimal(times), span, name, start, end, fact))
    every, within = _recurrences(pack)
    for match in every.finditer(plain):
        if re.compile(pack.weekday).match(plain, match.start("unit")):
            continue
        times, at = pack.often.get(match["often"] or "", 1), places[match.start("unit")]
        fact = next((f for f in _facts(text, pack) if f.kind == "number" and f.start <= at < f.end and f.unit), None) or next((f for f in stated if f.start == places[match.end("unit")]), None)
        if fact is not None and UNITS.get(fact.unit or "", ("",))[0] in _TIMES and fact.value and fact.high is None:
            add(times, Decimal(fact.value), str(fact.unit), match.start(), match.end(), fact)
        elif match["unit"] in pack.parts and (whole := re.compile(rf"\s+(?:{pack.partitive})?(?P<unit>{WORD})").match(plain, match.end())) and (part := _PARTS.get((unit(whole["unit"]), pack.parts[match["unit"]]))):
            add(times, Decimal(part[0]), part[1], match.start(), whole.end())
        elif day := re.compile(rf"(?:{pack.workdays})(?!\w)").match(plain, match.start("unit")):
            add(times, Decimal(1), "workday", match.start(), day.end())
        elif (name := unit(match["unit"])) and not (pack.article and match["unit"].startswith(pack.article)):  # `كل الأيام` counts nothing.
            add(times, Decimal(2 if match["other"] else 1), name, match.start(), match.end())
    for match in re.finditer(rf"(?<!\w)(?:{pack.repeated})\s+(?=\d)", plain):  # `every 90 days`
        if (fact := next((f for f in stated if f.start == places[match.end()]), None)) and UNITS.get(fact.unit or "", ("",))[0] in _TIMES and fact.value and fact.high is None:
            add(1, Decimal(fact.value), str(fact.unit), match.start(), match.end(), fact)
    for match in within.finditer(plain):
        if name := unit(match["unit"]):
            add(pack.often[match["often"]], Decimal(1), name, match.start(), match.end())
    before = ""
    for word in re.finditer(rf"(?<![\w-]){WORD}", plain):
        if (name := pack.word(pack.recurring, word[0])) and not (pack.word(pack.coupled, word[0]) and (_couple(plain, word.start(), word.end(), pack) or _names(plain, word.end(), pack))):
            span = _PARTS.get((str(name), pack.parts.get(before, 0)), (1, str(name)))
            add(1, Decimal(span[0]), span[1], word.start(), word.end())
        before = word[0]
    return tuple(sorted(found, key=lambda x: x.start))


@dataclass(frozen=True)
class Numbered:
    """A thing that has a number or a letter as its name, such as `room 12`, `gate B` or `rooms 12 to 15`."""

    kind: str  # its English name
    names: frozenset[str]
    start: int
    at: int  # where the names begin
    end: int


_CALLED = re.compile(r"(?:(?<![\w.,-])|(?<=\s\u0648))(?:[a-z]{0,2}-?\d{1,6}[a-z]?|[a-z\u0627\u0628\u062c\u062f\u0647])(?![\w%\u066a]|[.,:/]\d|-\w)")
_ALSO = re.compile(r"\s*(?P<to>-|\u2013|to|through|\u0627\u0644\u064a|\u062d\u062a\u064a)?(?:,|&|and|or|\u060c|\u0648|\u0627\u0648)?\s*(?=[\d])")


@lru_cache(maxsize=8192)
def numbered(text: str, tag: str) -> tuple[Numbered, ...]:
    """Things that are told apart by their number. The number is no amount."""
    pack = language(tag)
    if not pack.numbered:
        return ()
    plain, places = folded(text)
    found: list[Numbered] = []
    for match in re.finditer(WORD, plain):
        kind = pack.word(pack.numbered, match[0])
        if not kind or found and places[match.start()] < found[-1].end or re.search(rf"(?<!\w)(?:{pack.rated}|{pack.repeated})\s+$", plain[:match.start()]):
            continue  # `Each room 5 people` counts the people.
        gap = re.compile(rf"\s+(?:(?:{pack.numbering})\s*)?").match(plain, match.end())
        name = gap and _CALLED.match(plain, gap.end())
        if not name or not name[0][-1:].isdigit() and not any(c.isdigit() for c in name[0]) and pack.capital and not (text[places[name.start()]].isupper() and name[0] != "i"):
            continue
        start, end, names = name.start(), name.end(), [name[0]]
        while str(kind).endswith("+") and (link := _ALSO.match(plain, end)) and link.end() > end and (more := _CALLED.match(plain, link.end())):
            if link["to"] and names[-1].isdigit() and more[0].isdigit() and 0 < _digits(more[0]) - _digits(names[-1]) <= 1000:
                names += map(str, range(_digits(names[-1]) + 1, _digits(more[0])))
            names.append(more[0])
            end = more.end()
        if names[-1].isdigit() and (_measured(text, places[end - 1] + 1, pack) or _counts(plain, end, _digits(names[-1]), pack)):
            continue  # `Open the gate 5 minutes before the start.` and `باقة الفريق 8 أشخاص`, eight people in the team plan
        found.append(Numbered(str(kind).rstrip("+"), frozenset(str(_digits(n)) if n.isdigit() else n for n in names), places[match.start()], places[start], places[end - 1] + 1))
    return tuple(found)


@lru_cache(maxsize=8192)
def counted(text: str, tag: str) -> tuple[tuple[str, Fact], ...]:
    """Amounts of things that are no known unit, with the word for them, such as `two doctors`. The number can be a word."""
    pack, found = language(tag), []
    places = ordinals(text, tag)  # In `دون الثانية عشرة شخص بالغ` nobody counts twelve people.
    stated, barred = _facts(text, pack), (*numbered(text, tag), *places)

    def thing(at: int) -> re.Match[str] | None:
        """The word that is counted. An English adjective such as `monthly` can stand before it."""
        after = _FOLLOWED.match(text, at)
        return after and (not pack.prefixes and key(after[1]) in pack.recurring and _FOLLOWED.match(text, after.end()) or after)
    for fact in stated:
        if fact.kind == "number" and fact.unit is None and not fact.per and not any(x.start == fact.start for x in places) and (after := thing(fact.end)):
            found.append((after[1], fact))
    at = 0
    while word := _SPOKEN.search(text, at):
        spoken = _numeral(text, word.start(), pack)
        at = spoken[1] if spoken else word.end()
        if spoken is None or any(f.start < at and word.start() < f.end for f in (*stated, *barred)) or not (after := thing(at)):
            continue
        if key(after[1]) in pack.stop or pack.word(pack.numbers, after[1]) is not None or pack.word(pack.months, after[1]) or re.match(pack.weekday, folded(text[word.start():at])[0]):
            continue
        fact = Fact("number", spoken[0], None, word.start(), at)
        found.append((after[1], replace(fact, operator=_comparator(text, fact, pack))))
    for word in re.finditer(WORD, text) if pack.paired else ():
        plain = key(word[0])
        base = next((plain[len(p):] for p in ("", *pack.prefixes) if plain.startswith(p) and pack.paired(plain[len(p):])), None)
        if base and not any(f.start < word.end() and word.start() < f.end for f in (*stated, *barred)) and not ((after := _FOLLOWED.match(text, word.end())) and pack.behind.get(key(after[1]))):
            found.append((word[0], Fact("number", Decimal(2), None, word.start(), word.end())))
    for word in re.finditer(WORD, text) if pack.behind else ():
        if (after := _FOLLOWED.match(text, word.end())) and (count := pack.behind.get(key(after[1]))) and pack.word(pack.units, word[0]) is None and not re.search(rf"^(?:{pack.weekday})", folded(text[word.start():after.end()])[0]):
            found.append((word[0], Fact("number", Decimal(count), None, after.start(1), after.end())))
    return tuple(sorted(found, key=lambda x: x[1].start))


@dataclass(frozen=True)
class Named:
    """A weekday or a month, with its English name."""

    kind: str
    name: str
    start: int
    end: int


WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


@lru_cache(maxsize=8192)
def named(text: str, tag: str) -> tuple[Named, ...]:
    """The weekdays and months in a text, except months that belong to a date."""
    pack = language(tag)
    plain, places = folded(text)
    dates = [f for f in _facts(text, pack) if f.kind in ("date", "period")]
    found = [Named("weekday", WEEKDAYS[pack.weekdays[m["day"]]], places[m.start()], places[m.end() - 1] + 1) for m in re.finditer(pack.weekday, plain)]
    for match in re.finditer(WORD + rf"(?:\s+{WORD})?", plain):
        for word, at in ((match[0], match.start()), *((w[0], match.start() + w.start()) for w in re.finditer(WORD, match[0]))):
            start = places[at]
            number = pack.word(pack.months, word)
            if number and not any(f.start <= start < f.end for f in dates) and (not pack.capital or text[start].isupper() and (len(word) > 3 or word == "may" and re.search(r"[^\s.!?:]\s+$", text[:start]))):
                found.append(Named("month", MONTHS[int(str(number)) - 1], start, places[at + len(word) - 1] + 1))
    return tuple(sorted(dict.fromkeys(found), key=lambda x: x.start))


def _date(year: int, month: int, day: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _digits(text: str) -> int:
    return int("".join(str(unicodedata.digit(c)) for c in text))


def _month(text: str, at: int, end: int, digits: str, pack: Language) -> Fact | None:
    """`1 July 2027`, `١ يوليو ٢٠٢٧`."""
    named = re.compile(r"(?:st|nd|rd|th)?\s+(?:of\s+)?(" + WORD + r")\.?,?\s+(\d{4})(?!\d)").match(text, end)
    if named and digits.isdigit() and len(digits) <= 2 and (month := pack.word(pack.months, named[1])):
        if value := _date(_digits(named[2]), int(month), _digits(digits)):
            return Fact("date", value, None, at, named.end())
    return None


def _counts(plain: str, at: int, value: int, pack: Language) -> bool:
    """Whether the folded text goes on with what is counted."""
    return pack.countable is not None and (after := _FOLLOWED.match(plain, at)) is not None and pack.countable(after[1], value, plain[after.end():after.end() + 20])


def _couple(plain: str, start: int, end: int, pack: Language) -> tuple[str, int] | None:
    """The unit of `ساعتي عمل` and `أسبوعي إجازة`, two hours of work and two weeks of leave, and where it ends. A word that can also mean `daily` needs a word before it that only fits a span of time."""
    word = plain[start:end]
    unit, after = pack.word(pack.coupled, word), _FOLLOWED.match(plain, end)
    if not unit or not after or after[1].startswith(pack.article) or after[1] in pack.stop or _names(plain, end, pack):
        return None
    for pattern, name in ((pack.workdays, "workday"), (pack.workhours, "workhour")):  # Read as if one day stood there.
        if UNITS[name] and str(unit) == name.removeprefix("work") and (found := re.compile(pattern.partition(r"\s+")[2] + r"(?!\w)").match(plain, after.start(1))):
            return name, found.end()
    sure = pack.word(pack.recurring, word) is None and not word.endswith("ا")
    return (str(unit), end) if sure or re.search(rf"(?<!\w)(?:{pack.lasting})\s+$", plain[:start]) else None


def _names(plain: str, at: int, pack: Language) -> bool:
    """`يومي السبت والأحد` and `شهري يناير وفبراير` name the days and months."""
    after = _FOLLOWED.match(plain, at)
    return bool(re.compile(r"\s+\d").match(plain, at) or after and (pack.word(pack.months, after[1]) or re.match(pack.weekday, after[1])))


def _measured(text: str, at: int, pack: Language) -> bool:
    """Whether a unit or symbol follows, so that a number such as 2000 is an amount and no year."""
    return _suffix(text, at, Decimal(1), None, pack)[1] is not None


_SEASON = re.compile(r"(?P<first>[1\u0661][9\u0669]\d\d|[2\u0662][0\u0660]\d\d)\s?[/\u2013-]\s?(?P<last>[1\u0661][9\u0669]\d\d|[2\u0662][0\u0660]\d\d|\d\d)(?![\d\w/\u2013-]|[.,:]\d)")
_CODED = re.compile(r"(?<![\w-])([A-Z]{3})[ \u00a0]?$")
_BESIDE = re.compile(r"(?:\s+[a-z]+)?(?:\s*[,;]\s*(?:(?:and|but|while|or)\s+)?|\s+(?:and|but|while|or)\s+)(?:the\s+)?[A-Z][A-Za-z]+ ")


def _scan(text: str, pack: Language) -> Iterator[Fact]:
    at, bare = 0, None  # where the last number without a unit ended
    while found := _TOKEN.search(text, at):
        start, at = found.start(), found.end()
        kind = found.lastgroup if found.lastgroup not in ("sign", "symbol", "digits") else "number"
        if kind == "iso":
            year, month, day = map(_digits, found[0].split("-"))
            if value := _date(year, month, day):
                yield Fact("date", value, None, start, at)
        elif kind == "slash":
            first, second, year = map(_digits, re.split(r"[/.]", found[0]))
            value = _date(year, second, first) or _date(year, first, second)
            if value:
                yield Fact("date", value, None, start, at, ambiguous=first <= 12 and second <= 12 and first != second)
        elif kind == "version":
            yield Fact("version", found[0].lstrip("vV"), None, start, at)
        elif kind == "number":
            digits = found["digits"]
            if dated := _month(text, start, found.end("digits"), digits, pack):
                yield dated
                at = dated.end
                continue
            if before := re.search(r"(?:\bversion|\brelease|الإصدار|إصدار)\s+$", text[:start], re.I):
                yield Fact("version", str(number(digits, GENERIC)[0]) if "." not in digits else digits, None, start, at)
                del before
                continue
            if (season := _SEASON.match(text, start)) and season.end("first") == found.end() and not _measured(text, season.end(), pack):
                first, last = (_digits(season[x]) for x in ("first", "last"))
                if last > first or 12 < last == first % 100 + 1:  # `The campaign 2026-2027` has the name of two years.
                    yield Fact("period", str(first), None, start, season.end("first"))
                    yield Fact("period", str(last if last > first else first + 1), None, season.start("last"), season.end())
                    at = season.end()
                    continue
            if re.fullmatch(r"(?:19|20)\d\d", key(digits)) and _YEAR.search(text[:start]) and not _measured(text, found.end(), pack):
                yield Fact("period", str(_digits(digits)), None, start, found.end())
                continue
            code = _CODED.search(text[max(0, start - 8):start]) if not found["symbol"] else None
            if not code and (name := re.search(r"(?<=[\w,] )(?!The\b|A\b)([A-Z][A-Za-z]+) $", text[:start])) and not re.fullmatch(pack.weekday, folded(name[1])[0]) and not found["symbol"] and not _measured(text, found.end(), pack) and not (bare is not None and _BESIDE.fullmatch(text[bare:start])):
                continue  # Part of a name such as `Windows 7`. In `Team includes 8 and Business 25` the second number is a value like the first one.
            value, unsure = number(digits, pack)
            if found["sign"] in ("-", "\u2212"):
                value = -value
            unit = CURRENCIES.get(found["symbol"] or "") or (code[1] if code and code[1] in _CODES else None)
            start -= len(code[0]) if code and unit else 0
            value, unit, at = _suffix(text, at, value, unit, pack)
            high = None
            joint = _AND if _BETWEEN.search(text[:start]) else _RANGE
            if span := joint.match(text, at if unit or text[at - 1:at].isdigit() else found.end()):
                upper, _ = number(span["digits"], pack)
                upper, second, stop = _suffix(text, span.end(), upper, CURRENCIES.get(span["symbol"] or ""), pack)
                if upper > value and (unit is None or second in (None, unit)):
                    high, unit, at = upper, unit or second, stop
            bare = at if unit is None and high is None else None
            yield Fact("number", value, unit, start, at, high=high, ambiguous=unsure)
        else:
            yield from _word(text, found, pack)
            later = _word_end(text, found, pack)
            at = max(at, later)


def _suffix(text: str, at: int, value: Decimal, unit: str | None, pack: Language) -> tuple[Decimal, str | None, int]:
    """Scale word and unit behind a number."""
    for _ in range(3):
        for pattern, named in ((pack.workdays, "workday"), (pack.workhours, "workhour"), *pack.compound) if unit is None else ():  # Nobody can convert business days without a calendar.
            if phrase := re.compile(rf"[\s\u00a0-]*(?:{pattern})(?!\w)", re.I).match(text, at):
                return value, named, phrase.end()
        after = _AFTER.match(text, at)
        if not after:
            break
        if after["mark"]:
            if unit is not None and after["mark"] not in ("%", "٪"):
                break
            unit = unit_name(after["mark"])
            return value, unit, after.end()
        word = after["word"]
        attached = after.start("word") == at
        scale = _scale(pack, word)
        if scale and (len(word) > 1 or attached):
            value, at = tidy(value * int(scale)), after.end()
            continue
        if unit is not None or "-" in text[at:after.start("word")] and text[at:after.start("word")] != "-":
            break
        name = pack.word(pack.units, word)
        if word.upper() in _CODES and word.isupper():
            name = word
        if name and (len(word) > 1 or attached and word not in ("D", "G") or word in ("s", "h", "d", "g", "l", "L")):  # `3D` is no duration, and `5G` no weight.
            if UNITS.get(str(name), ("",))[0] in _TIMES and _when(text, after.end(), word, pack):
                break
            return value, str(name), after.end()
        break
    return value, unit, at


def _when(text: str, at: int, word: str, pack: Language) -> bool:
    """`في القاعة 1 الساعة 09:30` and `الطابق 2 الدقيقة الخامسة`: a definite unit with its own number behind it says when, and the number before it belongs to something else. `24 الساعة الأولى`, the first 24 hours, has none."""
    if not pack.article or not re.match(rf"و?{pack.article}", key(word)):
        return False
    if re.compile(r"[\s\u00a0]+\d").match(text, at):
        return True
    after = _FOLLOWED.match(text, at)
    if not after:
        return False
    said = key(after[1])
    bare = said.removeprefix(pack.article)
    order = pack.ordinals.get(said) or pack.ordinals.get(bare) or 0
    return said in pack.numbers or bare in pack.numbers or int(order) > 1 or bool(order and re.compile(pack.beyond_ten).match(folded(text[after.end():after.end() + 20])[0]))


def _word(text: str, found: re.Match[str], pack: Language) -> Iterator[Fact]:
    """Numbers written as words, and month names that start a date."""
    word = found["word"]
    if unit := pack.word(pack.duals, word):
        yield Fact("number", Decimal(2), str(unit), found.start(), found.end())
        return
    if pack.word(pack.coupled, word):
        plain, places = folded(text[max(0, found.start() - 20):found.end() + 40])
        first, last = (next(n for n, p in enumerate(places) if p >= at - max(0, found.start() - 20)) for at in (found.start(), found.end()))
        if couple := _couple(plain, first, last, pack):
            yield Fact("number", Decimal(2), couple[0], found.start(), max(0, found.start() - 20) + places[couple[1] - 1] + 1)
            return
    if joint := _FOLLOWED.match(text, found.end()):  # Some months have two words.
        month, stop = pack.months.get(f"{key(word)} {key(joint[1])}"), joint.end()
    else:
        month, stop = None, found.end()
    if month is None:
        month, stop = pack.months.get(key(word)), found.end()
    if month:
        if other := re.compile(r"\s*\((" + WORD + r")\)").match(text, stop):  # A second name of the same month.
            stop = other.end() if pack.months.get(key(other[1])) == month else stop
        named = re.compile(r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})(?!\d)").match(text, stop)
        if named and (value := _date(_digits(named[2]), month, _digits(named[1]))):
            yield Fact("date", value, None, found.start(), named.end())
        elif year := re.compile(r"\.?,?\s+(\d{4})(?!\d)").match(text, stop):
            yield Fact("period", f"{_digits(year[1]):04}-{month:02}", None, found.start(), year.end())
        return
    if pack.behind and (after := _FOLLOWED.match(text, found.end())) and (count := pack.behind.get(key(after[1]))):
        unit = pack.word(pack.units, word)
        if re.search(rf"^(?:{pack.weekday})", folded(text[found.start():after.end()])[0]) and not re.fullmatch(pack.dual, key(word)):
            return  # `يوم اثنين` is a Monday.
        if unit or count == 2 and re.fullmatch(pack.dual, key(word)):
            yield Fact("number", Decimal(count), str(unit) if unit else None, found.start() if unit else after.start(1), after.end())
            return
    spoken = _numeral(text, found.start(), pack)
    if spoken is None:
        return
    amount, unit, end = _suffix(text, spoken[1], spoken[0], None, pack)
    if unit:  # A bare number word is usually grammar, such as "one of them".
        yield Fact("number", amount, unit, found.start(), end)


_FOLLOWED = re.compile(rf"\s+({WORD})")
_SPOKEN = re.compile(rf"{WORD}(?:-{WORD})?")
_NEXT = re.compile(rf"[\s-]+({WORD})")


def _scale(pack: Language, word: str) -> int | None:
    """What a word multiplies a number with. `بالمئة` is a unit, although it is `مئة` behind a particle."""
    found = None if key(word) in pack.units and key(word) not in pack.scales else pack.word(pack.scales, word)
    return None if found is None else int(str(found))


def _numeral(text: str, at: int, pack: Language) -> tuple[Decimal, int] | None:
    """A number of one or more words, such as `one hundred and twenty`, and where it ends."""
    first = _SPOKEN.match(text, at)
    if first is None:
        return None
    total, part, end, found = 0, 0, at, first
    while found:
        word = key(found[1] if found.re is _NEXT else found[0])
        joined = found.re is _NEXT and bool(pack.joint) and (word == pack.joint or bool(pack.prefixes) and word.startswith(pack.joint) and word not in pack.numbers)
        if joined and word == pack.joint:
            if (after := _NEXT.match(text, found.end())) is None or part < 100:
                break
            found, word = after, key(after[1])
        number, scale = pack.word(pack.numbers, word), _scale(pack, word)
        short = word if word in pack.before_ten else word[1:] if word[:1] in pack.prefixes else ""  # Never without an article, `الأحد` is Sunday.
        if number is None and end == at and short in pack.before_ten and (after := _NEXT.match(text, found.end())) and pack.word(pack.numbers, after[1]) == 10:
            number = pack.before_ten[short]
        if number is not None:
            number, ones, rest = int(number), part % 10, part % 100
            fits = (part + total == 0 and end == at or rest == 0 and number < (1000 if part == 0 else 100) and (joined or not pack.prefixes) or not pack.prefixes and rest >= 20 and not ones and 0 < number < 10
                    or bool(pack.prefixes) and 0 < rest < 10 and (joined and number in range(20, 100, 10) or not joined and number == 10))
            if not fits or number >= 1000 and part:
                break
            part += number
        elif scale is not None and (len(word) > 3 or pack.prefixes) and not (joined and not part + total):
            if int(scale) == 100:
                part = max(part, 1) * 100 if not joined else part + 100
            else:
                total, part = total + max(part, 1) * int(scale), 0
        else:
            break
        end = found.end()
        found = _NEXT.match(text, end)
    if end == at:
        return None
    half = re.compile(pack.half).match(text, end) if not pack.prefixes else None
    return Decimal(total + part) + (Decimal("0.5") if half else 0), half.end() if half else end


def numerals(text: str, tag: str) -> set[int]:
    """Whole numbers that a text writes with words, also those without a unit."""
    pack, found, at = language(tag), set(), 0
    while word := _SPOKEN.search(text, at):
        spoken = _numeral(text, word.start(), pack)
        at = spoken[1] if spoken else word.end()
        if spoken and spoken[0] == int(spoken[0]):
            found.add(int(spoken[0]))
    return found | {x.value for x in ordinals(text, tag) if x.value > 10}


def _word_end(text: str, found: re.Match[str], pack: Language) -> int:
    last = found.end()
    for fact in _word(text, found, pack):
        last = fact.end
    return last
