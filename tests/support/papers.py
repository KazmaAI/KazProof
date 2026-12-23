"""Read back the PDF and spreadsheet files that KazProof writes. Strict on purpose: only what our own writers produce is understood."""
from __future__ import annotations

from dataclasses import dataclass, field
import io
import re
import unicodedata
from xml.etree import ElementTree
import zipfile
import zlib

NUMBER = r"-?\d+(?:\.\d+)?"
SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


@dataclass
class Show:
    """Neighbouring signs on a page."""

    x: float
    y: float
    size: float
    font: int
    color: str
    letters: tuple[str, ...]  # of each glyph, from left to right
    width: float

    @property
    def text(self) -> str:
        return "".join(self.letters)

    @property
    def read(self) -> str:
        """In the order of reading. Neighbours of one direction are written together, so the direction of one letter is that of all."""
        rtl = any(unicodedata.bidirectional(x) in ("R", "AL") for x in self.text)
        return "".join(re.sub(r"[^\W\u0590-\u08ff\ufb1d-\ufefc]+", lambda m: m[0][::-1], "".join(reversed(self.letters)))) if rtl else self.text


@dataclass
class Leaf:
    shows: list[Show] = field(default_factory=list)
    boxes: list[tuple[float, ...]] = field(default_factory=list)
    links: list[tuple[tuple[float, ...], str, str]] = field(default_factory=list)  # corners, anchor, other file

    def rows(self) -> list[str]:
        """The signs from left to right, one text for each height and column of a page."""
        found: dict[float, list[Show]] = {}
        for show in self.shows:
            found.setdefault(show.y, []).append(show)
        def joined(row: list[Show]) -> str:
            row, text = sorted(row, key=lambda s: s.x), ""
            for last, show in zip([None, *row], row):
                text += (" " if last and last.width and show.width and show.x - last.x - last.width > 1.5 else "") + show.text
            return text
        return [joined(row) for _, row in sorted(found.items(), reverse=True)]


class Paper:
    def __init__(self, data: bytes):
        self.data = data
        assert data.startswith(b"%PDF-1.7\n") and data.endswith(b"%%EOF\n")
        start = int(re.search(rb"startxref\n(\d+)\n%%EOF\n$", data)[1])
        table = re.match(rb"xref\n0 (\d+)\n0000000000 65535 f \n((?:\d{10} 00000 n \n)*)trailer\n(<<.*>>)\n", data[start:])
        assert table, "the table of objects is where the file says"
        places = [int(x[:10]) for x in table[2].splitlines()]
        assert len(places) + 1 == int(table[1])
        self.objects: dict[int, tuple[str, bytes]] = {}
        for number, place in enumerate(places, 1):
            head = b"%d 0 obj\n" % number
            assert data[place:place + len(head)] == head, number
            end = data.index(b"\nendobj\n", place)
            body = data[place + len(head):end]
            about, mark, content = body.partition(b"\nstream\n")
            if mark:
                size = int(re.search(rb"/Length (\d+)", about)[1])
                assert content[size:] == b"\nendstream", number
                content = zlib.decompress(content[:size])
            self.objects[number] = about.decode("latin-1"), content
        self.trailer = table[3].decode("latin-1")
        for about, _ in self.objects.values():
            assert about, "an object was reserved and never written"
            assert all(int(n) in self.objects for n in re.findall(r"(\d+) 0 R", about)), about
        self.root = self.get(self.trailer, "Root")
        self.info = self.get(self.trailer, "Info")
        self.fonts: dict[int, tuple[dict[str, str], dict[int, float]]] = {}
        self.leaves = list(map(self._leaf, self._numbers(self.objects[int(re.search(r"/Pages (\d+)", self.root)[1])][0], "Kids")))
        names = re.search(r"/Dests<</Names\[(.*?)\]>>>>", self.root)
        listed = re.findall(r"<([0-9A-F]+)>\[", names[1])
        assert listed == sorted(set(listed)), "a reader looks for a name by halves"
        kids = self._numbers(self.objects[int(re.search(r"/Pages (\d+)", self.root)[1])][0], "Kids")
        self.places = {self.string(a): (kids.index(int(p)), float(y)) for a, p, y in re.findall(rf"<([0-9A-F]+)>\[(\d+) 0 R/XYZ null ({NUMBER}) null\]", names[1] + "]")} if names else {}

    def get(self, about: str, key: str) -> str:
        return self.objects[int(re.search(rf"/{key} (\d+) 0 R", about)[1])][0]

    @staticmethod
    def _numbers(about: str, key: str) -> list[int]:
        return [int(x) for x in re.findall(r"(\d+) 0 R", re.search(rf"/{key}\[(.*?)\]", about)[1])]

    @staticmethod
    def string(value: str) -> str:
        text = bytes.fromhex(value).decode("utf-16-be")
        assert text[0] == "\ufeff"
        return text[1:]

    def _font(self, number: int) -> tuple[dict[str, str], dict[int, float]]:
        if number not in self.fonts:
            about, _ = self.objects[number]
            letters = self.objects[int(re.search(r"/ToUnicode (\d+)", about)[1])][1].decode("ascii")
            inner = self.objects[self._numbers(about, "DescendantFonts")[0]][0]
            widths = [float(x) for x in re.search(r"/W\[1\[(.*?)\]\]", inner)[1].split()]
            found = {a: bytes.fromhex(b).decode("utf-16-be") for a, b in re.findall(r"<([0-9A-F]{4})> <([0-9A-F]+)>", letters.split("endcodespacerange")[1])}
            assert len(found) == len(widths)
            self.fonts[number] = found, dict(enumerate(widths, 1))
        return self.fonts[number]

    def _leaf(self, number: int) -> Leaf:
        about, _ = self.objects[number]
        leaf = Leaf()
        fonts = {int(a): int(b) for a, b in re.findall(r"/F(\d+) (\d+) 0 R", self.get(about, "Resources"))}
        for line in self.objects[int(re.search(r"/Contents (\d+)", about)[1])][1].decode("ascii").splitlines():
            if box := re.fullmatch(rf"({NUMBER} {NUMBER} {NUMBER}) rg ({NUMBER}) ({NUMBER}) ({NUMBER}) ({NUMBER}) re f", line):
                leaf.boxes.append(tuple(float(x) for x in box.groups()[1:]))
                continue
            show = re.fullmatch(rf"BT ({NUMBER} {NUMBER} {NUMBER}) rg /F(\d+) ({NUMBER}) Tf ({NUMBER}) ({NUMBER}) Td <([0-9A-F]*)> Tj ET", line)
            assert show, line
            letters, widths = self._font(fonts[int(show[2])])
            codes = re.findall("....", show[6])
            leaf.shows.append(Show(float(show[4]), float(show[5]), float(show[3]), int(show[2]), show[1], tuple(letters[c] for c in codes), sum(widths[int(c, 16)] for c in codes) * float(show[3]) / 1000))
        for note in re.findall(r"<</Type/Annot/Subtype/Link/Rect\[(.*?)\]/Border\[0 0 0\](.*?)>>(?=<<|\]|/A|$)", re.search(r"/Annots\[(.*)\]", about)[1] + "$" if "/Annots" in about else ""):
            goal = re.search(r"<([0-9A-F]+)>", note[1])
            other = re.search(r"/F\((.*?)\)", note[1])
            leaf.links.append((tuple(float(x) for x in note[0].split()), self.string(goal[1]), other[1] if other else ""))
        return leaf

    @property
    def text(self) -> str:
        return "\n".join(row for leaf in self.leaves for row in leaf.rows())

    @property
    def title(self) -> str:
        return self.string(re.search(r"/Title <([0-9A-F]+)>", self.info)[1])

    def outline(self) -> list[str]:
        return [self.string(x) for about, _ in self.objects.values() if "/Parent" in about and "/Title" in about for x in re.findall(r"/Title <([0-9A-F]+)>", about)]


def everything(name: str, data: bytes) -> str:
    """Every word of a file, also those that no page shows. A digest of a file and a picture of a letter are no words."""
    if data.startswith(b"%PDF"):
        paper = Paper(data)
        return "\n".join([paper.text, paper.title, *paper.outline(), *paper.places, *(x for leaf in paper.leaves for _, a, b in leaf.links for x in (a, b)), *(about for about, _ in paper.objects.values())])
    if data.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return "\n".join([name, *archive.namelist(), *(archive.read(n).decode("utf-8") for n in archive.namelist()), *(str(x) for rows in sheets(data).values() for row in rows for x in row)])
    return data.decode("utf-8-sig")


def sheets(data: bytes) -> dict[str, list[list[str | int | None]]]:
    """The cells of each sheet. Every part of the file has to be well formed, and none may hold anything but values."""
    found = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
        parts = {n: ElementTree.fromstring(archive.read(n)) for n in archive.namelist()}
    links = {x.get("Id"): x.get("Target") for x in parts["xl/_rels/workbook.xml.rels"]}
    for sheet in parts["xl/workbook.xml"].iter(f"{SHEET}sheet"):
        root = parts["xl/" + links[sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")]]
        assert not list(root.iter(f"{SHEET}f")) and not list(root.iter(f"{SHEET}hyperlink")), "a formula or a link"
        rows = []
        for row in root.iter(f"{SHEET}row"):
            assert int(row.get("r")) == len(rows) + 1
            cells: list[str | int | None] = []
            for cell in row:
                at = 0
                for sign in re.match("[A-Z]+", cell.get("r"))[0]:
                    at = at * 26 + ord(sign) - 64
                cells += [None] * (at - 1 - len(cells))
                text = "".join(cell.itertext())
                cells.append(int(text) if cell.get("t") is None else re.sub("_x005F_", "_", text))
            rows.append(cells)
        found[sheet.get("name")] = rows
    return found
