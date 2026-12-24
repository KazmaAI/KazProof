"""Writes small PDF files for tests, part by part, so that a test can also write what no good program would.

A page is 300 points wide and 200 high. Every letter is half as wide as high, a blank a quarter, and only `W` and `M` are wider, so that a test can count where words stand.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
import unicodedata
import zlib

from kazproof.report import bidi

WIDE, HIGH = 300, 200


def step(text: str, size: float = 10) -> float:
    """How wide a text is."""
    return size * sum(0 if unicodedata.combining(c) else 0.25 if c == " " else 0.75 if c in "WM" else 0.5 for c in text)


def shown(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def line(text: str, x: float, y: float, size: float = 10, font: str = "F1") -> str:
    """Text whose letters stand on the height `y`, counted from below as in the file."""
    return f"BT /{font} {size} Tf {x} {y} Td ({shown(text)}) Tj ET\n"


def marked(number: int, content: str, role: str = "P") -> str:
    return f"/{role} <</MCID {number}>> BDC\n{content}EMC\n"


def hexes(text: str) -> str:
    return text.encode("utf-16-be").hex()


def spoken(text: str) -> str:
    """A text of the file, in the way that can hold every letter."""
    return f"<feff{hexes(text)}>"


class Paper:
    """`F1` is a simple font with Latin letters. `F0` has every letter, its codes are those of Unicode, and `say` draws with it."""

    def __init__(self, version: str = "1.7", start: bytes = b""):
        self.start, self.version = start, version
        self.objects: dict[int, bytes] = {}
        self.pages: list[int] = []
        self.root, self.tree, self.latin, self.whole, self.map = (self.keep() for _ in range(5))
        self.catalog = ""
        self.used: set[str] = set()
        self.put(self.latin, "<</Type/Font/Subtype/Type1/BaseFont/Invented/Encoding/WinAnsiEncoding/FirstChar 32/LastChar 255/Widths[" + " ".join(str(round(step(chr(c), 1000))) for c in range(32, 256)) + "]>>")

    # Objects --------------------------------------------------------------------------------

    def keep(self) -> int:
        """A number for an object that is written later."""
        number = len(self.objects) + 1
        self.objects[number] = b"null"
        return number

    def put(self, number: int, body: str | bytes) -> int:
        self.objects[number] = body if isinstance(body, bytes) else body.encode("latin-1")
        return number

    def add(self, body: str | bytes) -> int:
        return self.put(self.keep(), body)

    def stream(self, data: str | bytes, about: str = "", packed: bool = False) -> int:
        data = data if isinstance(data, bytes) else data.encode("latin-1")
        if packed:
            data, about = zlib.compress(data), about + "/Filter/FlateDecode"
        return self.add(f"<<{about}/Length {len(data)}>>\nstream\n".encode("latin-1") + data + b"\nendstream")

    # Pages ----------------------------------------------------------------------------------

    def page(self, content: str | bytes | Sequence[int], more: str = "", fonts: str = "", resources: str = "", box: str = f"0 0 {WIDE} {HIGH}") -> int:
        """`content` is what is drawn, or the numbers of streams that hold it."""
        parts = [self.stream(content)] if isinstance(content, (str, bytes)) else content
        number = self.add(f"<</Type/Page/Parent {self.tree} 0 R/MediaBox[{box}]/Contents[" + " ".join(f"{n} 0 R" for n in parts) + "]"
                          f"/Resources<</Font<</F1 {self.latin} 0 R/F0 {self.whole} 0 R{fonts}>>{resources}>>{more}>>")
        self.pages.append(number)
        return number

    def say(self, text: str, x: float, y: float, size: float = 10, right: bool = False, whole: bool = False, brackets: bool = True) -> str:
        """Text in the order in which it stands on paper. For a line to the left, `x` is its right end. Each direction is drawn on its own, or the `whole` line in one go.
        With `brackets`, the file tells which bracket was written. Otherwise it tells what the sign looks like."""
        levels = bidi.levels(text, int(right))
        at = x - step(text, size) if right else x
        runs: list[tuple[float, str]] = []
        last = None
        for n in bidi.order(levels):
            sign = text[n]
            if not brackets and levels[n] % 2:
                sign = bidi.MIRRORED.get(sign, sign)
            if not runs or not whole and levels[n] != last:
                runs.append((at, ""))
            runs[-1] = runs[-1][0], runs[-1][1] + sign
            last = levels[n]
            at += step(sign, size)
        self.used.update(text, *(run for _, run in runs))
        return "".join(f"BT /F0 {size} Tf {left:.2f} {y} Td <{hexes(run)}> Tj ET\n" for left, run in runs)

    def letters(self, found: Iterable[tuple[str, str]], spaces: str = "<0000> <ffff>") -> int:
        """A map from codes to letters, both as signs of a hex string."""
        rows = [f"<{code}> <{hexes(text)}>" for code, text in found]
        parts = [rows[n:n + 100] for n in range(0, len(rows), 100)]
        return self.stream(f"/CIDInit /ProcSet findresource begin begincmap 1 begincodespacerange {spaces} endcodespacerange\n"
                           + "\n".join(f"{len(part)} beginbfchar\n" + "\n".join(part) + "\nendbfchar" for part in parts) + "\nendcmap end")

    # Structure ------------------------------------------------------------------------------

    def tags(self, parts: Sequence[tuple], roles: str = "", more: str = "") -> None:
        """The structure of the file. A part is a role, what is in it (parts, or the numbers of marked text on the first page, or a page and such a number) and more traits."""
        root = self.keep()

        def write(part: tuple, parent: int) -> int:
            role, inner, traits = (*part, "")[:3]
            number = self.keep()
            kids = []
            for kid in inner:
                if isinstance(kid, int):
                    kids.append(str(kid))
                elif isinstance(kid[0], int):
                    kids.append(f"<</Type/MCR/Pg {self.pages[kid[0]]} 0 R/MCID {kid[1]}>>")
                else:
                    kids.append(f"{write(kid, number)} 0 R")
            self.put(number, f"<</Type/StructElem/S/{role}/P {parent} 0 R/Pg {self.pages[0]} 0 R/K[{' '.join(kids)}]{traits}>>")
            return number
        kids = [write(part, root) for part in parts]
        self.put(root, f"<</Type/StructTreeRoot/K[{' '.join(f'{n} 0 R' for n in kids)}]{f'/RoleMap<<{roles}>>' if roles else ''}{more}>>")
        self.catalog += f"/MarkInfo<</Marked true>>/StructTreeRoot {root} 0 R"

    # The file -------------------------------------------------------------------------------

    def finish(self) -> None:
        """Write the parts that every file needs."""
        self.put(self.root, f"<</Type/Catalog/Pages {self.tree} 0 R{self.catalog}>>")
        if self.objects[self.tree] == b"null":
            self.put(self.tree, f"<</Type/Pages/Count {len(self.pages)}/Kids[{' '.join(f'{n} 0 R' for n in self.pages)}]>>")
        if self.objects[self.whole] == b"null":
            self.put(self.map, self.objects.pop(self.letters((hexes(c), c) for c in sorted(self.used))))
            inner = self.add("<</Type/Font/Subtype/CIDFontType2/BaseFont/Whole/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/DW 500/W[32[250] " + " ".join(
                f"{ord(c)}[0]" for c in sorted(self.used) if unicodedata.combining(c)) + "]>>")
            self.put(self.whole, f"<</Type/Font/Subtype/Type0/BaseFont/Whole/Encoding/Identity-H/DescendantFonts[{inner} 0 R]/ToUnicode {self.map} 0 R>>")

    def file(self, trailer: str = "") -> bytes:
        """A file with a classic list of its objects."""
        self.finish()
        out = bytearray(self.start + f"%PDF-{self.version}\n%\xe2\xe3\xcf\xd3\n".encode("latin-1"))
        shift = len(self.start)
        places = {}
        for number, body in sorted(self.objects.items()):
            places[number] = len(out) - shift
            out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
        begin, count = len(out) - shift, max(places) + 1
        rows = "".join(f"{places[n]:010} 00000 n \n" if n in places else "0000000000 65535 f \n" for n in range(count))
        return bytes(out) + f"xref\n0 {count}\n{rows}trailer\n<</Size {count}/Root {self.root} 0 R{trailer}>>\nstartxref\n{begin}\n%%EOF\n".encode("latin-1")

    def packed(self, filters: Callable[[bytes], tuple[bytes, str]] | None = None) -> bytes:
        """The same file in the way of newer programs: objects without data stand in one packed stream, and so does the list."""
        self.finish()
        filters = filters or (lambda data: (zlib.compress(data), "/Filter/FlateDecode"))
        inner = [n for n, body in sorted(self.objects.items()) if b"stream" not in body]
        box, table = max(self.objects) + 1, max(self.objects) + 2
        head, body = "", b""
        for number in inner:
            head += f"{number} {len(body)} "
            body += self.objects[number] + b"\n"
        data, about = filters(head.encode() + body)
        out = bytearray(b"%PDF-1.7\n")
        places = {0: (0, 0, 65535), **{number: (2, box, n) for n, number in enumerate(inner)}}

        def write(number: int, content: bytes) -> None:
            places[number] = (1, len(out), 0)
            out.extend(b"%d 0 obj\n" % number + content + b"\nendobj\n")
        for number, content in sorted(self.objects.items()):
            if number not in inner:
                write(number, content)
        write(box, f"<</Type/ObjStm/N {len(inner)}/First {len(head)}{about}/Length {len(data)}>>\nstream\n".encode() + data + b"\nendstream")
        begin = places[table] = (1, len(out), 0)
        rows = b"".join(bytes((places[n][0],)) + places[n][1].to_bytes(4, "big") + places[n][2].to_bytes(2, "big") for n in range(table + 1))
        data, about = filters(rows)
        return bytes(out) + f"{table} 0 obj\n<</Type/XRef/Size {table + 1}/W[1 4 2]/Root {self.root} 0 R{about}/Length {len(data)}>>\nstream\n".encode() + data + f"\nendstream\nendobj\nstartxref\n{begin[1]}\n%%EOF".encode()


def update(data: bytes, changes: dict[int, str | bytes], more: str = "", root: int = 1, shift: int = 0) -> bytes:
    """The file with new objects behind its end, as a program writes them that only adds."""
    before = int(data[data.rfind(b"startxref") + 9:].split()[0])
    out = bytearray(data)
    rows = ""
    for number, body in sorted(changes.items()):
        if body == "free":
            rows += f"{number} 1\n0000000000 00001 f \n"
            continue
        rows += f"{number} 1\n{len(out) - shift:010} 00000 n \n"
        out += b"%d 0 obj\n" % number + (body if isinstance(body, bytes) else body.encode("latin-1")) + b"\nendobj\n"
    begin = len(out) - shift
    return bytes(out) + f"xref\n{rows}trailer\n<</Size 1000/Root {root} 0 R/Prev {before}{more}>>\nstartxref\n{begin}\n%%EOF\n".encode()


def simple(*contents: str, **more: str) -> bytes:
    """A file with these pages."""
    paper = Paper()
    for content in contents:
        paper.page(content, **more)
    return paper.file()
