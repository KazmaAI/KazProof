"""Read Markdown into blocks. Directives and components that this reader cannot expand stay visible as unsupported."""
from __future__ import annotations

from bisect import bisect_left
from html import unescape
import re
from typing import Any

from ..domain.errors import InvalidInput
from .html import Page
from .regions import Block, Document, Outline, Visible
from .structured import Malformed, Node, parse_toml, parse_yaml
from .text import Text, squash

Line = tuple[int, int]
DEEPEST = 100  # lists, quotes and containers in each other
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})[ \t]*([^`]*)$")
_ATX = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_RULE = re.compile(r" {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_ITEM = re.compile(r"( {0,3})([-*+]|(\d{1,9})[.)])([ \t]+|$)")
_SETEXT = re.compile(r" {0,3}(=+|-+)[ \t]*$")
_DELIMITER = re.compile(r"\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
_HTML = re.compile(r" {0,3}</?([a-z][a-z0-9-]*)(?=[\s/>]|$)")
_COMPONENT = re.compile(r" {0,3}</?([A-Z][\w.]*)(?=[\s/>]|$)")
_DEFINITION = re.compile(r" {0,3}\[(?!\^)([^\]]+)\]:[ \t]*(\S+)(?:[ \t]+([\"'(].+[\"')])[ \t]*$)?")
_FOOTNOTE = re.compile(r" {0,3}\[\^([^\]]+)\]:[ \t]*")
_DIRECTIVE = re.compile(r"[ \t]*(?::{3,}\s*(\{?[\w-]+)?.*|!!!\s*([\w-]+).*|\?\?\?\+?\s*([\w-]+).*|===[!+]?\s+(?=(\")[^\"]+\").*)$")
_TEMPLATE = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.S)
_HIDDEN = re.compile(r"<([a-z][a-z0-9-]*)\b[^>]*?(?:\shidden\b|display:\s*none|visibility:\s*hidden|aria-hidden=[\"']?true)")
_ALERT = re.compile(r"\s*\[!(\w+)\]\s*$")
_BLOCK_TAGS = {"address", "article", "aside", "blockquote", "body", "center", "details", "dialog", "dd", "div", "dl", "dt", "fieldset",
               "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "head", "header", "hr", "html", "iframe", "li",
               "link", "main", "menu", "meta", "nav", "ol", "p", "section", "summary", "table", "tbody", "td", "tfoot", "th", "thead",
               "title", "tr", "ul", "pre", "script", "style", "textarea", "img", "picture", "video", "source", "svg"}
_CLOSED_BY = {"{{": "}}", "{%": "%}", "<!--": "-->"}
_INLINE = re.compile(r"""(?P<escape>\\[!-/:-@\[-`{-~\n])|(?P<ticks>`+)|(?P<until>\{\{|\{%|<!--)
    |(?P<auto><(?:[A-Za-z][A-Za-z0-9+.-]*:[^\s<>]*|[^\s<>@]+@[\w.-]+)>)|(?P<tag></?[A-Za-z][^<>]*>)|(?P<entity>&(?:\#\d+|\#[xX][0-9a-fA-F]+|\w+);)
    |(?P<note>\[\^[^\]\s]+\])|(?P<image>!\[)|(?P<open>\[)|(?P<close>\])|(?P<mark>\*{1,3}|_{1,3}|~~)""", re.X | re.S)
_BARS = re.compile(r"\\.|(?P<ticks>`+)|(?P<bar>\|)")
_TICKS = re.compile(r"(?<!`)`+")
_TARGET = re.compile(r"""\(\s*(<[^>]*>|[^\s()]*(?:\([^\s()]*\)[^\s()]*)*)(?:\s+("[^"]*"|'[^']*'|\([^)]*\)))?\s*\)""")


class _Reader:
    def __init__(self, text: Text, *, components: bool, front: bool = True):
        self.text, self.components = text, components
        self.source = text.text
        self.outline = Outline()
        self.blocks: list[Block] = []
        self.problems: list[Block] = []
        self.references: dict[str, str] = {}
        self.markup: list[Line] = []
        self.tables = self.depth = 0
        self.closers: dict[int, dict[int, int]] = {}
        self.data: Node | None = None
        lines = [(s, e) for s, e in zip(text.starts, text.ends)]
        lines = self.front(lines) if front else lines
        for start, end in lines:
            if found := _DEFINITION.match(self.source, start, end):
                self.references.setdefault(squash(found[1]).casefold(), found[2])
        self.parse(lines, {})
        self.blocks.sort(key=lambda b: (b.start, b.end))

    # Structure ------------------------------------------------------------------------------

    def front(self, lines: list[Line]) -> list[Line]:
        mark = self.raw(lines[0]).rstrip() if lines else ""
        if mark not in ("---", "+++"):
            return lines
        close = next((i for i in range(1, len(lines)) if self.raw(lines[i]).rstrip() == mark), None)
        if close is None:
            return lines
        start, end = lines[0][0], lines[close][1]
        first = lines[1][0] if close > 1 else lines[close][0]
        body = self.source[first:lines[close][0]]
        try:
            self.data = (parse_yaml if mark == "---" else parse_toml)(body)
        except Malformed as error:
            self.problem("front_matter", first + error.position, end, str(error), "malformed")
        else:
            for key, node in self.data.leaves():
                if isinstance(node.value, str) and node.value.strip():
                    form = {"title": "title", "description": "description"}.get(key, "metadata")
                    self.add(form, first + node.start, first + node.end, node.value, {"key": key})
        self.add("front_matter", start, end, "", {}, status="excluded" if self.data else "malformed", detail="page settings")
        return lines[close + 1:]

    def raw(self, line: Line) -> str:
        return self.source[line[0]:line[1]]

    def add(self, form: str, start: int, end: int, text: str, attrs: dict[str, Any], runs=(), status: str = "parsed", detail: str = "") -> Block:
        block = Block(form, start, end, text, self.outline.chain, status, detail, attrs, tuple(runs))
        self.blocks.append(block)
        return block

    def problem(self, form: str, start: int, end: int, detail: str, status: str = "unsupported") -> None:
        self.problems.append(Block(form, start, end, status=status, detail=detail, heading=self.outline.chain))

    def starts_block(self, line: str) -> bool:
        item = _ITEM.match(line)
        return bool(_FENCE.match(line) or _ATX.match(line) or _RULE.match(line) or line.lstrip().startswith((">", "<!--"))
                    or item and item[4] and (item[3] is None or item[3] == "1") or _DIRECTIVE.match(line)
                    or (found := _HTML.match(line)) and found[1] in _BLOCK_TAGS or _COMPONENT.match(line))

    def parse(self, lines: list[Line], attrs: dict[str, Any], form: str = "paragraph") -> None:
        if self.depth > DEEPEST:
            raise InvalidInput("the page is nested too deeply")
        self.depth += 1
        self.read(lines, attrs, form)
        self.closers.pop(id(lines), None)
        self.depth -= 1

    def read(self, lines: list[Line], attrs: dict[str, Any], form: str) -> None:
        at, group = 0, None  # ordered or not, start of the list that the last item belongs to
        while at < len(lines):
            line = self.raw(lines[at])
            if not line.strip():
                at += 1
                continue
            start, end = lines[at]
            item = _ITEM.match(line) if not _RULE.match(line) else None
            group = (group if group and group[0] == (item[3] is not None) else (item[3] is not None, start)) if item else None
            indent = len(line) - len(line.lstrip(" "))
            if line[0] == "\t" or indent >= 4:
                last = at
                while last + 1 < len(lines) and (not self.raw(lines[last + 1]).strip() or re.match(r" {4}|\t", self.raw(lines[last + 1]))):
                    last += 1
                while not self.raw(lines[last]).strip():
                    last -= 1
                body = "\n".join(re.sub(r"^( {4}|\t)", "", self.raw(x)) for x in lines[at:last + 1])
                self.add("code", start, lines[last][1], body, {**attrs, "info": ""})
                at = last + 1
            elif found := _FENCE.match(line):
                at = self.fence(lines, at, found, attrs)
            elif found := _ATX.match(line):
                body = found[2] or ""
                anchor = re.search(r"\s*\{#([\w:.-]+)\}$", body)
                first = start + (found.start(2) if found[2] else found.end())
                self.heading(first, first + (anchor.start() if anchor else len(body)), start, end, len(found[1]),
                             {**attrs, "id": anchor[1]} if anchor else attrs)
                at += 1
            elif line.lstrip().startswith("<!--"):
                at = self.comment(lines, at, attrs)
            elif _RULE.match(line):
                at += 1
            elif line.lstrip().startswith(">"):
                at = self.quote(lines, at, attrs)
            elif item:
                at = self.item(lines, at, {**attrs, "list": group[1]})
            elif found := _DIRECTIVE.match(line):
                at = self.directive(lines, at, found, attrs)
            elif (found := _HTML.match(line)) and found[1] in _BLOCK_TAGS:
                at = self.html(lines, at, found[1], attrs)
            elif _COMPONENT.match(line) or self.components and re.match(r"(import|export)\s", line):
                self.problem("component", start, end, "this component or script line was not expanded")
                at += 1
            elif re.fullmatch(r"\s*(?:\{\{.*\}\}|\{%.*%\})\s*", line):
                self.problem("template", start, end, "this template instruction was not expanded")
                at += 1
            elif found := _FOOTNOTE.match(line):
                last = at
                while last + 1 < len(lines) and self.raw(lines[last + 1]).startswith("    "):
                    last += 1
                self.markup.append((start, start + found.end()))
                self.prose("footnote", [(start + found.end(), end), *lines[at + 1:last + 1]], {**attrs, "note": found[1]})
                at = last + 1
            elif found := _DEFINITION.match(line):
                self.add("link", start, end, found[1], {**attrs, "href": found[2], "definition": True})
                if found[3]:
                    self.tooltip(start + found.start(3), start + found.end(3), attrs)
                at += 1
            elif "|" in line and at + 1 < len(lines) and _DELIMITER.match(self.raw(lines[at + 1])) \
                    and len(self.split(lines[at])) == len(self.split(lines[at + 1])):
                at = self.table(lines, at, attrs)
            else:
                at = self.paragraph(lines, at, attrs, form)

    def paragraph(self, lines: list[Line], at: int, attrs: dict[str, Any], form: str) -> int:
        last = at
        while last + 1 < len(lines):
            line = self.raw(lines[last + 1])
            if found := _SETEXT.match(line):
                self.heading(lines[at][0], lines[last][1], lines[at][0], lines[last + 1][1], 1 if found[1][0] == "=" else 2, attrs)
                return last + 2
            if not line.strip() or self.starts_block(line):
                break
            last += 1
        self.prose(form, lines[at:last + 1], attrs)
        return last + 1

    def heading(self, first: int, last: int, start: int, end: int, level: int, attrs: dict[str, Any]) -> None:
        shown = Visible()
        self.inline(first, last, shown, attrs)
        text = squash(shown.text)
        chain = self.outline.enter(level, text)
        self.blocks.append(Block("heading", start, end, text, chain, attrs={**attrs, "level": level}))

    def prose(self, form: str, lines: list[Line], attrs: dict[str, Any]) -> None:
        shown = Visible()
        lines = [(s + len(self.source[s:e]) - len(self.source[s:e].lstrip()), e) for s, e in lines]
        lines = [x for x in lines if x[0] < x[1]]
        if not lines:
            return
        joined = all(b[0] - a[1] <= 2 for a, b in zip(lines, lines[1:]))
        if joined:
            self.inline(lines[0][0], lines[-1][1], shown, attrs)
        else:
            for index, (start, end) in enumerate(lines):
                if index:
                    shown.add("\n", lines[index - 1][1], start - lines[index - 1][1])
                self.inline(start, end, shown, attrs)
        if shown.text.strip():
            self.add(form, lines[0][0], lines[-1][1], shown.text, attrs, shown.runs).codes = tuple(shown.codes)

    def fence(self, lines: list[Line], at: int, found: re.Match[str], attrs: dict[str, Any]) -> int:
        mark, info = found[1], found[2].strip()
        close = next((i for i in range(at + 1, len(lines))
                      if re.fullmatch(rf" {{0,3}}{re.escape(mark[0])}{{{len(mark)},}}[ \t]*", self.raw(lines[i]))), None)
        last = len(lines) if close is None else close
        body = lines[at + 1:last]
        text = "\n".join(self.raw(x) for x in body)
        first, end = (body[0][0], body[-1][1]) if body else (lines[at][1], lines[at][1])
        self.markup.append(lines[at])
        self.add("code", first, end, text, {**attrs, "info": info.split()[0] if info else "", "fence": info},
                 ((0, first, len(text)),) if self.source[first:end] == text else ())
        if close is None:
            self.problem("code", lines[at][0], lines[-1][1], "the code fence is never closed", "malformed")
        return last + 1

    def comment(self, lines: list[Line], at: int, attrs: dict[str, Any]) -> int:
        start = lines[at][0]
        close = self.source.find("-->", start, lines[-1][1])
        if close < 0:
            self.problem("comment", start, lines[-1][1], "the comment is never closed", "malformed")
            return len(lines)
        last = next(i for i in range(at, len(lines)) if lines[i][1] >= close)
        body = self.source[start:close + 3]
        self.add("comment", start, close + 3, squash(body.strip().removeprefix("<!--").removesuffix("-->")), attrs, status="excluded", detail="comment")
        rest = (close + 3, lines[last][1])
        if self.raw(rest).strip():
            self.prose("paragraph", [rest], attrs)
        return last + 1

    def quote(self, lines: list[Line], at: int, attrs: dict[str, Any]) -> int:
        inner, last = [], at
        while last < len(lines):
            line = self.raw(lines[last])
            if found := re.match(r" {0,3}> ?", line):
                inner.append((lines[last][0] + found.end(), lines[last][1]))
            elif line.strip() and self.raw(inner[-1]).strip() and not self.starts_block(line):
                inner.append(lines[last])
            else:
                break
            last += 1
        if inner and (alert := _ALERT.match(self.raw(inner[0]))):
            self.markup.append(inner[0])
            attrs, inner = {**attrs, "notice": alert[1].casefold()}, inner[1:]
        self.parse(inner, {**attrs, "quoted": True})
        return last

    def item(self, lines: list[Line], at: int, attrs: dict[str, Any]) -> int:
        line = self.raw(lines[at])
        found = _ITEM.match(line)
        content = found.end() if 0 < len(found[4].expandtabs(4)) <= 4 else found.end(2) + 1
        inner, last = [(min(lines[at][0] + content, lines[at][1]), lines[at][1])], at + 1
        while last < len(lines):
            line = self.raw(lines[last])
            own = len(line) - len(line.lstrip(" "))
            if not line.strip():
                following = next((self.raw(x) for x in lines[last:] if self.raw(x).strip()), "")
                if len(following) - len(following.lstrip(" ")) < content:
                    break
                inner.append((lines[last][1], lines[last][1]))
            elif own >= content or line[0] == "\t":
                inner.append((lines[last][0] + (1 if line[0] == "\t" else content), lines[last][1]))
            elif self.raw(inner[-1]).strip() and not self.starts_block(line) and not _ITEM.match(line):
                inner.append(lines[last])
            else:
                break
            last += 1
        place = {**attrs, "ordered": found[3] is not None, "ordinal": int(found[3]) if found[3] else None, "item": lines[at][0],
                 "within": attrs.get("item"), "depth": attrs.get("depth", 0) + 1}
        self.markup.append((lines[at][0], lines[at][0] + found.end()))
        if task := re.match(r"\[([ xX])\]\s", self.raw(inner[0])):
            place["done"] = task[1] != " "
            self.markup.append((inner[0][0], inner[0][0] + task.end()))
            inner[0] = (inner[0][0] + task.end(), inner[0][1])
        self.parse(inner, place, "list_item")
        return last

    def directive(self, lines: list[Line], at: int, found: re.Match[str], attrs: dict[str, Any]) -> int:
        """Admonition containers and tabs. Their content is read, the marker line itself is not text."""
        name = (found[1] or found[2] or found[3] or "").strip("{}").casefold()
        last = at + 1
        begin, end = lines[at]
        if found[4]:
            title = self.source[begin + found.start(4) + 1:end].partition('"')[0]
            attrs = {**attrs, "tab": title}
            self.prose("label", [(begin + found.start(4) + 1, begin + found.start(4) + 1 + len(title))], attrs)
            self.markup += [(begin, begin + found.start(4) + 1), (begin + found.start(4) + 1 + len(title), end)]
            return self.indented(lines, last, attrs)
        if found[1] is None and not name:
            return last  # A lone closing marker.
        group = next(g for g in (1, 2, 3) if found[g])
        self.markup.append((begin, begin + found.end(group)))
        rest = re.compile(r"[ \t}+]*(?:\{[^}]*\})?[ \t]*").match(self.source, begin + found.end(group), end)
        title = (rest.end(), end)
        self.markup.append(rest.span())
        while title[0] < title[1] and (self.source[title[0]], self.source[title[1] - 1]) in (('"', '"'), ("[", "]")):
            title = (title[0] + 1, title[1] - 1)
        if self.raw(title).strip():
            self.prose("label", [title], {**attrs, "notice": name})
        if self.raw(lines[at]).lstrip().startswith(":"):
            if id(lines) not in self.closers:
                self.closers[id(lines)] = self.closing(lines)
            if (close := self.closers[id(lines)].get(at)) is None:
                self.problem("directive", *lines[at], "this block marker is never closed", "malformed")
                return last
            self.parse(lines[last:close], {**attrs, "notice": name})
            return close + 1
        return self.indented(lines, last, {**attrs, "notice": name})

    def closing(self, lines: list[Line]) -> dict[int, int]:
        """The line that closes each container."""
        found, opened = {}, []
        for index, line in enumerate(map(self.raw, lines)):
            if line.lstrip().startswith(":") and (mark := _DIRECTIVE.match(line)):
                if mark[1]:
                    opened.append(index)
                elif opened:
                    found[opened.pop()] = index
        return found

    def indented(self, lines: list[Line], first: int, attrs: dict[str, Any]) -> int:
        """Lines that belong to the marker above them."""
        last = first
        while last < len(lines) and (not self.raw(lines[last]).strip() or self.raw(lines[last]).startswith("    ")):
            last += 1
        self.parse([(min(s + 4, e), e) for s, e in lines[first:last]], attrs)
        return last

    def html(self, lines: list[Line], at: int, tag: str, attrs: dict[str, Any]) -> int:
        last = at
        if tag in ("pre", "script", "style", "textarea"):
            while last < len(lines) and f"</{tag}>" not in self.raw(lines[last]).casefold():
                last += 1
            last = min(last, len(lines) - 1)
        else:
            while last + 1 < len(lines) and self.raw(lines[last + 1]).strip():
                last += 1
        start, end = lines[at][0], lines[last][1]
        page = Page(self.source[start:end], start, self.outline, attrs)
        self.blocks += page.blocks
        self.markup += page.markup
        # A blank line ends an HTML block in Markdown, so a container may close in a later block.
        self.problems += [p for p in page.problems if tag in ("pre", "script", "style", "textarea")]
        return last + 1

    def split(self, line: Line, wanted: int = 0) -> list[Line]:
        """Cell ranges. Escaped pipes do not separate cells.

        Tools disagree about a bare pipe inside code. It counts as code unless only the other reading gives the wanted number of cells.
        """
        start, end = line
        while start < end and self.source[start] in " \t":
            start += 1
        while end > start and self.source[end - 1] in " \t":
            end -= 1
        start += self.source.startswith("|", start)
        if end > start and self.source[end - 1] == "|" and self.source[end - 2] != "\\":
            end -= 1
        def parts(ticks: dict[int, list[int]]) -> list[Line]:
            cells, first, at = [], start, start
            while found := _BARS.search(self.source, at, end):
                at = found.end()
                if found["bar"]:
                    cells.append((first, found.start()))
                    first = at
                elif found["ticks"] and self.source[found.start() - 1:found.start()] != "`" and (close := self.closed(ticks, found["ticks"], at)) is not None:
                    at = close + len(found["ticks"])
            return [*cells, (first, end)]
        cells = parts(self.ticks(start, end))
        return bare if wanted and len(cells) != wanted and len(bare := parts({})) == wanted else cells

    def ticks(self, start: int, end: int) -> dict[int, list[int]]:
        """Where the runs of back quotes start, by their length. Code ends at the next run as long as the first."""
        found: dict[int, list[int]] = {}
        for run in _TICKS.finditer(self.source, start, end):
            found.setdefault(len(run[0]), []).append(run.start())
        return found

    @staticmethod
    def closed(ticks: dict[int, list[int]], mark: str, at: int) -> int | None:
        places = ticks.get(len(mark), [])
        index = bisect_left(places, at)
        return places[index] if index < len(places) else None

    def table(self, lines: list[Line], at: int, attrs: dict[str, Any]) -> int:
        self.tables += 1
        header: list[str] = []
        index, row = at, 0
        while index < len(lines) and self.raw(lines[index]).strip() and (index == at or not self.starts_block(self.raw(lines[index]))):
            if index == at + 1:
                index += 1
                continue
            shown = []
            for cell in self.split(lines[index], len(header)):
                visible = Visible()
                self.inline(*cell, visible, attrs, cell=True)
                shown.append((cell, visible, squash(visible.text)))
            if header and len(shown) != len(header):
                self.problem("cell", *lines[index], f"a row has {len(shown)} cells, the header has {len(header)}", "malformed")
            for column, (cell, visible, text) in enumerate(shown):
                self.add("cell", *cell, visible.text, {**attrs, "table": self.tables, "row": row, "column": column, "header": not row,
                                                       "column_name": header[column] if column < len(header) else "",
                                                       "row_name": shown[0][2] if row else ""}, visible.runs).codes = tuple(visible.codes)
            header = header or [text for _, _, text in shown]
            index, row = index + 1, row + 1
        return index

    # Inline ---------------------------------------------------------------------------------

    def inline(self, start: int, end: int, out: Visible, attrs: dict[str, Any], *, cell: bool = False) -> None:
        """Reader text of a range. Emphasis marks count as text unless they pair up. In a cell, an escaped pipe is a pipe even inside code."""
        tokens: list[list[Any]] = []  # visible text, source start, source width, kind
        openers: list[int] = []
        links: list[int] = []
        ticks: dict[int, list[int]] | None = None
        never: set[str] = set()  # marks that nothing closes from here on
        at = look = start
        while at < end:
            found = _INLINE.search(self.source, max(at, look), end)
            if found and (mark := found["until"]):
                close = -1 if mark in never else self.source.find(_CLOSED_BY[mark], found.end(), end)
                if close < 0:
                    never.add(mark)
                    look = found.start() + 1
                    continue
            if not found:
                tokens.append([self.source[at:end], at, end - at, "text"])
                break
            if found.start() > at:
                tokens.append([self.source[at:found.start()], at, found.start() - at, "text"])
            kind, body, first = found.lastgroup, found[0], found.start()
            at = found.end()
            if kind == "until":
                kind, at = "comment" if body == "<!--" else "template", close + len(_CLOSED_BY[body])
                body = self.source[first:at]
            if kind == "escape":
                tokens.append([body[1], first, 2, "text"])
            elif kind == "ticks":
                ticks = self.ticks(start, end) if ticks is None else ticks
                if (close := self.closed(ticks, body, at)) is not None:
                    code = self.source[at:close]
                    trim = code.startswith(" ") and code.endswith(" ") and code.strip() != ""
                    tokens.append([code[1:-1] if trim else code, at + trim, len(code) - 2 * trim, "code"])
                    at = close + len(body)
                else:
                    tokens.append([body, first, len(body), "text"])
            elif kind == "template":
                self.problem("template", first, at, "this template expression was not expanded")
                tokens.append([body, first, len(body), "text"])
            elif kind == "auto":
                tokens.append([body[1:-1], first + 1, len(body) - 2, "text"])
                self.add("link", first, at, body[1:-1], {**attrs, "href": body[1:-1]})
            elif kind == "entity":
                tokens.append([unescape(body), first, len(body), "text"])
            elif kind == "tag":
                if re.match(r"<br\b", body, re.I):
                    tokens.append(["\n", first, len(body), "text"])
                elif re.match(r"<img\b", body, re.I):
                    self.blocks += Page(body, first, self.outline, attrs).blocks
                elif (secret := _HIDDEN.match(body)) and (close := self.source.find(f"</{secret[1]}>", at, end)) >= 0:
                    self.add("paragraph", first, close, squash(re.sub(r"<[^>]*>", "", self.source[at:close])), attrs, status="excluded",
                             detail="hidden from every reader")
                    at = close
            elif kind in ("image", "open"):
                links.append(len(tokens))
                tokens.append([body, first, len(body), kind])
            elif kind == "close":
                opened = links[-1] if links else 0
                if (after := self.link(tokens, links, first, at, end, attrs)) != at:
                    openers[:] = [p for p in openers if p < opened]  # Emphasis that starts in a link or picture ends in it.
                at = after
            elif kind == "mark":
                self.mark(tokens, openers, body, first, start, end)
        for text, first, width, kind in tokens:
            if kind != "gone":
                if kind != "code":
                    out.add(text, first, width)
                    continue
                begin = out.length
                for piece in re.finditer(r"\\\||(?:(?!\\\|).)+", text, re.S) if cell else ():
                    out.add("|" if piece[0] == "\\|" else piece[0], first + piece.start(), len(piece[0]))
                if not cell:
                    out.add(text, first, width)
                out.codes.append((begin, out.length))

    def mark(self, tokens: list[list[Any]], openers: list[int], body: str, first: int, start: int, end: int) -> None:
        before = self.source[first - 1] if first > start else " "
        after = self.source[first + len(body)] if first + len(body) < end else " "
        opens, closes = not after.isspace(), not before.isspace()
        if body[0] == "_":
            opens, closes = opens and not before.isalnum(), closes and not after.isalnum()
        index = len(tokens)
        tokens.append([body, first, len(body), "text"])
        if closes:
            for position in reversed(openers):
                if tokens[position][0] == body:
                    tokens[position][3] = tokens[index][3] = "gone"
                    del openers[openers.index(position):]
                    return
        if opens:
            openers.append(index)

    def tooltip(self, start: int, end: int, attrs: dict[str, Any]) -> None:
        self.add("label", start + 1, end - 1, self.source[start + 1:end - 1], {**attrs, "attribute": "title"}, ((0, start + 1, end - start - 2),))

    def link(self, tokens: list[list[Any]], links: list[int], first: int, at: int, end: int, attrs: dict[str, Any]) -> int:
        if not links:
            tokens.append(["]", first, 1, "text"])
            return at
        opened = links.pop()
        label = "".join(t[0] for t in tokens[opened + 1:] if t[3] != "gone")
        source = self.source[tokens[opened][1] + tokens[opened][2]:first]
        if target := _TARGET.match(self.source, at, end):
            href, stop = target[1].strip("<>"), target.end()
            if target[2]:
                self.tooltip(*target.span(2), attrs)
        else:
            named = re.compile(r"\[([^\]]*)\]").match(self.source, at, end)
            name = squash(named[1] if named and named[1] else source).casefold()
            if name not in self.references:
                tokens[opened][3] = "text"
                tokens.append(["]", first, 1, "text"])
                return at
            href, stop = self.references[name], named.end() if named else at
        begin = tokens[opened][1]
        if tokens[opened][3] == "image":
            inside = (begin + tokens[opened][2], first)
            self.add("alt", *(inside if inside[0] < inside[1] else (begin, stop)), label,
                     {**attrs, "src": href, "element": "img", **({} if label.strip() else {"missing": True})})
            self.markup.append((first, stop))
            del tokens[opened:]
        else:
            tokens[opened][3] = "gone"
            self.add("link", begin, stop, squash(label), {**attrs, "href": href})
        return stop


def parse_markdown(text: Text, *, components: bool = False, front: bool = True) -> Document:
    """`front` allows page settings at the top, which only a file has and not a text inside of another one."""
    reader = _Reader(text, components=components, front=front)
    return Document("markdown", text, reader.blocks, reader.data, reader.problems, reader.markup)
