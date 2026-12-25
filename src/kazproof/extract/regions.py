"""Common shape of a parsed document: ordered blocks with visible text and exact source positions."""
from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import cached_property
import re
from typing import Any

from .structured import Node
from .text import Text, squash

_WORDS = re.compile(r"\w(?:[^\n]*\w)?")
# Blocks a reader sees as running text. Statements are extracted from these.
PROSE = ("heading", "paragraph", "list_item", "cell", "caption", "alt", "footnote", "summary", "label", "title", "description")


class Visible:
    """Visible characters collected with the source position of every run."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.runs: list[tuple[int, int, int]] = []  # visible start, source start, source length
        self.codes: list[tuple[int, int]] = []  # visible ranges marked as code
        self.length = 0

    def add(self, text: str, start: int, width: int | None = None) -> None:
        if text:
            self.runs.append((self.length, start, len(text) if width is None else width))
            self.parts.append(text)
            self.length += len(text)

    @property
    def text(self) -> str:
        return "".join(self.parts)


@dataclass
class Block:
    form: str
    start: int
    end: int
    text: str = ""
    heading: tuple[str, ...] = ()
    status: str = "parsed"  # parsed, unsupported, malformed or excluded
    detail: str = ""
    attrs: Mapping[str, Any] = field(default_factory=dict)
    runs: tuple[tuple[int, int, int], ...] = ()
    codes: tuple[tuple[int, int], ...] = ()

    @cached_property
    def _begins(self) -> list[int]:
        """Where each run is visible. A block is asked for a place once for every sentence, and it can have thousands of both."""
        return [r[0] for r in self.runs]

    def source(self, start: int, end: int) -> tuple[int, int]:
        """Source range behind a visible range. A decoded entity maps to its whole notation."""
        if not self.runs or start >= end:
            return self.start, self.end
        keys = self._begins

        def at(position: int, last: bool) -> int:
            index = max(0, bisect_right(keys, position) - 1)
            visible, source, width = self.runs[index]
            following = keys[index + 1] if index + 1 < len(keys) else len(self.text)
            if following - visible != width:
                return source + width if last else source
            return source + min(position - visible, width) + last
        return at(start, False), at(end - 1, True)

    def shown(self, start: int, end: int) -> str:
        """Visible text behind a source range, the inverse of `source`."""
        if not self.runs:
            return self.text if start <= self.start and self.end <= end else ""
        parts = []
        for index, (visible, source, width) in enumerate(self.runs):
            following = self.runs[index + 1][0] if index + 1 < len(self.runs) else len(self.text)
            first, last = max(start, source), min(end, source + width)
            if first < last:
                exact = following - visible == width
                parts.append(self.text[visible + first - source:visible + last - source] if exact else self.text[visible:following])
        return "".join(parts)


@dataclass
class Document:
    form: str
    text: Text
    blocks: list[Block]
    data: Node | None = None
    problems: list[Block] = field(default_factory=list)
    markup: list[tuple[int, int]] = field(default_factory=list)  # notation without text for a reader, such as tags and list marks
    place: Callable[[int, int], str] | None = None  # names a range in a file that has no lines
    left_out: Mapping[str, int] = field(default_factory=dict)  # what the reader of such a file did not take over, by kind
    pictures: list[tuple[str, str, bool]] = field(default_factory=list)  # of an HTML page: address, part of the page, and whether the page itself calls it decoration

    def where(self, start: int, end: int) -> str:
        return self.place(start, end) if self.place else f"line {self.text.line_of(min(start, max(0, len(self.text.text) - 1)))}"

    def unread(self) -> list[tuple[int, int]]:
        """Letters and digits that no block, problem or notation accounts for. A result means that the reader has a defect."""
        source, at, found = self.text.text, 0, []
        taken = sorted([(b.start, b.end) for b in (*self.blocks, *self.problems)] + self.markup)
        for start, end in [*taken, (len(source), len(source))]:
            if start > at:
                found += [m.span() for m in _WORDS.finditer(source, at, start)]
            at = max(at, end)
        return found

    def sections(self) -> list[tuple[tuple[str, ...], int, int, Block]]:
        """Every heading with the range that belongs to it, up to the next heading of its level."""
        heads = [b for b in self.blocks if b.form == "heading"]
        result = []
        for index, block in enumerate(heads):
            level = block.attrs["level"]
            end = next((b.start for b in heads[index + 1:] if b.attrs["level"] <= level), len(self.text.text))
            result.append(((*block.heading, block.text), block.start, end, block))
        return result

    def visible(self, start: int, end: int) -> str:
        """Readable text of all blocks inside a source range."""
        return "\n".join(squash(b.text) for b in self.blocks if b.start >= start and b.end <= end and b.text.strip()
                         and b.status == "parsed")


class Outline:
    """Tracks the chain of open headings."""

    def __init__(self) -> None:
        self.stack: list[tuple[int, str]] = []

    def enter(self, level: int, text: str) -> tuple[str, ...]:
        while self.stack and self.stack[-1][0] >= level:
            self.stack.pop()
        chain = self.chain
        self.stack.append((level, text))
        return chain

    @property
    def chain(self) -> tuple[str, ...]:
        return tuple(t for _, t in self.stack)
