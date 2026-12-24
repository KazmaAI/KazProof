"""Pictures of a PDF that hold a whole page, ready for a program that recognizes characters.

A JPEG is handed over as it is. Fax data get the frame of a TIFF file, and pictures that are only packed that of a PNG file. Everything else is named, because its data cannot be opened here.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import hypot
import struct
from typing import Any
import zlib

from .pdf_content import Area, Matrix, around
from .pdf_objects import PICTURES, File, Stream
from .transcript import Box

LARGEST = 200_000_000  # bytes of one picture after it is unpacked


@dataclass(frozen=True)
class Scan:
    """`box` is its place on the page. `turn` says how far its data has to be turned to the right to stand as on the page. Without data, `reason` says why."""

    page: int
    box: Box
    media_type: str = ""
    data: bytes = b""
    width: int = 0
    height: int = 0
    reason: str = ""
    turn: int = 0


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(width: int, height: int, bits: int, color: int, rows: bytes, palette: bytes = b"") -> bytes:
    """`rows` begin with the number of their filter each."""
    head = struct.pack(">IIBBBBB", width, height, bits, color, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", head) + (_chunk(b"PLTE", palette) if palette else b"") + _chunk(b"IDAT", zlib.compress(rows, 1)) + _chunk(b"IEND", b"")


def tiff(width: int, height: int, body: bytes, about: dict[str, Any], turned: bool) -> bytes:
    """Fax data as they are, as the only strip of a file. `turned` exchanges dark and light."""
    many = about.get("K", 0)
    entries = [(256, 4, width), (257, 4, height), (258, 3, 1), (259, 3, 4 if many < 0 else 3), (262, 3, int(turned)), (273, 4, 0), (277, 3, 1), (278, 4, height), (279, 4, len(body)), (293 if many < 0 else 292, 4, int(many > 0))]
    start = 8 + 2 + 12 * len(entries) + 4
    packed = b"".join(struct.pack("<HHIHH" if kind == 3 else "<HHII", tag, kind, 1, start if tag == 273 else value, *((0,) if kind == 3 else ())) for tag, kind, value in entries)
    return struct.pack("<2sHIH", b"II", 42, 8, len(entries)) + packed + bytes(4) + body


def _colors(file: File, space: Any, resources: Any) -> tuple[int, bytes]:
    """How many values each point has, and the colours that they stand for if there is a list of them. Nothing if it is not known."""
    space = file.resolve(space)
    if isinstance(space, str) and space not in ("DeviceGray", "DeviceRGB", "G", "RGB", "CalGray", "CalRGB", "DeviceCMYK", "CMYK", "I", "Indexed"):
        space = file.at(resources, "ColorSpace", space)
    items = space if isinstance(space, list) else [space]
    kind = file.resolve(items[0]) if items else None
    if kind in ("DeviceGray", "G", "CalGray"):
        return 1, b""
    if kind in ("DeviceRGB", "RGB", "CalRGB"):
        return 3, b""
    if kind == "ICCBased" and len(items) > 1:
        count = file.at(items[1], "N")
        return (count, b"") if count in (1, 3) else (0, b"")
    if kind in ("Indexed", "I") and len(items) > 3:
        count, inner = _colors(file, items[1], resources)
        table = file.resolve(items[3])
        table = file.unpack(table, 4096)[0] if isinstance(table, Stream) else table
        if inner or not isinstance(table, bytes) or count not in (1, 3):
            return 0, b""
        return 1, table[:768 - 768 % 3] if count == 3 else bytes(x for value in table[:256] for x in (value, value, value))
    return 0, b""


def upright(matrix: Matrix) -> int:
    """How far the data of a picture has to be turned to the right, in quarters of a turn."""
    a, b, _, _, _, _ = matrix
    if abs(a) >= abs(b):
        return 0 if a >= 0 else 180
    return 90 if b > 0 else 270


def scan(file: File, page: int, shown: Area, source: Any, matrix: Matrix, resources: Any = None) -> Scan:
    """What can be handed to another program from one picture. `shown` is the part of it that the page shows."""
    picture = file.resolve(source)
    box: Box = tuple(round(x) for x in shown)
    if not isinstance(picture, Stream):
        return Scan(page, box, reason="its data is missing")
    about = picture.about

    def number(long: str, short: str, usual: int = 0) -> int:
        value = file.resolve(about.get(long, about.get(short, usual)))
        return value if type(value) is int else 0
    width, height, turn = number("Width", "W"), number("Height", "H"), upright(matrix)

    def without(reason: str) -> Scan:
        return Scan(page, box, width=width, height=height, reason=reason, turn=turn)
    if not (0 < width <= 100_000 and 0 < height <= 100_000):
        return without("its size is not possible")
    names = [name for name, _ in file.filters(about)]
    last = names[-1] if names else ""
    if last in PICTURES and last not in ("DCTDecode", "CCITTFaxDecode"):
        return without(f"it is stored as {PICTURES[last]} ({last}), which cannot be opened here")
    body, waiting, fault = file.unpack(picture, LARGEST)
    if fault and not body:
        return without(fault)
    decode = file.numbers(about.get("Decode", about.get("D")), 2)
    turned = bool(decode and decode[0] > decode[1])  # Dark and light are exchanged.
    if last == "CCITTFaxDecode":
        told = {key: file.resolve(value) for key, value in waiting[0][1].items()}
        if type(told.setdefault("K", 0)) is not int or told.get("EncodedByteAlign") is True or told.get("Columns", 1728) != width:
            return without("its fax data are stored in a way that cannot be opened here")
        return Scan(page, box, "image/tiff", tiff(width, height, body, told, turned != (told.get("BlackIs1") is True)), width, height, turn=turn)
    if waiting:
        return Scan(page, box, "image/jpeg", body, width, height, turn=turn)
    mask = file.resolve(about.get("ImageMask", about.get("IM"))) is True
    bits = 1 if mask else number("BitsPerComponent", "BPC", 8)
    count, palette = (1, b"") if mask else _colors(file, about.get("ColorSpace", about.get("CS")), resources)
    if not count or bits not in (1, 2, 4, 8) or count == 3 and bits != 8:
        return without(f"its colours are stored in a way that cannot be opened here, with {bits} bits for each value")
    wide = (width * count * bits + 7) // 8
    if len(body) < wide * height * 0.5:
        return without("its data ends too early")
    body = body[:wide * height].ljust(wide * height, b"\xff")
    if not palette and turned:
        body = body.translate(bytes(255 - n for n in range(256)))
    file.spend(len(body) * 20)
    rows = b"".join(b"\0" + body[n:n + wide] for n in range(0, len(body), wide))
    return Scan(page, box, "image/png", png(width, height, bits, 3 if palette else 2 if count == 3 else 0, rows, palette), width, height, turn=turn)


def placed(matrix: Matrix, width: float, height: float) -> tuple[Matrix, float]:
    """From the points of a picture, counted from its upper left corner, to the page, and how large one of them is there."""
    a, b, c, d, e, f = matrix
    found = a / width, b / width, -c / height, -d / height, e + c, f + d
    return found, (hypot(found[0], found[1]) * hypot(found[2], found[3])) ** 0.5


def moved(box: Area, matrix: Matrix) -> Area:
    return around(matrix, *box)
