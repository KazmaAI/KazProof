"""Tables between two markers in a page. The first marker names the source and the digest of what was generated, so that an edit by hand is seen."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import html
import re

from ..domain.errors import InvalidInput
from ..domain.wire import digest_bytes
from ..evidence.reference import Cell, Part, Table
from ..extract.regions import Document

NAME = "kazproof:"
_FIRST = re.compile(r"kazproof:reference ([A-Za-z0-9][A-Za-z0-9_.-]{0,127})(?: from (\S+) sha256:([0-9a-f]{16}))?")
_LAST = re.compile(r"kazproof:end ([A-Za-z0-9][A-Za-z0-9_.-]{0,127})")
_CONTROL = re.compile("[\\x00-\\x1f\\x7f-\\x9f\\u2028\\u2029\\u202a-\\u202e\\u2066-\\u2069]")
_NOTATION = re.compile(r"[\\`*\[\]|]|(?<!\w)_|_(?!\w)|[&<>{}]|~~")
HEADINGS = {"options": "option", "commands": "command", "values": "setting", "rows": "name"}
WORDS: dict[str, dict[str, str]] = {
    "en": {"option": "Option", "command": "Command", "setting": "Setting", "name": "Name", "value": "Value", "takes": "Value", "default": "Default", "allowed": "Allowed", "meaning": "Meaning",
           ",": ", ", "none": "none", "unset": "not set", "any": "any", "undescribed": "not described", "required": "required", "on": "on", "off": "off", "repeatable": "may be repeated", "if": "if {0}", "only": "only if {0}", "between": "from {0} to {1}", "least": "at least {0}", "most": "at most {0}",
           "int": "whole number", "float": "number", "text": "text", "path": "path", "count": "how often it is given", "unknown": "value"},
    "ar": {"option": "الخيار", "command": "الأمر", "setting": "الإعداد", "name": "الاسم", "value": "القيمة", "takes": "القيمة", "default": "القيمة الافتراضية", "allowed": "القيم المسموح بها", "meaning": "الشرح",
           ",": "، ", "none": "لا يوجد", "unset": "غير محددة", "any": "أي قيمة", "undescribed": "غير موصوف", "required": "مطلوب", "on": "مفعّل", "off": "معطّل", "repeatable": "يمكن تكراره", "if": "إذا كان {0}", "only": "فقط إذا كان {0}", "between": "من {0} إلى {1}", "least": "{0} على الأقل", "most": "{0} على الأكثر",
           "int": "عدد صحيح", "float": "عدد", "text": "نص", "path": "مسار", "count": "عدد مرات ذكره", "unknown": "قيمة"},
}


@dataclass(frozen=True)
class Region:
    """One generated table with its markers. Positions are characters of the file."""

    id: str
    line: int
    start: int
    end: int
    indent: str
    origin: str | None  # source and path that the marker names
    digest: str | None
    body: str

    @property
    def empty(self) -> bool:
        return not self.body.strip()

    @property
    def edited(self) -> bool:
        """Whether something else stands there than what was generated."""
        return not self.empty and fingerprint(self.body) != self.digest


def regions(document: Document) -> tuple[list[Region], list[tuple[int, str]]]:
    """Generated tables of a page, and markers that make no sense, with their line. Markers inside of examples are text."""
    raw, line_of = document.text.text, document.text.line_of
    found: list[Region] = []
    wrong: list[tuple[int, str]] = []
    opened = None
    for block in sorted((b for b in document.blocks if b.form == "comment" and b.text.startswith(NAME)), key=lambda b: b.start):
        first, last = _FIRST.fullmatch(block.text), _LAST.fullmatch(block.text)
        indent = raw[raw.rfind("\n", 0, block.start) + 1:block.start]
        rest = raw[block.end:].partition("\n")[0]
        if not first and not last:
            wrong.append((line_of(block.start), f"nobody knows the marker {block.text[:80]}"))
        elif indent.strip() or rest.strip():
            wrong.append((line_of(block.start), "a marker has to stand on a line of its own"))
        elif first:
            if opened:
                wrong.append((line_of(opened[0].start), f"the table {opened[1][1]} has no end"))
            opened = block, first, indent
        elif opened is None or opened[1][1] != last[1]:
            wrong.append((line_of(block.start), f"the end of {last[1]} has no beginning"))
        else:
            begin, name, space = opened
            found.append(Region(name[1], line_of(begin.start), begin.start, block.end, space, name[2], name[3], raw[begin.end:raw.rfind("\n", 0, block.start) + 1]))
            opened = None
    if opened:
        wrong.append((line_of(opened[0].start), f"the table {opened[1][1]} has no end"))
    return found, wrong


def fingerprint(body: str) -> str:
    """A digest that spaces and rules between cells do not change, because tools align tables."""
    lines = []
    for line in body.split("\n"):
        parts = re.split(r"(`+)(.*?)(?<!`)\1(?!`)", line)
        kept = "".join(re.sub(r"-{3,}", "---", re.sub(r"\s+", " ", p)) if n % 3 == 0 else p for n, p in enumerate(parts))
        if kept.strip():
            lines.append(kept.strip())
    return digest_bytes("\n".join(lines).encode("utf-8"))[:16]


# Writing ---------------------------------------------------------------------------------------------------------

def words_for(tag: str, own: Mapping[str, Mapping[str, str]]) -> Mapping[str, str]:
    """Words of a language, with those of the project first."""
    family = tag.casefold().partition("-")[0]
    return {**WORDS.get(family, {}), **own.get(family, {}), **own.get(tag, {})}


def _plain(text: str) -> str:
    """Characters that no reader sees would hide what the source says."""
    return _CONTROL.sub(lambda m: {"\n": "\\n", "\t": "\\t", "\r": "\\r"}.get(m[0], f"[U+{ord(m[0]):04X}]"), text)


class _Writer:
    """Cells in the notation of one page."""

    def __init__(self, words: Mapping[str, str], tag: str, page: bool):
        self.words, self.tag, self.page = words, tag, page  # `page` stands for HTML, otherwise it is Markdown

    def word(self, name: str) -> str:
        if name not in self.words:
            raise InvalidInput(f"words.{self.tag} has no word for {name}")
        return self.words[name]

    def text(self, value: str) -> str:
        value = _plain(value)
        if self.page:
            return html.escape(value, quote=False)
        return _NOTATION.sub(lambda m: html.escape(m[0]) if m[0] in "&<>" else "".join(f"&#{ord(c)};" for c in m[0]) if m[0][0] in "{}~" else "\\" + m[0], value)

    def code(self, value: str) -> str:
        value = _plain(value) or '""'
        if self.page:
            return f"<code dir=\"ltr\">{html.escape(value, quote=False)}</code>"
        ticks = "`" * (max((len(m) for m in re.findall(r"`+", value)), default=0) + 1)
        pad = " " if value.startswith(("`", " ")) or value.endswith(("`", " ")) else ""
        return f"{ticks}{pad}{value}{pad}{ticks}".replace("|", "\\|")

    def part(self, part: Part) -> str:
        if part.kind != "word":
            return self.code(part.said) if part.kind == "code" else self.text(part.said)
        pieces = re.split(r"\{(\d)\}", self.word(part.said))
        return "".join(self.code(part.values[int(p)]) if n % 2 else self.text(p) for n, p in enumerate(pieces))

    def cell(self, cell: Cell) -> str:
        return (self.word(",") if len(cell) > 1 else "").join(" ".join(self.part(p) for p in item) for item in cell)


def heading(column: str, show: str) -> str:
    return HEADINGS[show] if column == "name" else column


def written(table: Table, name: str, origin: str, *, show: str, tag: str, words: Mapping[str, str], page: bool, indent: str = "", newline: str = "\n") -> str:
    """The whole region with its markers."""
    writer = _Writer(words, tag, page)
    # A registry names its own columns. Without another word for one, its name is the heading.
    heads = [writer.code(c) if show == "rows" and c != "name" and c not in words else writer.text(writer.word(heading(c, show))) for c in table.columns]
    rows = [[writer.cell(c) for c in row] for row in table.rows]
    if page:
        body = ["<table>", "<thead>", "<tr>" + "".join(f'<th scope="col">{h}</th>' for h in heads) + "</tr>", "</thead>", "<tbody>",
                *("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows), "</tbody>", "</table>"]
    else:  # Some readers of Markdown only see a table behind an empty line.
        body = ["", *("| " + " | ".join(row) + " |" for row in (heads, ["---"] * len(heads), *rows)), ""]
    seal = fingerprint("\n".join(body))
    place = re.sub(r"[\s%<>]|--", lambda m: "".join(f"%{b:02X}" for b in m[0].encode("utf-8")), origin)
    lines = [f"<!-- kazproof:reference {name} from {place} sha256:{seal} -->", *body, f"<!-- kazproof:end {name} -->"]
    return newline.join(indent + x if x and n else x for n, x in enumerate(lines))


def same(old: str, new: str) -> bool:
    """Whether a region is what would be written now, apart from the space between its cells."""
    first, _, rest = old.partition("-->")
    begin, _, body = new.partition("-->")
    return " ".join(first.split()) == " ".join(begin.split()) and fingerprint(rest) == fingerprint(body)
