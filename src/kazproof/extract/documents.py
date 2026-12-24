"""Choose a parser by media type. Extensions register additional readers explicitly."""
from __future__ import annotations

from collections.abc import Callable
import re

from .api import TYPES as APIS
from .api import parse_api
from .html import parse_html
from .markdown import parse_markdown
from .python import Module
from .regions import Block, Document, Outline
from .structured import PARSERS, Malformed, parse
from .text import Text
from .transcript import TooMuch, Transcript

VERSION = "4"  # Part of every cache key. Raise it when a reader interprets the same bytes differently.


def parse_plain(text: Text) -> Document:
    """Paragraphs between blank lines. A line underlined with one mark is a heading."""
    blocks, outline, levels, markup, items = [], Outline(), [], [], None
    source, at = text.text, 1
    while at <= text.line_count:
        line = text.line(at)
        if not line.strip():
            at += 1
            continue
        under = text.line(at + 1).strip() if at < text.line_count else ""
        if re.fullmatch(r"([=\-~^\"'*+#])\1{2,}", under) and len(under) >= len(line.strip()) - 1:
            if under[0] not in levels:
                levels.append(under[0])
            level = levels.index(under[0]) + 1
            chain = outline.enter(level, line.strip())
            blocks.append(Block("heading", text.starts[at - 1], text.ends[at], line.strip(), chain, attrs={"level": level}))
            at += 2
            continue
        first, form, attrs = at, "paragraph", {}
        item = re.match(r"\s*(?:[-*\u2022]|(\d{1,3})[.)])\s+", line)
        if item:
            items = items if items and items[0] == (item[1] is not None) else (item[1] is not None, text.starts[first - 1])
            form = "list_item"
            attrs = {"ordered": items[0], "ordinal": int(item[1]) if item[1] else None, "list": items[1], "item": text.starts[first - 1], "within": None, "depth": 1}
            markup.append((text.starts[first - 1], text.starts[first - 1] + item.end()))
        else:
            items = None
        while at < text.line_count and text.line(at + 1).strip() and not re.match(r"\s*(?:[-*\u2022]|\d{1,3}[.)])\s+", text.line(at + 1)):
            at += 1
        start = text.starts[first - 1] + (item.end() if item else len(line) - len(line.lstrip()))
        end = text.ends[at - 1]
        blocks.append(Block(form, start, end, source[start:end], outline.chain, attrs=attrs, runs=((0, start, end - start),)))
        at += 1
    return Document("plain", text, blocks, markup=markup)


def parse_data(text: Text, media_type: str) -> Document:
    """Text values of a data file, addressed by key. Interface catalogs are read this way."""
    try:
        root = parse(text.text, media_type)
    except Malformed as error:
        return Document("data", text, [], problems=[Block("data", error.position, len(text.text), status="malformed", detail=str(error))])
    blocks = [Block("value", n.start, n.end, n.value if isinstance(n.value, str) else "", attrs={"key": k, "value": n.value})
              for k, n in root.leaves() if n.kind == "scalar"]
    return Document("data", text, blocks, root)


def parse_code(text: Text) -> Document:
    try:
        module = Module(text)
    except Malformed as error:
        return Document("python", text, [], problems=[Block("code", 0, len(text.text), status="malformed", detail=str(error))])
    return Document("python", text, [Block(s.form, s.start, s.end, attrs={"symbol": s.name}) for s in module.symbols])


Reader = Callable[[Text], Document]
READERS: dict[str, Reader] = {
    "text/markdown": parse_markdown, "text/html": parse_html, "text/plain": parse_plain, "text/x-rst": parse_plain,
    "text/x-python": parse_code,
    **{kind: (lambda text, kind=kind: parse_data(text, kind)) for kind in PARSERS},
    **{kind: (lambda text, kind=kind: parse_api(text, kind)) for kind in APIS.values()},
}
PAGES = ("text/markdown", "text/html", "text/plain", "text/x-rst")  # written for readers, and shown on a site as they are
DOCUMENTS = (*PAGES, *APIS.values())  # with sentences for readers


# Files without lines of their own. Their text is read once, when they are captured, and stored with its places: name and version of the reader, and the reader.
TRANSCRIBERS: dict[str, tuple[str, str, Callable[[bytes], Transcript]]] = {}


def transcribe(data: bytes, media_type: str) -> Transcript:
    """A file that cannot be read has a transcript as well. It tells why."""
    name, version, reader = TRANSCRIBERS[media_type]
    try:
        return reader(data)
    except (Malformed, TooMuch) as error:
        return Transcript.failure(name, version, str(error))


def readable(media_type: str | None) -> bool:
    return media_type in READERS


def read(data: bytes, media_type: str | None, path: str = "") -> Document:
    if not readable(media_type):
        raise Malformed(f"no reader for {media_type or 'an unknown format'}")
    text = Text(data)
    if media_type == "text/markdown":
        return parse_markdown(text, components=path.casefold().endswith(".mdx"))
    return READERS[media_type](text)
