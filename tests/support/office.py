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
