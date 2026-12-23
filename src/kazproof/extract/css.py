"""Find text that a style sheet hides, on every screen or only on some. Reads `display` and `visibility`, nothing is rendered."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import cached_property
import re

from .html import Element, Page

_TEXT = re.compile(r"/\*.*?\*/|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", re.S)
_COMPOUND = re.compile(r"((?:[\w-]|\\.|[^\x00-\x7f])+|\*)?((?:[#.](?:[\w-]|\\.|[^\x00-\x7f])+|\[[^\]]*\]|::?[\w-]+(?:\((?:[^()]|\([^()]*\))*\))?)*)")
_TEST = re.compile(r"([#.])((?:[\w-]|\\.|[^\x00-\x7f])+)|\[\s*([\w:-]+)\s*(?:([~|^$*]?=)\s*(?:\"([^\"]*)\"|'([^']*)'|([^\]\s]+))\s*[iIsS]?\s*)?\]|(::?)([\w-]+)(?:\(((?:[^()]|\([^()]*\))*)\))?")
_RESTING = {"hover", "focus", "active", "focus-within", "focus-visible", "checked", "target", "visited", "disabled", "invalid", "valid", "open", "placeholder-shown", "empty", "autofill"}
_SKIPPED = ("font-face", "keyframes", "-webkit-keyframes", "-moz-keyframes", "page", "property", "counter-style", "font-feature-values", "charset", "namespace", "view-transition")
_WIDTH = re.compile(r"(min|max)-(?:device-)?width\s*:\s*([\d.]+)(px|em|rem|)")
_RANGE = re.compile(r"(?:([\d.]+)(px|em|rem|)\s*(<=?)\s*)?width\s*(?:([<>]=?)\s*([\d.]+)(px|em|rem|))?")
WIDE = 100_000.0
EVERYWHERE = ((0.0, WIDE),)


@dataclass(frozen=True)
class Medium:
    """`other` names a condition that depends on the reader's settings."""

    kind: str = "all"
    low: float = 0
    high: float = WIDE
    other: str = ""

    def both(self, more: Medium) -> Medium | None:
        kinds = {self.kind, more.kind} - {"all"}
        low, high = max(self.low, more.low), min(self.high, more.high)
        if len(kinds) > 1 or low > high:
            return None
        return Medium(*kinds or ("all",), low, high, " and ".join(filter(None, (self.other, more.other))))


@dataclass(frozen=True)
class Rule:
    steps: tuple[tuple[str, str, tuple], ...]  # how it relates to the step before, tag and tests
    weight: tuple[int, int, int]
    medium: Medium
    display: str | None
    visibility: str | None
    strong: bool
    order: int
    origin: str
    selector: str = ""
    unsure: str = ""  # a part of the selector that this reader does not understand

    @property
    def hides(self) -> bool:
        return self.display == "none" or self.visibility in ("hidden", "collapse")

    @property
    def names(self) -> tuple[str, str]:
        """An ID, class or tag that every matching element has."""
        _, tag, tests = self.steps[-1]
        return next(((t[0], t[1]) for t in tests if t[0] in "#."), ("", tag))


@dataclass
class Sheet:
    rules: list[Rule] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)

    @cached_property
    def index(self) -> dict[tuple[str, str], list[Rule]]:
        """Rules by a name that every matching element has. Read it when all rules are there."""
        found: dict[tuple[str, str], list[Rule]] = {}
        for rule in self.rules:
            found.setdefault(rule.names, []).append(rule)
        return found

    @cached_property
    def hiding(self) -> frozenset[tuple[str, str]]:
        return frozenset(name for name, rules in self.index.items() if any(x.hides for x in rules))


@dataclass(frozen=True)
class Hidden:
    """A source range that readers do not see. `widths` are the screens, `other` a condition such as print. Both empty if only the selector is in doubt."""

    start: int
    end: int
    origin: str
    widths: tuple[tuple[float, float], ...] = ()
    other: str = ""
    on_demand: bool = False  # another element of the page opens it
    unsure: str = ""
    selector: str = ""  # of the rule, which stays when its line moves

    @property
    def rule(self) -> str:
        return f"{self.origin.rpartition(':')[0]} {self.selector}"

    @property
    def always(self) -> bool:
        return self.widths == EVERYWHERE


def _length(number: str, unit: str) -> float:
    return float(number) * (16 if unit in ("em", "rem") else 1)


def _medium(text: str) -> Medium:
    result = Medium()
    for part in re.split(r"\band\b", text.strip().casefold()):
        part = part.strip()
        if part in ("", "all", "only"):
            continue
        name = part.removeprefix("only").strip()
        if name in ("screen", "print", "not screen", "not print"):
            more: Medium | None = Medium({"not screen": "print", "not print": "screen"}.get(name, name))
        elif found := _WIDTH.fullmatch(part.strip("() ")):
            size = _length(found[2], found[3])
            more = Medium(low=size) if found[1] == "min" else Medium(high=size)
        elif "width" in part and (found := _RANGE.fullmatch(part.strip("() "))) and (found[1] or found[5]):
            low, high = _length(found[1], found[2]) + (found[3] == "<") if found[1] else 0, WIDE
            if found[5]:
                size = _length(found[5], found[6])
                low, high = (max(low, size + (found[4] == ">")), high) if found[4][0] == ">" else (low, size - (found[4] == "<"))
            more = Medium(low=low, high=high)
        else:
            more = Medium(other=part.strip("() ") if not part.startswith("not") else part)
        result = result.both(more) or Medium(other="never")
    return result


def _split(text: str, mark: str) -> list[str]:
    parts, depth, last = [], 0, 0
    for index, char in enumerate(text):
        depth += (char in "([") - (char in ")]")
        if char == mark and not depth:
            parts.append(text[last:index])
            last = index + 1
    return [p.strip() for p in (*parts, text[last:])]


def _plain(name: str) -> str:
    return re.sub(r"\\(.)", r"\1", name)


def _compound(text: str) -> tuple[str, tuple, tuple[int, int, int]]:
    found = _COMPOUND.fullmatch(text)
    if not found or not text:
        return "*", (("unsure", text),), (0, 0, 0)
    tests, weight = [], [0, 0, int(bool(found[1]) and found[1] != "*")]
    for item in _TEST.finditer(found[2]):
        if item[1]:
            tests.append((item[1], _plain(item[2])))
            weight[0 if item[1] == "#" else 1] += 1
        elif item[3]:
            tests.append(("[", item[3].lower(), item[4], next((g for g in item.group(5, 6, 7) if g is not None), None)))
            weight[1] += 1
        elif item[8] == "::" or item[9] in ("before", "after", "first-line", "first-letter"):
            tests.append(("never",))
        elif item[9] in _RESTING:
            tests.append(("never",))
        elif item[9] == "root":
            tests.append(("root",))
            weight[1] += 1
        elif item[9] in ("not", "is", "where", "matches", "-webkit-any", "-moz-any") and item[10] and all(_COMPOUND.fullmatch(x) for x in _split(item[10], ",")):
            inner = [_compound(x) for x in _split(item[10], ",")]
            doubt = next((t[1] for _, checks, _ in inner for t in checks if t[0] == "unsure"), None)
            tests.append(("unsure", doubt) if doubt else ("not" if item[9] == "not" else "is", tuple((tag, checks) for tag, checks, _ in inner)))
            weight = [a + b for a, b in zip(weight, max(w for *_, w in inner) if item[9] != "where" else (0, 0, 0))]
        elif item[9] in ("first-child", "last-child", "only-child"):
            tests.append((item[9],))
            weight[1] += 1
        else:
            tests.append(("unsure", item[0]))
            weight[1] += 1
    return (found[1] or "*").lower(), tuple(tests), tuple(weight)


def _selector(text: str) -> tuple[tuple[tuple[str, str, tuple], ...], tuple[int, int, int]]:
    if "&" in text:
        return ((" ", "*", (("unsure", text),)),), (0, 0, 0)
    steps, weight, relation = [], (0, 0, 0), ""
    for token in re.findall(r"\s*[>+~]\s*|\s+|(?:\[[^\]]*\]|\((?:[^()]|\([^()]*\))*\)|\\.|[^\s>+~\[(\\])+", text.strip()):
        if not token.strip() or token.strip() in (">", "+", "~"):
            relation = token.strip() or " "
            continue
        tag, tests, own = _compound(token)
        steps.append((relation or " ", tag, tests))
        weight, relation = tuple(a + b for a, b in zip(weight, own)), ""
    return tuple(steps) or ((" ", "*", (("unsure", text),)),), weight


def _inside(outside: str, part: str) -> str:
    """Selector of a rule that stands in another rule."""
    if not outside:
        return part
    alone = outside if _COMPOUND.fullmatch(outside) else f":is({outside})"
    return part.replace("&", alone) if "&" in part else f"{outside} {part}"


def _declared(body: str) -> tuple[str | None, str | None, bool, bool]:
    """Display and visibility with their priority."""
    found: dict[str, tuple[str, bool]] = {}
    for part in _split(body, ";"):
        name, sep, value = part.partition(":")
        name, value = name.strip().casefold(), value.strip().casefold()
        if sep and name in ("display", "visibility"):
            strong = value.endswith("!important")
            if strong or not found.get(name, ("", False))[1]:
                found[name] = (value.removesuffix("!important").strip(), strong)
    display, visibility = found.get("display"), found.get("visibility")
    return display and display[0], visibility and visibility[0], bool(display and display[1]), bool(visibility and visibility[1])


def read_sheet(source: str, name: str, medium: str = "", first: int = 1) -> Sheet:
    """`first` is the line in the file where the text starts."""
    result = Sheet()
    # Comments and strings are blanked, so that braces in them do not count. Positions stay.
    text = _TEXT.sub(lambda m: re.sub(r"[^\n]", " ", m[0]) if m[0].startswith("/*") else m[0][0] + re.sub(r"[{};]", "_", m[0][1:-1]) + m[0][0], source)
    outer = [_medium(m) for m in _split(medium, ",")] if medium.strip() else [Medium()]

    def block(at: int) -> int:
        depth = 0
        for found in re.finditer(r"[{}]", text[at:]):
            depth += 1 if found[0] == "{" else -1
            if not depth:
                return at + found.start()
        return len(text)

    def walk(at: int, end: int, media: list[Medium], within: list[str]) -> None:
        """`within` holds the selectors of the rule around these ones."""
        while found := re.compile(r"[{;}]").search(text, at, end):
            prelude, place = text[at:found.start()], at + len(text[at:found.start()]) - len(text[at:found.start()].lstrip())
            head = " ".join(prelude.split())
            if found[0] != "{":
                if head.casefold().startswith("@import") and (link := re.search(r"[\"']([^\"']+)[\"']|url\(([^)\"']+)\)", head)):
                    result.imports.append(link[1] or link[2])
                at = found.end()
                continue
            close = block(found.start())
            inner, body = found.end(), text[found.end():close]
            if head.startswith("@"):
                word = re.match(r"@([\w-]*)", head)[1].casefold()
                rest = head[len(word) + 1:].strip()
                if word == "media":
                    walk(inner, close, [m for a in media for b in _split(rest, ",") if (m := a.both(_medium(b)))], within)
                    if within:
                        add(within, text[inner:close], inner, [m for a in media for b in _split(rest, ",") if (m := a.both(_medium(b)))])
                elif word == "container":
                    walk(inner, close, [m for a in media if (m := a.both(Medium(other=f"the area {rest}")))], within)
                elif word not in _SKIPPED:
                    walk(inner, close, media, within)
            elif head:
                names = [_inside(outside, part) for outside in within or [""] for part in _split(head, ",")]
                add(names, body, place, media)
                if "{" in body:
                    walk(inner, close, media, names)
            at = close + 1

    def add(names: list[str], body: str, place: int, media: list[Medium]) -> None:
        while "{" in body and (plain := re.sub(r"[^{};]*\{[^{}]*\}", "", body)) != body:
            body = plain  # Rules inside of this one are read on their own.
        display, visibility, strong, firm = _declared(body)
        if display is None and visibility is None:
            return
        origin = f"{name}:{first + source.count(chr(10), 0, place)}"
        for part in names:
            steps, weight = _selector(part)
            marks = [t for _, _, tests in steps for t in tests]
            if any(t[0] == "never" for t in marks):
                continue  # It applies while somebody points at the element, not to the page as it opens.
            unsure = next((t[1] for t in marks if t[0] == "unsure"), "")
            result.rules += [Rule(steps, weight, m, display, visibility, strong or firm, len(result.rules) + 1, origin, part, unsure) for m in media if m.other != "never"]
    walk(0, len(text), outer, [])
    return result


def _meets(node: Element, tag: str, tests: tuple) -> bool:
    if node.tag == "#root" or tag not in ("*", node.tag):
        return False
    for test in tests:
        mark = test[0]
        if mark == "#":
            good = node.attrs.get("id") == test[1]
        elif mark == ".":
            good = test[1] in node.attrs.get("class", "").split()
        elif mark == "root":
            good = node.tag == "html"
        elif mark in ("not", "is"):
            good = any(_meets(node, inner, checks) for inner, checks in test[1]) is (mark == "is")
        elif mark == "unsure":
            good = True  # The rule is marked, so its effect is reported as a doubt and never as a fact.
        elif mark in ("first-child", "last-child", "only-child"):
            around = [c for c in node.parent.children if isinstance(c, Element)] if node.parent else [node]
            good = (mark == "last-child" or around[0] is node) and (mark == "first-child" or around[-1] is node)
        else:
            value, relation, wanted = node.attrs.get(test[1]), test[2], test[3]
            good = value is not None and (relation is None or {"=": value == wanted, "~=": wanted in value.split(), "|=": value == wanted or value.startswith(f"{wanted}-"),
                                                               "^=": value.startswith(wanted), "$=": value.endswith(wanted), "*=": wanted in value}[relation])
        if not good:
            return False
    return True


def _before(node: Element) -> list[Element]:
    """Elements with the same parent in front of this one, nearest first."""
    return [c for c in node.parent.children if isinstance(c, Element) and c.start < node.start][::-1] if node.parent else []


def matches(node: Element, steps: tuple[tuple[str, str, tuple], ...]) -> bool:
    relation, tag, tests = steps[-1]
    if not _meets(node, tag, tests):
        return False
    rest = steps[:-1]
    if not rest:
        return True
    near = [node.parent] if relation == ">" and node.parent else list(node.ancestors()) if relation == " " else _before(node)[:1] if relation == "+" else _before(node)
    return any(matches(x, rest) for x in near)


def joined(parts: Iterable[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    """Ranges without overlaps and without gaps of a pixel."""
    result: list[tuple[float, float]] = []
    for low, high in sorted(parts):
        if result and low - result[-1][1] < 1.01:
            result[-1] = (result[-1][0], max(high, result[-1][1]))
        else:
            result.append((low, high))
    return tuple(result)


def common(left: Iterable[tuple[float, float]], right: Iterable[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    """Widths that are in both. A single width is no range."""
    right = tuple(right)
    return joined((max(a, c), min(b, d)) for a, b in left for c, d in right if min(b, d) - max(a, c) > 1)


def screens(parts: Iterable[tuple[float, float]]) -> str:
    """Ranges of widths in words, empty for all screens."""
    def show(value: float) -> str:
        return f"{round(value, 1):g}"
    parts = tuple(parts)
    return "" if parts == EVERYWHERE else " and ".join(f"on screens up to {show(high)} px" if not low else f"on screens from {show(low)} px" if high >= WIDE else
                                                       f"on screens from {show(low)} to {show(high)} px" for low, high in parts)


def _states(ranked: list[tuple[int, Rule]], node: Element) -> Iterator[tuple[Rule, tuple[tuple[float, float], ...], str]]:
    """Rule that decides, widths and other condition for each way in which the element is not shown. Each rule comes with the position of its sheet."""
    sheet_of = {id(rule): sheet for sheet, rule in ranked}
    rules = [rule for _, rule in ranked]
    inline = _declared(node.attrs.get("style", ""))
    for prop in ("display", "visibility"):
        mine = [x for x in rules if getattr(x, prop) is not None]
        off = lambda value: value == "none" if prop == "display" else value in ("hidden", "collapse")  # noqa: E731, B023
        if not any(off(getattr(x, prop)) for x in mine):
            continue
        own = inline[0 if prop == "display" else 1]
        firm = inline[2 if prop == "display" else 3]

        def decided(active: list[Rule]) -> Rule | None:
            best = max(active, key=lambda x: (x.strong, x.weight, sheet_of[id(x)], x.order), default=None)  # noqa: B023
            return None if best is None or own is not None and (firm or not best.strong) else best  # noqa: B023
        edges = sorted({0.0, WIDE, *(x.medium.low for x in mine), *(x.medium.high for x in mine)})
        cuts = [(a, b) for a, b in zip(edges, edges[1:])]
        lows, highs = {x.medium.low for x in mine}, {x.medium.high for x in mine}
        always = [x for x in mine if not x.medium.other]
        hidden: list[tuple[float, float]] = []
        origin = None
        for low, high in cuts:
            middle = (low + high) / 2
            best = decided([x for x in always if x.medium.kind != "print" and x.medium.low <= middle <= x.medium.high])
            if best is not None and off(getattr(best, prop)):  # A rule from 768 px on ends the range before it at 767 px.
                hidden.append((low + (low in highs and low not in lows), high - (high in lows and high not in highs)))
                origin = origin or best
        if hidden:
            yield origin, joined(hidden), ""
        for rule in mine:
            if rule.medium.other and off(getattr(rule, prop)) and len(hidden) < len(cuts):
                best = decided([x for x in mine if x.medium.kind != "print" and x.medium.other in ("", rule.medium.other)])
                if best is rule:
                    yield rule, (), f"when {rule.medium.other}"
        best = decided([x for x in always if x.medium.kind != "screen"])
        if best is not None and best.medium.kind == "print" and off(getattr(best, prop)) and len(hidden) < len(cuts):
            yield best, (), "in print"


def _opened(page: Page) -> set[str]:
    """IDs that a button or tab of the page opens."""
    found = set()
    for node in page.elements:
        found.update(node.attrs.get("aria-controls", "").split())
        if node.attrs.get("role") == "tab" or "data-toggle" in node.attrs or "data-bs-toggle" in node.attrs:
            found.add(node.attrs.get("href", "").removeprefix("#") or node.attrs.get("data-target", node.attrs.get("data-bs-target", "")).removeprefix("#"))
    return found - {""}


def hidden(page: Page, sheets: Iterable[Sheet]) -> list[Hidden]:
    """Elements that the style sheets hide, with the condition. The order of the sheets counts."""
    sheets = [s for s in sheets if s.rules]
    hiding = frozenset().union(*(s.hiding for s in sheets))
    if not hiding:
        return []
    found, opened = [], _opened(page)
    for node in page.elements:
        if node.tag in ("#root", "html", "head", "script", "style"):
            continue
        names = [("", "*"), ("", node.tag), ("#", node.attrs.get("id", "")), *((".", c) for c in dict.fromkeys(node.attrs.get("class", "").split()))]
        if hiding.isdisjoint(names):
            continue
        mine = [(at, x) for at, s in enumerate(sheets) for n in names for x in s.index.get(n, ()) if matches(node, x.steps)]
        demand = any(a.attrs.get("role") == "tabpanel" or a.attrs.get("id") in opened for a in (node, *node.ancestors()))
        found += [Hidden(node.start, node.end, x.origin, widths, other, demand and widths == EVERYWHERE, selector=x.selector) for x, widths, other in _states([m for m in mine if not m[1].unsure], node)]
        doubt = next((x for _, x in mine if x.unsure and x.hides), None)
        if doubt is not None:
            found.append(Hidden(node.start, node.end, doubt.origin, unsure=doubt.unsure, selector=doubt.selector))
    return found
