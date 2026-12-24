"""Choose a parser by media type. Extensions register additional readers explicitly."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
import re

from .api import TYPES as APIS
from .api import parse_api
from .hocr import TYPE as HOCR
from .hocr import VERSION as HOCR_VERSION
from .hocr import read_hocr
from .html import parse_html
from .markdown import parse_markdown
from .pdf import VERSION as PDF_VERSION
from .pdf import read_pdf
from .python import Module
from .regions import Block, Document, Outline
from .scans import SCANS, Recognize, read_scan
from .scans import VERSION as SCAN_VERSION
from .sheets import VERSION as SHEET_VERSION
from .sheets import read_sheets
from .slides import VERSION as SLIDE_VERSION
from .slides import read_slides
from .structured import PARSERS, Malformed, parse
from .text import Text
from .transcript import TooMuch, Transcript
from .word import VERSION as WORD_VERSION
from .word import read_word

VERSION = "5"  # Part of every cache key. Raise it when a reader interprets the same bytes differently.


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

# Documents that people read and nobody here can. They are named, because a page that was never looked at must not seem to be a page in which nothing is wrong.
FOREIGN = {**{f"application/vnd.oasis.opendocument.{kind}{end}": "OpenDocument" for kind in ("text", "spreadsheet", "presentation") for end in ("", "-template")},
           "application/rtf": "RTF", "application/epub+zip": "EPUB", "text/asciidoc": "AsciiDoc", "application/x-tex": "LaTeX", "text/x-org": "Org", "text/x-textile": "Textile", "text/x-wiki": "wiki text",
           "application/x-ipynb+json": "notebooks", "message/rfc822": "mail", "application/vnd.ms-outlook": "mail", "application/vnd.apple.pages": "Pages", "application/vnd.apple.numbers": "Numbers"}


@dataclass(frozen=True)
class Transcriber:
    """Reads files without lines of their own. That happens once, when they are captured, and their text is stored with its places."""

    name: str
    version: str
    read: Callable[..., Transcript]  # of the bytes, and with `pictures` also of a way to recognize characters or nothing
    pictures: bool = False


_OPEN, _MACROS = "application/vnd.openxmlformats-officedocument.", ".macroenabled.12"
# With templates and files that hold macros. The readers of Office also know the older formats: they tell that such a file has to be saved in the current one.
OFFICE = {
    Transcriber("word", WORD_VERSION, read_word): (*(f"{_OPEN}wordprocessingml.{x}" for x in ("document", "template")), *(f"application/vnd.ms-word.{x}{_MACROS}" for x in ("document", "template")), "application/msword"),
    Transcriber("excel", SHEET_VERSION, read_sheets): (*(f"{_OPEN}spreadsheetml.{x}" for x in ("sheet", "template")), *(f"application/vnd.ms-excel.{x}{_MACROS}" for x in ("sheet", "template", "sheet.binary")), "application/vnd.ms-excel"),
    Transcriber("powerpoint", SLIDE_VERSION, read_slides): (*(f"{_OPEN}presentationml.{x}" for x in ("presentation", "template", "slideshow")), *(f"application/vnd.ms-powerpoint.{x}{_MACROS}" for x in ("presentation", "template", "slideshow")),
                                                            "application/vnd.ms-powerpoint")}
TRANSCRIBERS: dict[str, Transcriber] = {HOCR: Transcriber("hocr", HOCR_VERSION, read_hocr), "application/pdf": Transcriber("pdf", PDF_VERSION, read_pdf, pictures=True), **{kind: by for by, kinds in OFFICE.items() for kind in kinds}}
SCAN = Transcriber("scan", SCAN_VERSION, read_scan, pictures=True)


def transcriber(media_type: str | None, scan: bool = False) -> Transcriber | None:
    """`scan` means that the project calls this file a picture of a page."""
    return SCAN if scan and media_type in SCANS else TRANSCRIBERS.get(media_type or "")


def transcribe(data: bytes, by: Transcriber, recognize: Recognize | None = None, name: str = "") -> Transcript:
    """A file that cannot be read has a transcript as well. It tells why. `name` stands for the program behind `recognize`."""
    try:
        if not by.pictures:
            return by.read(data)
        found = by.read(data, recognize)
        return replace(found, recognizer=name) if recognize is not None else found
    except (Malformed, TooMuch) as error:
        return Transcript.failure(by.name, by.version, str(error))


def readable(media_type: str | None) -> bool:
    return media_type in READERS


def read(data: bytes, media_type: str | None, path: str = "") -> Document:
    if media_type in FOREIGN:
        raise Malformed(f"there is no reader for {FOREIGN[media_type]}, save the file in another format or leave it out with exclude")
    if not readable(media_type):
        raise Malformed(f"no reader for {media_type or 'an unknown format'}")
    text = Text(data)
    if media_type == "text/markdown":
        return parse_markdown(text, components=path.casefold().endswith(".mdx"))
    return READERS[media_type](text)
