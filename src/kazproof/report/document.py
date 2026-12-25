"""A small document that HTML, Markdown and PDF are written from. It knows what a text is, not how it looks.

Text from sources is never plain text here. It is a `Quote`, a `Name` or `Code`, so a writer always knows what to escape and which way it runs.
"""
from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
import re
from typing import Any, Literal, Union
from unicodedata import bidirectional

from ..domain.pace import go_on

_UNSEEN = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ufeff\ufffe\uffff]")
RIGHT_TO_LEFT = ("ar", "fa", "he", "ur", "ps", "sd", "ug", "yi", "dv", "ckb")


def leaning(text: str) -> Literal["ltr", "rtl"] | None:
    """The direction of the first letter that has one."""
    found = next((x for x in map(bidirectional, text) if x in ("L", "R", "AL")), None)
    return None if found is None else "ltr" if found == "L" else "rtl"


def visible(text: str) -> str:
    """Control characters and marks that reorder text become readable. They could make a passage look like another one."""
    return _UNSEEN.sub(lambda m: f"[U+{ord(m[0]):04X}]", text)


def reading(text: str) -> Literal["ltr", "rtl"]:
    """The direction of lines of a file. Code and tables run to the right, also with Arabic words in them. Only Arabic prose runs to the left."""
    return "rtl" if {leaning(x) for x in text.splitlines()} - {None} == {"rtl"} and not re.search(r"[{}=;<>|\[\]\\]", text) else "ltr"


def direction(language: str) -> Literal["ltr", "rtl"]:
    return "rtl" if language.partition("-")[0].casefold() in RIGHT_TO_LEFT else "ltr"


@dataclass(frozen=True)
class Quote:
    """Words of a source in their own language."""

    text: str
    language: str = ""


@dataclass(frozen=True)
class Name:
    """A short text that somebody else chose, such as a scope or a person."""

    text: str


@dataclass(frozen=True)
class Code:
    """A path, value or command. It runs from left to right everywhere and is copied as it is."""

    text: str


@dataclass(frozen=True)
class Strong:
    parts: tuple["Inline", ...]


@dataclass(frozen=True)
class Mark:
    """A short label. `tone` tells how grave it is, and the words tell it as well."""

    text: str
    tone: Literal["critical", "high", "medium", "low", "good", "open", "plain"] = "plain"


@dataclass(frozen=True)
class Link:
    """To an anchor of this document, or of the detailed one that belongs to it."""

    parts: tuple["Inline", ...]
    anchor: str
    detailed: bool = False


Inline = Union[str, Quote, Name, Code, Strong, Mark, Link]
Text = tuple[Inline, ...]


@dataclass(frozen=True)
class Heading:
    level: int
    text: Text
    anchor: str = ""


@dataclass(frozen=True)
class Paragraph:
    text: Text
    tone: Literal["plain", "lead", "note", "warning"] = "plain"


@dataclass(frozen=True)
class Items:
    rows: tuple[Text, ...]


@dataclass(frozen=True)
class Facts:
    """Pairs of a label and what is known."""

    rows: tuple[tuple[Text, Text], ...]


@dataclass(frozen=True)
class Excerpt:
    """Lines of a file as they are."""

    text: str


Tags = Mapping[str, tuple[str, ...]]  # what a reader can filter by


@dataclass(frozen=True)
class Row:
    cells: tuple[Text, ...]
    anchors: tuple[str, ...] = ()
    tags: Tags = field(default_factory=dict)
    ident: str = ""  # the record that the row shows


class Later(Sequence[Any]):
    """Rows that are put together when somebody writes them, and not kept. A large project has a hundred thousand, and all of them at once take more memory than the report itself."""

    def __init__(self, items: Sequence[Any], make: Callable[[Any], Any], tags: Callable[[Any], Tags] | None = None):
        self.items, self.make, self.tags = items, make, tags

    def __len__(self) -> int:
        return len(self.items)

    def __iter__(self) -> Iterator[Any]:
        for item in self.items:
            go_on()
            yield self.make(item)

    def __getitem__(self, at: Any) -> Any:
        return Later(self.items[at], self.make, self.tags) if isinstance(at, slice) else self.make(self.items[at])


def marked(rows: Sequence[Row]) -> Iterator[Tags]:
    """What each row can be filtered by. Nothing else of it is put together for that."""
    return map(rows.tags, rows.items) if isinstance(rows, Later) and rows.tags else (row.tags for row in rows)


@dataclass(frozen=True)
class Table:
    columns: tuple[Text, ...]
    rows: Sequence[Row]
    widths: tuple[int, ...] = ()  # shares of the page, for paper
    totals: bool = False  # whether the last row adds the others up
    numbers: tuple[int, ...] = ()  # columns that hold figures


@dataclass(frozen=True)
class Card:
    """One thing with everything that belongs to it."""

    title: Text
    blocks: tuple["Block", ...]
    anchor: str = ""
    tone: str = "plain"
    idents: tuple[str, ...] = ()
    tags: Tags = field(default_factory=dict)


Block = Union[Heading, Paragraph, Items, Facts, Excerpt, Table, Card]


@dataclass(frozen=True)
class Choice:
    """A property that a reader can filter the tables by, with the names of its values."""

    name: str
    label: str
    values: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Document:
    language: str
    title: str
    brief: bool
    blocks: tuple[Block, ...]
    choices: tuple[Choice, ...] = ()
    contents: str = ""  # the word above the list of sections, if there is one
    skip: str = ""  # the words of the link that leads past it

    @property
    def direction(self) -> Literal["ltr", "rtl"]:
        return direction(self.language)


def drop(table: Table, columns: Collection[int]) -> Table:
    """The table without some of its columns. Their share of the page goes to the others."""
    if not columns:
        return table
    left = [n for n in range(len(table.columns)) if n not in columns]
    less = lambda row: replace(row, cells=tuple(row.cells[n] for n in left))  # noqa: E731
    rows = Later(table.rows.items, lambda x, make=table.rows.make: less(make(x)), table.rows.tags) if isinstance(table.rows, Later) else tuple(map(less, table.rows))
    return replace(table, columns=tuple(table.columns[n] for n in left), rows=rows, widths=tuple(table.widths[n] for n in left) if table.widths else (), numbers=tuple(left.index(n) for n in table.numbers if n in left))


def inlines(text: Text) -> Iterator[Inline]:
    """Every piece, also inside of links and strong text."""
    for part in text:
        yield part
        if isinstance(part, (Strong, Link)):
            yield from inlines(part.parts)


def spoken(text: Text, runs: Literal["ltr", "rtl"]) -> str:
    """The words alone, for a place that knows no markup. In a text that runs to the left, foreign pieces are kept apart, or their signs would change places."""
    def one(part: Inline) -> str:
        if isinstance(part, (Strong, Link)):
            return spoken(part.parts, runs)
        if isinstance(part, (str, Mark)):
            return part if isinstance(part, str) else part.text
        words = visible(part.text)
        opened, closed = ("“”" if runs == "ltr" else "«»") if isinstance(part, Quote) else ("", "")
        foreign = runs == "rtl" or isinstance(part, Quote) and direction(part.language) != runs
        return f"{opened}\u2068{words}\u2069{closed}" if foreign else f"{opened}{words}{closed}"
    return "".join(map(one, text))


def texts(block: Block) -> Iterator[Text]:
    if isinstance(block, (Heading, Paragraph)):
        yield block.text
    elif isinstance(block, Items):
        yield from block.rows
    elif isinstance(block, Facts):
        for row in block.rows:
            yield from row
    elif isinstance(block, Table):
        yield from block.columns
        for line in block.rows:
            yield from line.cells
    elif isinstance(block, Card):
        yield block.title
        for inner in block.blocks:
            yield from texts(inner)


def anchors(document: Document) -> list[str]:
    def of(block: Block) -> Iterator[str]:
        if isinstance(block, (Heading, Card)) and block.anchor:
            yield block.anchor
        if isinstance(block, Table):
            for row in block.rows:
                yield from row.anchors
        if isinstance(block, Card):
            for inner in block.blocks:
                yield from of(inner)
    return [a for block in document.blocks for a in of(block)]


def links(document: Document) -> Iterator[Link]:
    return (part for block in document.blocks for text in texts(block) for part in inlines(text) if isinstance(part, Link))
