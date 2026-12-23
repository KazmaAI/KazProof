"""Write a document as Markdown with tables. Text from sources stays text: it opens no link, tag, mention or list."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import re

from .document import Block, Card, Code, Document, Excerpt, Facts, Heading, Inline, Items, Mark, Name, Paragraph, Quote, Strong, Table, Text, direction
from .machine import visible

_SPECIAL = re.compile(r"[\\`*_\[\]<>|~&$]")
_START = re.compile(r"^([-+=#]|\d+(?=[.)]))")
_ADDRESS = re.compile(r"(?i)\b(https?|ftp|mailto|xmpp)(:)|\b(www)(\.)")
_CALL = re.compile(r"([@#])(?=\w)")
ISOLATE, END = "\u2068", "\u2069"


def plain(text: str) -> str:
    """Nothing in it means anything to Markdown, and no service takes an address, `@name` or `#number` in it for a link."""
    text = _SPECIAL.sub(r"\\\g<0>", " ".join(visible(text).split()))
    text = _ADDRESS.sub(lambda m: f"{m[1] or m[3]}\\{m[2] or m[4]}", text)
    text = _CALL.sub(r"\1<!-- -->", text)
    return _START.sub(lambda m: f"\\{m[1]}" if not m[1].isdigit() else f"{m[1]}\\", text)


def code(text: str, cell: bool = False) -> str:
    text = " ".join(visible(text).split()) or " "
    fence = "`" * (max(map(len, re.findall(r"`+", text)), default=0) + 1)
    pad = " " if text[0] == "`" or text[-1] == "`" else ""
    return f"{fence}{pad}{text.replace('|', chr(92) + '|') if cell else text}{pad}{fence}"


@dataclass
class Writer:
    document: Document
    detailed: str = ""

    def inline(self, item: Inline, cell: bool) -> str:
        if isinstance(item, str):
            return item.replace("|", "\\|") if cell else item
        if isinstance(item, Quote):
            opened, closed = "«»" if self.document.direction == "rtl" else "“”"
            apart = not item.language or direction(item.language) != self.document.direction
            return f"{opened}{ISOLATE if apart else ''}{plain(item.text)}{END if apart else ''}{closed}"
        if isinstance(item, Name):
            return f"{ISOLATE}{plain(item.text)}{END}" if self.document.direction == "rtl" else plain(item.text)
        if isinstance(item, Code):
            return f"{ISOLATE}{code(item.text, cell)}{END}" if self.document.direction == "rtl" else code(item.text, cell)
        if isinstance(item, Strong):
            return f"**{self.line(item.parts, cell)}**"
        if isinstance(item, Mark):
            return f"**{item.text}**"
        return f"[{self.line(item.parts, cell)}]({self.detailed if item.detailed else ''}#{item.anchor})"

    def line(self, text: Text, cell: bool = False) -> str:
        return "".join(self.inline(x, cell) for x in text)

    def lines(self, block: Block) -> Iterable[str]:
        if isinstance(block, Heading):
            yield (f'<a id="{block.anchor}"></a>\n\n' if block.anchor else "") + f"{'#' * block.level} {self.line(block.text)}"
        elif isinstance(block, Paragraph):
            yield f"> {self.line(block.text)}" if block.tone == "warning" else self.line(block.text)
        elif isinstance(block, Items):
            yield "\n".join(f"- {self.line(x)}" for x in block.rows)
        elif isinstance(block, Facts):
            yield "\n".join(f"- **{self.line(k)}:** {self.line(v)}" for k, v in block.rows)
        elif isinstance(block, Excerpt):
            text = "\n".join(visible(x) for x in block.text.splitlines())
            fence = "`" * max(3, max(map(len, re.findall(r"`+", text)), default=0) + 1)
            yield f"{fence}text\n{text}\n{fence}"
        elif isinstance(block, Card):
            yield f'<a id="{block.anchor}"></a>\n\n### {self.line(block.title)}'
            for inner in block.blocks:
                yield from self.lines(inner)
        else:
            yield self.table(block)

    def table(self, table: Table) -> str:
        rows = [f"| {' | '.join(self.line(c, True) for c in table.columns)} |", f"|{'|'.join(' ---: ' if n in table.numbers else ' --- ' for n in range(len(table.columns)))}|"]
        for number, row in enumerate(table.rows):
            cells = [self.line(c, True) for c in row.cells]
            if table.totals and number == len(table.rows) - 1:
                cells = [f"**{c}**" if c else "" for c in cells]
            rows.append(f"| {''.join(f'<a id={chr(34)}{a}{chr(34)}></a>' for a in row.anchors)}{' | '.join(cells)} |")
        return "\n".join(rows)


def write(document: Document, *, detailed: str = "", others: Iterable[tuple[str, str, str]] = ()) -> str:
    writer = Writer(document, detailed)
    parts = [f"# {plain(document.title)}"]
    if links := " · ".join(f"[{label}]({file})" for label, _, file in others):
        parts.append(links)
    if document.contents:
        parts.append("\n".join(f"- [{writer.line(b.text)}](#{b.anchor})" for b in document.blocks if isinstance(b, Heading) and b.level == 2 and b.anchor))
    for block in document.blocks:
        parts += writer.lines(block)
    text = "\n\n".join(parts)
    return f'<div dir="rtl">\n\n{text}\n\n</div>\n' if document.direction == "rtl" else text + "\n"
