"""Compare a written page with the page that readers get. Every passage counts, and hidden text is not shown text."""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from functools import lru_cache
from heapq import nsmallest
import re
from typing import Any

from ..extract import css
from ..extract.align import align
from ..extract.html import Element, Page, Piece
from ..extract.languages import folded, language
from ..extract.quantities import facts
from ..extract.regions import PROSE, Document
from ..extract.text import squash

VERSION = "3"
SCREENS, PRINT, SETTING = "screens", "paper", "setting"  # conditions that the page itself has, beside the captured views
SEVERE = ("warning", "danger", "caution", "important", "alert", "critical", "error", "attention")
_QUOTES = str.maketrans({"\u201c": '"', "\u201d": '"', "\u201e": '"', "\u00ab": '"', "\u00bb": '"', "\u2018": "'", "\u2019": "'", "\u02bc": "'", "\u2013": "-", "\u2014": "-",
                         "\u2012": "-", "\u2212": "-", "\u2011": "-", "\u00ad": None, "\u2026": "...", "\u2192": "->", "\u2190": "<-", "\u21d2": "=>", "\ufe0f": None, "\u200d": None,
                         **{chr(z + n): str(n) for z in (0x660, 0x6F0) for n in range(10)}})
_DASHES = re.compile(r"(?<![\s(\[])-{2,3}|(?<!\S)-{2,3}(?!\S)")
_ICONS = re.compile("[\u26a0\u2139\U0001f300-\U0001faff\U0001f1e6-\U0001f1ff]")
_SHORTCODE = re.compile(r"(?<![\w:]):[a-z][a-z0-9_+-]*:(?![\w:])")
_TEMPLATE = re.compile(r"\{\{.{1,200}?\}\}|\{%.{1,200}?%\}|<%.{1,200}?%>", re.S)
_TAG = re.compile(r"</?[A-Za-z][^<>]*>")
_WORD = re.compile(r"\S+")
_NOISE = re.compile(r"(?:^|\s)(?:headerlink|header-anchor|anchor-link|anchorjs-link|heading-anchor|hash-link|footnote-ref|footnote-backref|footnote-reference|permalink|sr-only|visually-hidden)(?:\s|$)")
_BACK = ("doc-noteref", "doc-backlink")
_COUNTED = re.compile(r"(?<![a-z])(?:ln|(?:line-?|l-?)n(?:o|os|um|ums|umber|umbers)|gutter)(?![a-z])")
_BOX = re.compile(r"(?<![a-z])(warning|danger|caution|important|alert|critical|error|attention|tip|hint|info|note|success|admonition|callout|notice|message|banner)(?![a-z])")
_MILD = ("tip", "hint", "info", "note", "success")
_INLINE = ("a", "span", "strong", "b", "em", "i", "code", "kbd", "small", "mark", "sup", "sub", "abbr")
_APART = ("blockquote", "aside", "details", "figure", "fieldset")
_NUMBERS = re.compile(r"\s*1\s+2(?:\s+\d+)*\s*")
_PLACEHOLDER = re.compile(r"\{\{.{1,120}?\}\}|\{%.{1,120}?%\}|<%.{1,120}?%>|\$\{[\w.]+\}|\[object Object\]|\bundefined\b|\bNaN\b|\bLiquid (?:syntax )?error\b.*|%\(\w+\)s|(?i:\bmissing translation\b.*)")


@dataclass(frozen=True)
class Point:
    """One thing that differs, or that could not be checked if `open`. Points with an equal `cause` are one defect that shows in several places."""

    kind: str
    severity: str
    text: str
    told: str
    line: int | None = None  # in the written page
    shown: str = ""
    shown_line: int | None = None
    heading: tuple[str, ...] = ()
    view: str = ""
    cause: str = ""
    open: bool = False
    note: str = ""  # what explains it, for example an earlier revision
    rests: tuple[str, ...] = ()  # further files that decide it, each with its source
    opposed: bool = False  # both texts say something about it, each the opposite, as `only members` and `everybody`
    part: str = ""  # tells it from other differences of the same sentences, so that an answer to one says nothing about the others
    recalled: bool = False  # seen earlier, and what decides it cannot be read now


@dataclass
class Unit:
    """A passage. `plain` is what gets compared."""

    form: str
    text: str
    plain: str
    line: int
    start: int
    heading: tuple[str, ...] = ()
    attrs: Mapping[str, Any] = field(default_factory=dict)
    hides: tuple[css.Hidden, ...] = ()
    unseen: str = ""  # an attribute that hides it
    template: str = ""  # an expression that the project does not explain
    end: int = 0
    codes: tuple[str, ...] = ()  # literal parts of a written passage
    look: tuple[str, ...] = ()  # elements around a shown passage with their classes, the nearest first

    @property
    def gone(self) -> bool:
        """No reader sees it as the page opens."""
        return bool(self.unseen) and self.unseen != "hidden from assistive technology" or any(h.always and not h.on_demand for h in self.hides)


@dataclass
class Compared:
    points: list[Point] = field(default_factory=list)
    extra: list[Unit] = field(default_factory=list)  # visible text that the written page does not explain
    frame: list[Unit] = field(default_factory=list)  # text around the content, such as navigation
    written: int = 0
    found: int = 0


def tidy(text: str) -> str:
    """The text without differences that every generator makes, such as typographic quotes."""
    text = _SHORTCODE.sub(" ", _ICONS.sub(" ", text.translate(_QUOTES)))
    return squash(_DASHES.sub("-", text))


def _plain(form: str, text: str) -> str:
    """Text for the comparison. In an example every character counts."""
    return squash(text) if form == "code" else tidy(text)


def _words(text: str) -> list[str]:
    return _WORD.findall(text)


# Units ------------------------------------------------------------------------------------------------------

def _fill(text: str, variables: Mapping[str, str]) -> str:
    for name, value in variables.items():
        text = re.sub(r"\s*".join(map(re.escape, re.findall(r"\w+|[^\w\s]+", name))), lambda _, value=value: value, text)
    return text


def written(document: Document, variables: Mapping[str, str]) -> list[Unit]:
    """Text that readers should see, in order. Lines that the reader did not understand stay, marked as uncertain."""
    found, text, reach = [], document.text, 0
    for block in sorted([*document.blocks, *document.problems], key=lambda b: (b.start, -b.end)):
        if block.form == "template" and block.start < reach:
            continue  # It is a part of a passage that is kept with it.
        raw, template = block.text, ""
        if block.status in ("unsupported", "malformed") and block.form in ("component", "template", "directive", "html"):
            raw = _fill(text.text[block.start:block.end], variables)
            if re.match(r"\s*(?:import|export)\s", raw):
                continue
            template = squash(text.text[block.start:block.end])[:120]
            raw = _TAG.sub(" ", _TEMPLATE.sub(" ", raw))
        elif block.status != "parsed" or block.form not in (*PROSE, "code") or block.form in ("title", "description", "alt"):
            continue
        elif block.form != "code":
            raw = _fill(raw, variables)
            template = found_[0] if (found_ := _TEMPLATE.search(raw)) else ""
        if raw.strip() or template:
            codes = tuple(c for a, b in block.codes if (c := squash(_fill(block.text[a:b], variables)))) if block.status == "parsed" else ()
            found.append(Unit(block.form, squash(raw) if block.form != "code" else raw.strip("\n"), _plain(block.form, raw), text.line_of(block.start), block.start, block.heading, block.attrs,
                              template=template, end=block.end, codes=codes))
            reach = max(reach, block.end)
    return found


def noisy(node: Element) -> bool:
    """A mark that only serves navigation, such as the link behind a heading or the number of a line."""
    names = node.attrs.get("class", "")
    return (node.tag in ("a", "sup", "span") and bool(_NOISE.search(names) or node.attrs.get("role") in _BACK)
            or bool(names and _COUNTED.search(names.casefold())) and not node.text().strip("0123456789 \t\n"))


def _cut(block: Any, ranges: list[tuple[int, int]]) -> str:
    """Text of a block without the elements that only serve navigation."""
    if not any(a < block.end and block.start < b for a, b in ranges):
        return block.text
    keep, parts = [], []
    at = block.start
    for start, end in sorted(ranges):
        if end > at and start < block.end:
            keep.append((at, start))
            at = max(at, end)
    for start, end in [*keep, (at, block.end)]:
        if start < end:
            parts.append(block.shown(start, end))
    return squash("".join(parts))


def _inner(node: Element, noise: set[int]) -> str:
    """Text of an element. Blocks inside it start a new line."""
    parts = []
    for child in node.children:
        if isinstance(child, Piece):
            parts.append(child.text)
        elif child.start not in noise:
            inner = _inner(child, noise)
            parts.append("\n" if child.tag == "br" else inner.rstrip("\n") + "\n" if child.tag in ("div", "p", "li", "tr") else inner)
    return "".join(parts)


def root_of(page: Page, content: str | None) -> Element | None:
    """The element with the text of the page. A configured one must exist."""
    if content:
        return next(iter(page.select(content)), None)
    for query in ("main", "[role=main]", "article", "body"):
        if found := page.select(query):
            return found[0]
    return page.root


def shown(page: Page, root: Element, hides: Sequence[css.Hidden], line_of: Any) -> tuple[list[Unit], list[Unit]]:
    """Passages of the content and of the frame around it, each with everything that can hide it."""
    noise = {n.start: n.end for n in page.elements if noisy(n)}
    ranges = list(noise.items())
    codes = [n for n in root.walk() if n.tag == "pre" and not any(a.tag == "pre" for a in n.ancestors())]
    heads = {n.start: n for n in page.elements if re.fullmatch(r"h[1-6]", n.tag)}
    outside = ("nav", "footer") if root.tag != "body" else ("nav", "footer", "header", "aside")
    apart = [(n.start, n.end) for n in root.walk() if n is not root and (n.tag in (*outside, "noscript", "button") or n.attrs.get("role") == "button" or n.tag == "dialog" and "open" not in n.attrs)]
    content, frame = [], []
    head_starts = sorted(heads)
    anchors = sorted((n.start, n.end) for n in page.elements if n.tag == "a" and n.start not in noise)

    def add(form: str, text: str, start: int, end: int, attrs: Mapping[str, Any], heading: tuple[str, ...], unseen: str) -> None:
        if not text.strip():
            return
        unit = Unit(form, squash(text) if form != "code" else text.strip("\n"), _plain(form, text), line_of(start), start, heading, attrs,
                    tuple(h for h in hides if h.start <= start < h.end), unseen, end=end)
        (content if within(start) else frame).append(unit)

    def within(start: int) -> bool:
        return root.start <= start < root.end and not any(a <= start < b for a, b in apart)
    for node in codes:
        unseen = "hidden from every reader" if any(b.detail for b in page.blocks if b.status == "excluded" and node.start <= b.start < node.end and b.detail == "hidden from every reader") else ""
        add("code", _inner(node, set(noise)), node.start, node.end, {}, (), unseen)
    for block in page.blocks:
        if block.form in ("comment", "script", "style", "link", "metadata", "title", "description", "alt", "embedded") or block.form == "label" and block.attrs.get("element") == "abbr" or block.status == "excluded" and not block.detail.startswith(("hidden", "template")):
            continue
        if any(n.start <= block.start < n.end for n in codes) and block.form != "label":
            continue
        text = block.text
        if block.form == "heading" and (at := bisect_right(head_starts, block.start)):
            node = heads[head_starts[at - 1]]
            text = squash(_inner(node, set(noise))) if node.end >= block.end else text
        elif block.runs:
            text = _cut(block, ranges)
            inner = [(max(a, block.start), min(b, block.end)) for a, b in anchors if a < block.end and block.start < b]
            if inner and not within(block.start):  # A menu is no sentence. Each link stands for itself.
                at = block.start
                for a, b in [*inner, (block.end, block.end)]:
                    for x, y in ((at, a), (a, b)):
                        if x < y:
                            add(block.form, block.shown(x, y), x, y, block.attrs, block.heading, block.detail if block.status == "excluded" else "")
                    at = max(at, b)
                continue
        add(block.form, text, block.start, block.end, block.attrs, block.heading, block.detail if block.status == "excluded" else "")
    content.sort(key=lambda u: (u.start, u.end))
    _looks(root, content)
    return content, frame


def _looks(root: Element, units: Iterable[Unit]) -> None:
    """Note for each passage, in the order of the page, in which elements it stands."""
    nodes = [n for n in root.walk() if n is not root and n.tag not in _INLINE]
    way: list[Element] = []
    at = 0
    for unit in units:
        while at < len(nodes) and nodes[at].start <= unit.start:
            while way and way[-1].end <= nodes[at].start:
                way.pop()
            way.append(nodes[at])
            at += 1
        while way and way[-1].end <= unit.start:
            way.pop()
        unit.look = tuple(squash(f"{n.tag} {n.attrs.get('class', '')} {n.attrs.get('role', '')}".casefold()) for n in reversed(way))


# Pairs ------------------------------------------------------------------------------------------------------

CLOSEST = 20  # passages that share the most words are compared word by word, however long a page is


@lru_cache(maxsize=8192)
def _tokens(text: str) -> tuple[list[str], Counter[str]]:
    words = _words(text.casefold())
    return words, Counter(words)


class _Pairs:
    """Which shown passages stand for which written ones."""

    def __init__(self, left: list[Unit], right: list[Unit]):
        self.left, self.right = left, right
        self.of: dict[int, list[int]] = {}
        self.taken: set[int] = set()
        self.changed: dict[int, list[int]] = {}  # not equal, but probably meant for it

    def open_left(self) -> list[int]:
        return [i for i in range(len(self.left)) if i not in self.of]

    def open_right(self) -> list[int]:
        return [j for j in range(len(self.right)) if j not in self.taken]

    def gap(self, index: int) -> tuple[int, int]:
        """Shown passages between those of the neighbours."""
        before = next((self.of[i][-1] for i in range(index - 1, -1, -1) if i in self.of), -1)
        after = next((self.of[i][0] for i in range(index + 1, len(self.left)) if i in self.of and self.of[i][0] > before), len(self.right))
        return before + 1, after

    def equal(self) -> None:
        for tag, i1, i2, j1, _ in align([u.plain for u in self.left], [u.plain for u in self.right]):
            if tag == "equal":
                for i in range(i1, i2):
                    self.of[i] = [j1 + i - i1]
        self.taken = {j for js in self.of.values() for j in js}
        places = defaultdict(list)
        for j in self.open_right():
            places[self.right[j].plain].append(j)
        for i in self.open_left():
            if near := places.get(self.left[i].plain):
                low = self.gap(i)[0]
                self.take(i, [near.pop(min(range(len(near)), key=lambda n: abs(near[n] - low)))])

    def take(self, index: int, members: list[int], *, changed: bool = False) -> None:
        self.of[index] = members
        self.taken.update(members)
        if changed:
            self.changed[index] = members

    def parts(self) -> None:
        """One written passage can be shown in several pieces, and several in one."""
        for i in self.open_left():
            words, (low, high) = _words(self.left[i].plain), self.gap(i)
            if not words:
                continue
            far = len(words) > 3
            for j in range(low if not far else 0, high if not far else len(self.right)):
                if j in self.taken:
                    continue
                at, run = 0, []
                while j + len(run) < len(self.right) and j + len(run) not in self.taken and at < len(words):
                    piece = _words(self.right[j + len(run)].plain)
                    if words[at:at + len(piece)] != piece:
                        break
                    at += len(piece)
                    run.append(j + len(run))
                if at == len(words):
                    self.take(i, run)
                    break
        within: dict[int, list[int]] = defaultdict(list)
        for i in self.open_left():
            words, (low, high) = self.left[i].plain, self.gap(i)
            far = len(_words(words)) > 3
            for j in range(0 if far else low, len(self.right) if far else high):
                if j not in self.taken and re.search(rf"(?<!\S){re.escape(words)}(?!\S)", self.right[j].plain):
                    within[j].append(i)
                    break
        for j, members in within.items():
            rest = self.right[j].plain
            for i in members:
                rest = rest.replace(self.left[i].plain, " ", 1)
            for i in members:
                self.of[i] = [j]
            self.taken.add(j)
            if _words(rest):
                self.right.append(replace(self.right[j], text=squash(rest), plain=squash(rest)))  # what else stands there

    def cells(self) -> None:
        """Cells of the same row and column belong together, whatever they say."""
        name = lambda u: (tidy(u.attrs.get("row_name", "")), tidy(u.attrs.get("column_name", "")))  # noqa: E731
        places = {name(self.right[j]): j for j in reversed(self.open_right()) if self.right[j].attrs.get("table") and all(name(self.right[j]))}
        for i in self.open_left():
            unit = self.left[i]
            if unit.attrs.get("table") and (j := places.pop(name(unit), None)) is not None:
                self.take(i, [j], changed=True)

    def _close(self, index: int, places: Mapping[str, list[tuple[int, int]]], near: bool) -> Iterator[tuple[float, int, int, int]]:
        """Shown passages with enough of the same words in the same order, as negative likeness, distance and both numbers."""
        unit, (low, high) = self.left[index], self.gap(index)
        words, bag = _tokens(unit.plain)
        if not near and len(words) < 4:
            return
        limit = 0.7 if not near else 0.3 if unit.form == "code" else 0.5
        shared: Counter[int] = Counter()
        for word, count in bag.items():
            for j, other in places.get(word, ()):
                if not near or low <= j < high:
                    shared[j] += min(count, other)
        bounds = [(-2 * n / (len(words) + len(_tokens(self.right[j].plain)[0])), abs(j - low), j) for j, n in shared.items() if (unit.form == "code") == (self.right[j].form == "code")]
        for _, distance, j in nsmallest(CLOSEST, (x for x in bounds if -x[0] >= limit)):
            if (score := SequenceMatcher(None, words, _tokens(self.right[j].plain)[0], autojunk=False).ratio()) >= limit:
                yield -score, distance, index, j

    def alike(self) -> None:
        for near in (True, False):
            places = defaultdict(list)
            for j in self.open_right():
                for word, count in _tokens(self.right[j].plain)[1].items():
                    places[word].append((j, count))
            for _, _, i, j in sorted(x for i in self.open_left() for x in self._close(i, places, near)):
                if i not in self.of and j not in self.taken:
                    self.take(i, [j], changed=True)
        for i in self.open_left():  # A heading that got another name between the same neighbours.
            low, high = self.gap(i)
            free = [j for j in range(low, min(high, len(self.right))) if j not in self.taken]
            alone = not any(k not in self.of for k in (i - 1, i + 1) if 0 <= k < len(self.left))
            if alone and len(free) == 1 and self.left[i].form == self.right[free[0]].form == "heading":
                self.take(i, free, changed=True)


# Meaning ----------------------------------------------------------------------------------------------------

def duty(text: str, tag: str) -> Counter[str]:
    """Words that oblige, forbid, deny or restrict."""
    pack, plain = language(tag), folded(text)[0]
    found: Counter[str] = Counter()
    for pattern, name in pack.modality:
        if name in ("must", "must_not"):
            hits = re.findall(pattern, plain)
            found[name] += len(hits)
            plain = re.sub(pattern, " ", plain)
    plain = re.sub(pack.neutral, " ", plain)
    found["not"] = len(re.findall(pack.negation, plain))
    found["except"] = len(re.findall(pack.exceptions, plain))
    found["only"] = sum(len(re.findall(p, plain)) for p, name in pack.quantifiers if name == "only")
    return +found


def gravity(text: str, tag: str, notice: str = "") -> str:
    return "High" if notice in SEVERE or duty(text, tag) else "Medium"


def _values(text: str, tag: str) -> Counter[tuple[Any, ...]]:
    return Counter((f.kind, str(f.value), f.unit, f.operator, f.per) for f in facts(text, tag))


def contrast(before: str, after: str, tag: str) -> tuple[str, str, str]:
    """What kind of change it is, how grave, and the words that differ."""
    left, right = _words(before), _words(after)
    parts = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        if op != "equal":
            old, new = " ".join(left[i1:i2]), " ".join(right[j1:j2])
            parts.append(f"“{old[:80]}” became “{new[:80]}”" if old and new else f"“{old[:80]}” is missing" if old else f"“{new[:80]}” was added")
    told = ", ".join(parts[:3]) + (f" and {len(parts) - 3} more changes" if len(parts) > 3 else "")
    if _values(before, tag) != _values(after, tag):
        return "value", "High", told
    if duty(before, tag) != duty(after, tag):
        return "meaning", "High", told
    if re.sub(r"\W+", "", before).casefold() == re.sub(r"\W+", "", after).casefold():
        return "spelling", "Low", told
    return "wording", "Medium", told


# Comparison -------------------------------------------------------------------------------------------------

def quote(text: str, size: int = 160) -> str:
    text = squash(text)
    return f"“{text[:size]}{'…' if len(text) > size else ''}”"


def _hidden(unit: Unit, copies: list[Unit], tag: str) -> list[Point]:
    """Where readers do not see a passage. Another copy on the same page can make up for it."""
    severity = gravity(unit.text, tag, unit.attrs.get("notice", ""))
    lower = "Medium" if severity == "High" else "Low"
    base = dict(text=unit.text, line=unit.line, heading=unit.heading)
    if all(c.gone for c in copies):
        copy = copies[0]
        rule = next((h for h in copy.hides if h.always and not h.on_demand), None)
        return [Point("hidden", severity, told=f"{quote(unit.text)} is on the page, but {f'{rule.origin} hides it' if rule else copy.unseen or 'hidden'}", shown_line=copy.line,
                      cause=f"hidden {rule.rule}" if rule else "", **base)]
    seen, found = [c for c in copies if not c.gone], []
    widths = css.EVERYWHERE
    for copy in seen:
        widths = css.common(widths, css.joined(w for h in copy.hides if not h.on_demand for w in h.widths))
    first = seen[0]
    if widths:
        rule = next(h for h in first.hides if h.widths and not h.on_demand)
        found.append(Point("hidden", severity, told=f"{quote(unit.text)} is not shown {css.screens(widths)}, {rule.origin} hides it", shown_line=first.line, view=SCREENS, cause=f"hidden {rule.rule}", **base))
    others = {h.other for h in first.hides if h.other}
    for other in sorted(others):
        if all(any(h.other == other for h in c.hides) for c in seen):
            rule = next(h for h in first.hides if h.other == other)
            found.append(Point("hidden", lower, told=f"{quote(unit.text)} is not shown {other}, {rule.origin} hides it", shown_line=first.line, view=PRINT if other == "in print" else SETTING,
                               cause=f"hidden {rule.rule} {other}", **base))
    doubt = next((h for h in first.hides if h.unsure), None)
    if doubt and not found and all(any(h.unsure for h in c.hides) for c in seen):
        found.append(Point("hidden", "Medium", told=f"{doubt.origin} may hide {quote(unit.text)}. The selector {doubt.unsure} was not understood", open=True, cause=f"hidden {doubt.rule}", **base))
    if all(c.unseen == "hidden from assistive technology" for c in seen):
        found.append(Point("hidden", lower, told=f"{quote(unit.text)} is hidden from assistive technology", shown_line=first.line, **base))
    return found


def lost_points(left: list[Unit], lost: set[int], view: str, tag: str, told: str = "is not shown") -> list[Point]:
    """Missing passages. A whole section is one point, and so is a row of a table."""
    found, done = [], set()
    levels = {i: u.attrs["level"] for i, u in enumerate(left) if u.form == "heading"}
    for i, level in levels.items():
        if i in done or i not in lost:
            continue
        end = next((k for k in range(i + 1, len(left)) if levels.get(k, 9) <= level), len(left))
        members = [k for k in range(i + 1, end) if k in lost]
        if members and len(members) >= 0.8 * (end - i - 1):
            grave = "High" if any(gravity(left[k].text, tag, left[k].attrs.get("notice", "")) == "High" for k in members) else "Medium"
            found.append(Point("section", grave, left[i].text, f"The section {quote(left[i].text)} with {len(members)} passage{'s' if len(members) != 1 else ''} {told}", left[i].line,
                               heading=left[i].heading, view=view))
            done.update(range(i, end))
            for k in range(i + 1, end):
                if k not in lost:
                    done.discard(k)
    rows: dict[tuple[Any, ...], list[int]] = defaultdict(list)
    for i in sorted(lost - done):
        unit = left[i]
        if unit.form == "label" and unit.attrs.get("notice") and i + 1 in lost and left[i + 1].attrs.get("notice") == unit.attrs["notice"]:
            continue  # The notice itself is missing, which says more than its title.
        rows[("row", unit.attrs["table"], unit.attrs["row"]) if unit.attrs.get("table") else ("unit", i)].append(i)
    for members in rows.values():
        unit = left[members[0]]
        text = " | ".join(left[k].text for k in members)
        if unit.template:
            found.append(Point("unread", "Medium", text or unit.template, f"{quote(unit.template)} was not expanded, so its text could not be compared", unit.line, heading=unit.heading, view=view, open=True,
                               cause=f"unread {unit.template}"))
            continue
        name = {"code": "The example", "heading": "The heading", "cell": "The table row", "label": "The label", "caption": "The caption"}.get(unit.form, "The passage")
        found.append(Point("missing", gravity(text, tag, unit.attrs.get("notice", "")), text, f"{name} {quote(text)} {told}", unit.line, heading=unit.heading, view=view))
    return found


def _expanded(unit: Unit, other: str) -> str | None:
    """What stands in place of an expression, if the text around it is equal."""
    pattern, at = "", 0
    for found in _TEMPLATE.finditer(unit.plain):
        pattern += re.escape(unit.plain[at:found.start()]) + "(.{0,200}?)"
        at = found.end()
    hit = re.fullmatch(pattern + re.escape(unit.plain[at:]), other) if at else None
    return hit[1] if hit else None


def _order(left: list[Unit], pairs: _Pairs, view: str) -> list[Point]:
    """Steps of a procedure that are shown in another order."""
    lists: dict[Any, list[int]] = defaultdict(list)
    for i, unit in enumerate(left):
        if unit.form == "list_item" and unit.attrs.get("ordered") and i in pairs.of:
            lists[unit.attrs.get("list")].append(i)
    found = []
    for members in lists.values():
        places = [pairs.of[i][0] for i in members]
        wrong = next((k for k in range(1, len(places)) if places[k] < places[k - 1]), None)
        if wrong is not None:
            unit = left[members[wrong]]
            found.append(Point("order", "High", unit.text, f"The step {quote(unit.text)} is shown before {quote(left[members[wrong - 1]].text)}, in the written page it comes later", unit.line,
                               shown_line=pairs.right[places[wrong]].line, heading=unit.heading, view=view))
    return found


def _notices(left: list[Unit], pairs: _Pairs, view: str, tag: str) -> list[Point]:
    """Warnings that look like ordinary text or like a tip."""
    usual = {name for i, js in pairs.of.items() if not left[i].attrs.get("notice") for name in pairs.right[js[0]].look}
    titles = f"(?:{language(tag).notices}|{language('en').notices})(?!\\w)"
    found = []
    for i, unit in enumerate(left):
        kind = unit.attrs.get("notice")
        if kind not in SEVERE or i not in pairs.of or unit.form == "label" or i and left[i - 1].attrs.get("notice") == kind:
            continue  # Its own title or its first passage tells enough.
        at = pairs.of[i][0]
        other = pairs.right[at]
        own = [name for name in other.look if name not in usual]
        box = next((names for name in own if (names := _BOX.findall(name))), [])
        base = dict(text=unit.text, line=unit.line, shown=other.text, shown_line=other.line, heading=unit.heading, view=view)
        if box and not any(x in SEVERE for x in box) and (mild := next((x for x in box if x in _MILD), "")) and kind != "important":
            found.append(Point("notice", "High", told=f"The {kind} {quote(unit.text)} is shown as {'an' if mild == 'info' else 'a'} {mild}", cause=f"notice {kind} {mild}", **base))
        elif not box and not any(" " in name or name in _APART for name in own):
            before = pairs.right[at - 1].plain if at else ""
            if not _ICONS.search(other.text) and not any(re.match(titles, folded(text)[0]) for text in (before, other.plain)):
                found.append(Point("notice", "Medium", told=f"The {kind} {quote(unit.text)} looks like ordinary text", cause=f"notice {kind}", **base))
    return found


def _layout(unit: Unit, other: Unit) -> str:
    """Whether an example lost line breaks or indentation, which can change what it does."""
    shape = lambda text: [(len(x) - len(x.lstrip()), x.strip()) for x in text.expandtabs(4).splitlines() if x.strip()]  # noqa: E731
    before, after = shape(unit.text), shape(other.text)
    if [x for _, x in before] != [x for _, x in after]:
        return "its line breaks differ" if len(before) > 1 else ""
    margin = min((n for n, _ in before), default=0), min((n for n, _ in after), default=0)
    return "its indentation differs" if [n - margin[0] for n, _ in before] != [n - margin[1] for n, _ in after] else ""


def compare(left: list[Unit], content: list[Unit], tag: str, view: str = "", frame: Iterable[Unit] = ()) -> Compared:
    """`left` is what was written, `content` what the page has at its place, `frame` the text around it."""
    result = Compared(written=len(left))
    present = [u for u in content if not u.gone]
    absent = [u for u in content if u.gone]
    pairs = _Pairs(left, list(present))
    pairs.equal()
    pairs.parts()
    copies = defaultdict(list)
    for unit in content:
        copies[unit.plain].append(unit)
    lost, names = set(), {u.plain for u in frame}
    for i in pairs.open_left():  # Text that is on the page and hidden from everybody.
        unit = left[i]
        behind = copies.get(unit.plain) or [u for u in absent if len(_words(unit.plain)) > 3 and unit.plain in u.plain]
        if unit.plain and behind and all(u.gone for u in behind):
            result.points += [replace(p, view=view) if view and not p.view else p for p in _hidden(unit, behind, tag)]
            pairs.of[i] = [len(pairs.right)]
            pairs.right.append(behind[0])
            pairs.taken.add(len(pairs.right) - 1)
    pairs.cells()
    pairs.alike()
    for i, unit in enumerate(left):
        if i not in pairs.of:
            if unit.plain not in names or not unit.attrs.get("tab"):  # Buttons open the parts of a page.
                lost.add(i)
            continue
        others = [pairs.right[j] for j in pairs.of[i]]
        if others[0].gone:
            continue
        result.found += 1
        if i in pairs.changed:
            other = others[0]
            value = _expanded(unit, other.plain) if unit.template else None
            place = dict(line=unit.line, shown=other.text, shown_line=other.line, heading=unit.heading, view=view)
            if value is not None:
                result.points.append(Point("unread", "Medium", unit.text, f"{unit.template} is shown as {quote(value)}. The project does not say which value is right", open=True, cause=f"unread {unit.template}", **place))
            else:
                kind, severity, told = contrast(unit.plain, other.plain, tag)
                severity = "High" if severity == "Medium" and unit.attrs.get("notice") in SEVERE else "Medium" if severity == "Low" and unit.form == "code" else severity
                name = "The example" if unit.form == "code" else "The passage"
                if (mark := placeholder(other.text)) and mark not in unit.text:
                    result.points.append(Point("placeholder", "High", unit.text, f"{name} {quote(unit.text)} shows {quote(mark)}, which nobody filled in", cause=f"placeholder {mark}", **place))
                    continue
                result.points.append(Point(kind, severity, unit.text, f"{name} {quote(unit.text)} differs: {told}", open=bool(unit.template), **place))
        elif unit.form == "code" and (why := _layout(unit, others[0])) and len(others) == 1:
            strict = unit.attrs.get("info", "").split(" ")[0].casefold() in ("yaml", "yml", "python", "py", "makefile")  # There it has a meaning.
            result.points.append(Point("layout", "High" if strict else "Medium", unit.text, f"The example {quote(unit.text)} is shown, but {why}", unit.line, others[0].text, others[0].line, unit.heading, view))
        around = " ".join(o.text for o in others)
        for code in dict.fromkeys(unit.codes):
            if code not in around and tidy(code) in tidy(around):
                result.points.append(Point("layout", "Medium", code, f"{quote(code)} is shown with other characters, so a copy of it does not work", unit.line, others[0].text, others[0].line, unit.heading, view))
        for other in others:
            same = [c for c in copies.get(other.plain, ()) if not c.gone] or [other]
            if hides := _hidden(unit, same, tag):
                result.points += [replace(p, view=view) if view and not p.view else p for p in hides]
                break
    result.points += lost_points(left, lost, view, tag) + _order(left, pairs, view) + _notices(left, pairs, view, tag)
    known = {u.plain for u in left}
    texts = " ".join(u.plain for u in left)
    notices = language(tag).notices
    for j in pairs.open_right():
        unit = pairs.right[j]
        if unit.plain in known or len(_words(unit.plain)) > 2 and unit.plain in texts or _NUMBERS.fullmatch(unit.text) or not re.search(r"\w", unit.plain):
            continue  # A table of contents, a repeated heading or line numbers.
        if re.fullmatch(notices, folded(unit.plain.rstrip(":"))[0]):
            continue
        result.extra.append(unit)
    return result


def placeholder(text: str) -> str:
    """An expression or an error that a generator left behind."""
    found = _PLACEHOLDER.search(text)
    return squash(found[0])[:120] if found else ""


def failed(titles: Iterable[str], tag: str) -> str:
    """The title of an error page, as servers and generators write it."""
    return next((t for t in titles if re.search(language(tag).errors, folded(tidy(t))[0]) or re.search(language("en").errors, folded(tidy(t))[0])), "")
