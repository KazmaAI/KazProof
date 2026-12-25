"""Read static HTML into blocks and elements. Scripts never run and nothing is fetched."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cached_property
from html import unescape
from html.parser import HTMLParser
import re
from typing import Any

from ..domain.errors import InvalidInput
from .regions import Block, Document, Outline, Visible
from .text import Text, squash

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
OPTIONAL_END = {"p", "li", "td", "th", "tr", "dt", "dd", "option", "thead", "tbody", "tfoot", "colgroup", "html", "body", "head"}
CLOSES = {"li": {"li"}, "td": {"td", "th"}, "th": {"td", "th"}, "tr": {"tr", "td", "th"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"},
          "option": {"option"}, "tbody": {"thead", "tr", "td", "th", "tbody"}, "tfoot": {"tbody", "tr", "td", "th"}}
BLOCK = {"address", "article", "aside", "blockquote", "body", "details", "dialog", "dd", "div", "dl", "dt", "fieldset", "figcaption",
         "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "head", "header", "hgroup", "hr", "html", "li", "main", "nav",
         "ol", "p", "pre", "section", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul", "caption", "title", "button", "label",
         "legend", "option", "summary", "select", "textarea", "colgroup", "template", "noscript", "optgroup"}
FORMS = {**{f"h{n}": "heading" for n in range(1, 7)}, "li": "list_item", "dt": "list_item", "dd": "list_item", "td": "cell", "th": "cell",
         "pre": "code", "caption": "caption", "figcaption": "caption", "title": "title", "button": "label", "label": "label",
         "legend": "label", "option": "label", "summary": "label", "textarea": "label"}
AREAS = {"nav": "navigation", "header": "header", "footer": "footer", "aside": "aside"}
EMBEDDED = {"iframe", "object", "embed", "canvas", "video", "audio", "svg", "math"}
TEXT_ATTRIBUTES = {"alt": "alt", "aria-label": "label", "placeholder": "label", "title": "label", "aria-description": "label"}
_ENTITY = re.compile(r"&(?:#\d+|#[xX][0-9a-fA-F]+|\w+);")
_ATTRIBUTE = re.compile(r"""([^\s"'<>/=]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""")


@dataclass
class Piece:
    """Text as shown, with the source it came from."""

    text: str
    start: int
    width: int


@dataclass
class Element:
    tag: str
    attrs: dict[str, str]
    start: int
    end: int
    inner: int
    parent: Element | None = None
    children: list[Element | Piece] = field(default_factory=list)
    places: dict[str, tuple[int, int]] = field(default_factory=dict)
    unseen: str | None = field(default=None, repr=False, compare=False)  # what `hidden` found, once the page is read

    def walk(self) -> Iterator[Element]:
        waiting = [self]
        while waiting:
            node = waiting.pop()
            yield node
            waiting += [c for c in reversed(node.children) if isinstance(c, Element)]

    def ancestors(self) -> Iterator[Element]:
        node = self.parent
        while node is not None:
            yield node
            node = node.parent

    def text(self) -> str:
        return "".join(c.text if isinstance(c, Piece) else " " if c.tag == "br" else c.text() for c in self.children)


def _words(node: Element) -> bool:
    """Whether a drawing shows text. Most of them are small signs beside a word."""
    return any(bool(c.text.strip()) if isinstance(c, Piece) else c.tag not in ("style", "script") and _words(c) for c in node.children)


class _Tree(HTMLParser):
    def __init__(self, source: str, offset: int):
        super().__init__(convert_charrefs=False)
        self.source, self.shift = source, offset
        self.lines = [0, *(m.end() for m in re.finditer("\n", source))]
        self.root = Element("#root", {}, offset, offset + len(source), offset)
        self.open = self.root
        self.depth = 0
        self.problems: list[Block] = []
        self.comments: list[Block] = []
        self.feed(source)
        self.close()
        while self.open is not self.root:
            self._leave(offset + len(source), implied=self.open.tag in OPTIONAL_END)

    def here(self) -> int:
        line, column = self.getpos()
        return self.shift + self.lines[line - 1] + column

    def _problem(self, start: int, end: int, detail: str) -> None:
        self.problems.append(Block("html", start, end, status="malformed", detail=detail))

    def _leave(self, end: int, *, implied: bool) -> None:
        if not implied:
            self._problem(self.open.start, self.open.inner, f"<{self.open.tag}> is never closed")
        self.open.end = end
        self.open = self.open.parent
        self.depth -= 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        start = self.here()
        raw = self.get_starttag_text() or ""
        if tag in BLOCK and self.open.tag == "p":
            self._leave(start, implied=True)
        while self.open.tag in CLOSES.get(tag, ()):
            self._leave(start, implied=True)
        node = Element(tag, {k: v or "" for k, v in reversed(attrs)}, start, start + len(raw), start + len(raw), self.open)
        for found in _ATTRIBUTE.finditer(raw, len(tag) + 1):
            group = next(g for g in (2, 3, 4) if found[g] is not None)
            node.places.setdefault(found[1].lower(), (start + found.start(group), start + found.end(group)))
        self.open.children.append(node)
        if tag not in VOID:
            if self.depth > 400:
                raise InvalidInput("the page is nested too deeply")
            self.open = node
            self.depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.open.tag == tag:
            self._leave(self.open.inner, implied=True)

    def handle_endtag(self, tag: str) -> None:
        start = self.here()
        end = self.source.find(">", start - self.shift) + 1 + self.shift
        node: Element | None = self.open
        while node is not None and node.tag != tag:
            node = node.parent
        if node is None:
            if tag != "p":
                self._problem(start, end, f"</{tag}> closes nothing")
            return
        while self.open is not node:
            self._leave(start, implied=self.open.tag in OPTIONAL_END)
        self._leave(end, implied=True)

    def handle_data(self, data: str) -> None:
        self.open.children.append(Piece(data, self.here(), len(data)))

    def _reference(self, raw: str) -> None:
        start = self.here()
        if self.source.startswith(raw + ";", start - self.shift):
            raw += ";"
        self.open.children.append(Piece(unescape(raw), start, len(raw)))

    def handle_entityref(self, name: str) -> None:
        self._reference("&" + name)

    def handle_charref(self, name: str) -> None:
        self._reference("&#" + name)

    def handle_comment(self, data: str) -> None:
        start = self.here()
        end = self.source.find(">", start - self.shift + 4 + len(data) - 2) + 1
        self.comments.append(Block("comment", start, self.shift + (end or len(self.source)), squash(data), status="excluded", detail="comment"))


def _unseen(item: Element) -> str:
    if item.attrs:
        style = re.sub(r"\s", "", item.attrs.get("style", "")).casefold()
        if "hidden" in item.attrs or "display:none" in style or "visibility:hidden" in style:
            return "hidden from every reader"
        if item.attrs.get("aria-hidden") == "true":
            return "hidden from assistive technology"
    return "template content" if item.tag == "template" else ""


def hidden(node: Element) -> str:
    """Why nobody sees an element. The nearest reason counts."""
    path = []
    item: Element | None = node
    while item is not None and item.unseen is None:
        path.append(item)
        item = item.parent
    why = item.unseen if item is not None else ""
    for item in reversed(path):
        item.unseen = why = _unseen(item) or why or ""
    return why or ""


def _item(node: Element) -> dict[str, Any]:
    """Position of a list item, with the number that a browser shows."""
    parent, ordinal = node.parent, None
    ordered = parent is not None and parent.tag == "ol"
    if ordered:
        first = parent.attrs.get("start", "1")
        ordinal = int(first) - 1 if re.fullmatch(r"-?\d{1,6}", first) else 0
        for sibling in (c for c in parent.children if isinstance(c, Element) and c.tag == "li"):
            own = sibling.attrs.get("value", "")
            ordinal = int(own) if re.fullmatch(r"-?\d{1,6}", own) else ordinal + 1
            if sibling is node:
                break
    outer = [a for a in node.ancestors() if a.tag == "li"]
    return {"ordered": ordered, "ordinal": ordinal, "list": parent.start if parent else node.start, "item": node.start,
            "within": outer[0].start if outer else None, "depth": len(outer) + 1}


class Page:
    """Elements and blocks of one HTML text or fragment."""

    def __init__(self, source: str, offset: int = 0, outline: Outline | None = None, attrs: dict[str, Any] | None = None):
        tree = _Tree(source, offset)
        self.root, self.problems = tree.root, tree.problems
        self.source, self.offset = source, offset
        self.outline = outline or Outline()
        self.base = attrs or {}
        self.blocks: list[Block] = list(tree.comments)
        self.tables = 0
        self.pictures: list[tuple[str, str, bool]] = []
        shown = [(offset, offset), *((p.start, p.start + p.width) for p in self._pieces(self.root)), (offset + len(source),) * 2]
        self.markup = [(a[1], b[0]) for a, b in zip(shown, shown[1:]) if a[1] < b[0]]
        self._emit(self.root, {})
        self.blocks.sort(key=lambda b: (b.start, b.end))

    @cached_property
    def elements(self) -> list[Element]:
        """All elements in the order of the text."""
        return list(self.root.walk())

    def _pieces(self, node: Element) -> Iterator[Piece]:
        for child in node.children:
            if isinstance(child, Piece):
                yield child
            else:
                yield from self._pieces(child)

    def _raw(self, start: int, end: int) -> str:
        return self.source[start - self.offset:end - self.offset]

    def _add(self, form: str, node: Element, start: int, end: int, text: str, attrs: dict[str, Any], runs=(), status="parsed", detail="") -> None:
        if status == "parsed" and (why := hidden(node)):
            status, detail = "excluded", why
        self.blocks.append(Block(form, start, end, text, self.outline.chain, status, detail, {**self.base, **attrs}, tuple(runs)))

    def _value(self, form: str, node: Element, name: str, attrs: dict[str, Any]) -> None:
        """Text of an attribute. Entities keep their own source range."""
        start, end = node.places[name]
        shown, at = Visible(), start
        for found in _ENTITY.finditer(raw := self._raw(start, end)):
            shown.add(raw[at - start:found.start()], at)
            shown.add(unescape(found[0]), start + found.start(), len(found[0]))
            at = start + found.end()
        shown.add(raw[at - start:], at)
        self._add(form, node, start, end, shown.text, attrs, shown.runs)

    def _attributes(self, node: Element, attrs: dict[str, Any]) -> None:
        for name, form in TEXT_ATTRIBUTES.items():
            if node.attrs.get(name, "").strip() and name in node.places:
                self._value(form, node, name, {**attrs, "attribute": name, "element": node.tag})
        if node.tag == "img" and node.attrs.get("src") and not hidden(node):
            self.pictures.append((node.attrs["src"], str(attrs.get("area") or ""), not node.attrs.get("alt", "x").strip()))
        if node.tag == "img" and "alt" not in node.attrs:
            self._add("alt", node, node.start, node.inner, "", {**attrs, "missing": True, "element": "img", "src": node.attrs.get("src", "")})
        elif node.tag == "input" and node.attrs.get("value", "").strip() and node.attrs.get("type") in ("button", "submit", "reset"):
            self._value("label", node, "value", {**attrs, "attribute": "value", "element": "input"})
        elif node.tag == "a" and node.attrs.get("href"):
            self._add("link", node, node.start, node.end, squash(node.text()), {**attrs, "href": node.attrs["href"]})
        elif node.tag == "meta" and node.attrs.get("content", "").strip() and "content" in node.places:
            name = node.attrs.get("name") or node.attrs.get("property") or node.attrs.get("http-equiv") or "meta"
            form = "description" if name.rpartition(":")[2] == "description" else "title" if name.endswith(":title") else "metadata"
            self._value(form, node, "content", {**attrs, "name": name})
        elif node.tag == "link" and node.attrs.get("href"):
            self._add("metadata", node, node.start, node.inner, node.attrs["href"],
                      {**attrs, "name": node.attrs.get("rel", "link"), "language": node.attrs.get("hreflang")})

    def _emit(self, node: Element, attrs: dict[str, Any]) -> None:
        """Blocks of a block-level element. Inline children join the text around them."""
        if node.tag in AREAS:
            attrs = {**attrs, "area": AREAS[node.tag]}
        if node.attrs.get("lang"):
            attrs = {**attrs, "language": node.attrs["lang"]}
        if node.attrs.get("role") in ("alert", "note", "status") or "warning" in node.attrs.get("class", "").casefold().split():
            attrs = {**attrs, "notice": node.attrs.get("role") or "warning"}
        if node.attrs.get("id"):
            attrs = {**attrs, "id": node.attrs["id"]}
        if node.tag == "li":
            attrs = {**attrs, **_item(node)}
        elif node.tag == "dd" and node.parent is not None:
            before = [c for c in node.parent.children if isinstance(c, Element) and c.tag == "dt" and c.start < node.start]
            attrs = {**attrs, "term": squash(before[-1].text())} if before else attrs
        elif node.tag == "details" and (summary := next((c for c in node.children if isinstance(c, Element) and c.tag == "summary"), None)):
            attrs = {**attrs, "summary": squash(summary.text())}
        if node.tag == "table":
            self._table(node, attrs)
            return
        form = FORMS.get(node.tag, "paragraph")
        inline = Visible()
        span: list[int] = []

        def flush() -> None:
            text = inline.text
            if text.strip():
                extra = {"level": int(node.tag[1])} if form == "heading" else {}
                if form == "code":
                    found = next((c for c in node.walk() if c.attrs.get("class", "").startswith("language-")), None)
                    extra = {"info": found.attrs["class"][9:].split()[0]} if found else {}
                shown = text if form == "code" else squash(text)
                chain = self.outline.enter(extra["level"], shown) if form == "heading" else self.outline.chain
                self._add(form, node, span[0], span[1], text, {**attrs, **extra}, inline.runs)
                self.blocks[-1].codes = tuple(inline.codes)
                if form == "heading":
                    self.blocks[-1].heading = chain
                    self.blocks[-1].text = shown
                    self.blocks[-1].runs = ()
            inline.__init__()
            span.clear()

        def gather(item: Element) -> None:
            for child in item.children:
                if isinstance(child, Piece):
                    if child.text.strip():
                        span[:] = [span[0] if span else child.start, child.start + child.width]
                    inline.add(child.text, child.start, child.width)
                    continue
                self._attributes(child, attrs)
                if child.tag in ("script", "style"):
                    kind = "metadata" if child.attrs.get("type") == "application/ld+json" else child.tag
                    self._add(kind, child, child.start, child.end, child.text() if kind == "metadata" else "", attrs,
                              status="parsed" if kind == "metadata" else "excluded", detail="" if kind == "metadata" else "not reader text")
                elif child.tag == "svg" and not _words(child):
                    self._add("embedded", child, child.start, child.end, "", {**attrs, "element": "svg"}, status="excluded", detail="a drawing without words")
                elif child.tag in EMBEDDED:
                    self._add("embedded", child, child.start, child.end, "", {**attrs, "element": child.tag, "src": child.attrs.get("src", "")},
                              status="unsupported", detail=f"content inside <{child.tag}> was not inspected")
                elif child.tag == "br":
                    inline.add("\n", child.start, child.inner - child.start)
                elif child.tag in BLOCK:
                    flush()
                    self._emit(child, attrs)
                elif hidden(child) and not hidden(item):
                    flush_text = squash(child.text())
                    if flush_text:
                        self._add(form, child, child.start, child.end, flush_text, attrs)
                else:
                    first = inline.length
                    gather(child)
                    if child.tag in ("code", "kbd", "samp", "var") and inline.length > first:
                        inline.codes.append((first, inline.length))
        gather(node)
        flush()

    def _table(self, node: Element, attrs: dict[str, Any]) -> None:
        self.tables += 1
        number = self.tables
        header: list[str] = []
        index = 0
        for item in node.walk():
            if item.tag == "caption":
                self._emit(item, {**attrs, "table": number})
            if item.tag != "tr" or next(a for a in item.ancestors() if a.tag == "table") is not node:
                continue
            cells = [c for c in item.children if isinstance(c, Element) and c.tag in ("td", "th")]
            texts = [squash(c.text()) for c in cells]
            is_header = not header and (item.parent.tag == "thead" or all(c.tag == "th" for c in cells))
            for column, cell in enumerate(cells):
                place = {"table": number, "row": index, "column": column, "header": is_header, "column_name": header[column] if column < len(header) else "",
                         "row_name": "" if is_header else texts[0]}
                before = len(self.blocks)
                self._emit(cell, {**attrs, **place})
                if len(self.blocks) == before:
                    self._add("cell", cell, cell.start, cell.end, "", {**attrs, **place})
                if "colspan" in cell.attrs or "rowspan" in cell.attrs:
                    self.problems.append(Block("cell", cell.start, cell.end, status="unsupported",
                                               detail="merged cells were not mapped to rows and columns"))
            if is_header:
                header = texts
            index += 1

    def select(self, query: str) -> list[Element]:
        """Elements for selectors such as `#limits`, `main p.note` or `[data-id=retention]`."""
        steps = []
        for part in re.findall(r"(?:\[[^\]]*\]|[^\s\[])+", query):
            found = re.fullmatch(r"([A-Za-z][\w-]*|\*)?((?:#[\w:.-]+?|\.[\w-]+|\[[\w:-]+(?:=[^\]]*)?\])*)", part)
            if not found or not part:
                raise InvalidInput(f"unsupported element selector {part!r}")
            steps.append(((found[1] or "*").lower(), _tests(found[2])))
        if not steps:
            raise InvalidInput("an element selector cannot be empty")

        def match(node: Element, step) -> bool:
            tag, tests = step
            return node.tag != "#root" and tag in ("*", node.tag) and all(
                node.attrs.get("id") == value if mark == "#" else value in node.attrs.get("class", "").split() if mark == "."
                else value[0] in node.attrs and value[1] in (None, node.attrs[value[0]]) for mark, value in tests)

        def reaches(node: Element, rest) -> bool:
            if not rest:
                return True
            return any(match(a, rest[-1]) and reaches(a, rest[:-1]) for a in node.ancestors())
        return [n for n in self.root.walk() if match(n, steps[-1]) and reaches(n, steps[:-1])]


def _tests(text: str) -> list[tuple[str, Any]]:
    result: list[tuple[str, Any]] = []
    for found in re.finditer(r"([#.])([\w:-]+)|\[([\w:-]+)(?:=[\"']?([^\]\"']*)[\"']?)?\]", text):
        result.append((found[1], found[2]) if found[1] else ("[", (found[3].lower(), found[4])))
    return result


def parse_html(text: Text) -> Document:
    page = Page(text.text)
    return Document("html", text, page.blocks, problems=page.problems, markup=page.markup, pictures=page.pictures)
