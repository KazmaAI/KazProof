"""Small writers of Word, Excel and PowerPoint files, and an own walk along the places that the readers name."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from html import escape
import io
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
OPEN = "http://schemas.openxmlformats.org/"
LINKS = f"{OPEN}officeDocument/2006/relationships"
KINDS = f"{OPEN}package/2006/content-types"
RELS = f"{OPEN}package/2006/relationships"
TYPE = "application/vnd.openxmlformats-officedocument."
MS = "http://schemas.microsoft.com/office/"
SPACES = {"w": f"{OPEN}wordprocessingml/2006/main", "s": f"{OPEN}spreadsheetml/2006/main", "p": f"{OPEN}presentationml/2006/main", "a": f"{OPEN}drawingml/2006/main", "r": LINKS,
          "wp": f"{OPEN}drawingml/2006/wordprocessingDrawing", "xdr": f"{OPEN}drawingml/2006/spreadsheetDrawing", "pic": f"{OPEN}drawingml/2006/picture", "c": f"{OPEN}drawingml/2006/chart", "dgm": f"{OPEN}drawingml/2006/diagram",
          "m": f"{OPEN}officeDocument/2006/math", "mc": f"{OPEN}markup-compatibility/2006", "v": "urn:schemas-microsoft-com:vml", "o": "urn:schemas-microsoft-com:office:office",
          "wps": f"{MS}word/2010/wordprocessingShape", "w14": f"{MS}word/2010/wordml", "a14": f"{MS}drawing/2010/main", "adec": f"{MS}drawing/2017/decorative", "cx1": f"{MS}drawing/2015/9/8/chartex", "x9": "urn:unknown:x9"}
XMLNS = " ".join(f'xmlns:{k}="{v}"' for k, v in SPACES.items())


def strict(text: str) -> str:
    """The same XML with the addresses of the strict kind."""
    text = re.sub(r"http://schemas\.openxmlformats\.org/officeDocument/2006/(relationships|math)", r"http://purl.oclc.org/ooxml/officeDocument/\1", text)
    return re.sub(r"http://schemas\.openxmlformats\.org/(wordprocessingml|spreadsheetml|presentationml|drawingml)/2006/(\w+)", r"http://purl.oclc.org/ooxml/\1/\2", text)


def pack(parts: Mapping[str, str | bytes], *, method: int = zipfile.ZIP_DEFLATED) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", method) as archive:
        for name, content in parts.items():
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.filename = name  # Python changes some names on Windows.
            archive.writestr(info, content if isinstance(content, bytes) else content.encode("utf-8"), method)
    return out.getvalue()


def unpack(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {x.filename: archive.read(x) for x in archive.infolist()}


def types(overrides: Mapping[str, str]) -> str:
    return (f'{HEAD}<Types xmlns="{KINDS}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
            + "".join(f'<Override PartName="/{name}" ContentType="{kind}"/>' for name, kind in overrides.items()) + "</Types>")


def relations(*rows: Sequence[str]) -> str:
    """Rows of ID, kind and target. A fourth value says that the target lies outside."""
    return f'{HEAD}<Relationships xmlns="{RELS}">' + "".join(
        f'<Relationship Id="{row[0]}" Type="{row[1] if ":" in row[1] else LINKS + "/" + row[1]}" Target="{escape(row[2])}"{" TargetMode=" + chr(34) + "External" + chr(34) if len(row) > 3 else ""}/>' for row in rows) + "</Relationships>"


# Word ---------------------------------------------------------------------------------------

def run(text: str, look: str = "") -> str:
    return f'<w:r>{f"<w:rPr>{look}</w:rPr>" if look else ""}<w:t xml:space="preserve">{escape(text, False)}</w:t></w:r>'


def par(*content: str, style: str = "", props: str = "") -> str:
    """A paragraph. Content without markup is a run."""
    about = (f'<w:pStyle w:val="{style}"/>' if style else "") + props
    return f'<w:p>{f"<w:pPr>{about}</w:pPr>" if about else ""}{"".join(x if x.startswith("<") else run(x) for x in content)}</w:p>'


def listed(num: int | str, depth: int = 0) -> str:
    return f'<w:numPr><w:ilvl w:val="{depth}"/><w:numId w:val="{num}"/></w:numPr>'


def cell(*content: str, props: str = "") -> str:
    return f'<w:tc>{f"<w:tcPr>{props}</w:tcPr>" if props else ""}{"".join(x if x.startswith("<") else par(x) for x in content) or par()}</w:tc>'


def row(*cells: str, props: str = "") -> str:
    return f'<w:tr>{f"<w:trPr>{props}</w:trPr>" if props else ""}{"".join(x if x.startswith("<") else cell(x) for x in cells)}</w:tr>'


def table(*rows: str, props: str = "") -> str:
    return f"<w:tbl><w:tblPr>{props}</w:tblPr>{''.join(rows)}</w:tbl>"


def style(ident: str, name: str, *, based: str = "", props: str = "", look: str = "", kind: str = "paragraph", default: bool = False) -> str:
    return (f'<w:style w:type="{kind}" w:styleId="{ident}"{" w:default=" + chr(34) + "1" + chr(34) if default else ""}><w:name w:val="{name}"/>{f"<w:basedOn w:val={chr(34)}{based}{chr(34)}/>" if based else ""}'
            f'{f"<w:pPr>{props}</w:pPr>" if props else ""}{f"<w:rPr>{look}</w:rPr>" if look else ""}</w:style>')


NORMAL = style("Normal", "Normal", default=True)
HEADINGS = NORMAL + "".join(style(f"Heading{n}", f"heading {n}", based="Normal", props=f'<w:outlineLvl w:val="{n - 1}"/>') for n in range(1, 4))


def level(depth: int, text: str, form: str = "decimal", start: int | None = 1, more: str = "") -> str:
    return f'<w:lvl w:ilvl="{depth}">{"" if start is None else f"<w:start w:val={chr(34)}{start}{chr(34)}/>"}<w:numFmt w:val="{form}"/>{more}<w:lvlText w:val="{escape(text)}"/></w:lvl>'


def shape(ident: int, *levels: str, more: str = "") -> str:
    return f'<w:abstractNum w:abstractNumId="{ident}"><w:multiLevelType w:val="multilevel"/>{more}{"".join(levels)}</w:abstractNum>'


def num(ident: int, of: int, *changes: str) -> str:
    return f'<w:num w:numId="{ident}"><w:abstractNumId w:val="{of}"/>{"".join(changes)}</w:num>'


def docx(body: str = "", *, links: Sequence[Sequence[str]] = (), extra: Mapping[str, str | bytes] = {}, kinds: Mapping[str, str] = {}, main: str = "document.main+xml", **parts: str) -> bytes:
    """`parts` are the insides of styles, numbering, footnotes, endnotes, comments, settings and headers such as header1."""
    roots = {"styles": "styles", "numbering": "numbering", "footnotes": "footnotes", "endnotes": "endnotes", "comments": "comments", "settings": "settings", "header": "hdr", "footer": "ftr"}
    word = TYPE + "wordprocessingml."
    files: dict[str, str | bytes] = {"_rels/.rels": relations(("rId1", "officeDocument", "word/document.xml")), "word/document.xml": f"{HEAD}<w:document {XMLNS}><w:body>{body}<w:sectPr/></w:body></w:document>"}
    overrides, rows = {"word/document.xml": main if "/" in main else word + main}, list(links)
    for number, (name, inside) in enumerate(parts.items(), 100):
        kind = name.rstrip("0123456789")
        files[f"word/{name}.xml"] = f"{HEAD}<w:{roots[kind]} {XMLNS}>{inside}</w:{roots[kind]}>"
        overrides[f"word/{name}.xml"] = f"{word}{kind}+xml"
        rows.append((f"rId{number}", kind, f"{name}.xml"))
    if rows:
        files["word/_rels/document.xml.rels"] = relations(*rows)
    return pack({"[Content_Types].xml": types({**overrides, **kinds}), **files, **extra})


# Excel --------------------------------------------------------------------------------------

def value(where: str, content: object = None, style: int = 0, formula: str | None = None, **more: str) -> str:
    """A cell. Texts stand inside of it, `more` are its other attributes. Content that begins with < is its inside as it is."""
    kind, inside = "", ""
    if isinstance(content, bool):
        kind, inside = "b", f"<v>{int(content)}</v>"
    elif isinstance(content, str) and content.startswith("<"):
        inside = content
    elif isinstance(content, str) and formula is None:
        kind, inside = "inlineStr", f'<is><t xml:space="preserve">{escape(content, False)}</t></is>'
    elif content is not None:
        kind, inside = "str" if isinstance(content, str) else "", f"<v>{escape(str(content), False)}</v>"
    about = {"r": where, **({"s": str(style)} if style else {}), **({"t": kind} if kind else {}), **more}
    return f'<c {" ".join(f"{k}={chr(34)}{v}{chr(34)}" for k, v in about.items())}>{"" if formula is None else f"<f>{escape(formula, False)}</f>"}{inside}</c>'


def letter(number: int) -> str:
    """0 is A."""
    return letter(number // 26 - 1) + chr(65 + number % 26) if number > 25 else chr(65 + number)


def line(number: int, *content: object, left: int = 0, style: int | Sequence[int] = 0, **more: str) -> str:
    """A row. Content is a value or the finished XML of a cell, None leaves a cell out."""
    looks = [style] * len(content) if isinstance(style, int) else style
    cells = "".join(x if isinstance(x, str) and x.startswith("<c ") else value(f"{letter(left + n)}{number}", x, looks[n]) for n, x in enumerate(content) if x is not None)
    return f'<row r="{number}"{"".join(f" {k}={chr(34)}{v}{chr(34)}" for k, v in more.items())}>{cells}</row>'


def lines(*rows: Sequence[object], top: int = 1, left: int = 0) -> str:
    return "".join(line(n, *row, left=left) for n, row in enumerate(rows, top) if row)


def sheet(rows: str = "", before: str = "", after: str = "", root: str = "worksheet") -> str:
    """`before` and `after` stand on both sides of the cells."""
    return f"{HEAD}<{root} {XMLNS.replace('xmlns:s=', 'xmlns=')}>{before}<sheetData>{rows}</sheetData>{after}</{root}>"


def looks(*codes: str, fonts: Sequence[str] = (), cells: Sequence[tuple[int, int]] = ()) -> str:
    """Styles. Number n has the n-th format, 0 is the usual one. `cells` are more styles as pairs of a format and a font."""
    formats = "".join(f'<numFmt numFmtId="{163 + n}" formatCode="{escape(x)}"/>' for n, x in enumerate(codes, 1))
    listed = [(n, 0) for n in range(len(codes) + 1)] + list(cells)
    return (f'{HEAD}<styleSheet {XMLNS.replace("xmlns:s=", "xmlns=")}><numFmts>{formats}</numFmts><fonts><font><name val="Calibri"/></font>{"".join(f"<font>{x}</font>" for x in fonts)}</fonts><fills><fill><patternFill/></fill></fills><borders><border/></borders><cellStyleXfs><xf/></cellStyleXfs><cellXfs>'
            + "".join(f'<xf numFmtId="{163 + n if n else 0}" fontId="{font}"/>' for n, font in listed) + "</cellXfs></styleSheet>")


def xlsx(*sheets: str, names: Sequence[str] = (), states: Mapping[int, str] = {}, styles: str = "", strings: str = "", book: str = "", links: Mapping[int, Sequence[Sequence[str]]] = {}, kinds: Mapping[int, str] = {}, extra: Mapping[str, str | bytes] = {}) -> bytes:
    """A workbook. `links` are the relations of a sheet by its number, which starts at 0, `kinds` say if one is something else than a worksheet."""
    files: dict[str, str | bytes] = {}
    overrides, rows, listed = {"xl/workbook.xml": f"{TYPE}spreadsheetml.sheet.main+xml"}, [], ""
    for n, content in enumerate(sheets):
        name = f"xl/worksheets/sheet{n + 1}.xml"
        files[name] = content if content.startswith("<?xml") else sheet(content)
        overrides[name] = f"{TYPE}spreadsheetml.{kinds.get(n, 'worksheet')}+xml"
        rows.append((f"rId{n + 1}", kinds.get(n, "worksheet"), f"worksheets/sheet{n + 1}.xml"))
        listed += f'<sheet name="{escape(names[n] if n < len(names) else f"Sheet{n + 1}")}" sheetId="{n + 1}" r:id="rId{n + 1}"{f" state={chr(34)}{states[n]}{chr(34)}" if n in states else ""}/>'
        if n in links:
            files[f"xl/worksheets/_rels/sheet{n + 1}.xml.rels"] = relations(*links[n])
    for name, content in (("styles", styles), ("sharedStrings", strings)):
        if content:
            files[f"xl/{name}.xml"] = content if content.startswith("<?xml") else f'{HEAD}<sst xmlns="{SPACES["s"]}">{content}</sst>'
            overrides[f"xl/{name}.xml"] = f"{TYPE}spreadsheetml.{name}+xml"
            rows.append((f"rId{len(rows) + 1}", name, f"{name}.xml"))
    files["xl/workbook.xml"] = f'{HEAD}<workbook {XMLNS.replace("xmlns:s=", "xmlns=")}>{book}<sheets>{listed}</sheets></workbook>'
    return pack({"[Content_Types].xml": types(overrides), "_rels/.rels": relations(("rId1", "officeDocument", "xl/workbook.xml")), "xl/_rels/workbook.xml.rels": relations(*rows), **files, **extra})


# PowerPoint ---------------------------------------------------------------------------------

def text(*content: str, props: str = "", level: int = 0, look: str = "") -> str:
    """A paragraph of a slide. Content without markup is a run."""
    about = f'<a:pPr{f" lvl={chr(34)}{level}{chr(34)}" if level else ""}>{props}</a:pPr>' if props or level else ""
    return f'<a:p>{about}{"".join(x if x.startswith("<") else f"<a:r>{look}<a:t>{escape(x, False)}</a:t></a:r>" for x in content)}</a:p>'


def body(*paragraphs: str, rules: str = "") -> str:
    return f'<p:txBody><a:bodyPr/><a:lstStyle>{rules}</a:lstStyle>{"".join(x if x.startswith("<") else text(x) for x in paragraphs) or "<a:p/>"}</p:txBody>'


def item(*paragraphs: str, kind: str | None = None, idx: int | None = None, about: str = "", at: Sequence[int] = (), rules: str = "", tag: str = "sp") -> str:
    """A shape. With a kind or a number it is a placeholder, `at` is left, top, width and height."""
    held = f'<p:ph{f" type={chr(34)}{kind}{chr(34)}" if kind else ""}{f" idx={chr(34)}{idx}{chr(34)}" if idx is not None else ""}/>' if kind is not None or idx is not None else ""
    place = '<a:xfrm><a:off x="{}" y="{}"/><a:ext cx="{}" cy="{}"/></a:xfrm>'.format(*at) if at else ""
    return f'<p:{tag}><p:nvSpPr><p:cNvPr id="2" name="Shape 1"{about}/><p:cNvSpPr/><p:nvPr>{held}</p:nvPr></p:nvSpPr><p:spPr>{place}</p:spPr>{body(*paragraphs, rules=rules)}</p:{tag}>'


def page(*shapes: str, root: str = "sld", more: str = "", after: str = "") -> str:
    return f'{HEAD}<p:{root} {XMLNS}{more}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>{"".join(shapes)}</p:spTree></p:cSld>{after}</p:{root}>'


BULLET = '<a:buFont typeface="Arial"/><a:buChar char="&#8226;"/>'
MASTER = page(item("Title", kind="title"), item("Text", kind="body", idx=1), item("1", kind="sldNum", idx=4), root="sldMaster",
              after=f'<p:txStyles><p:titleStyle><a:lvl1pPr><a:buNone/></a:lvl1pPr></p:titleStyle><p:bodyStyle>{"".join(f"<a:lvl{n}pPr>{BULLET}</a:lvl{n}pPr>" for n in range(1, 6))}</p:bodyStyle><p:otherStyle/></p:txStyles>')
LAYOUT = page(item("Title", kind="title"), item("Text", idx=1), root="sldLayout")


def pptx(*slides: str, layout: str = LAYOUT, master: str = MASTER, links: Mapping[int, Sequence[Sequence[str]]] = {}, about: str = "", rules: str = "", extra: Mapping[str, str | bytes] = {}) -> bytes:
    """A presentation. Slides are the shapes on them or whole parts, `links` are more relations of a slide by its number, which starts at 0."""
    kinds = TYPE + "presentationml."
    files: dict[str, str | bytes] = {"ppt/slideLayouts/slideLayout1.xml": layout, "ppt/slideMasters/slideMaster1.xml": master, "ppt/slideLayouts/_rels/slideLayout1.xml.rels": relations(("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")),
                                     "ppt/slideMasters/_rels/slideMaster1.xml.rels": relations(("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"))}
    overrides = {"ppt/presentation.xml": f"{kinds}presentation.main+xml", "ppt/slideLayouts/slideLayout1.xml": f"{kinds}slideLayout+xml", "ppt/slideMasters/slideMaster1.xml": f"{kinds}slideMaster+xml"}
    rows, listed = [("rId1", "slideMaster", "slideMasters/slideMaster1.xml")], ""
    for n, content in enumerate(slides):
        files[f"ppt/slides/slide{n + 1}.xml"] = content if content.startswith("<?xml") else page(content)
        files[f"ppt/slides/_rels/slide{n + 1}.xml.rels"] = relations(("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), *links.get(n, ()))
        overrides[f"ppt/slides/slide{n + 1}.xml"] = f"{kinds}slide+xml"
        rows.append((f"rId{n + 2}", "slide", f"slides/slide{n + 1}.xml"))
        listed += f'<p:sldId id="{256 + n}" r:id="rId{n + 2}"/>'
    files["ppt/presentation.xml"] = (f'{HEAD}<p:presentation {XMLNS}{about}><p:sldMasterIdLst><p:sldMasterId r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>{listed}</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/>'
                                     f'{f"<p:defaultTextStyle>{rules}</p:defaultTextStyle>" if rules else ""}</p:presentation>')
    return pack({"[Content_Types].xml": types(overrides), "_rels/.rels": relations(("rId1", "officeDocument", "ppt/presentation.xml")), "ppt/_rels/presentation.xml.rels": relations(*rows), **files, **extra})


# Places -------------------------------------------------------------------------------------

def found(data: bytes, where: str) -> ET.Element:
    """The element that a place such as `word/document.xml /body/p[12]` names. It uses nothing of the product."""
    name, _, path = where.partition(" /")
    root = ET.fromstring(unpack(data)[name])
    steps = [re.fullmatch(r"([\w.]+)(?:\[(\d+)\])?", x).groups() for x in path.split("/") if not x.startswith("@")]
    local = lambda node: node.tag.rpartition("}")[2]  # noqa: E731
    if steps and steps[0][0] == local(root):
        steps.pop(0)
    node = root
    for wanted, number in steps:
        same = [x for x in node if local(x) == wanted]
        node = same[int(number or 1) - 1]
    return node


def words(node: ET.Element) -> str:
    """The text of an element without what a program does not show as text."""
    return re.sub(r"\s+", " ", "".join(x.text or "" for x in node.iter() if x.tag.rpartition("}")[2] == "t")).strip()


def named(data: bytes, where: str) -> str:
    """The text that stands at a place, found without the product. A place can end with the attribute that holds the text."""
    path, _, attribute = where.partition("/@")
    node = found(data, path)
    if attribute:
        return next(v for k, v in node.attrib.items() if k.rpartition("}")[2] == attribute)
    return words(node)


def shown(transcript) -> list[tuple[str, str]]:
    return [(p.form, transcript.text[p.start:p.end]) for p in transcript.parts]


def problems(transcript) -> list[tuple[str, str]]:
    return [(p.detail, p.place.where) for p in transcript.problems]


def plain(text: str) -> str:
    """Letters and digits only, so that two ways to write the same text can be compared."""
    return "".join(x for x in unicodedata.normalize("NFKC", text) if x.isalnum())


def stored(data: bytes, where: str) -> str | None:
    """What a workbook keeps in the cell at a place such as 'Price list'!B4. None if there is no such cell. It uses nothing of the product."""
    raw = unpack(data)
    local = lambda node: node.tag.rpartition("}")[2]  # noqa: E731
    name, _, area = where.rpartition("!")
    name = name[1:-1].replace("''", "'") if name.startswith("'") else name
    listed = next(x for x in ET.fromstring(raw["xl/workbook.xml"]).iter() if local(x) == "sheet" and x.get("name") == name)
    ident = next(v for k, v in listed.items() if k.endswith("}id"))
    target = next(x.get("Target") for x in ET.fromstring(raw["xl/_rels/workbook.xml.rels"]) if x.get("Id") == ident)
    cell = next((x for x in ET.fromstring(raw[f"xl/{target}"]).iter() if local(x) == "c" and x.get("r") == area.partition(":")[0]), None)
    if cell is None:
        return None
    if cell.get("t") == "s":
        cell = [x for x in ET.fromstring(raw["xl/sharedStrings.xml"]) if local(x) == "si"][int(next(x.text for x in cell if local(x) == "v"))]
    return "".join(x.text or "" for x in cell.iter() if local(x) in ("v", "t"))


def misplaced(data: bytes, transcript) -> list[str]:
    """Parts of the text that do not stand where the transcript says. Something that is not shown may stand between two words."""
    wrong = []
    for start, end, place in transcript.places:
        there, at = plain(named(data, place.where)), 0
        for word in transcript.text[start:end].split():
            if (found := there.find(plain(word), at)) < 0:
                wrong.append(f"{word!r} is not at {place.where}")
                break
            at = found + len(plain(word))
    return wrong
