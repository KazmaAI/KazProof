"""An invented TrueType font. Every sign is a box, so tests need no font of the computer and know each glyph."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
import struct
import unicodedata

LATIN = [*range(0x20, 0x7F), *range(0xA0, 0x180), 0x301, *range(0x400, 0x460), *map(ord, "–—‘’“”•…→←€")]
ARABIC = [*range(0x60C, 0x60D), 0x61B, 0x61F, *range(0x621, 0x66E), *range(0xFE70, 0xFEFD), *map(ord, "پچژگکی")]
UNITS = 1000


def width(code: int) -> int:
    """Different for neighbours, so that a wrong glyph is a wrong width."""
    return 400 + code * 37 % 300


def _box(x0: int, y0: int, x1: int, y1: int) -> bytes:
    return struct.pack(">5h", 1, x0, y0, x1, y1) + struct.pack(">HH4B", 3, 0, 1, 1, 1, 1) + struct.pack(">4h", x0, 0, x1 - x0, 0) + struct.pack(">4h", y0, y1 - y0, 0, y0 - y1)


DEEP = {0x67, 0xFEA1}  # g and an Arabic letter, which reach below the line
WIDE = 0x401  # wider than anything else, as the word signs of some Arabic fonts are


def font(codes: Iterable[int] = (*LATIN, *ARABIC), *, name: str = "Invented", rights: int = 0, bold: bool = False, fixed: bool = False, long: bool = True, form: int = 4) -> bytes:
    codes = sorted(set(codes))
    outlines, widths, signs = [b""], [500], {}
    for code in codes:
        signs[code] = len(outlines)
        mark = unicodedata.category(chr(code)) in ("Mn", "Me")
        wide = 0 if mark else 600 if fixed else 12_345 if code == WIDE else width(code)
        widths.append(wide)
        below = mark and unicodedata.combining(chr(code)) in (29, 32, 220)
        outlines.append(b"" if chr(code).isspace() else _box(0, -200 if below else 750, 200, -100 if below else 850) if mark else _box(50, -250 if code in DEEP else 0, wide - 50, 300 + code % 7 * 50))
    if 0xE9 in signs and 0x65 in signs and 0xB4 in signs:  # composed of two others
        parts = struct.pack(">2H2h", 0x23, signs[0x65], 0, 0) + struct.pack(">2H2b", 0x02, signs[0xB4], 0, 100)
        outlines[signs[0xE9]] = struct.pack(">5h", -1, 0, 0, 500, 900) + parts
    body, places = b"", [0]
    for outline in outlines:
        body += outline + bytes(-len(outline) % 4)
        places.append(len(body))
    count = len(outlines)
    if form == 4:
        runs = []
        for code in codes:
            if runs and runs[-1][1] == code - 1:
                runs[-1][1] = code
            else:
                runs.append([code, code])
        runs.append([0xFFFF, 0xFFFF])
        size = len(runs)
        moved = [(signs.get(a, 0) - a) & 0xFFFF for a, _ in runs]
        table = struct.pack(f">{size}H", *(b for _, b in runs)) + bytes(2) + struct.pack(f">{size}H", *(a for a, _ in runs)) + struct.pack(f">{size}H", *moved) + bytes(2 * size)
        table = struct.pack(">7H", 4, 14 + len(table), 0, 2 * size, 0, 0, 0) + table
    else:
        table = struct.pack(">HHIII", 12, 0, 16 + 12 * count, 0, len(codes)) + b"".join(struct.pack(">3I", c, c, g) for c, g in signs.items())
    label = name.encode("utf-16-be")
    tables = {
        "cmap": struct.pack(">HHHHI", 0, 1, 3, 1 if form == 4 else 10, 12) + table,
        "glyf": body, "loca": struct.pack(f">{count + 1}I", *places) if long else struct.pack(f">{count + 1}H", *(x // 2 for x in places)),
        "head": struct.pack(">IIIIHH16x4hHHhhh", 0x10000, 0, 0, 0x5F0F3CF5, 0, UNITS, 0, -200, 1000, 1000, int(bold), 8, 2, int(long), 0),
        "hhea": struct.pack(">I3h", 0x10000, 900, -250, 0) + bytes(24) + struct.pack(">H", count), "hmtx": b"".join(struct.pack(">Hh", w, 0) for w in widths),
        "maxp": struct.pack(">IH", 0x10000, count) + bytes(26), "OS/2": struct.pack(">4H", 4, 500, 400, 5) + struct.pack(">H", rights) + bytes(86), "post": struct.pack(">IIhhI", 0x30000, 0, 0, 0, int(fixed)) + bytes(16),
        "name": struct.pack(">3H", 0, 1, 18) + struct.pack(">6H", 3, 1, 0x409, 6, len(label), 0) + label}
    start, entries, content = 12 + 16 * len(tables), b"", b""
    for tag in sorted(tables):
        data = tables[tag]
        entries += struct.pack(">4s3I", tag.encode(), 0, start + len(content), len(data))
        content += data + bytes(-len(data) % 4)
    return struct.pack(">4s4H", b"\0\1\0\0", len(tables), 0, 0, 0) + entries + content


def save(folder: Path) -> tuple[Path, ...]:
    """Regular, bold and for code."""
    found = []
    for name, about in (("plain", {}), ("bold", {"bold": True}), ("code", {"fixed": True})):
        path = folder / f"{name}.ttf"
        path.write_bytes(font(name=f"Invented-{name}", **about))
        found.append(path)
    return tuple(found)
