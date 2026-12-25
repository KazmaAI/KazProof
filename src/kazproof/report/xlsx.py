"""Write a report as a spreadsheet: the summary, then one sheet that can be filtered for each table.

Every text is stored as text. No cell holds a formula, a link or a macro, and a text that looks like a formula stays one when somebody edits the cell.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from html import escape
import io
import re
from typing import Any
import zipfile

from ..domain.errors import InvalidInput
from .compose import Composer
from .document import Block, Card, Document, Excerpt, Facts, Heading, Items, Later, Paragraph, leaning, spoken, visible
from .machine import ACTIVE, Table, tables
from .texts import Words
from .view import NONE, Report

CELL, ROWS = 32_767, 1_048_576  # the limits of Excel
_CODED = re.compile(r"_(?=x[0-9A-Fa-f]{4}_)")
_WIDE = {"statement": 50, "title": 40, "detail": 60, "text": 50, "reason": 50, "impact": 40, "fix": 40, "excerpt": 70, "path": 34, "evidence": 34, "stated": 20, "observed": 24, "scope": 26, "limits": 40, "question": 26, "type": 26, "kind": 26, "standing": 26}
_MAIN, _LINKS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main", "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PARTS, _TYPES = "http://schemas.openxmlformats.org/package/2006/relationships", "http://schemas.openxmlformats.org/package/2006/content-types"
_KIND = "application/vnd.openxmlformats-officedocument.spreadsheetml."
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
PLAIN, GUARDED, HEADER, TITLE, SECTION, FIGURE = range(6)
# What each style adds: the font, the fill, more attributes and whether long texts wrap. Each one exists in three directions.
_LOOKS = ((0, 0, "", True), (0, 0, ' quotePrefix="1"', True), (1, 2, "", True), (2, 0, "", False), (3, 0, "", False), (0, 0, "", False))
STYLES = (f'{_HEAD}<styleSheet xmlns="{_MAIN}"><fonts count="4"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="16"/><name val="Calibri"/></font>'
          '<font><b/><sz val="13"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
          '<fill><patternFill patternType="solid"><fgColor rgb="FFE8ECF0"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
          f'<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="{3 * len(_LOOKS)}">'
          + "".join(f'<xf numFmtId="0" fontId="{font}" fillId="{fill}" borderId="0" xfId="0"{more} applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="top"{" wrapText=" + chr(34) + "1" + chr(34) if wrap else ""} readingOrder="{runs}"/></xf>'
                    for font, fill, more, wrap in _LOOKS for runs in range(3))
          + '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')

Value = str | int | None


def column(number: int) -> str:
    """0 is A, 26 is AA."""
    name = ""
    number += 1
    while number:
        number, rest = divmod(number - 1, 26)
        name = chr(65 + rest) + name
    return name


def fitted(text: str, cut: str) -> str:
    """As much as a cell can hold. Excel counts a sign beyond the first 65,536 as two."""
    if len(text) * 2 <= CELL or len(text.encode("utf-16-le")) // 2 <= CELL:
        return text
    size, keep = len(cut), 0
    for keep, char in enumerate(text):
        size += 2 if ord(char) > 0xFFFF else 1
        if size > CELL:
            break
    return text[:keep] + cut


@dataclass
class Sheet:
    name: str
    widths: tuple[int, ...]
    rows: Any = field(default_factory=list)  # each one a list of values with their styles
    filtered: bool = False  # whether the first row names the columns of all the others. If not, the sheet is prose

    def xml(self, rtl: bool, cut: str) -> Iterator[str]:
        last = f"{column((len(self.widths) if self.filtered else max((len(r) for r in self.rows), default=1)) - 1)}{max(len(self.rows), 1)}"
        view = f'<sheetView{" rightToLeft=" + chr(34) + "1" + chr(34) if rtl else ""} workbookViewId="0"'
        fit = "" if self.filtered else '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
        yield (f'{_HEAD}<worksheet xmlns="{_MAIN}">{fit}<dimension ref="A1:{last}"/><sheetViews>{view}'
               + ('><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/><selection pane="bottomLeft"/></sheetView>' if self.filtered else "/>") + '</sheetViews><sheetFormatPr defaultRowHeight="15"/><cols>'
               + "".join(f'<col min="{n}" max="{n}" width="{w}" customWidth="1"/>' for n, w in enumerate(self.widths, 1)) + "</cols><sheetData>")
        for number, row in enumerate(self.rows, 1):
            yield f'<row r="{number}">' + "".join(self.cell(f"{column(at)}{number}", value, style, cut, None if self.filtered else rtl) for at, (value, style) in enumerate(row) if value not in (None, "")) + "</row>"
        yield "</sheetData>" + (f'<autoFilter ref="A1:{last}"/>' if self.filtered else "")
        yield '<pageMargins left="0.5" right="0.5" top="0.6" bottom="0.6" header="0.3" footer="0.3"/><pageSetup paperSize="9" orientation="landscape"' + ("" if self.filtered else ' fitToWidth="1" fitToHeight="0"') + '/><headerFooter><oddFooter>&amp;C&amp;P / &amp;N</oddFooter></headerFooter></worksheet>'

    @staticmethod
    def cell(where: str, value: Value, style: int, cut: str, rtl: bool | None) -> str:
        if isinstance(value, int):
            return f'<c r="{where}" s="{FIGURE * 3}"><v>{value}</v></c>'
        text = fitted(str(value).replace("\r\n", "\n").replace("\r", "\n"), cut)
        runs = {None: 0, "ltr": 1, "rtl": 2}[leaning(text)] if rtl is None else 1 + rtl
        if style == PLAIN and ACTIVE.match(text):
            style = GUARDED
        return f'<c r="{where}" s="{style * 3 + runs}" t="inlineStr"><is><t xml:space="preserve">{escape(_CODED.sub("_x005F_", text))}</t></is></c>'


def summary(document: Document, name: str) -> Sheet:
    """The brief report as rows. A table keeps its columns, and everything else stands in the first ones."""
    sheet = Sheet(name, (34, 34, 26, 26, 26, 26, 26, 26))

    def add(block: Block) -> None:
        tell = lambda text: spoken(text, document.direction)  # noqa: E731
        rows = sheet.rows
        if isinstance(block, Heading):
            rows += [[], [(tell(block.text), SECTION)]]
        elif isinstance(block, Paragraph):
            rows.append([(tell(block.text), FIGURE)])
        elif isinstance(block, Items):
            rows.extend([(tell(x), FIGURE)] for x in block.rows)
        elif isinstance(block, Facts):
            rows.extend([(tell(k), PLAIN), (tell(v), FIGURE)] for k, v in block.rows)
        elif isinstance(block, Excerpt):
            rows.extend([(visible(x), PLAIN)] for x in block.text.splitlines())
        elif isinstance(block, Card):
            rows.append([(tell(block.title), SECTION)])
            for inner in block.blocks:
                add(inner)
        else:
            rows.append([(tell(c), HEADER) for c in block.columns])
            rows.extend([(int(x), FIGURE) if n in block.numbers and (x := tell(c)).isascii() and x.isdecimal() else (tell(c), PLAIN) for n, c in enumerate(r.cells)] for r in block.rows)
    sheet.rows.append([(visible(document.title), TITLE)])
    for item in document.blocks:
        add(item)
    return sheet


SELDOM = ("number", "audit", "earlier_statement", "became", "today")  # Without an earlier audit nobody needs these columns.


def _translated(words: Words, table: str, name: str) -> Callable[[Value], Value]:
    """How this language writes the values of one column. A value that somebody else made up stays as it is."""
    def one(group: str) -> Callable[[str], str]:
        return lambda x: words.name(group, x) or x

    def several(value: Value) -> Value:
        return words.text("marks")[0].join(one("question")(x) for x in value.split(", ")).replace("،", "، ").replace(",", ", ") if isinstance(value, str) and value else value

    def kind(value: str) -> str:
        area, _, rest = value.partition("/")
        return f"{one('owner')(area)}: {one('difference')(rest)}" if rest and area in ("translation", "publication") else one("type")(value)
    group = {"before": "verdict", "kind": {"open": "open", "statements": "kind"}.get(table, ""), "status": {"evidence": "read", "causes": "cause"}.get(table, "status"),
             "since": "changed cause" if table == "causes" else "since", "judged_by": "judged"}.get(name, name)
    if name == "question":
        return several
    if name == "type":
        return lambda x: kind(str(x)) if x else x
    if group in ("status", "read", "severity", "owner", "since", "verdict", "basis", "judged", "became", "standing", "state", "role", "approval", "completeness", "open", "kind", "found", "language", "cause", "changed cause", "correction") and not (table, name) == ("findings", "cause"):
        return lambda x: one(group)(str(x)) if x and x != NONE else x
    return lambda x: x


def sheets(report: Report, words: Words) -> Iterator[Sheet]:
    names = {t: words.name("sheet", t) or t for t in ("summary", "findings", "causes", "statements", "evidence", "open", "sources")}
    yield summary(Composer(report, words.language).brief(), names["summary"])
    for table in tables(report):
        if table.name not in names or not table.rows and report.shared:
            continue
        doubt = {n for n, name in enumerate(table.columns) if report.shared or name in SELDOM}
        empty = set(doubt)
        for row in table.rows if doubt else ():
            empty -= {n for n in empty if row[n] not in (None, "")}
            if not empty:
                break
        shown = [n for n, name in enumerate(table.columns) if n not in doubt or n not in empty and not (name == "owner" and report.hides("owners"))]
        yield _sheet(table, shown, names[table.name], words)


def _sheet(table: Table, shown: list[int], name: str, words: Words) -> Sheet:
    if len(table.rows) >= ROWS:
        raise InvalidInput(f"a spreadsheet has no room for {len(table.rows)} {table.name}, select a part of the report")
    ways = [_translated(words, table.name, table.columns[n]) for n in shown]
    head = [(words.name("column", table.columns[n]) or table.columns[n], HEADER) for n in shown]
    make = table.rows.make if isinstance(table.rows, Later) else lambda row: row

    def one(item: Any) -> list[tuple[Value, int]]:
        if item is None:
            return head
        row = make(item)
        return [(visible(x) if isinstance(x := way(row[n]), str) else x, PLAIN) for n, way in zip(shown, ways)]
    return Sheet(name, tuple(_WIDE.get(table.columns[n], 18) for n in shown), Later([None, *(table.rows.items if isinstance(table.rows, Later) else table.rows)], one), True)


def write(report: Report, language: str) -> bytes:
    words = Words(language)
    pages = list(sheets(report, words))
    rtl = language == "ar"
    title = words.text("report").replace("{project}", visible(report.title))
    parts: list[tuple[str, Iterable[str]]] = [
        ("[Content_Types].xml", [f'{_HEAD}<Types xmlns="{_TYPES}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                                 f'<Override PartName="/xl/workbook.xml" ContentType="{_KIND}sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="{_KIND}styles+xml"/>',
                                 '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
                                 *(f'<Override PartName="/xl/worksheets/sheet{n}.xml" ContentType="{_KIND}worksheet+xml"/>' for n in range(1, len(pages) + 1)), "</Types>"]),
        ("_rels/.rels", [f'{_HEAD}<Relationships xmlns="{_PARTS}"><Relationship Id="rId1" Type="{_LINKS}/officeDocument" Target="xl/workbook.xml"/>',
                         '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>']),
        ("docProps/core.xml", [f'{_HEAD}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
                               f'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>{escape(title)}</dc:title><dc:creator>KazProof</dc:creator><dcterms:created xsi:type="dcterms:W3CDTF">{escape(report.moment)}</dcterms:created>',
                               f"<dc:language>{language}</dc:language></cp:coreProperties>"]),
        ("xl/workbook.xml", [f'{_HEAD}<workbook xmlns="{_MAIN}" xmlns:r="{_LINKS}"><bookViews><workbookView/></bookViews><sheets>', *(f'<sheet name="{escape(p.name)}" sheetId="{n}" r:id="rId{n}"/>' for n, p in enumerate(pages, 1)),
                             "</sheets><definedNames>", *(f"""<definedName name="_xlnm._FilterDatabase" localSheetId="{n}" hidden="1">'{escape(p.name)}'!$A$1:${column(len(p.rows[0]) - 1)}${len(p.rows)}</definedName>""" for n, p in enumerate(pages) if p.filtered),
                             *(f"""<definedName name="_xlnm.Print_Titles" localSheetId="{n}">'{escape(p.name)}'!$1:$1</definedName>""" for n, p in enumerate(pages) if p.filtered), "</definedNames></workbook>"]),
        ("xl/_rels/workbook.xml.rels", [f'{_HEAD}<Relationships xmlns="{_PARTS}">', *(f'<Relationship Id="rId{n}" Type="{_LINKS}/worksheet" Target="worksheets/sheet{n}.xml"/>' for n in range(1, len(pages) + 1)),
                                        f'<Relationship Id="rId{len(pages) + 1}" Type="{_LINKS}/styles" Target="styles.xml"/></Relationships>']),
        ("xl/styles.xml", [STYLES]),
        *((f"xl/worksheets/sheet{n}.xml", p.xml(rtl, words.text("cut cell"))) for n, p in enumerate(pages, 1))]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, pieces in parts:
            about = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))  # no clock, so that the same report gives the same file
            about.compress_type, about.create_system, about.external_attr = zipfile.ZIP_DEFLATED, 3, 0o644 << 16
            archive.writestr(about, b"".join(x.encode("utf-8") for x in pieces))
    return out.getvalue()
