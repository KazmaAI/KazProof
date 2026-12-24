"""Writes the invented documents of this example: a PDF, two Word files and a workbook. It needs nothing but Python.

`python make.py` writes them as the library published them. `python make.py 21 8 40` writes them with other numbers: the days of a loan, the books of a member and the seats at the harbour.
"""
from html import escape
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
SPACE = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
SHEET = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
KINDS = "application/vnd.openxmlformats-officedocument."
LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
LETTERS = {"C": "0E1110101110E", "L": "101010101011F", "O": "0E11111111110E", "S": "0F10100E01011E", "E": "1F10101E10101F", "D": "1E11111111111E", "I": "0E04040404040E", "N": "11191513111111", "M": "111B1515111111", "A": "0E11111F111111", "Y": "11110A04040404", " ": "00000000000000"}


# PDF ------------------------------------------------------------------------------------------

def line(text: str, x: int, y: int, size: int = 11, font: str = "F1") -> str:
    return f"BT /{font} {size} Tf {x} {y} Td ({text}) Tj ET\n"


def table(rows: list[tuple[str, ...]], xs: tuple[int, ...], top: int, step: int = 22) -> str:
    """Cells between lines."""
    bottom = top - step * len(rows)
    drawn = "".join(f"{xs[0]} {top - step * n} m {xs[-1]} {top - step * n} l S\n" for n in range(len(rows) + 1)) + "".join(f"{x} {top} m {x} {bottom} l S\n" for x in xs)
    return "0.5 w\n" + drawn + "".join(line(cell, x + 6, top - step * n - 15, 10, "F2" if not n else "F1") for n, row in enumerate(rows) for cell, x in zip(row, xs))


def notice(text: str, large: int = 8) -> tuple[int, int, bytes]:
    """A picture of an old notice, as a scanner would make it. Its text is only dots."""
    rows = []
    for y in range(-2, 9):
        bits = "0" * 16 + "".join(f"{int(LETTERS[x].ljust(14, '0')[2 * y:2 * y + 2], 16):05b}0" if 0 <= y < 7 else "0" * 6 for x in text) + "0" * 16
        rows += ["".join(b * large for b in bits)] * large
    wide = len(rows[0]) + -len(rows[0]) % 8
    return wide, len(rows), b"".join(int(row.ljust(wide, "0"), 2).to_bytes(wide // 8, "big") for row in rows)


def pdf(pages: list[str], picture: tuple[int, int, bytes]) -> bytes:
    wide, high, dots = picture
    count = len(pages)
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", f"<</Type/Pages/Count {count}/Kids[{' '.join(f'{6 + 2 * n} 0 R' for n in range(count))}]>>".encode(),
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold/Encoding/WinAnsiEncoding>>",
               f"<</Type/XObject/Subtype/Image/Width {wide}/Height {high}/BitsPerComponent 1/ColorSpace/DeviceGray/Decode[1 0]/Length {len(dots)}>>stream\n".encode() + dots + b"\nendstream"]
    for n, content in enumerate(pages):
        objects.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<</Font<</F1 3 0 R/F2 4 0 R>>/XObject<</Scan 5 0 R>>>>/Contents {7 + 2 * n} 0 R>>".encode())
        objects.append(f"<</Length {len(content)}>>stream\n{content}\nendstream".encode())
    out, places = b"%PDF-1.7\n", []
    for number, body in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    rows = "".join(f"{place:010} 00000 n \n" for place in places)
    return out + f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{rows}trailer\n<</Size {len(objects) + 1}/Root 1 0 R>>\nstartxref\n{len(out)}\n%%EOF\n".encode()


# Office ---------------------------------------------------------------------------------------

def pack(path: Path, main: str, kinds: dict[str, str], parts: dict[str, str], links: str = "") -> None:
    """The parts of an Office file. `main` is the first one that a program opens."""
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    relations = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
    folder, _, name = main.partition("/")
    files = {"[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             + "".join(f'<Override PartName="/{part}" ContentType="{KINDS}{kind}+xml"/>' for part, kind in kinds.items()) + "</Types>",
             "_rels/.rels": f'<Relationships {relations}><Relationship Id="r1" Type="{LINKS}officeDocument" Target="{main}"/></Relationships>',
             f"{folder}/_rels/{name}.rels": f"<Relationships {relations}>{links}</Relationships>", **parts}
    with zipfile.ZipFile(path, "w") as archive:
        for part, text in files.items():
            entry = zipfile.ZipInfo(part, (2027, 1, 1, 0, 0, 0))
            entry.create_system = 3  # The same bytes on every system.
            archive.writestr(entry, head + text)


def word(path: Path, title: str, *lines: str, right: bool = False) -> None:
    way = "<w:bidi/>" if right else ""
    body = "".join(f'<w:p><w:pPr>{style}{way}</w:pPr><w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>' for text, style in [(title, '<w:pStyle w:val="Heading1"/>'), *((x, "") for x in lines)])
    pack(path, "word/document.xml", {"word/document.xml": "wordprocessingml.document.main", "word/styles.xml": "wordprocessingml.styles"},
         {"word/document.xml": f"<w:document {SPACE}><w:body>{body}</w:body></w:document>",
          "word/styles.xml": f'<w:styles {SPACE}><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="36"/></w:rPr></w:style></w:styles>'},
         f'<Relationship Id="r1" Type="{LINKS}styles" Target="styles.xml"/>')


def workbook(path: Path, name: str, rows: list[tuple[str | int, ...]]) -> None:
    cells = "".join(f'<row r="{r}">' + "".join(f'<c r="{chr(65 + c)}{r}"><v>{x}</v></c>' if isinstance(x, int) else f'<c r="{chr(65 + c)}{r}" t="inlineStr"><is><t>{escape(x)}</t></is></c>' for c, x in enumerate(row)) + "</row>" for r, row in enumerate(rows, 1))
    pack(path, "xl/workbook.xml", {"xl/workbook.xml": "spreadsheetml.sheet.main", "xl/worksheets/sheet1.xml": "spreadsheetml.worksheet"},
         {"xl/workbook.xml": f'<workbook {SHEET}><sheets><sheet name="{name}" sheetId="1" r:id="r1"/></sheets></workbook>', "xl/worksheets/sheet1.xml": f"<worksheet {SHEET}><sheetData>{cells}</sheetData></worksheet>"},
         f'<Relationship Id="r1" Type="{LINKS}worksheet" Target="worksheets/sheet1.xml"/>')


def main(days: int = 28, books: int = 10, seats: int = 60) -> None:
    help_ = HERE / "help"
    for folder in (help_, HERE / "product"):
        folder.mkdir(exist_ok=True)
    first = line("Member handbook", 60, 770, 24, "F2") + line("Loans", 60, 720, 16, "F2") + line(f"Books are lent for {days} days.", 60, 690) + line(f"A member can borrow {books} books at the same time.", 60, 660)
    second = line("Fees", 60, 770, 16, "F2") + table([("Medium", "Loan period", "Fee per day"), ("Book", f"{days} days", "0.20 EUR"), ("Film", "7 days", "1.00 EUR")], (60, 200, 320, 440), 740)
    third = "q 400 0 0 60 60 700 cm /Scan Do Q"
    (help_ / "handbook.pdf").write_bytes(pdf([first, second, third], notice("CLOSED IN MAY")))
    word(help_ / "welcome.docx", "Welcome", f"Books are lent for {days} days.", f"The branch at the harbour has {seats} seats.")
    word(help_ / "welcome.ar.docx", "أهلًا بكم", "تُعار الكتب لمدة 21 يومًا.", right=True)
    workbook(HERE / "product" / "branches.xlsx", "Branches", [("Branch", "Seats", "Computers"), ("Harbour", 40, 6), ("Old Town", 25, 4)])


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
