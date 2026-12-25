"""Compare what governing documents say with what other pages say. Every result is a proposal for a person or a later check, never a verdict."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import groupby
import re

from ..domain.pace import each
from ..domain.scope import ANY, Scope
from ..extract.languages import folded, key, language
from ..extract.quantities import PRICE, UNITS, WEEKDAYS, Fact, convert, counted, facts, named, opposed, pace, rhythms, same_clock, told_rate, told_side
from ..extract.text import squash
from .groups import bounded, groups, limits, mentions
from .matching import ACTIONS, APART, CONTRARY, CROWD, DENYING, ENDING, FEWER, GENERAL, HAVING, LASTING, LATER, MORE, NEAR, PRICED, SOONER, SURE, Frames, Index, Link, Passage, Series, concepts, leading, measure, nothing, ordinals, spans, unvalued
from .values import _SIGN, show

VERSION = "14"
CLOSE = 0.25  # a statement without a counterpart is shown beside the nearest rule from here on
SIGN = 0.1  # what each equal value adds to that, and half as much again between two languages
MARGIN = 0.1  # candidates this close to the best one are considered together
SAME_STEP = 0.4
REVIEW = ("conflict", "outdated", "upcoming", "unclear", "qualifier", "missing", "extra", "order")  # in order of urgency
_DAILY = rhythms("every day", "en")[0].pace
_STRENGTH = {"must": 3, "should": 2, "may": 1, "can": 1}


@dataclass(frozen=True)
class Difference:
    aspect: str  # value, currency, code, polarity, unit, scope, plan, version, quantifier, strength, condition, exception, wording, step, edition, start
    governing: str
    other: str


@dataclass(frozen=True)
class Relation:
    """`governing` or `other` is missing if one side has no counterpart."""

    kind: str
    governing: Passage | None
    other: Passage | None
    differences: tuple[Difference, ...] = ()
    score: float = 0.0
    since: str | None = None  # when the governing statement takes effect or took effect
    also: Passage | None = None  # what governs until then
    page: tuple[str, str] | None = None  # another document that the differences name


@dataclass
class Result:
    relations: list[Relation] = field(default_factory=list)
    unmatched: list[Passage] = field(default_factory=list)  # statements that no governing document covers
    uncovered: list[Passage] = field(default_factory=list)  # governing statements about subjects that no page mentions
    skipped: Counter[str] = field(default_factory=Counter)  # reasons why passages were not compared
    duplicates: list[tuple[Passage, ...]] = field(default_factory=list)
    index: Index | None = None  # of the governing statements that hold now
    clashes: list[Relation] = field(default_factory=list)  # two governing statements that disagree, found because a page repeats one of them


# Two statements ------------------------------------------------------------------------------------------------

def _tell(fact: Fact) -> str:
    if fact.kind == "unlimited":
        return "unlimited"
    if fact.high is not None:
        return f"{show(fact.value)} to {show(fact.high, fact.unit)}{told_rate(fact)}"
    return _SIGN[fact.operator] + show(fact.value, fact.unit) + told_rate(fact)


def _paced(first: Fact, second: Fact) -> tuple[str, str]:
    """Two amounts for different things. `100 a minute` and `100 an hour` differ, `5 a month` is `60 a year`, and a yearly price beside a monthly one is no contradiction."""
    values = []
    for fact in (first, second):
        times = [UNITS[u] for u in fact.per if u in UNITS]
        values.append((fact.base / times[0][1], times[0][0], [u for u in fact.per if u not in UNITS]) if len(times) == 1 and fact.high is None else None)
    if None not in values and values[0] == values[1] and first.family == second.family:
        return "equal", "rate"
    return ("conflict" if first.value == second.value and first.unit == second.unit else "unclear"), "rate"


def _value(governing: Fact, other: Fact) -> tuple[str, str]:
    """How the second value relates to the first, as `equal`, `conflict`, `unclear` or `bound`, and the aspect."""
    if "unlimited" in (governing.kind, other.kind):
        return ("equal" if governing.kind == other.kind else "conflict"), "value"
    if governing.kind == other.kind == "clock":
        return ("equal" if same_clock(governing, other) and not opposed(governing, other) else "conflict"), "value"
    if governing.kind != "number":
        if governing.ambiguous != other.ambiguous:  # Nobody can tell whether 01/03/2027 is in January or in March.
            return "unclear", governing.kind
        if governing.value == other.value and opposed(governing, other):
            return "conflict", governing.kind
        return ("equal" if governing.value == other.value else "unclear" if governing.ambiguous else "conflict"), governing.kind
    if governing.ambiguous or other.ambiguous:
        return "unclear", "value"
    if (governing.unit is None) != (other.unit is None):
        return ("equal" if governing.value == other.value else "unclear"), "unit"
    if pace(governing, other) == "other":
        return _paced(governing, other)
    value = convert(Decimal(other.value), other.unit, governing.unit) if governing.unit else Decimal(other.value)
    if value is None:
        return ("conflict", "currency") if governing.family == "money" else ("unclear", "unit")
    if governing.high is not None or other.high is not None:
        high = None if other.high is None else convert(Decimal(other.high), other.unit, governing.unit) if governing.unit else Decimal(other.high)
        if governing.high is not None and other.high is not None:
            return ("equal" if (value, high) == (governing.value, governing.high) else "conflict"), "value"
        low, top, single = (governing.value, governing.high, value) if governing.high is not None else (value, high, governing.value)
        return ("bound" if low <= single <= top else "conflict"), "value"
    if value == governing.value and opposed(governing, other):
        return "conflict", "value"
    if value == governing.value:
        signs = {governing.operator, other.operator}
        return ("equal" if len(signs) == 1 or "eq" in signs and signs <= {"eq", "le", "ge"} and governing.side == other.side else "conflict" if signs in ({"le", "ge"}, {"lt", "gt"}, {"le", "gt"}, {"lt", "ge"}) else "bound"), "value"
    if "approx" in (governing.operator, other.operator):
        close = abs(value - governing.value) * 10 <= abs(governing.value)
        return ("bound" if close else "conflict"), "value"
    if _next(governing, value, other) and other.unit == governing.unit:
        return ("equal" if governing.unit in (None, "year") or governing.family.startswith("count:") else "unclear"), "value"
    if {governing.operator, other.operator} in ({"ge", "eq"}, {"gt", "eq"}) and (value > governing.value) == (other.operator == "eq"):
        return "bound", "value"  # Twelve years are at least ten.
    return "conflict", "value"


def _next(governing: Fact, value: Decimal, other: Fact) -> bool:
    """`Up to 12` and `under 13` are the same for whole numbers, and also for ages."""
    lower = {"le": 0, "lt": -1, "ge": 0, "gt": 1}
    pair = {governing.operator, other.operator}
    if pair not in ({"le", "lt"}, {"ge", "gt"}) or value != int(value) or governing.value != int(governing.value):
        return False
    return governing.value + lower[governing.operator] == value + lower[other.operator]


def _bounds(governing: Passage, other: Passage) -> bool:
    """Whether both say when the same thing ends, or begins. What one says about the time before a date and the other about the time after it can both be right, if there is more to it than the date."""
    mine, theirs = ([f for f in p.values if f.kind in ("date", "period") and f.side[0]] for p in (governing, other))
    if len(mine) != 1 or len(theirs) != 1:
        return False
    return mine[0].value == theirs[0].value and {*governing.measures, *other.measures} <= {"date", "period"} if opposed(mine[0], theirs[0]) else True


def _counts(passage: Passage, fact: Fact) -> str | None:
    """The word for what a plain number counts."""
    return next((name for name, x in passage.amounts.items() if x == fact), None)


def _values(governing: Passage, other: Passage) -> list[tuple[str, Difference]]:
    """Values are paired by kind of unit. Several of a kind are paired in the order of the text."""
    result = []
    left, right = defaultdict(list), defaultdict(list)
    bounds = _bounds(governing, other)
    for table, passage in ((left, governing), (right, other)):
        for fact in passage.values:
            if fact.kind not in ("date", "period") or fact.side[0] and bounds or not (passage.scope.effective_from or passage.scope.effective_to):
                table[measure(fact)].append(fact)
    for one, far, passage in ((left, right, governing), (right, left, other)):  # `Free of charge` answers `half price`. Beside an amount of money see _priced, and `not free` leaves open what it costs.
        if not any(map(nothing, far[PRICE])) and not (far[PRICE] and passage.gratis):
            one[PRICE] = [f for f in one[PRICE] if not nothing(f)]
    for one, far in ((left, right), (right, left)):  # `forever` and `unlimited projects` say how much without a unit of their own.
        endless = [f for f in one.get("number", ()) if f.kind == "unlimited"]
        limited = [(family, items) for family, items in far.items() if family not in one and family not in ("date", "clock", "version")]
        if len(endless) == len(limited) == len(limited[0][1] if limited else ()) == 1:
            family, items = limited[0]
            one["number"].remove(endless[0])
            one[family].append(endless[0])
    for family in sorted(k for k in left.keys() | right.keys() if left.get(k) or right.get(k)):
        mine, theirs = left.get(family, []), right.get(family, [])
        if (not mine or not theirs) and family.startswith("count:") and family != "count:" and len(mine or theirs) == 1:
            plain = (right if mine else left).get("count:", [])  # `5 retries` and `retried 5 times`
            if len(plain) == 1 and (named_ := _counts(other if mine else governing, plain[0])) and named_ not in (governing if mine else other).words:
                plain = []  # `4 dinars` are no answer to `3 times`.
            if len(plain) == 1:
                if plain[0].value != (mine or theirs)[0].value:
                    result.append(("conflict", Difference("value", _tell((mine or plain)[0]), _tell((theirs or plain)[0]))))
                continue
        if not mine or not theirs:
            if family != "number" and family not in ("version", "count:"):
                result.append(("omitted" if mine else "added", Difference("value", ", ".join(map(_tell, mine)), ", ".join(map(_tell, theirs)))))
            continue
        note = Difference("value", ", ".join(map(_tell, mine)), ", ".join(map(_tell, theirs)))
        if len(mine) != len(theirs):
            known = [any(_value(a, b)[0] in ("equal", "bound") for a in mine) for b in theirs]
            if not all(known) and len(theirs) <= len(mine):
                result.append(("conflict" if not any(known) else "unclear", note))
            elif not all(any(_value(a, b)[0] in ("equal", "bound") for b in theirs) for a in mine):
                result.append(("unclear", note))
            continue
        if len({f.per for f in mine}) > 1 and Counter(f.per for f in mine) == Counter(f.per for f in theirs):  # A monthly and a yearly price can stand in another order.
            mine, theirs = sorted(mine, key=lambda f: f.per), sorted(theirs, key=lambda f: f.per)
        for a, b in zip(mine, theirs):
            state, aspect = _value(a, b)
            if state == "conflict" and a.unit is None and b.unit is None and _counts(governing, a) and _counts(other, b) and _counts(governing, a) not in other.words and _counts(other, b) not in governing.words:
                state = "unclear"  # `5 bicycles` and `6 suitcases`.
            if state == "bound" and other.form == "cell" and b.operator == "eq" and b.high is None and a.value == b.value:
                state = "equal"  # A table states a limit without the words around it.
            if state != "equal":
                result.append(("qualifier" if state == "bound" else state, Difference(aspect, *((told_side(x, _tell(x)) for x in (a, b)) if opposed(a, b) else (_tell(a), _tell(b))))))
    return result


_UPTO = re.compile(r"\s*(?:-|\u2013|to|through|till|until|\u0625\u0644\u0649|\u0627\u0644\u0649|\u062d\u062a\u0649)\s+(?:\u064a\u0648\u0645\s+)?|\s*[-\u2013]\s*", re.I)


def _days(passage: Passage) -> frozenset[str]:
    """The weekdays that a statement names, with those between the two of `Monday to Friday`."""
    found = [x for x in named(passage.main, passage.tag) if x.kind == "weekday"]
    result = {x.name for x in found}
    for first, last in zip(found, found[1:]):
        if _UPTO.fullmatch(passage.main[first.end:last.start]):
            start, end = WEEKDAYS.index(first.name), WEEKDAYS.index(last.name)
            result.update(WEEKDAYS[n % 7] for n in range(start, end + 1 if end >= start else end + 8))
    return frozenset(result)


def _day_apart(general: Passage, special: Passage) -> bool:
    """Whether only one of them names a day or two, such as the hours of Sunday beside those of the shop. `Every day` names it as well."""
    return not _days(general) and 0 < len(_days(special)) < 3 and not any(x.pace == _DAILY for x in rhythms(general.text, general.tag))


def _recurring(governing: Passage, other: Passage) -> list[tuple[str, Difference]]:
    """Statements about how often or on which day something happens, if they have nothing in common."""
    result = []
    one, two = ({x.pace: x for x in rhythms(p.text, p.tag)} for p in (governing, other))
    if one and two and not one.keys() & two.keys():
        a, b = next(iter(one.values())), next(iter(two.values()))
        if not (a.stated and b.stated):  # Both amounts are compared as values.
            sure = len(one) == len(two) == 1 and a.pace[0] == b.pace[0]  # Nobody can tell whether 30 days are meant to be a month.
            result.append(("conflict" if sure else "unclear", Difference("rate", str(a), str(b))))
    for kind in ("weekday", "month"):
        mine, theirs = (list(dict.fromkeys(x.name for x in named(p.main, p.tag) if x.kind == kind)) for p in (governing, other))
        if mine and theirs and not {*mine} & {*theirs} and not (kind == "weekday" and _days(governing) & _days(other)):
            result.append(("conflict" if len(mine) == len(theirs) == 1 else "unclear", Difference("value", " and ".join(mine), " and ".join(theirs))))
    return result


def _everything(passage: Passage) -> list[Fact]:
    """Every amount, date and time that a statement gives, also in its conditions and as a word. The number of its section is none."""
    behind = leading(passage.text)
    found = {f.start: f for f in (*(f for _, f in counted(passage.text, passage.tag)), *facts(passage.text, passage.tag), *passage.values)}
    paced = {x.stated.start for x in rhythms(passage.text, passage.tag) if x.stated}  # `Every seven days` is compared as a rhythm.
    return [found[at] for at in sorted(found) if at >= behind and at not in paced and not nothing(found[at])]


def _answered(stated: Fact, known: Fact) -> bool:
    """Whether one amount of the governing statement says what the other one says. How they differ in detail is told elsewhere."""
    if stated.kind in ("date", "period"):
        return stated.kind == known.kind and stated.value == known.value  # The sides are compared as days.
    if stated.kind != known.kind and "unlimited" not in (stated.kind, known.kind):
        return False
    if (stated.unit is None) != (known.unit is None) and stated.kind == known.kind == "number" and not any(f.family.startswith("count:") and f.unit for f in (stated, known)) and any(f.operator != "eq" for f in (stated, known)):
        return False
    return _value(known, stated)[0] == "equal" or _value(known, stated)[0] == "bound"


def _priced(governing: Passage, other: Passage) -> list[tuple[str, Difference]]:
    """`Free of charge` beside an amount that somebody pays."""
    if governing.gratis == other.gratis:
        return []
    free, costly = (governing, other) if governing.gratis else (other, governing)
    amounts = [f for f in costly.values if f.family == "money" or f.unit == PRICE and not any(x.unit == PRICE for x in free.values) or f.unit is None and {"fee", "price", "pay"} & costly.words.keys()]
    told = "free of charge", ", ".join(map(_tell, amounts))
    special = [{*ordinals(p.text, p.tag)} | ({"if"} if p.conditions or p.exceptions else set()) for p in (governing, other)]  # `The first hour is free` and `free if you book online` are exceptions to a price.
    state = "conflict" if special[0] == special[1] else "unclear"
    return [(state, Difference("value", *(told if governing.gratis else reversed(told))))] if amounts and all(f.value for f in amounts) else []


def _complement(governing: Passage, other: Passage, *, equal: bool = False) -> bool:
    """Whether one bounds what the other one leaves, as `at most 21 days` and `more than 21 days`. `equal` asks for the same amount."""
    pairs = [(a, b) for a in governing.values for b in other.values if a.kind == b.kind == "number" and a.family == b.family and a.unit and b.unit and a.base == b.base]
    return any({a.operator, b.operator} in ({"le", "gt"}, {"lt", "ge"}) and (not equal or a.value == b.value and a.unit == b.unit) for a, b in pairs)


def _dual(passage: Passage, other: Passage) -> bool:
    """`معلمان` are two teachers."""
    pack = language(passage.tag)
    return any(re.fullmatch(pack.dual, folded(w)[0]) and concepts(w, passage.tag)[0] & other.words.keys() for w in re.findall(r"[^\W\d_][\w\u064b-\u0652]*", passage.text))


def _alone(passage: Passage) -> list[tuple[Decimal, str]]:
    """Numbers in words that count nothing beside them, as in `if there are fewer than four`, with the word. `One` can stand for anybody."""
    pack, stated = language(passage.tag), _everything(passage)
    found = [(pack.word(pack.numbers, w[0]), w) for w in re.finditer(r"[^\W\d_]+", passage.text)]
    return [(Decimal(str(n)), w[0]) for n, w in found if n is not None and Decimal(str(n)) > 1 and not any(f.start < w.end() and w.start() < f.end for f in stated)]


def _more(one: Passage, far: Passage) -> list[tuple[str, str]]:
    """Amounts, dates, days, rhythms and places in an order that one side states and the other one does not, with their aspect. As long as there is one, nobody knows that both say the same."""
    known, words = _everything(far), {n for n, _ in _alone(far)}
    result = [("value", _tell(f)) for f in _everything(one) if not (f.kind == "number" and f.unit is None and f.value in words) and f.kind != "version" and not any(_answered(f, x) for x in known) and not (f.value == 2 and _dual(far, one))]
    pack, paces = language(far.tag), {x.pace for x in rhythms(far.text, far.tag)}
    units = {u for f in known for u in f.per} | {str(u) for w in re.findall(r"[^\W\d_]+", far.text) if (u := pack.word(pack.units, w))}  # `Per month` in a table, and `a monthly price`.
    result += [("rate", str(x)) for x in rhythms(one.text, one.tag) if x.pace not in paces and not (x.times == x.span == 1 and x.unit in units) and not any(x.stated and _answered(x.stated, f) for f in known)]
    days, theirs = _days(one), _days(far) | {x.name for label in far.context for x in named(label, far.tag)}
    if not (theirs and days.isdisjoint(theirs) and (one.denied != far.denied or one.against(far))):  # `Closed on Friday` beside `open from Sunday to Thursday`.
        result += [("value", x) for x in WEEKDAYS if x in days - theirs]
    halves, theirs_ = (Counter(folded(w)[0] for w in re.findall(r"[^\W\d_]+", p.text) if folded(w)[0] in language(p.tag).parts) for p in (one, far))
    if one.tag == far.tag and any(f.kind == "number" for f in known):  # `An hour and a half` beside `an hour`.
        result += [("value", x) for x in sorted((halves - theirs_).keys())]
    numbers = {f.value for f in known if f.kind == "number"} | words
    result += [("value", word) for n, word in _alone(one) if n not in numbers]
    months = {x.name for x in named(far.text, far.tag)}
    result += [("value", x.name) for x in named(one.text, one.tag) if x.kind == "month" and x.name not in months]
    places = {number for _, number in ordinals(far.text, far.tag)}
    return result + [("value", f"{number}. {name}") for name, number in ordinals(one.text, one.tag) if name and number not in places]


def _omitted(governing: Passage, other: Passage) -> list[tuple[str, str]]:
    """What the governing statement states and the page does not. A page may tell one of several amounts of a kind, and it may leave out since when a rule holds."""
    told = {measure(f) for f in other.values}
    dated = governing.scope.effective_from or governing.scope.effective_to
    passed = {_tell(f) for f in _everything(governing) if f.kind in ("date", "period") and dated or f.kind == "version" or measure(f) in told}
    return [(aspect, x) for aspect, x in _more(governing, other) if x not in passed and not (x in WEEKDAYS and _days(other))]


def _facing(passage: Passage) -> dict[tuple[str, str], tuple[bool, str]]:
    """For each value whether the sentence means what comes before it, such as `until the age of 27`, with these words."""
    result, behind = {}, 0
    for fact in _everything(passage):
        words, behind = [*re.compile(r"[^\W\d_]+").finditer(passage.text, behind, fact.start)][-4:], fact.end
        if fact.kind == "number" and fact.operator == "eq" and (word := next((w for w in reversed(words) if key(w[0]) in SOONER | LATER), None)):
            result[fact.kind, str(fact.base)] = key(word[0]) in SOONER, squash(passage.text[word.start():fact.end])
    return result


def _turned(governing: Passage, other: Passage, ends: bool) -> list[tuple[str, Difference]]:
    """Small words that turn the meaning around although every other word has its answer: a denial in a condition, `more` and `less`, `until` and `from`."""
    result, sides = [], (governing, other)
    if all(p.conditions or p.exceptions for p in sides) and governing.refused != other.refused:
        result.append(Difference("condition", *("; ".join(map(squash, (*p.conditions, *p.exceptions))) for p in sides)))
    if all(f.operator == "eq" for p in sides for f in p.values):  # Otherwise the words belong to a bound, which is compared as a value.
        told = [[w for w in re.findall(r"[^\W\d_]+", p.text) if key(w) in FEWER | MORE] for p in sides]
        if any(told[0]) and any(told[1]) and {key(w) in MORE for w in told[0]} != {key(w) in MORE for w in told[1]}:
            result.append(Difference("wording", *(", ".join(x) for x in told)))
    if not ends and governing.denied == other.denied:
        mine, theirs = map(_facing, sides)
        result += [Difference("condition", mine[x][1], theirs[x][1]) for x in sorted(mine.keys() & theirs.keys()) if mine[x][0] != theirs[x][0]]
    return [("unclear", d) for d in result]


def _span(passage: Passage) -> dict[str, str]:
    """The first and the last day that a statement gives, as in `from 1 October to 31 January`."""
    found = [f for f in facts(passage.text, passage.tag) if f.kind == "date" and not f.ambiguous]
    result = {}
    for at, fact in enumerate(found):
        if fact.side[0] in ("until", "before") or at and _UPTO.fullmatch(passage.text[found[at - 1].end:fact.start]):
            result["last"] = str(fact.value)
        elif fact.side[0] == "from":
            result["first"] = str(fact.value)
    return result if len(result) == len(found) else {}


def _dates(governing: Passage, other: Passage) -> list[tuple[str, Difference]]:
    """Something that ends on two days, or begins on two."""
    mine, theirs = _span(governing), _span(other)
    return [("conflict", Difference("date", f"{side} day {mine[side]}", f"{side} day {theirs[side]}")) for side in ("first", "last") if side in mine and side in theirs and abs(date.fromisoformat(mine[side]) - date.fromisoformat(theirs[side])) > timedelta(days=side == "last")]  # `Until 31 January` and `before 1 February`.


def _placed(governing: Passage, other: Passage) -> list[tuple[str, Difference]]:
    """`From the first day` and `from the third day`, if each side names one place of the same thing."""
    result = []
    mine, theirs = (defaultdict(set) for _ in range(2))
    for table, passage in ((mine, governing), (theirs, other)):
        for name, number in ordinals(passage.text, passage.tag):
            table[name].add(number)
    for name in sorted(mine.keys() & theirs.keys() - {""}):
        if len(mine[name]) == len(theirs[name]) == 1 and mine[name] != theirs[name]:
            result.append(("conflict", Difference("value", f"{min(mine[name])}. {name}", f"{min(theirs[name])}. {name}")))
    return result


def _amounts(governing: Passage, other: Passage) -> list[tuple[str, Difference]]:
    """How many of the same things, if a side writes the number as a word. Two digits are compared as values."""
    result = []
    for name in sorted(governing.amounts.keys() & other.amounts.keys()):
        a, b = governing.amounts[name], other.amounts[name]
        if not (a in governing.values and b in other.values) or a.family != b.family:
            state, aspect = _value(a, b)
            if state != "equal":
                result.append(("qualifier" if state == "bound" else state, Difference(aspect, _tell(a), _tell(b))))
    return result


def _numbers(governing: Passage, other: Passage) -> Difference | None:
    """Things of the same kind with other numbers, such as room 12 and room 15."""
    for kind in sorted(governing.numbers.keys() & other.numbers.keys()):
        mine, theirs = governing.numbers[kind], other.numbers[kind]
        if mine.isdisjoint(theirs):
            return Difference("value", f"{kind} {', '.join(sorted(mine)[:5])}", f"{kind} {', '.join(sorted(theirs)[:5])}")
    return None


def _links(governing: Passage, other: Passage) -> tuple[list[Difference], list[Difference]]:
    """Where both say something else about how the sentence stands to the same thing: `before every rental` and `after every rental`. The first ones turn the meaning around."""
    turned, unsure = [], []
    for head in sorted(governing.links.keys() | other.links.keys()):
        mine, theirs = governing.links.get(head, ()), other.links.get(head, ())
        names = {x.name for x in mine}, {x.name for x in theirs}
        told = Difference("condition", mine[0].text if mine else "", theirs[0].text if theirs else "")
        if common := names[0] & names[1]:
            if any(frozenset((a, b)) in CONTRARY for a in common for b in names[0] ^ names[1]):  # `Before and after lunch`, and only `before lunch`.
                unsure.append(told)
            continue
        if names[0] | names[1] == {"if", "unless"} and governing.refused == other.refused:  # `Unless you cancel` and `if you do not cancel`.
            continue
        if any(frozenset((a, b)) in CONTRARY for a in names[0] for b in names[1]) or _asserted(mine, theirs, head, other) or _asserted(theirs, mine, head, governing):
            turned.append(told)
        elif any(frozenset((a, b)) in APART for a in names[0] for b in names[1]):
            unsure.append(told)
    return turned, unsure


def _provided(governing: Passage, other: Passage) -> list[tuple[str, Difference]]:
    """`With a valid card` limits a statement like a condition. Reported if the other side names nothing of it."""
    result = []
    for one, far, omitted in ((governing, other, True), (other, governing, False)):
        for link in (x for items in one.links.values() for x in items if x.name in ("with", "without")):
            if one.priced(link.text) and far.gratis:
                continue
            if (words := _phrase(unvalued(link.text, one.tag), one.tag)) and words.isdisjoint(far.words.keys() | far.around) and one.tag == far.tag:
                result.append(("qualifier", Difference("condition", link.text if omitted else "", "" if omitted else link.text)))
    return result


def _asserted(denying: Sequence[Link], others: Sequence[Link], head: str, far: Passage) -> bool:
    """`Without a ticket` on one side, and the ticket without such a word on the other one."""
    return bool(denying) and all(x.name in DENYING for x in denying) and not any(x.name in DENYING for x in others) and head in far.words and not any(
        head in concepts(x.text, far.tag)[0] for items in far.links.values() for x in items if x.name in DENYING)  # `Without a ticket` and `without a valid ticket`.


def _begins(governing: Passage, other: Passage) -> bool:
    """`Does not open before 8:00` and `opens at 8:00` say the same."""
    denying, stating = (governing, other) if governing.denied else (other, governing)
    pairs = [(a, b) for a in denying.values for b in stating.values if a.kind == b.kind and a.value == b.value and a.unit == b.unit]
    return any(a.side[0] in ("before", "until") and b.side[0] in ("", "from", "after") for a, b in pairs)


def _phrase(text: str, tag: str) -> frozenset[str]:
    return concepts(text, tag)[0]


def _overlap(left: frozenset[str], right: frozenset[str]) -> float:
    return len(left & right) / min(len(left), len(right)) if left and right else 0.0


def _phrases(aspect: str, governing: Passage, other: Passage) -> list[tuple[str, Difference]]:
    """Conditions or exceptions that only one side states. A page may also state them in its headings or as part of the assertion."""
    mine, theirs = (getattr(p, aspect + "s") for p in (governing, other))
    result = []
    for one, own, far, omitted in ((governing, mine, other, True), (other, theirs, governing, False)):
        if not own:
            continue
        everything = _phrase(" ".join([far.text, *far.context, *far.conditions, *far.exceptions]), far.tag) | {t for t in far.words if t.startswith("term:")}
        dims = {v.casefold() for values in far.scope.dims.values() for v in values}
        for phrase in own:
            if one.priced(phrase) and far.gratis:
                continue
            words = _phrase(unvalued(phrase, one.tag), one.tag) or _phrase(phrase, one.tag)  # The values are compared on their own, so `2 mm` and `0.2 cm` are no difference.
            named = {x.head for items in one.links.values() for x in items if x.name in DENYING and x.text in squash(phrase)} if one.tag == far.tag else set()
            if one.tag != far.tag:  # A word that nobody translated shows no difference. The whole pair is doubted for it.
                words -= concepts(phrase, one.tag)[2]
            if not words or _overlap(words, everything) >= 0.6 and named <= everything or words <= dims or one.tag != far.tag and not any(w in everything for w in words) and getattr(far, aspect + "s"):
                continue
            result.append(("qualifier", Difference(aspect, squash(phrase) if omitted else "", "" if omitted else squash(phrase))))
    return result


def _offers(passage: Passage) -> dict[str, str]:
    """Plans that a statement names although the project does not declare them, by the word that tells them apart."""
    pack, (plain, at) = language(passage.tag), folded(passage.text)
    result = {}
    for found in re.finditer(pack.offers, plain):
        shown = squash(passage.text[at[found.start()]:at[found.end()]])
        for word in found["name"].split():
            if word.strip(",") not in pack.imperatives:  # `If you change plans` names none.
                result |= {name: shown for name in _phrase(word, passage.tag) if name not in result}
    return result


def _kind_of_row(cell: Passage, other: Passage) -> set[str]:
    """`The Team plan` is the row `Team`, so `plan` names nothing more."""
    plans = _offers(other)
    return _phrase(" ".join(plans.values()), other.tag) - plans.keys() if plans and plans.keys() <= cell.words.keys() | cell.around else set()


def _held(governing: Passage, other: Passage) -> list[tuple[str, Difference]]:
    """A governing statement that holds only for some plans or a version, while the page does not say so. A page that speaks about less than the governing statement is right."""
    result = []
    declared = {name for name, values in governing.scope.dims.items() if ANY not in values}
    if "plan" not in declared:
        mine, theirs = _offers(governing), _offers(other)
        around = other.words.keys() | other.around | {w for values in other.scope.dims.values() for v in values for w in _phrase(v, other.tag)}
        foreign = {w for p in (governing, other) for w in concepts(p.text, p.tag)[2]} if governing.tag != other.tag else set()
        beyond = [] if foreign & (mine.keys() | theirs.keys()) else [shown for name, shown in theirs.items() if name not in mine]
        if mine and (beyond if theirs else not mine.keys() & around):
            result.append(("qualifier", Difference("plan", next(iter(mine.values())), beyond[0] if beyond else "")))
    versions = [f for f in governing.values if f.kind == "version"]
    of_page = Scope(dims={k: v for k, v in other.scope.dims.items() if k == "version"})
    if versions and "version" not in declared and not any(f.kind == "version" for f in other.values) and not any(Scope(dims={"version": (f.value, f"{f.value}.x")}).applies_to(of_page).state == "yes" for f in versions):
        told = [re.search(r"(?:\S+\s+)?\Z", governing.text[:f.start])[0] + governing.text[f.start:f.end] for f in versions]
        result.append(("qualifier", Difference("version", ", ".join(map(squash, told)), "")))
    return result


def _costing(governing: Passage, other: Passage) -> bool:
    """Whether one says that something is not free, and the other one what it costs. Both can be right."""
    return any(one.denied and any(map(nothing, one.values)) and any(f.family in ("money", PRICE) and f.value for f in far.values) for one, far in ((governing, other), (other, governing)))


def _unknown(governing: Passage, other: Passage) -> bool:
    """Whether a word such as `forbidden` makes the difference, while the other language has a word that nobody translated."""
    if governing.tag == other.tag:
        return False
    mine, theirs = (concepts(p.main, p.tag) for p in (governing, other))
    return bool(mine[1] and theirs[2] - mine[0] or theirs[1] and mine[2] - theirs[0]) and (mine[1] - theirs[1]) % 2 == 1


def relate(governing: Passage, other: Passage, score: float, *, equal: bool = False) -> Relation:
    """What two statements about the same subject have to say to each other. `apart` means that they are about different things after all.

    `equal` tells that none of them governs, so that either one can name something that the other one does not.
    """
    if governing.tag == other.tag and governing.wording == other.wording:
        if "cell" not in (governing.form, other.form):
            if equal or not _headed(governing, other):
                return Relation("same", governing, other, score=score)
            return Relation("unclear", governing, other, (Difference("wording", governing.context[-1], other.context[-1]),), score)
        if not (_left(governing, other) or _left(other, governing) or _more(governing, other) or _more(other, governing)):  # `24 dollars` says the same only in the same column.
            return Relation("same", governing, other, score=score)
    found = _values(governing, other) + _recurring(governing, other) + _amounts(governing, other) + _placed(governing, other) + _priced(governing, other)
    ends, denied = governing.ends(other), governing.denied != other.denied
    complement = (ends or denied) and _complement(governing, other)  # `We remove what was left for more than 21 days` and `it may stay for at most 21 days`.
    if complement:
        found = [x for x in found if x[1].aspect != "value"]
    elif governing.acts()[1] != other.acts()[1] and _complement(governing, other, equal=True):  # `Kept for at most 28 days` and `given away after more than 28 days`. Nobody knows whether the other act ends it.
        found = [("unclear", d) if d.aspect == "value" else (state, d) for state, d in found]
    if not any(d.aspect in ("date", "period") for _, d in found):
        found += _dates(governing, other)
    apart, against = _numbers(governing, other), governing.against(other)
    valued = [d for state, d in found if state == "conflict"]
    said = [(a, b) for a, b in against if a in governing.states and b in other.states]
    if apart and (valued or governing.topics & other.topics & governing.numbers.keys() & other.numbers.keys()):
        return Relation("apart", governing, other, (apart, *valued), score)
    able = {governing.modality, other.modality} <= {"may", "can"}
    if len(against) > len(said) and (valued or able or any(a in ACTIONS for a, _ in against) or {f.value for f in governing.values} != {f.value for f in other.values}):  # When it opens and when it closes, or that somebody can do both.
        return Relation("apart", governing, other, (*(Difference("wording", a, b) for a, b in against), *valued), score)
    if able and governing.polarity == other.polarity == "positive" and governing.denied != other.denied:  # `You can enable it` and `you can disable it`.
        return Relation("apart", governing, other, (Difference("polarity", "stated", "stated"),), score)
    if apart:
        found.append(("unclear", apart))
    only = "only" in (governing.quantifier, other.quantifier)
    turned, unsure = _links(governing, other)
    turned += [Difference("wording", a, b) for a, b in said]
    found += [("unclear", d) for d in (*unsure, *(Difference("wording", a, b) for a, b in against if (a, b) not in said))]
    denied = denied and not _begins(governing, other) and not complement and not (ends and any(_answered(b, a) for a in governing.values for b in other.values))  # `No ferry leaves` and `every ferry stays`.
    if governing.lacking != other.lacking:
        found.append(("unclear", Difference("polarity", *("denied of a part" if x.lacking else "stated" for x in (governing, other)))))
    days, others = _days(governing), _days(other)
    hours = days and others and days.isdisjoint(others) and all(any(f.kind == "clock" for f in p.values) for p in (governing, other))  # `Monday: 9:00 to 17:00` says nothing about Tuesday.
    if (denied + len(turned)) % 2 and days and others and days.isdisjoint(others):  # `Open from Monday to Friday` and `closed on Saturday`.
        found = [x for x in found if x not in _recurring(governing, other)]
    elif (denied + len(turned)) % 2:
        exact = not valued and (not denied or not only) and not _unknown(governing, other) and not (denied and _costing(governing, other))
        told = [*turned, *([Difference("polarity", "denied" if governing.denied else "stated", "denied" if other.denied else "stated")] if denied else ())]
        found += [("conflict" if exact and score >= SURE else "unclear", d) for d in told]
    elif len(turned) > 1:
        found += [("unclear", d) for d in turned]
    if governing.quantifier != other.quantifier and only and governing.denied == other.denied:
        found.append(("qualifier", Difference("quantifier", governing.quantifier or "", other.quantifier or "")))
    elif {governing.quantifier, other.quantifier} == {"all", "some"}:
        found.append(("qualifier", Difference("quantifier", governing.quantifier or "", other.quantifier or "")))
    strength = [_STRENGTH.get(p.modality) for p in (governing, other)]
    if not governing.denied and not other.denied and strength[0] != strength[1] and (None not in strength or 2 in strength):
        found.append(("qualifier", Difference("strength", governing.modality, other.modality)))
    found += _phrases("condition", governing, other) + _phrases("exception", governing, other) + _held(governing, other)
    if len(governing.codes) == len(other.codes) == 1 and governing.codes != other.codes:
        found.append(("conflict" if score >= SURE else "unclear", Difference("code", governing.codes[0], other.codes[0])))
    match = governing.scope.applies_to(other.scope)
    if match.state == "unknown" and any(state == "conflict" for state, _ in found):
        found.append(("scope", Difference("scope", "; ".join(match.reasons), "")))
    compared = governing.measures and other.measures and set(governing.measures) & set(other.measures)
    if compared or score < 0.75:  # Otherwise one side leaves out the only value, and the words must show that they mean the same.
        found = [x for x in found if x[0] not in ("omitted", "added")]
    if not found:
        found = _provided(governing, other)
    lacking = {a for a, _ in against}, {b for _, b in against}
    mine, theirs = _left(governing, other) - lacking[0], _left(other, governing) - lacking[1]
    if governing.form != "cell" and not (mine & governing.named) - GENERAL:  # `Exports` and `exported files`, `items` and `products`.
        theirs -= GENERAL
    if governing.tag == other.tag:  # `North` and `northern`.
        kin = {(a, b) for a in mine for b in theirs if (same := _same_start(a, b)) >= 5 and same * 5 >= max(len(a), len(b)) * 3}
        kin |= {(a, b) for a in mine - governing.named for b in theirs - other.named if (same_ := _letters(a)) and same_ == _letters(b)}
        mine, theirs = mine - {a for a, _ in kin}, theirs - {b for _, b in kin}
    if governing.form == "cell":  # `Gold includes 5 guests` is the row `Gold` and the column `Guests`.
        theirs -= HAVING - other.named
    if ends and other.values:
        mine, theirs = mine - ENDING - LASTING, theirs - ENDING - LASTING
    if not mine & (governing.home | governing.proper):  # `At the northern station, parking is free` on the page of this station, and a rule for all of them.
        theirs -= other.home
    if governing.form != "cell" and _offers(other) and not _offers(governing):  # What holds for everybody holds for one plan.
        theirs -= {*_offers(other), *_phrase(" ".join(_offers(other).values()), other.tag)}
    else:
        theirs -= _kind_of_row(governing, other)
    if governing.gratis and (other.gratis or PRICE in other.measures) or other.gratis and PRICE in governing.measures or _priced(governing, other):  # `Free of charge` and `for a fee of 15 dollars` speak of the price.
        mine, theirs = mine - PRICED if governing.tag == other.tag else mine, theirs - PRICED  # What is left over counts below against words that nobody translated.
    paced = [sorted(x & spans() - {y.unit for y in rhythms(far.text, far.tag)}) for x, far in ((mine, other), (theirs, governing))]  # `2 guests a month` and `2 guests a week`
    if all(paced) and not any(d.aspect == "rate" for _, d in found):
        found.append(("unclear", Difference("rate", *(" and ".join(f"every {x}" for x in names) for names in paced))))
    kinds = {state for state, _ in found}
    measured = {measure(f) for f in governing.values if f.unit} & {measure(f) for f in other.values if f.unit}
    counted = all(d.aspect in ("value", "rate") for state, d in found if state == "conflict")
    alike = not counted or measured or not mine or not theirs or score >= 0.8  # `The depot accepts 40 boats` and `A member can borrow 30 boats of the depot` count the same things, and still say something else.
    beyond = theirs | _conditioned(other, governing, inherited=bool(valued))
    if equal or governing.tag != other.tag and (valued or turned) and len(beyond & other.named) <= len(mine & governing.named):  # Words without a translation can be those that the other side has left over.
        beyond = set()
    weak = governing.tag == other.tag and not any(d.aspect in ("value", "rate", "unit", "currency", "date", "period", "code") for _, d in found) and len(other.named & governing.named) < 2  # One word in common and a denial.
    if score < SURE and kinds & {"conflict", "unclear"} and (weak or not _same_thing(governing, other, ())):
        kind = "similar"
    elif "conflict" in kinds:
        kind = "conflict" if score >= SURE and alike and not (valued and (hours or _day_apart(governing, other))) and not _bare(governing) and not _bare(other) and _same_thing(governing, other, beyond) and (equal or not _short_of(governing, other)) else "unclear"
    elif "unclear" in kinds:
        kind = "unclear"
    elif kinds & {"qualifier", "omitted", "added"}:
        kind = "qualifier"
    elif score < SURE or _bare(governing) or _bare(other) or theirs and not ((compared or _everything(governing) and any(aspect == "value" for aspect, _ in _more(other, governing))) and _same_thing(governing, other, ())):
        kind = "similar"
        found.append((kind, Difference("wording", ", ".join(sorted(mine)), ", ".join(sorted(theirs)))))
    else:  # An agreement has an answer for everything that the page says.
        theirs |= _conditioned(other, governing) - {"another"}  # `Within 30 days after the delivery` is not `within 30 days after the payment`.
        found = [("unclear", Difference(aspect, "", x)) for aspect, x in _more(other, governing) if not complement or aspect != "value"]
        if theirs and not found:
            found = [("unclear", Difference("wording", ", ".join(sorted(mine)), ", ".join(sorted(theirs))))]
        found = found or _turned(governing, other, ends)
        kind = "unclear" if found else "agrees"
        if not found and not complement and (left_out := _omitted(governing, other) + [("rate", f"every {x}") for x in paced[0]]):
            kind, found = "qualifier", [("qualifier", Difference(aspect, x, "")) for aspect, x in left_out]
    return Relation(kind, governing, other, tuple(d for _, d in found), score)


def _headed(governing: Passage, other: Passage) -> bool:
    """Whether equal words speak of something that only the headings name, and these name nothing in common, as `It costs 5 dollars` under `Sauna` and under `Pool`."""
    return bool(governing.context and other.context) and (other.refers or not other.named) and governing.around.isdisjoint(other.around)


def _letters(verb: str) -> str:
    """The letters that the forms of an Arabic verb with a long vowel keep, such as `أعد`, `أعيدوا` and `يعاد`. Nothing for any other verb, whose forms look alike anyway."""
    rest = re.sub(r"\A[\u064a\u062a\u0646](?=\w{2})|\u0648\u0627\Z", "", verb)
    return re.sub(r"[\u0627\u0648\u064a]", "", rest) if re.fullmatch(r"[\u0621-\u064a]{3,}", verb) and re.match(r"\u0627|\w[\u0627\u0648\u064a]", rest) else ""


def _same_start(one: str, other: str) -> int:
    return next((n for n, (a, b) in enumerate(zip(one, other)) if a != b), min(len(one), len(other)))


def _left(one: Passage, other: Passage) -> set[str]:
    """What a statement names or says and the other one does not. Values and places in an order are compared on their own."""
    placed = {w for word in language(one.tag).ordinals for w in concepts(word, one.tag)[0]}
    counted = {w for f in (*one.values, *other.values) for word in [f.unit or ("version" if f.kind == "version" else "")] if word for w in concepts(word, "en")[0]}  # `5 projects` beside `unlimited projects`.
    return {w for w in one.alone(other) if not w.startswith("unit:") and w not in placed} - one.light - counted


def _conditioned(one: Passage, other: Passage, *, inherited: bool = False) -> set[str]:
    """What the conditions of a statement name and the other one does not. `inherited` counts only those that hold a value, as in `before the trip and insurance costs 8 dollars`, and those of the sentence before it, as in `For a fasting test, adults eat nothing for 10 hours. For children, 6 hours are enough.`"""
    valued = [one.text[f.start:f.end] for f in one.values]
    words = {w for phrase in (*one.conditions, *one.exceptions) if not inherited or squash(phrase) not in squash(one.text) or one.tag == other.tag and any(v in phrase for v in valued) for w in concepts(unvalued(phrase, one.tag), one.tag)[0]}
    return {w for w in words - other.words.keys() - other.around - one.light if not any(w in concepts(x, other.tag)[0] for x in (*other.conditions, *other.exceptions))}


def _same_thing(governing: Passage, other: Passage, beyond: Iterable[str]) -> bool:
    """Whether both name the same thing, and the page nothing else. `We keep each of them for 35 days` names none, whatever its heading is about, and `the pharmacy across the street` is no part of the clinic."""
    if other.named & frozenset(beyond) or other.refers or other.form != "cell" and not other.named and not _days(other) and not any(f.unit and f.family.startswith("count:") for f in other.values):  # `You pay 25 dollars` for what?
        return False
    counted = [{f.family for f in p.values if f.unit and f.family.startswith("count:")} for p in (governing, other)]  # `One file can have up to 10,000 rows` names nothing but what it counts.
    return bool((other.named | other.around) & (governing.named | governing.around) or _days(other) & _days(governing) or len(counted[0] & counted[1]) > 1)


def _short_of(governing: Passage, other: Passage) -> bool:
    """`For children, 6 hours are enough` does not say for what, and the governing statement names more than one thing that it could mean. Words side by side, such as `swimming pool`, name one."""
    lacking = (governing.named & _left(governing, other)) - GENERAL - PRICED
    acts = {w for w in _left(governing, other) - lacking - GENERAL - PRICED if w not in governing.named}  # `It is enough to cancel 12 hours before` says for what.
    if other.form == "cell" or len(other.named & governing.named) >= 2 or len(lacking) + len(acts) < 2:
        return False
    told = [concepts(w, governing.tag)[0] & lacking for w in re.findall(r"[^\W\d_]+", governing.main)]
    return sum(bool(x) and not (at and told[at - 1]) for at, x in enumerate(told)) + len(lacking.difference(*told)) + len(acts) > 1


def _bare(passage: Passage) -> bool:
    """A heading, or a few words that say nothing about their subject. Nothing can agree with them."""
    if passage.form in ("heading", "title") or passage.form != "cell" and not ((passage.named - passage.light) & concepts(passage.text, passage.tag)[0] or passage.values or passage.amounts or _days(passage)):  # `Then delete it`.
        return True
    if passage.values or passage.amounts or passage.denied or rhythms(passage.text, passage.tag) or _days(passage) or passage.form != "cell" and passage.text.rstrip().endswith((".", "!", "؟")):
        return False
    if passage.form == "cell":
        return passage.context[-1:] == (passage.said,) or not passage.said
    pack = language(passage.tag)
    return not pack.nominal and not any(pack.has(pack.verbs, w) or re.fullmatch(pack.verb, w) for w in re.findall(r"[^\W\d_][\w'-]*", folded(passage.text)[0]))


# Editions and time ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Page:
    """What a page says about itself."""

    path: str
    document: str | None = None  # an ID that all editions share
    since: str | None = None
    edition: str = ""
    supersedes: str | None = None
    draft: bool = False


def endings(pages: Iterable[Page]) -> dict[str, str]:
    """When a later edition takes over from a page of the same source. An empty text means that it already has. Dates win over version numbers."""
    pages = [p for p in pages if not p.draft]
    result: dict[str, str] = {}

    def end(path: str, since: str | None) -> None:
        result[path] = min(result.get(path, since or ""), since or "")
    groups: dict[str, list[Page]] = defaultdict(list)
    for page in pages:
        if page.document:
            groups[page.document].append(page)
        if page.supersedes:
            for old in pages:
                if old is not page and page.supersedes in (old.document, old.path) and not (old.document == page.document and old.document):
                    end(old.path, page.since)
    for members in groups.values():
        rank = lambda p: (p.since or "", [int(n) for n in re.findall(r"\d+", p.edition)])  # noqa: E731
        order = sorted(members, key=lambda p: (*rank(p), p.path))
        for page, later in zip(order, order[1:]):
            if rank(page) != rank(later):
                end(page.path, later.since)
    return result


def _time(scope: Scope, moment: str) -> str:
    return max(moment, scope.effective_from or moment)


# Collections ---------------------------------------------------------------------------------------------------

def _settle(found: Sequence[Relation], other: Passage) -> Relation | None:
    """One answer from the candidates that are nearly equally close. Plans that differ make an unspecific statement unclear."""
    found = [x for x in found if not _bare(x.governing) or x.kind == "same"] or found  # A heading decides nothing as long as a sentence speaks of the same.
    if not found:
        return None
    top = max(x.score for x in found)
    near = [x for x in found if x.score >= top - MARGIN]
    good = [x for x in near if x.kind in ("same", "agrees")]
    bad = [x for x in near if x.kind == "conflict"]
    if good and bad:
        apart = [n for n in good[0].governing.scope.dims.keys() | bad[0].governing.scope.dims.keys()
                 if good[0].governing.scope.dims.get(n) != bad[0].governing.scope.dims.get(n) and n not in other.scope.dims]
        if apart:
            name = sorted(apart)[0]
            tell = lambda x: ", ".join(x.governing.scope.dims.get(name, ("any",)))  # noqa: E731
            return replace(good[0], kind="unclear", differences=(Difference("scope", f"holds for {name} {tell(good[0])}, not for {tell(bad[0])}", f"names no {name}"),))
    near = [x for x in near if x.kind != "similar" or x.score >= SURE]
    if not near:
        return None
    settled = [x for x in near if x.governing.scope.applies_to(other.scope).state == "yes"]
    pool = settled if settled and max(x.score for x in settled) >= top - MARGIN / 2 else near
    order = ("same", "agrees", "qualifier", "conflict", "unclear", "similar")
    return min(pool, key=lambda x: (x.kind != "same", *_misses(x.governing, other), -round(x.score / 0.03), x.kind == "unclear" and not _fits(x), order.index(x.kind), x.governing.at))  # A name would depend on the history of the workspace.


def _columns(one: Passage, other: Passage) -> bool:
    """Whether they are two cells of one table, such as the price of one visit and of ten visits. They say something else and disagree about nothing."""
    return one.form == other.form == "cell" and one.at[:2] == other.at[:2] and one.context[:-2] == other.context[:-2]


def _labelled(governing: Passage, other: Passage) -> tuple[int, int]:
    """How many numbers in the name of a row or a column, such as `Ten visits`, the page has, and how many it lacks."""
    told = [f for label in governing.context[-2:] for f in (*(f for _, f in counted(label, governing.tag)), *facts(label, governing.tag))] if governing.form == "cell" else ()
    known = _everything(other) if told else ()
    found = sum(any(_answered(f, x) for x in known) for f in told)
    return found, len(told) - found


def _misses(governing: Passage, other: Passage) -> tuple[int, int, float, int]:
    """How badly a governing statement fits the page: another day, another row or column, then how much of what the page names it leaves out. How many words it has does not count."""
    days, theirs = _days(governing), _days(other)
    found, lacking = _labelled(governing, other)
    return (0 if not theirs or days & theirs else 1 if not days else 2), -found, round(sum(other.words[w] for w in _left(other, governing)), 2), lacking


def _fits(relation: Relation) -> bool:
    """Whether the page states a value and this governing statement has it."""
    stated = [f for f in _everything(relation.other) if f.kind != "version"]
    known = _everything(relation.governing)
    return bool(stated) and all(any(_answered(f, x) for x in known) for f in stated) and not any(d.aspect in ("value", "rate", "polarity") and d.governing and d.other for d in relation.differences)


def _rival(best: Relation, found: Sequence[Relation], index: Index, around: Mapping[tuple[str, str], Sequence[Passage]]) -> tuple[Relation, Relation] | None:
    """Another governing statement about the same thing that says the opposite about the page, and how both of them differ. Then nobody may accuse the page or call it right, because the documents that decide have to agree first."""
    agreed = best.kind in ("same", "agrees") or _fits(best)
    if not best.other.values or not agreed and not any(d.aspect in ("value", "rate", "date", "currency") and d.governing and d.other for d in best.differences):
        return None
    for near in sorted(found, key=lambda x: (-x.score, x.governing.at)):
        if near.governing.id == best.governing.id or _columns(near.governing, best.governing) or _fits(near) == agreed or near.governing.scope.applies_to(best.governing.scope).state == "no":
            continue
        if not near.governing.named and best.other.named & best.governing.words.keys() - near.governing.words.keys():
            continue  # `Notes are kept for 5 days` names its thing with a word that says little, so it is no rule about the posters that the page and the other rule name.
        one, far = sorted((best.governing, near.governing), key=lambda p: p.at)
        clash = _disagree(one, far, round(index.score(one, far), 6), index.series)
        if clash is not None and any(d.aspect in ("value", "rate", "date", "currency") for d in clash.differences) and not any(_narrower(a, b, around) for a, b in ((one, far), (far, one))):
            return near, clash
    return None


def match(governing: Iterable[Passage], others: Iterable[Passage], moment: str, *, least: float = NEAR) -> Result:
    """Compare each statement with the governing statements that hold for it at that time."""
    result = Result()
    mine, theirs = [*governing], []
    for passage in others:
        if passage.state != "current":
            result.skipped[f"the page is {'an archive' if passage.state == 'archived' else 'a draft' if passage.state == 'draft' else passage.state}"] += 1
        elif passage.scope.effective_to and passage.scope.effective_to <= moment:
            result.skipped["the statement ended"] += 1
        else:
            theirs.append(passage)
    drafts = [p for p in mine if p.state == "draft"]
    result.skipped["the governing page is a draft"] += len(drafts)
    past = [p for p in mine if p.state == "archived" or p.scope.effective_to and p.scope.effective_to <= moment]
    known = {p.id for p in [*drafts, *past]}
    present = [p for p in mine if p.id not in known]
    now, before = Index(present, theirs), Index(past, theirs)
    result.index = now
    used: dict[str, list[Relation]] = defaultdict(list)
    around: dict[tuple[str, str], list[Passage]] = defaultdict(list)
    for passage in present:
        around[passage.at[:2]].append(passage)
    for other in each(theirs, "Comparing the documents with those that decide"):
        at = _time(other.scope, moment)
        current, later = [], []
        excluded = 0
        for score, passage in now.nearest(other, least=least):
            if passage.scope.applies_to(other.scope).state == "no":
                excluded += 1
                continue
            if (relation := relate(passage, other, score)).kind != "apart":
                (current if passage.scope.effective(at) else later if passage.scope.effective_from and passage.scope.effective_from > at else []).append(relation)
        best, soon = _settle(current, other), _settle(later, other)
        for known in (best, soon):
            if known is not None:
                used[known.governing.id].append(known)
        if best is not None and best.governing is not None and (rival := _rival(best, current, now, around)):
            rival, clash = rival
            if not any((x.governing.id, x.other.id) == (clash.governing.id, clash.other.id) for x in result.clashes):
                result.clashes.append(clash)
            best = replace(best, kind="unclear", also=rival.governing, differences=(Difference("scope", "two statements that decide disagree", ""), *best.differences, *rival.differences)[:6])
            if used[best.governing.id]:
                used[best.governing.id][-1] = best
            used[rival.governing.id].append(best)
        old = _settle([x for s, p in before.nearest(other, least=SURE) if p.scope.applies_to(other.scope).state != "no" and (x := relate(p, other, s)).kind != "apart"], other)
        if old is not None and old.kind in ("same", "agrees", "qualifier") and (best is None and soon is None or best is not None and best.kind == "conflict"):
            fresh = best or old
            since = fresh.governing.scope.effective_from if best else old.governing.scope.effective_to
            best = replace(fresh, kind="outdated", since=since, differences=(*fresh.differences, Difference("edition", old.governing.path, "repeats an earlier edition")), page=(old.governing.source, old.governing.path))
        elif soon is not None and (best is None or best.kind in ("same", "agrees", "qualifier") or best.kind == "unclear" and _fits(best)) and (soon.kind == "conflict" or best is None):
            best = replace(soon, kind="upcoming", also=best.governing if best else None, since=soon.governing.scope.effective_from,
                           differences=soon.differences or (Difference("start", soon.governing.scope.effective_from or "", "is stated as current"),))
        if best is None:
            result.unmatched.append(other)
            if excluded:
                result.skipped["only statements for another scope match"] += 1
            continue
        result.relations.append(best)
    _absent(result, present, used, theirs, moment)
    _steps(result, present, theirs, moment)
    rank = {k: n for n, k in enumerate((*REVIEW, "similar", "agrees", "same"))}
    result.relations.sort(key=lambda x: (rank[x.kind], *(p.at if (p := x.other or x.governing) else ())))
    result.skipped = Counter({k: v for k, v in result.skipped.items() if v})
    return result


def states(passage: Passage) -> bool:
    """Whether a statement gives a value, denies something, or says what somebody has to do or may do only. If nothing decides about it, somebody has to know."""
    return bool(passage.denied or passage.modality in ("must", "must_not", "should") or passage.quantifier == "only" or passage.exceptions or _everything(passage) or rhythms(passage.text, passage.tag))


def closest(index: Index, passages: Iterable[Passage]) -> dict[str, tuple[Passage, float]]:
    """The governing statement that comes nearest to one without a counterpart. Nobody knows whether both speak of the same thing, so this is no finding, and a person reads both.

    Between two languages few words are known. Then an equal value is a sign as well.
    """
    result, valued = {}, defaultdict(list)
    for rule in index.passages:
        for fact in _everything(rule):
            valued[fact.kind, str(fact.base)].append(rule)
    for passage in passages:
        found = {p.id: (s, p) for s, p in index.nearest(passage, least=0.0, every=True)}
        same = [p for key in {(f.kind, str(f.base)) for f in _everything(passage)} for p in valued.get(key, ())]
        for rule in same if len(same) <= CROWD else ():  # An amount that half of the rules have says nothing.
            if rule.tag != passage.tag or rule.id in found:
                score = found[rule.id][0] if rule.id in found else round(index.score(rule, passage), 6)
                found[rule.id] = (min(1.0, score + (SIGN if rule.tag == passage.tag else 1.5 * SIGN)), rule)
        kept = [(s, p) for s, p in found.values() if s >= CLOSE and not _bare(p)]
        if kept:
            score, rule = min(kept, key=lambda x: (-x[0], x[1].at))
            result[passage.id] = rule, round(score, 2)
    return result


def _absent(result: Result, present: Sequence[Passage], used: Mapping[str, Sequence[Relation]], theirs: Sequence[Passage], moment: str) -> None:
    """A governing statement without a counterpart is a gap if the statements around it have one. Otherwise its subject is not covered at all."""
    sections: dict[tuple, list[Passage]] = defaultdict(list)
    for passage in present:
        if passage.scope.effective(moment):
            sections[passage.section].append(passage)
    for members in sections.values():
        if all(p.order for p in members):
            continue  # Steps are compared as a sequence.
        pages = Counter((x.other.source, x.other.path) for p in members for x in used.get(p.id, ()) if x.other)
        for passage in members:
            if passage.id in used or passage.order:
                continue
            near = [page for page, n in pages.items() if n >= 2 or n * 2 >= len(members)]
            if near and len(passage.words) >= 2:
                source, path = min(near)
                result.relations.append(Relation("missing", passage, None, (Difference("statement", passage.text, f"not on {source}/{path}"),), page=(source, path)))
            else:
                result.uncovered.append(passage)


def _procedures(passages: Iterable[Passage]) -> list[list[Passage]]:
    """Numbered steps that belong to one list."""
    steps = sorted((p for p in passages if p.order), key=lambda p: (p.source, p.path, p.place))
    result: list[list[Passage]] = []
    for _, group in groupby(steps, key=lambda p: p.section):
        for step in group:
            if result and result[-1][-1].section == step.section and step.order >= result[-1][-1].order:
                result[-1].append(step)
            else:
                result.append([step])
    return [x for x in result if len({p.order for p in x}) > 1]


def _displaced(numbers: Sequence[int]) -> list[int]:
    """Positions that have to move so that the rest is in order. As few as possible, and rather later ones."""
    best: list[tuple[int, ...]] = []
    for position, number in enumerate(numbers):
        before = [b for b in best if numbers[b[-1]] <= number]
        best.append((*max(before, key=lambda b: (len(b), [-x for x in b]), default=()), position))
    kept = max(best, key=lambda b: (len(b), [-x for x in b]), default=())
    return [p for p in range(len(numbers)) if p not in kept]


def _steps(result: Result, present: Sequence[Passage], theirs: Sequence[Passage], moment: str) -> None:
    """Missing, additional and swapped steps of the procedure that shares most steps."""
    own = [g for g in _procedures(present) if g[0].scope.effective(moment)]
    if not own:
        return
    index = Index([p for g in own for p in g], theirs)
    group_of = {p.id: n for n, g in enumerate(own) for p in g}
    matched: set[int] = set()
    for steps in _procedures(theirs):
        pairs: dict[int, dict[str, tuple[float, Passage]]] = defaultdict(dict)
        for step in steps:
            for score, passage in index.nearest(step, least=SAME_STEP, limit=20):
                if passage.scope.applies_to(step.scope).state != "no":
                    known = pairs[group_of[passage.id]].get(step.id)
                    if known is None or known[0] < score:
                        pairs[group_of[passage.id]][step.id] = (score, passage)
        ranked = sorted(pairs, key=lambda n: (-len({p.id for _, p in pairs[n].values()}), -sum(s for s, _ in pairs[n].values()), n))
        if not ranked:
            continue
        number, found = ranked[0], pairs[ranked[0]]
        governing = own[number]
        shared = {p.id for _, p in found.values()}
        if len(shared) < 2 or len(shared) * 2 < min(len(governing), len(steps)):
            continue
        matched.add(number)
        place = f"{steps[0].source}/{steps[0].path}"
        for step in governing:
            if step.id not in shared:
                result.relations.append(Relation("missing", step, None, (Difference("step", f"step {step.order}: {step.text}", f"not in the steps on {place}"),), page=(steps[0].source, steps[0].path)))
        for step in steps:
            if step.id not in found:
                result.relations = [x for x in result.relations if x.other is not step or x.kind != "similar"]
                result.relations.append(Relation("extra", governing[0], step, (Difference("step", "", f"step {step.order}: {step.text}"),)))
        orders = [(found[s.id][1].order, s) for s in steps if s.id in found]
        for position in _displaced([n for n, _ in orders]):
            number, step = orders[position]
            result.relations = [x for x in result.relations if x.other is not step or x.kind not in ("same", "agrees", "similar")]
            after = orders[position - 1][0] if position else None
            result.relations.append(Relation("order", found[step.id][1], step, (Difference(
                "step", f"step {number}", f"step {step.order}" + (f", after governing step {after}" if after else "")),)))
    done = {id(p) for n in matched for p in own[n]}
    result.uncovered += [p for g in own for p in g if id(p) not in done]
    result.unmatched = [p for p in result.unmatched if not any(x.other is p for x in result.relations)]


# Within one collection -------------------------------------------------------------------------------------------

def _narrower(general: Passage, special: Passage, beside: Mapping[tuple[str, str], Sequence[Passage]]) -> bool:
    """`Customers have 30 days` and, in the same section, `business customers have 14 days`. The second one is the exception to the first one. Everything that leaves a doubt is no such pair."""
    if general.section != special.section or general.tag != special.tag or general.quantifier or special.quantifier not in (None, "all") and not (special.quantifier == "only" and bounded(special.text, special.tag)):  # `All customers have 30 days` leaves no exception.
        return False
    mine, theirs = groups(general.text, general.tag), groups(special.text, special.tag)
    if len(mine) != 1 or len(theirs) != 1 or mine[0].kind or mine[0].people != theirs[0].people or (kind := theirs[0].kind) is None or theirs[0].joined:
        return False
    if general.alone(special) or special.alone(general) != {kind.name}:
        return False
    if any(mentions(label, general.tag, kind) for label in general.context):  # Then both sentences speak about it.
        return False
    if any(mentions(label, tag, kind) for label in (general.path, *(v for p in (general, special) for values in p.scope.dims.values() for v in values)) for tag in ("en", "ar")):
        return False
    return not any(limits(p.text, p.tag, kind, f"{general.text} {special.text}") for p in beside.get(general.at[:2], ()) if p.id not in (general.id, special.id))


def _excepted(general: Passage, other: Passage, index: Index, around: Mapping[tuple[str, str], Sequence[Passage]]) -> bool:
    """The general rule of one document or language and the rule for a narrower group in another one, if the first document has the same rule for this group beside the general one."""
    named = groups(other.text, other.tag)
    if len(named) != 1 or named[0].kind is None or named[0].joined:
        return False
    beside = [p for p in index.passages if p.section == general.section and p.id not in (general.id, other.id) and [g.kind for g in groups(p.text, p.tag)] == [named[0].kind]]
    return any(relate(p, other, index.score(p, other)).kind in ("same", "agrees") and _narrower(general, p, around) for p in beside)


_ONCE = {"en": re.compile(r"\b(?:was|were|had|used to)\b"), "ar": re.compile(r"(?<!\w)[وف]?كانت?(?!\w)")}
_WHICH = {"en": re.compile(r"\b(?:that|which|who|whoever|whatever)(?: [\w'-]+){0,2}? (?:was|were|had)\b"), "ar": re.compile(r"(?<!\w)(?:الذي|التي|الذين)(?: \w+)? كانت?(?!\w)")}  # `A booking that was not paid is kept` tells no history.


def _past(passage: Passage) -> bool:
    short = passage.tag.casefold().partition("-")[0]
    return short in _ONCE and _ONCE[short].search(_WHICH[short].sub(" ", folded(passage.main)[0])) is not None


def _around(passage: Passage, names: Iterable[str]) -> list[str]:
    """The words of a sentence in their order, without its values and these names."""
    names = frozenset(names)
    return [w for w in re.findall(r"[^\W\d_]+", folded(unvalued(passage.text, passage.tag))[0]) if concepts(w, passage.tag)[0].isdisjoint(names)]


def _likely(index: Index, one: Passage, other: Passage) -> float:
    """How alike two sentences are that stand on pages about the same thing, or zero if they measure nothing in common and share few words."""
    if one.values and other.values and not one.denied and not other.denied and set(one.measures).isdisjoint(other.measures):
        return 0.0
    score = round(index.score(one, other), 6)
    return score if score >= NEAR or len(one.values) == len(other.values) > 1 and one.measures == other.measures else 0.0


def _disagree(first: Passage, second: Passage, score: float, series: Series) -> Relation | None:
    """Two statements of equal standing that cannot both be right. Fewer words in common need more signs that both measure the same thing, and what each of them names alone is told."""
    if _bare(first) or _bare(second) or _past(first) != _past(second):  # What was so once can differ from what is so now.
        return None
    if first.at[:2] == second.at[:2] and (first.text.startswith(second.text) or second.text.startswith(first.text)):
        return None  # What introduces a list, and its first item.
    if first.values and second.values and (days := _days(first)) and (others := _days(second)) and days.isdisjoint(others):
        return None  # The hours of Saturday and those of the week.
    if first.values and second.values and (_day_apart(first, second) or _day_apart(second, first)):
        return None  # What holds on Sunday is an exception to what holds.
    paces = [{x.pace for x in rhythms(p.text, p.tag) if x.stated is None} for p in (first, second)]
    if first.values and second.values and all(paces) and not paces[0] & paces[1]:
        return None  # The prices of a weekly and of a yearly ticket.
    relation, sure = relate(first, second, max(score, SURE), equal=True), True
    if relation.kind != "conflict":
        relation, sure = relate(first, second, 0.8, equal=True), False  # `60 spaces behind the building` and `45 spaces behind the clinic`: only a question.
    if relation.kind != "conflict":
        return None
    relation = replace(relation, score=score)
    mine, theirs = (((_left(a, b) & a.named) | _conditioned(a, b)) - GENERAL - (_kind_of_row(b, a) if b.form == "cell" else set()) for a, b in ((first, second), (second, first)))
    named = [a.named - b.words.keys() - GENERAL - a.light for a, b in ((first, second), (second, first))]  # Without the headings, which can name all the districts.
    mixed = (first.form == "cell") != (second.form == "cell")
    if sure and score >= 0.75 and not (first.alone(second) and second.alone(first) or all(named)) and not (mixed and (mine or theirs)):
        return relation
    if first.form == "cell" or second.form == "cell" or first.refers or second.refers or not {d.aspect for d in relation.differences} <= {"value", "rate", "currency", "date", "period", "condition"}:
        return None
    if [g.kind for g in groups(first.text, first.tag)] != [g.kind for g in groups(second.text, second.tag)]:
        return None
    if sure and score >= SURE and not (mine and theirs or all(named)) and not (_left(first, second) and _left(second, first)):  # `Files are kept for 30 days` and `most files are ready within a minute`.
        return relation
    if first.proper & named[0] and second.proper & named[1]:
        return None  # The fares of two districts.
    if series.differ(*named) or all(named) and _around(first, named[0]) == _around(second, named[1]):
        return None  # The same words around another name: `on coaches 2 suitcases are free` and `on ferries 3 suitcases are free`.
    told = replace(relation, differences=(*relation.differences, Difference("wording", ", ".join(sorted(mine)), ", ".join(sorted(theirs))))) if mine or theirs else relation
    if (first.named & second.named) - GENERAL and first.measures == second.measures and len(first.values) == len(second.values) > 1 and any(_answered(a, b) for a, b in zip(first.values, second.values)):
        return told  # `Opens at 8:15 and closes at 17:15` and `is there from 10:15 to 17:15`.
    if score < NEAR:
        return None
    units = [{f.unit for f in p.values if f.family.startswith("count:") and f.unit} for p in (first, second)]
    nouns = [{name for f in p.values if (name := _counts(p, f))} or {name for name in p.amounts} for p in (first, second)]
    if not (units[0] & units[1] or all(nouns) and nouns[0] <= second.words.keys() and nouns[1] <= first.words.keys()) or max(len(mine), len(theirs)) > 3 or (mine or theirs) and len((first.named & second.named) - GENERAL) < 2:
        return None
    return told


def peers(passages: Iterable[Passage], moment: str, beside: Iterable[Passage] = ()) -> list[Relation]:
    """Statements of equal standing that contradict each other. The earlier place is named first. `beside` are further sentences of their pages, which can say whom a page means."""
    passages = [*passages]
    around = defaultdict(list)  # by page
    for passage in (*passages, *beside):
        around[passage.at[:2]].append(passage)
    current = [p for p in passages if p.state == "current" and p.scope.effective(moment)]
    index, frames, result, seen = Index(current), Frames(current), [], set()
    for passage in each(index.passages, "Comparing the documents with each other"):
        spread = frames.spread(passage)  # The same sentence stands on the page of every station. Only the other pages of this station can say something else about it.
        for score, near in [(s, p) for p in frames.beside(passage) if (p.at > passage.at or not frames.spread(p)) and (s := _likely(index, passage, p)) and not index.series.apart(passage, p)] if spread else index.nearest(passage):
            if not spread and frames.apart(passage, near):
                continue
            pair = tuple(sorted((passage.id, near.id)))
            if pair in seen or _columns(passage, near):
                continue
            seen.add(pair)
            first, second = sorted((passage, near), key=lambda p: p.at)
            if first.scope.applies_to(second.scope).state == "no" or second.scope.applies_to(first.scope).state == "no":
                continue
            relation = _disagree(first, second, score, index.series)
            if relation is None:
                continue
            if not any(_narrower(a, b, around) or _excepted(a, b, index, around) for a, b in ((first, second), (second, first))):
                result.append(relation)
    return result


def duplicates(passages: Iterable[Passage], *, least: int = 4) -> list[tuple[Passage, ...]]:
    """The same sentence at several places of the current pages, longest list first."""
    groups: dict[tuple[str, str], list[Passage]] = defaultdict(list)
    for passage in passages:
        if passage.state == "current" and passage.form != "cell" and len(passage.wording.split()) >= least:
            groups[passage.tag, passage.wording].append(passage)
    found = [tuple(sorted(g, key=lambda p: p.at)) for g in groups.values() if len(g) > 1]
    return sorted(found, key=lambda g: (-len(g), g[0].source, g[0].path, g[0].place))
