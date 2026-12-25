"""Decide whether a sentence describes an option the way the program defines it.

The existence of the option proves nothing about the sentence. What no rule can settle stays with a person.
"""
from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from functools import lru_cache
import re
from typing import Any

from ..extract.languages import Language, folded, key, language
from ..extract.quantities import WORD, Fact, convert, facts, label_unit, unit_name
from ..extract.text import blanked, squash
from .matching import Passage, concepts
from .values import Judgment, key_unit, show

VERSION = "8"
_OPTION = re.compile(r"(?<![\w-])--?[A-Za-z][\w-]*")
_VARIABLE = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+")
_SETTING = re.compile(r"[a-z][\w-]*(?:\.[\w-]+)+")
_ASIDE = re.compile(r"\b(?:that|which|who|whose|where|when|while|if|unless|until|because|so)\b")
_PART = re.compile(r"[,;:.]\s+(?:but\b|and\b)?|\s+but\b")
_FORMAT = {key(w) for w in ("format", "value", "صيغة", "تنسيق")}  # `Default is csv format`
_STATED = re.compile(r"\w*(?:\s+(?:value|format|is|to|=|:|هي|هو|الي)|\s+(?:(?:of|for)(?: the(?: option)?)?|للخيار|لخيار)?\s*\0\s*)*\s+([\w./+-]*[\w])")  # `default value of --format is csv`
_FIXED = ("duration", "calendar", "data", "mass", "length", "ratio")
_NEXT_ONE = re.compile(r"\b(?:a|the|every|each|another|its|their) second (?!(?:and|or|of|to|is|are|was|at|in|on|for|until|before|after|than|with|when|if|by|from|between|since|per|as|has|have|can|may|must|long)\b)(?=[a-z])", re.I)


@lru_cache(maxsize=4096)
def _units(text: str, tag: str) -> tuple[str, ...]:
    """Every unit that a description names. `A second request` counts requests."""
    text = _NEXT_ONE.sub(" ", text) if tag == "en" else text
    found = [u for w in re.findall(WORD, text) if len(w) > 1 and (u := unit_name(w, tag)) and u not in ("time", "version", "copy")]
    return tuple(dict.fromkeys(found))


def unit_of(option: Mapping[str, Any]) -> str | None:
    """The unit of an option, from its name or the only measuring word of its description."""
    if option.get("takes") not in ("int", "float", "text", "unknown"):
        return None
    if unit := key_unit(option["name"].lstrip("-").replace("-", "_")):
        return unit
    named = _units(str(option.get("meaning", "")), "en")
    fixed = [u for u in named if Fact("number", Decimal(1), u, 0, 0).family in _FIXED]
    if len(fixed) == 1:
        return fixed[0]
    return named[0] if len(named) == 1 and option.get("takes") in ("int", "float") else None


class _Sentence:
    def __init__(self, passage: Passage, option: Mapping[str, Any]):
        self.passage, self.option = passage, option
        self.pack: Language = language(passage.tag)
        self.text = passage.text
        self.codes = [c for c in passage.codes if c in self.text]
        self.own = {option["name"], *option.get("names", ()), *option.get("off", ())}
        # Names never carry a value of the sentence. Their places stay visible for the patterns as one mark.
        plain = self.text
        row = plain.partition(" \u203a ")[0] if passage.form == "cell" and " \u203a " in plain else ""
        for code in sorted({*self.codes, *_OPTION.findall(plain), *_VARIABLE.findall(plain), *([row] if row else [])}, key=len, reverse=True):
            if not re.fullmatch(r"[-+]?[\d.,]+\s*[%\w]{0,3}", code):
                plain = blanked(plain, code, "\0" + " " * (len(code) - 1))
        self.plain = plain
        self.folded = folded(plain)[0]
        self.values = [f for f in facts(plain, passage.tag) if f.kind in ("number", "unlimited", "version")]

    def says(self, pattern: str) -> re.Match[str] | None:
        return re.search(pattern, self.folded)


def judge(passage: Passage, observed: Mapping[str, Any]) -> Judgment:
    if "among" in observed:  # The page does not say which command it means.
        results = [(o["command"], judge(passage, o)) for o in observed["among"]]
        states = {j.state for _, j in results}
        if len(states) == 1:
            return results[0][1]
        return Judgment("unknown", "it depends on the command: " + "; ".join(f"{name}: {j.reason}" for name, j in results[:4]))
    if observed.get("absent"):
        hint = f", it belongs to {', '.join(observed['elsewhere'][:3])}" if observed.get("elsewhere") else f", similar to {observed['similar']}" if observed.get("similar") else ""
        if passage.polarity == "negative" or re.search(language(passage.tag).measures.past, folded(passage.text)[0]):
            return Judgment("unknown", f"{observed['command']} has no option {observed['name']}{hint}, the text may say so")
        if (label := _elsewhere(passage, observed["command"])) is not None:
            return Judgment("unknown", f"{observed['command']} has no option {observed['name']}{hint}, but “{label}” can be about something else")
        return Judgment("disagrees", f"{observed['command']} has no option {observed['name']}{hint}")
    if "accepted" in observed:
        return _invocation(passage, observed)
    if "options" in observed:
        return _meaning(passage, observed, [])
    return _option(passage, observed)


def _elsewhere(passage: Passage, command: str) -> str | None:
    """A heading between the statement and the one that names the command, if it could change the subject."""
    names = {key(w) for w in command.split()}
    if names.intersection(key(w) for c in (*passage.codes, passage.text) for w in re.findall(r"[\w.-]*\w", c)):
        return None
    pack = language(passage.tag)
    plain = {pack.stem(w) for w in pack.usage.generic} | pack.usage.generic | pack.stop
    for label in reversed(passage.context):
        words = [w for w in re.findall(WORD, label)]
        if names.intersection(map(key, re.findall(r"[\w.-]*\w", label))):
            return None
        if any(key(w) not in plain and pack.stem(w) not in plain for w in words):
            return label
    return None


def _invocation(passage: Passage, observed: Mapping[str, Any]) -> Judgment:
    lacks = observed.get("lacks", ())
    if passage.form != "command" and lacks and len(lacks) == len(observed["problems"]):  # A sentence often names only the part that matters.
        return Judgment("unknown", f"the text shows a part of a command: {'; '.join(lacks)}")
    if observed["accepted"] is False:
        return Judgment("disagrees", "; ".join(observed["problems"]))
    if observed.get("open"):
        return Judgment("unknown", "; ".join(observed["open"]))
    if passage.form == "command":
        return Judgment("agrees", f"{observed['command']} accepts this command", complete=True)
    return Judgment("unknown", f"{observed['command']} accepts the command, what it does has to be read")


def _option(passage: Passage, option: Mapping[str, Any]) -> Judgment:
    said = _Sentence(passage, option)
    if (cell := _entry(said)) is not None:
        return cell
    found = [x for rule in (_unit, _default, _bounds, _choices, _required, _order, _together, _repeats, _names, _kind) for x in rule(said)]
    wrong = [reason for state, reason in found if state == "disagrees"]
    if wrong:
        return Judgment("disagrees", "; ".join(dict.fromkeys(wrong)))
    doubt = [reason for state, reason in found if state == "unknown"]
    good = [reason for state, reason in found if state == "agrees"]
    if option.get("effect") == "none found" and not (good and not _claims(said)):
        doubt.append(f"no effect of {option['name']} was found in the code")
    if doubt:
        return Judgment("unknown", "; ".join(dict.fromkeys(doubt)))
    meaning = _meaning(passage, option, good)
    if meaning.state == "agrees" and option.get("open"):
        return Judgment("unknown", f"{meaning.reason}; {'; '.join(option['open'])}") if not good else meaning
    return meaning


def _entry(said: _Sentence) -> Judgment | None:
    """A cell that says one thing with a fixed word, such as `Default: required`. The word is no value there."""
    row, sep, rest = said.text.rpartition(" \u203a ")
    head, colon, value = rest.partition(": ")
    if said.passage.form != "cell" or not sep or not colon or said.passage.polarity == "negative" and not value.strip():
        return None
    usage, option, name = said.pack.usage, said.option, said.option["name"]
    head, value = (folded(squash(x))[0].casefold().strip() for x in (head, value))
    about = "default" if re.search(usage.default, head) else usage.column.get(head)
    parts = [value] if value in usage.entry else re.split(r"\s*[,\u060c]\s*", value)
    words = [usage.entry.get(p) or ("repeats" if re.fullmatch(rf"(?:{usage.repeats})", p) else None) for p in parts]
    if None in words or about != "takes" and len(words) != 1:
        return None
    found = [_entered(option, about, w) for w in words]
    if None in found:
        return None
    for state in ("disagrees", "unknown", "agrees"):
        if reasons := [f"{name} {reason}" for s, reason in found if s == state]:
            return Judgment(state, "; ".join(reasons), complete=state == "agrees")
    return None


def _entered(option: Mapping[str, Any], about: str, word: str) -> tuple[str, str] | None:
    """What the program says to a fixed word in a column, or nothing if the word means something else there."""
    takes, required, unsure = option.get("takes"), option.get("required", False), bool(option.get("open"))
    rows, choices = _defaults(option), option.get("choices")
    if about == "default" and word == "required":
        return ("agrees", "is required") if required else ("unknown", "is optional for the parser, the code behind it is not known completely") if unsure else ("disagrees", "is optional")
    if about == "default" and word in ("none", "unset") and takes != "flag":
        if any(str(row["value"]).casefold() in ("none", "") for row in rows):
            return None
        if rows or unsure:
            return ("disagrees", f"has the default {_told(option, rows)}") if rows else ("unknown", "has a default that is only known when it runs")
        if required:
            return "agrees", "is required and has no default"
        if word == "none" and option.get("effect") == "unknown":
            return "unknown", "is not set by the command line, what the program does then is only known when it runs"
        return "agrees", "has no default"
    if about == "allowed":
        limits = [f"{side} {show(option[k])}" for k, side in (("least", "at least"), ("most", "at most")) if option.get(k) is not None]
        if word == "none":
            return ("agrees", "takes no value") if takes == "flag" else None
        if word != "any" or takes == "flag":
            return None
        if choices is not None or limits:
            return "disagrees", f"accepts only {', '.join(map(str, choices)) if choices is not None else ' and '.join(limits)}"
        return ("unknown", "has limits that are only known when it runs") if unsure else ("agrees", "accepts any value for the parser")
    if about != "takes" or word in ("required", "any"):
        return None
    if word == "repeats":
        return ("agrees", "can be repeated") if option.get("repeatable") else ("disagrees", "cannot be repeated, only the last one counts")
    if takes == "flag" or word in ("flag", "none"):
        if takes in ("unknown", None) or word == "none" and takes != "flag":
            return None
        return ("agrees", "takes no value") if word in ("flag", "none") and takes == "flag" else ("disagrees", "takes no value" if takes == "flag" else "takes a value")
    known = {"int": ("int", "number"), "float": ("number",), "text": ("text",), "path": ("path", "text")}
    told = {"int": "takes a whole number", "float": "takes a number, also with a fraction", "text": "takes text for the parser", "path": "takes a path"}
    if takes not in known:
        return None
    return ("agrees" if word in known[takes] else "unknown" if takes == "text" else "disagrees"), told[takes]


# What a sentence can state about an option ----------------------------------------------------------------------

def _unit(said: _Sentence) -> list[tuple[str, str]]:
    """`number of hours` for an option that counts days is wrong, whatever its name is."""
    wanted = unit_of(said.option)
    if wanted is None:
        return []
    named = []
    for match in re.finditer(said.pack.usage.counted, said.folded):
        unit = unit_name(match["unit"], said.passage.tag)
        if unit and unit not in ("time", "version", "copy"):
            named.append(unit)
    if not named:
        return []
    if wanted in named:
        return [("agrees", f"{said.option['name']} counts in {wanted}s")]
    left, right = (Fact("number", Decimal(1), u, 0, 0).family for u in (wanted, named[0]))
    if left in _FIXED or right in _FIXED:
        return [("disagrees", f"{said.option['name']} counts in {wanted}s, not in {named[0]}s")]
    return [("unknown", f"{said.option['name']} counts {wanted}s, the text says {named[0]}s")]


def _mentions(said: _Sentence) -> list[tuple[int, str, Any]]:
    """Places where the text or its headings name a value on which the default depends."""
    tests = [t for row in said.option.get("default", ()) for t in row.get("if", ()) if t]
    found = []
    for name, operator, value in {(t[0], t[1], str(t[2])) for t in tests if t[1] in ("eq", "ne") and isinstance(t[2], str)}:
        others = said.option.get("related", {}).get(name, ())
        for item in dict.fromkeys((value, *map(str, others))):
            for match in re.finditer(rf"(?<![\w-]){re.escape(item)}(?![\w-])", said.text, re.I):
                found.append((match.start(), name, item))
    if not found:
        for label in reversed(said.passage.context):
            for name, value in {(t[0], str(t[2])) for t in tests if t[1] in ("eq", "ne")}:
                for item in dict.fromkeys((value, *map(str, said.option.get("related", {}).get(name, ())))):
                    if re.search(rf"(?<![\w-]){re.escape(item)}(?![\w-])", label, re.I):
                        found.append((-1, name, item))
            if found:
                break
    return sorted(set(found))


def _holds(test: Any, given: Mapping[str, str]) -> bool | None:
    if not test or test[0] not in given or test[1] not in ("eq", "ne"):
        return None
    return (given[test[0]].casefold() == str(test[2]).casefold()) is (test[1] == "eq")


def _applicable(rows: list[Mapping[str, Any]], given: Mapping[str, str]) -> list[Mapping[str, Any]]:
    """Defaults that remain possible under the conditions the text names."""
    result = []
    for row in rows:
        states = [_holds(t, given) for t in row.get("if", ())]
        if False in states:
            continue
        result.append(row)
        if all(states):  # True for every condition, or without one.
            break
    return result


def _same(option: Mapping[str, Any], stated: Any, unit: str | None, row: Mapping[str, Any]) -> bool | None:
    actual = row["value"]
    if isinstance(stated, bool) or isinstance(actual, bool):
        return stated is actual if isinstance(stated, bool) and isinstance(actual, bool) else None
    if isinstance(stated, Decimal):
        if not isinstance(actual, (int, Decimal)):
            try:
                actual = Decimal(str(actual))
            except ArithmeticError:
                return False if isinstance(actual, str) else None
        own = unit_of(option)
        if unit and own and unit != own:
            turned = convert(stated, unit, own)
            if turned is None:
                return False if Fact("number", stated, unit, 0, 0).family in _FIXED and Fact("number", stated, own, 0, 0).family in _FIXED else None
            stated = turned
        return stated == actual
    if isinstance(actual, (list, tuple)):
        return [str(a) for a in actual] == [stated]
    return str(actual).casefold() == str(stated).casefold()


def _stated_defaults(said: _Sentence) -> list[tuple[int, Any, str | None]]:
    """Values of the sentence that can only be a default."""
    usage = said.pack.usage
    limits = ("eq", "le") if said.says(usage.omitted) else ("eq",)  # `Without it, at most 1000 rows are written.`
    result: list[tuple[int, Any, str | None]] = [(f.start, f.value, f.unit) for f in said.values if f.kind == "number" and f.operator in limits and f.high is None]
    if result:
        return result
    for code in said.codes:
        at = said.text.find(code)
        if code in said.own or code.startswith("-") or _VARIABLE.fullmatch(code) or code in said.option.get("order", ()):
            continue
        if any(code == item for _, _, item in _mentions(said)):
            continue
        result.append((at, said.pack.booleans.get(key(code), code) if said.option.get("takes") == "flag" else code, None))
    if result:
        return result
    marker = said.says(usage.default)
    if said.option.get("takes") == "flag":
        for match in re.finditer(WORD, said.folded):
            state = said.pack.word(said.pack.booleans, match[0])
            if isinstance(state, bool):
                return [(match.start(), state, None)]
        does = _words(str(said.option.get("meaning", "")), "en")  # `Night trips are included by default.`
        if marker and does and does <= _words(said.plain, said.passage.tag) and not said.says(usage.omitted):
            return [(marker.start(), said.passage.polarity != "negative", None)]
    if marker and (word := _STATED.match(said.folded, marker.end())):
        at = folded(said.plain)[1]
        value = said.plain[at[word.start(1)]:at[word.end(1)]]
        choices = {str(c).casefold(): str(c) for c in said.option.get("choices", ())}
        if word[1].casefold() in choices:
            return [(word.start(1), choices[word[1].casefold()], None)]
        rest = re.match(rf"\s+({WORD})", said.folded[word.end():])
        ends = rest is None or key(rest[1]) in _FORMAT or re.match(said.pack.conditions, said.folded[word.end():].lstrip()) is not None
        if choices and said.option.get("takes") == "text" and ends:  # `Default is taken from the profile` names no value.
            return [(word.start(1), value, None)]
    return []


def _default(said: _Sentence) -> list[tuple[str, str]]:
    usage, option = said.pack.usage, said.option
    marker = said.says(usage.default) or said.says(usage.omitted)
    if not marker:
        return []
    rows, name = _defaults(option), option["name"]
    order = option.get("order", ())
    referred = [c for c in said.codes if (_VARIABLE.fullmatch(c) or _SETTING.fullmatch(c) or c in order) and c not in said.own]
    stated = _stated_defaults(said)
    if not stated:
        if referred:
            absent = [c for c in referred if c not in order]
            return [("unknown", f"{name} does not read {', '.join(absent)}")] if absent else [("agrees", f"{name} falls back to {', '.join(referred)}")]
        if option.get("required") and said.says(usage.default):
            return [("disagrees", f"{name} is required and has no default")]
        return [("unknown", f"the default of {name} is {_told(option, rows)}, the text states none that can be compared")] if said.says(usage.default) else []
    if not rows:
        if option.get("open") or option.get("effect") == "unknown":
            return [("unknown", f"the default of {name} is only known when it runs")]
        if option.get("required"):
            return [("disagrees", f"{name} is required and has no default")]
        return [("unknown", f"no default of {name} was found in the code")]
    result, places = [], _mentions(said)
    for index, (at, value, unit) in enumerate(stated):
        given = {}
        if len(places) == 1 or len({p[2] for p in places}) == 1 and places:
            given = {places[0][1]: places[0][2]}
        elif len(places) == len(stated):
            given = {places[index][1]: places[index][2]}
        elif places:
            return [("unknown", f"the default of {name} is {_told(option, rows)}, which value belongs to which condition has to be read")]
        elif said.says(usage.other) and index:
            continue
        open_rows = _applicable(rows, given)
        states = [_same(option, value, unit, row) for row in open_rows]
        text = show(value, unit) if not isinstance(value, str) else value
        if all(s is True for s in states):
            result.append(("agrees", f"the default of {name} is {_told(option, open_rows)}"))
        elif any(s is None for s in states):
            result.append(("unknown", f"the default of {name} is {_told(option, open_rows)}, {text} cannot be compared with it"))
        elif not any(states):
            result.append(("disagrees", f"the default of {name} is {_told(option, open_rows)}, not {text}"))
        else:
            result.append(("disagrees", f"{text} is only one of the defaults of {name}: {_told(option, open_rows)}"))
    for item in referred:
        if item not in order and _VARIABLE.fullmatch(item):
            result.append(("unknown", f"{name} does not read {item}"))
    return result


def _defaults(option: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """An empty list is no value. A parser needs it to collect what is given, and the code behind it decides what happens without any."""
    rows = list(option.get("default", ()))
    return [] if all(row["value"] in ([], ()) for row in rows) else rows


def _told(option: Mapping[str, Any], rows: list[Mapping[str, Any]]) -> str:
    unit = unit_of(option)
    def value(row: Mapping[str, Any]) -> str:
        return show(row["value"], unit) if isinstance(row["value"], (int, Decimal)) and not isinstance(row["value"], bool) else _plain(row["value"])
    return "; ".join(f"{value(r)}{' if ' + r['when'] if r.get('when') else ''}{' from ' + r['from'] if r.get('from') else ''}" for r in rows) or "not set"


def _plain(value: Any) -> str:
    return ("on" if value else "off") if isinstance(value, bool) else str(value) if not isinstance(value, (list, tuple)) else ", ".join(map(str, value))


def _bounds(said: _Sentence) -> list[tuple[str, str]]:
    option, usage, result = said.option, said.pack.usage, []
    low, high = option.get("least"), option.get("most")
    if said.says(usage.omitted):  # A limit that holds without the option is its default.
        return []
    for fact in said.values:
        limits = []
        if fact.high is not None:
            limits = [("least", fact.value, low), ("most", fact.high, high)]
        elif fact.operator in ("le", "lt"):
            limits = [("most", fact.value, high)]
        elif fact.operator in ("ge", "gt"):
            limits = [("least", fact.value, low)]
        elif fact.operator == "eq" and not said.says(usage.default) and not said.says(usage.omitted):  # `The maximum is 9.`
            limits = [(side, fact.value, actual) for side, actual, pattern in (("most", high, usage.most), ("least", low, usage.least)) if said.says(pattern)][:1]
        for side, stated, actual in limits:
            word = "largest" if side == "most" else "smallest"
            strict = fact.operator in ("lt", "gt")
            if actual is None:
                result.append(("unknown", f"no {word} value of {option['name']} was found in the code"))
                continue
            own = unit_of(option)
            turned = convert(Decimal(stated), fact.unit, own) if fact.unit and own else Decimal(stated)
            if turned is None:
                result.append(("unknown", f"the {word} value of {option['name']} is {show(actual, own)}, {show(stated, fact.unit)} cannot be compared with it"))
            elif strict and option.get("takes") == "int":
                turned += 1 if side == "least" else -1
                result.append(_bound(option, word, actual, own, turned, stated, fact))
            else:
                result.append(_bound(option, word, actual, own, turned, stated, fact))
    return result


def _bound(option: Mapping[str, Any], word: str, actual: Any, own: str | None, turned: Decimal, stated: Any, fact: Fact) -> tuple[str, str]:
    if turned == actual:
        return "agrees", f"the {word} value of {option['name']} is {show(actual, own)}"
    return "disagrees", f"the {word} value of {option['name']} is {show(actual, own)}, not {show(stated, fact.unit)}"


def _choices(said: _Sentence) -> list[tuple[str, str]]:
    option, usage = said.option, said.pack.usage
    known = option.get("choices")
    marker = said.says(usage.accepts)
    if known is None or not marker or said.says(usage.default) and len(said.codes) < 3:
        return []
    names = {str(k).casefold(): str(k) for k in known}
    before = said.text[:marker.start()]
    listed = [c for c in said.codes if c not in said.own and c != option.get("command") and not c.startswith("-") and not _VARIABLE.fullmatch(c) and c not in before]
    if not listed:
        words = re.findall(r"[\w.+-]*\w", said.plain[marker.end():])
        listed = [w for w in words if w.casefold() in names]
        row = _enumerated(said.plain[marker.end():], said.pack)
        if listed and any(w.casefold() in names for w in row):  # The others belong to the same list, as in `csv, json and xml`.
            listed = list(dict.fromkeys([*listed, *row]))
    if not listed:
        return []
    foreign = [c for c in listed if c.casefold() not in names]
    if foreign:
        return [("disagrees", f"{option['name']} does not accept {', '.join(foreign)}, only {', '.join(names.values())}")]
    left = [v for k, v in names.items() if k not in {c.casefold() for c in listed}]
    if left and said.says(usage.closed):
        return [("disagrees", f"{option['name']} also accepts {', '.join(left)}")]
    if left:
        return [("unknown", f"{option['name']} also accepts {', '.join(left)}, which the text does not mention")]
    return [("agrees", f"{option['name']} accepts {', '.join(names.values())}")]


def _enumerated(text: str, pack: Language) -> list[str]:
    """`csv, json and xml` without a last word that starts another phrase, as in `csv and other formats`."""
    word, both = r"[\w+-](?:[\w.+-]*[\w+-])?", "|".join(map(re.escape, sorted(pack.usage.joins, key=len, reverse=True))) or r"(?!)"
    found = re.match(rf"\W*?({word}(?:\s*[,\u060c/]\s*(?!(?:{both})\b){word})*)(?:\s*[,\u060c]?\s*(?:{both})\s*({word}))?(?=\s*(?:$|[^\w\s]))", text)
    return [*re.split(r"\s*[,\u060c/]\s*", found[1]), *([found[2]] if found[2] else [])] if found else []


def _required(said: _Sentence) -> list[tuple[str, str]]:
    usage, option = said.pack.usage, said.option
    optional, required = said.says(usage.optional), said.says(usage.required)
    if not optional and not required:
        return []
    needed, name = option.get("required", False), option["name"]
    if bool(optional) is not needed:
        return [("agrees", f"{name} is {'required' if needed else 'optional'}")]
    if said.passage.conditions or said.passage.exceptions or said.says(usage.earlier):
        return [("unknown", f"{name} is {'required' if needed else 'optional'} for the parser, the condition has to be read")]
    if not needed and option.get("open"):
        return [("unknown", f"{name} is optional for the parser, the code behind it is not known completely")]
    return [("disagrees", f"{name} is {'required' if needed else 'optional'}")]


def _order(said: _Sentence) -> list[tuple[str, str]]:
    """`A overrides B` against the order in which the code looks."""
    usage, order = said.pack.usage, list(said.option.get("order", (said.option["name"],)))
    over, under = said.says(usage.over), said.says(usage.under)
    marker = under or over
    if not marker:
        return []
    alias = {n: said.option["name"] for n in said.own}
    places = sorted((said.text.find(c), alias.get(c, c)) for c in {*said.codes, *_OPTION.findall(said.text)} if c in alias or _VARIABLE.fullmatch(c) or _SETTING.fullmatch(c))
    left, right = [n for at, n in places if at < marker.start()], [n for at, n in places if at >= marker.end()]
    if not left or not right:
        return [("unknown", f"the order is {' before '.join(order)}")] if len(order) > 1 else []
    first, second = (right[0], left[-1]) if under else (left[-1], right[0])
    absent = [n for n in (first, second) if n not in order]
    if absent:
        return [("unknown", f"{said.option['name']} does not read {', '.join(absent)}")]
    if order.index(first) < order.index(second):
        return [("agrees", f"the order is {' before '.join(order)}")]
    return [("disagrees", f"{second} wins over {first}, the order is {' before '.join(order)}")]


def _together(said: _Sentence) -> list[tuple[str, str]]:
    separate, joint = said.says(said.pack.usage.apart), said.says(said.pack.usage.joint)
    if not separate and not joint:
        return []
    others = [c for c in {*said.codes, *_OPTION.findall(said.text)} if c.startswith("-") and c not in said.own]
    apart = said.option.get("excludes", ())
    if not others:
        return []
    if not separate:
        both = sorted(set(others) & set(apart))
        return [("disagrees", f"{said.option['name']} excludes {', '.join(both)}")] if both and said.passage.polarity != "negative" else []
    if set(others) <= set(apart):
        return [("agrees", f"{said.option['name']} excludes {', '.join(apart)}")]
    return [("unknown", f"the parser does not keep {said.option['name']} and {', '.join(sorted(set(others) - set(apart)))} apart")]


def _names(said: _Sentence) -> list[tuple[str, str]]:
    """`-d` is short for `--days`."""
    if not said.says(said.pack.usage.alias):
        return []
    named = sorted(c for c in {*said.codes, *_OPTION.findall(said.text)} if c.startswith("-"))
    other = [c for c in named if c not in said.own]
    if other:
        return [("disagrees", f"{', '.join(other)} is no other name of {said.option['name']}, only {', '.join(sorted(said.own - {said.option['name']})) or 'nothing'} is")]
    return [("agrees", f"{' and '.join(named)} are one option")] if len(named) > 1 else []


def _kind(said: _Sentence) -> list[tuple[str, str]]:
    """`--days needs a date` for an option that takes a number."""
    takes, found = said.option.get("takes"), said.says(said.pack.usage.kind)
    kind = said.pack.usage.kinds.get(found["kind"]) if found else None
    if kind is None or takes not in ("int", "float", "flag") or takes in ("int", "float") and kind == "number":
        return []
    return [("disagrees", f"{said.option['name']} takes {'no value' if takes == 'flag' else 'a number'}, not a {kind}")] if takes != "flag" or found[0].startswith(("take", "need", "expect", "want")) else []


def _repeats(said: _Sentence) -> list[tuple[str, str]]:
    if said.says(said.pack.usage.once):
        return [("disagrees", f"{said.option['name']} can be repeated")] if said.option.get("repeatable") else [("unknown", f"only the last {said.option['name']} counts, the parser accepts several")]
    if not said.says(said.pack.usage.repeats):
        return []
    if said.option.get("repeatable"):
        return [("agrees", f"{said.option['name']} can be repeated")]
    return [("disagrees", f"only the last {said.option['name']} counts")] if not said.option.get("open") else [("unknown", "whether it can be repeated is only known when it runs")]


# What the option does -------------------------------------------------------------------------------------------

def _claims(said: _Sentence) -> set[str]:
    """What the sentence says beyond names and the properties that a rule has compared."""
    return _spoken(said) - _words(said.option["name"].lstrip("-").replace("-", " "), "en") - _words(said.option["command"], "en")


def _spoken(said: _Sentence) -> frozenset[str]:
    plain, usage = said.plain, said.pack.usage
    at = folded(plain)[1]
    for pattern in (usage.default, usage.omitted, usage.required, usage.optional, usage.accepts, usage.closed, usage.over, usage.under, usage.repeats, usage.apart, usage.most, usage.least, usage.alias, usage.counted, *(p for p, _ in said.pack.bounds), *(rf"(?<!\w){re.escape(p)}(?!\w)" for p in said.pack.postfix)):
        for match in re.finditer(rf"\w*(?:{pattern})\w*", said.folded):
            first, last = at[match.start()], at[match.end()]
            plain = plain[:first] + " " * (last - first) + plain[last:]
    told = {str(c).casefold() for c in said.option.get("choices", ())}
    for _, name, value in _mentions(said):  # `on the team plan`, once the default was compared for it
        told |= {value.casefold(), *_words(name.lstrip("-").replace("-", " "), "en")}
    for match in reversed(list(re.finditer(WORD, plain))):  # A value that a rule has compared.
        if match[0].casefold() in told or _stem(match[0], said.passage.tag) in told or said.option.get("takes") == "flag" and isinstance(said.pack.word(said.pack.booleans, match[0]), bool):
            plain = plain[:match.start()] + " " * len(match[0]) + plain[match.end():]
    return _words(plain, said.passage.tag)


@lru_cache(maxsize=16384)
def _words(text: str, tag: str) -> frozenset[str]:
    pack = language(tag)
    plain = text.replace("\0", " ")
    for fact in reversed(facts(plain, tag)):
        plain = plain[:fact.start] + " " + plain[fact.end:]
    found, _, _ = concepts(squash(plain), tag)
    generic = {pack.stem(w) for w in pack.usage.generic} | pack.usage.generic | {language("en").stem(w) for w in language("en").usage.generic}
    return frozenset(w for w in found if w not in generic and len(w) > 1)


def _meaning(passage: Passage, option: Mapping[str, Any], good: list[str]) -> Judgment:
    """Compare with the description that the program itself gives. A name in common is not enough."""
    said = _Sentence(passage, {"name": option["command"].rpartition(" ")[2], **option})
    help_, subject = str(option.get("meaning", "")), option.get("name") or option["command"]
    unit = unit_of({"name": "", "takes": "", **option}) if "name" in option else None
    text = _claims(said) - ({language("en").stem(unit)} if unit else set())
    known = _words(help_, "en")
    head = next((w for w in (_stem(w, "en") for w in re.findall(WORD, help_)) if w in known), "")
    contrary = {language("en").stem(a): language("en").stem(b) for a, b in language("en").usage.contrary.items()}
    spoken = _raw(said.plain, passage.tag)
    described = _raw(help_, "en")
    against = sorted({(w, contrary[w]) for w in spoken if w in contrary and contrary[w] in described and (w not in described or contrary[w] == head) and contrary[w] not in spoken})
    turned = {_stem(w, "en") for w in ("before", "after")}  # `saves before it migrates` and `migrate after a save` agree.
    against = [(a, b) for a, b in against if a not in turned or _follows(said.plain, passage.tag, a) & _follows(help_, "en", b)]
    common = (spoken & described) - {w for pair in against for w in pair}
    if against and common:
        return Judgment("disagrees", f"the text says {', '.join(a for a, _ in against)}, the program describes {subject} as “{help_}”")
    if good and not text - known - _words(str(option.get("purpose", "")), "en"):
        return Judgment("agrees", "; ".join(dict.fromkeys(good)), complete=True)
    if good:
        rest = f"“{help_}”" if help_ else "nothing about it"
        return Judgment("unknown", f"{'; '.join(dict.fromkeys(good))}; the rest has to be read, the program says {rest}")
    # `confirm that a page is no longer found` denies nothing that the program does.
    # `needs a reason, the others do not` and `show it, but do not count it` deny only one of two things.
    parts = [p for p in _PART.split(folded(help_)[0]) if p.strip()] or [""]
    wholes = [x.rpartition("\u203a ")[2].partition(": ")[2] if passage.form == "cell" and "\u203a " in x else x for x in (said.folded, folded(passage.text)[0])]  # without the names of row and column, and also with the names that the help has too
    told, given = {squash(x).rstrip(".") for x in wholes} - {""}, {squash(p).rstrip(".") for p in (*parts, *re.split(r"\.\s+", folded(help_)[0]), folded(help_)[0])}
    if help_ and any(p == x or p.startswith(f"{x} and ") or p.endswith(f" and {x}") for p in given for x in told):  # A sentence such as `it writes nothing and only looks` is read as two statements.
        return Judgment("agrees", f"the program describes {subject} the same way: “{help_}”", complete=True)
    part = max(parts, key=lambda p: len(_words(p, "en") & _spoken(said)))
    main, aside = (re.search(language("en").negation, x) is not None for x in (*_ASIDE.split(part, maxsplit=1), "")[:2])
    denied = (passage.polarity == "negative") is not main
    if help_ and _spoken(said) and not text - known and not passage.conditions and not passage.exceptions:
        if denied and (main or not aside):
            return Judgment("disagrees", f"the program describes {subject} as “{help_}”")
        here = _words(part, "en")
        shared, lead = _spoken(said) & here, next((w for w in (_stem(w, "en") for w in re.findall(WORD, part)) if w in here), "")
        silent = aside and re.search(said.pack.negation, said.folded) is None  # `that no rule knows` is not repeated by `that a rule knows`.
        if not denied and not silent and lead in shared and (len(shared) * 2 >= len(here) or len(shared) > 2):
            return Judgment("agrees", f"the program describes {subject} the same way: “{help_}”", complete=True)
    return Judgment("unknown", f"{subject} exists, what it does has to be read" + (f". The program says “{help_}”" if help_ else ""))


def _follows(text: str, tag: str, word: str) -> set[str]:
    """The first word with a meaning behind each place of a small word such as `before`."""
    words = re.findall(WORD, text)
    found = (next((m for w in words[i + 1:] if (m := _words(w, tag))), frozenset()) for i, x in enumerate(words) if _stem(x, tag) == word)
    return {w for m in found for w in m}


@lru_cache(maxsize=16384)
def _raw(text: str, tag: str) -> frozenset[str]:
    """Stems with the small words that a comparison usually skips, such as `before`."""
    return frozenset(_stem(w, tag) for w in re.findall(WORD, text))


def _stem(word: str, tag: str) -> str:
    pack = language(tag)
    return pack.concept(word) if tag != "en" else pack.stem(word)


__all__ = ["VERSION", "judge", "label_unit", "unit_of"]
