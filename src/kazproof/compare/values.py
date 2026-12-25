"""Decide whether one observed value agrees with a structured statement. Doubt is a result of its own."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
import re
from typing import Any, Literal

from ..domain.records import Part, Predicate
from ..extract.languages import key as folded
from ..extract.languages import language as pack_for
from ..extract.quantities import PRICE, UNITS, Fact, convert, facts, unit_name
from ..extract.text import squash

VERSION = "6"
_ORDER = {"eq": lambda a, b: a == b, "ne": lambda a, b: a != b, "lt": lambda a, b: a < b, "le": lambda a, b: a <= b,
          "gt": lambda a, b: a > b, "ge": lambda a, b: a >= b}
_SIGN = {"eq": "", "ne": "not ", "lt": "less than ", "le": "at most ", "gt": "more than ", "ge": "at least ", "approx": "about "}
_BOOLEAN = {"true": True, "yes": True, "on": True, "1": True, "enabled": True, "false": False, "no": False, "off": False, "0": False, "disabled": False}


@dataclass(frozen=True)
class Judgment:
    state: Literal["agrees", "disagrees", "unknown"]
    reason: str
    complete: bool = False  # conditions and exceptions were compared too
    parts: tuple[Part, ...] = ()  # differences that count one by one


_SAME = {"percent", "ratio", "number", "celsius", "fahrenheit", "lb", "oz"}
_MANY = {"copy": "copies", "foot": "feet", "inch": "inches"}
_BOUND = {"le": ("max", "maximum", "limit", "limits", "cap", "quota", "quotas"), "ge": ("min", "minimum")}
_LIMIT = {"maximum": "le", "minimum": "ge"}
_SHOWN = {"workday": "business day", "workhour": "working hour"}
_PRICED = {"0": "free of charge", "0.5": "half the price", "1": "the full price"}
_SIGNED = {"celsius": "°C", "fahrenheit": "°F"}


def show(value: Any, unit: str | None = None) -> str:
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, str):
        text = f"“{value[:120]}”"
    elif isinstance(value, (list, tuple)):
        text = ", ".join(show(v) for v in value[:8]) + (f" and {len(value) - 8} more" if len(value) > 8 else "")
    else:
        text = "nothing" if value is None else str(value)
    if not unit:
        return text
    if unit == PRICE:
        return _PRICED.get(text, f"{text} of the price")
    if unit in _SIGNED:
        return f"{text} {_SIGNED[unit]}"
    if unit in _SHOWN:
        return f"{text} {_SHOWN[unit]}" + ("" if text in ("1", "-1") else "s")
    counts = unit.islower() and unit not in _SAME and unit_name(unit, "en") == unit
    return f"{text} {_MANY.get(unit, unit + 's')}" if counts and text not in ("1", "-1") else f"{text} {unit}"


def as_number(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, Decimal)):
        return Decimal(value)
    if isinstance(value, str) and re.fullmatch(r"\s*[-+]?\d+(\.\d+)?\s*", value):
        return Decimal(value.strip())
    return None


def _words(name: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", name)]


def key_unit(name: str | None) -> str | None:
    """A unit that a setting carries in its own name, such as `retention_hours` or `maxSizeMb`."""
    if not name:
        return None
    words = _words(re.split(r"[.\]]", name)[-1] or name)
    if "per" in words:  # `requests_per_minute` counts requests.
        words = words[:words.index("per")]
    return unit_name(words[-1]) if words and len(words[-1]) > 1 else None


def key_bound(name: str | None) -> str:
    """The comparison that a setting carries in its own name, such as `max_rows`. A trailing `min` counts minutes."""
    words = _words(name or "")
    sides = {side for word in (words[:-1] if words and words[-1] == "min" else words) for side, names in _BOUND.items() if word in names}
    return sides.pop() if len(sides) == 1 else "eq"


def _settle(state: bool, claimed: str, observed: str) -> Judgment:
    return Judgment("agrees" if state else "disagrees", f"stated {claimed}, observed {observed}")


def _compare(predicate: Predicate, claimed: Decimal, fact: Fact, note: str = "") -> Judgment:
    """A plain value is tested against the statement. A stated bound is compared with the same bound."""
    value = convert(Decimal(fact.value), fact.unit, predicate.unit) if fact.unit and predicate.unit else Decimal(fact.value)
    stated = _SIGN[predicate.operator] + show(claimed, predicate.unit)
    seen = _SIGN[fact.operator] + show(fact.value, fact.unit) + note
    if value is None:  # Two currencies differ for certain. A month and 30 days may or may not.
        money = Fact("number", claimed, predicate.unit, 0, 0).family == fact.family == "money"
        return Judgment("disagrees" if money else "unknown", f"stated {stated}, observed {seen}, a unit without an exact conversion")
    if fact.ambiguous:
        return Judgment("unknown", f"the notation of {seen} is ambiguous")
    if fact.high is not None:
        return Judgment("unknown", f"the evidence states a range from {fact.value} to {fact.high}")
    if fact.operator != "eq":
        if fact.operator == predicate.operator:
            return _settle(value == claimed, stated, seen)
        return Judgment("unknown", f"stated {stated}, the evidence states {seen}")
    return _settle(_ORDER[predicate.operator](value, claimed), stated, seen)


def _numeric(predicate: Predicate, claimed: Decimal, observed: Any, *, prose: bool, language: str, unit: str | None, bound: str) -> Judgment:
    plain = as_number(observed)
    if plain is not None and not (prose and isinstance(observed, str) and predicate.unit):
        note = ""
        if predicate.unit and unit is None:
            note = f" (taken as {predicate.unit})"
        fact = Fact("number", plain, unit if predicate.unit else None, 0, 0)
        # `At most 5000` is wrong for a maximum of 4000. As a plain value 4000 would satisfy it.
        return _compare(predicate, claimed, fact if predicate.operator in ("eq", "ne") else replace(fact, operator=bound), note)
    if not isinstance(observed, str):
        return Judgment("unknown", f"{show(observed)} is not a number")
    found = [f for f in facts(observed, language) if f.kind == "number"]
    if predicate.unit:
        same = [f for f in found if convert(Decimal(1), f.unit, predicate.unit) is not None]
        family = Fact("number", Decimal(1), predicate.unit, 0, 0).family
        found = same or [f for f in found if f.family == family]
    distinct = {(f.value, f.unit, f.operator, f.high) for f in found}
    if not distinct:
        return Judgment("unknown", f"the evidence states no value in {predicate.unit}" if predicate.unit else "the evidence states no number")
    if len(distinct) > 1:
        return Judgment("unknown", "the evidence states several values: " + ", ".join(show(f.value, f.unit) for f in found[:5]))
    return _compare(predicate, claimed, found[0])


def _text(predicate: Predicate, observed: Any, *, prose: bool) -> Judgment:
    claimed = squash(predicate.value)
    if not isinstance(observed, str):
        return Judgment("unknown", f"{show(observed)} is not text")
    seen = squash(observed)
    if prose:
        if folded(claimed) in folded(seen):
            return Judgment("agrees", f"the evidence states {show(claimed)}")
        return Judgment("unknown", f"the evidence does not state {show(claimed)}")
    if seen != claimed and seen.casefold() == claimed.casefold():
        return Judgment("unknown", f"{show(claimed)} and {show(seen)} differ only in letter case")
    return _settle((seen == claimed) is (predicate.operator == "eq"), show(claimed), show(seen))


def judge_run(predicate: Predicate | None, facts_: Mapping[str, Any]) -> Judgment:
    """A recorded run supports a statement only with its outcome, date and revision. A person said which run tests which statement."""
    outcome = facts_["outcome"]
    lacking = [n for n in ("performed_at", "revision") if not facts_.get(n)]
    if outcome in ("skipped", "error"):
        return Judgment("unknown", f"the recorded run {facts_['name']} was {outcome}")
    if lacking:
        return Judgment("unknown", f"the recorded run does not state its {' and '.join(lacking).replace('performed_at', 'date')}")
    claimed = as_number(predicate.value) if predicate is not None else None
    if claimed is not None and predicate.operator in _ORDER:
        value = as_number(facts_.get("value"))
        if value is None and outcome == "failed":
            return Judgment("disagrees", f"the recorded run {facts_['name']} failed at revision {facts_['revision']}")
        if value is None:
            return Judgment("unknown", "the recorded run has no value")
        if predicate.unit == "percent" and not facts_.get("population"):
            return Judgment("unknown", "a share needs the population it was measured on")
        return _compare(predicate, claimed, Fact("number", value, unit_name(str(facts_.get("unit") or "")) or facts_.get("unit"), 0, 0),
                        f" at revision {facts_['revision']}")
    if outcome == "measured" and (predicate is None or predicate.value != outcome):
        return Judgment("unknown", f"the recorded run {facts_['name']} measured something, the statement names no value")
    if predicate is None:
        return Judgment("agrees" if outcome == "passed" else "disagrees", f"the recorded run {facts_['name']} {outcome} at revision {facts_['revision']}")
    wanted = predicate.value if isinstance(predicate.value, str) else "passed"
    return _settle(outcome == wanted, wanted, outcome)


def open_bound(predicate: Predicate | None, name: str | None) -> bool:
    """Whether a statement gives a bound and the name of the setting does not say that it holds one."""
    return predicate is not None and predicate.operator in ("lt", "le", "gt", "ge") and key_bound(name) == "eq"


def denied_by_words(predicate: Predicate | None, text: str, language: str) -> str | None:
    """Why the value that a rule would check cannot be the one in the words of the statement. A list can say 60 days for a sentence with 90 days, and evidence for one of them proves nothing about the other."""
    claimed = as_number(predicate.value) if predicate is not None and not isinstance(predicate.value, (bool, str)) else None
    if claimed is None or predicate.operator not in _ORDER:
        return None
    unit = unit_name(predicate.unit or "") or predicate.unit
    told = []
    for fact in facts(text, language):
        if fact.kind != "number":
            continue
        if unit is None:
            same = [fact.value, *([fact.high] if fact.high is not None else []), *(convert(fact.value, fact.unit, x) for x in UNITS if fact.unit in UNITS and UNITS[x][0] == UNITS[fact.unit][0])]
        else:
            same = [x for value in (fact.value, fact.high) if value is not None and (x := value if fact.unit == unit else convert(value, fact.unit, unit)) is not None]
        if claimed in same:
            return None
        if same:
            told.append(show(fact.value, fact.unit))
    return f"the statement says {' and '.join(dict.fromkeys(told))}, but the value that was given for it is {show(claimed, unit)}" if told else None


def judge(predicate: Predicate, observed: Any, *, form: str, name: str | None = None, limit: str | None = None, language: str = "en") -> Judgment:
    """`form` is the selector form, `name` its key and `limit` what a person said about the value. Prose never contradicts by silence."""
    prose = form in ("quote", "lines", "bytes", "heading", "element", "page")
    operator = predicate.operator
    if form == "receipt":
        return judge_run(predicate, observed)
    if operator in ("exists", "absent"):
        present = not observed if form == "absence" else predicate.value in observed if form == "inventory" else observed is not None
        state = present is (operator == "exists")
        return Judgment("agrees" if state else "disagrees", f"{predicate.subject} is {'present' if present else 'absent'}")
    if form in ("absence", "file"):
        return Judgment("unknown", f"a {form} selector cannot show a value")
    if form == "symbol" and isinstance(observed, Mapping) and observed.keys() <= {"signature", "expression"}:
        return Judgment("unknown", f"only running the code shows the value of {name}")
    if operator in ("in", "contains"):
        container, item = (predicate.value, observed) if operator == "in" else (observed, predicate.value)
        if isinstance(container, str) and isinstance(item, str):
            present = folded(squash(item)) in folded(squash(container))
            return Judgment("agrees", f"{show(item)} is stated") if present else Judgment("unknown" if prose else "disagrees", f"{show(item)} is not stated")
        if not isinstance(container, (list, tuple)):
            return Judgment("unknown", f"{show(container)} is not a list")
        return _settle(item in container, show(predicate.value), show(observed))
    if operator in ("matches", "states"):
        if not isinstance(observed, str) or not isinstance(predicate.value, str):
            return Judgment("unknown", "only text can be searched")
        body = squash(observed)[:20000]
        present = re.search(predicate.value, body) is not None if operator == "matches" else folded(squash(predicate.value)) in folded(body)
        return Judgment("agrees", "the evidence contains the stated text") if present else Judgment("unknown", "the evidence does not contain the stated text")
    if isinstance(predicate.value, bool):
        seen = observed
        if isinstance(observed, str):
            word = squash(observed).casefold()
            seen = _BOOLEAN.get(word, pack_for(language).booleans.get(folded(word), observed))
        elif isinstance(observed, (int, Decimal)) and not isinstance(observed, bool) and observed in (0, 1):
            seen = bool(observed)
        if not isinstance(seen, bool):
            return Judgment("unknown", f"{show(observed)} is not a yes or no value")
        return _settle((seen == predicate.value) is (operator == "eq"), show(predicate.value), show(seen))
    claimed = as_number(predicate.value) if not isinstance(predicate.value, str) or predicate.unit not in (None, "date", "clock", "version") else None
    if claimed is not None and operator in _ORDER:
        named = name if form in ("key", "symbol", "cell") else None
        return _numeric(predicate, claimed, observed, prose=prose, language=language, unit=key_unit(named), bound=_LIMIT[limit] if limit else key_bound(named))
    if isinstance(predicate.value, str) and predicate.unit in ("date", "clock", "version") and isinstance(observed, str):
        found = {f.value for f in facts(observed, language) if f.kind == predicate.unit and not f.ambiguous} if prose or predicate.unit == "clock" else {squash(observed)}
        if len(found) != 1:
            return Judgment("unknown", f"the evidence states {len(found)} usable values of type {predicate.unit}")
        value = found.pop()
        if predicate.unit == "version" and operator not in ("eq", "ne"):
            return Judgment("unknown", "versions are only compared for equality")
        return _settle(_ORDER[operator](value, predicate.value), show(predicate.value), show(value))
    if isinstance(predicate.value, str) and operator in ("eq", "ne"):
        return _text(predicate, observed, prose=prose)
    if predicate.value is None or isinstance(predicate.value, (list, tuple)):
        if prose:
            return Judgment("unknown", "prose cannot be compared with a list")
        same = list(observed) == list(predicate.value) if isinstance(observed, (list, tuple)) and predicate.value is not None else observed == predicate.value
        return _settle(same is (operator == "eq"), show(predicate.value), show(observed))
    return Judgment("unknown", f"{operator} is not defined for {show(predicate.value)}")
