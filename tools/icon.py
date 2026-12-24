"""Draw the mark of KazProof as an icon for Windows: src/kazproof/interfaces/window/web/kazproof.ico, from the numbers of mark.svg.

    python tools/icon.py          write the file
    python tools/icon.py --check  exit with 1 if its pictures are other ones
"""
from __future__ import annotations

import argparse
from math import hypot
from pathlib import Path
import re
import struct
import zlib

WEB = Path(__file__).resolve().parents[1] / "src/kazproof/interfaces/window/web"
FILE, SIZES = WEB / "kazproof.ico", (16, 24, 32, 48, 64, 256)
Point = tuple[float, float]


def shapes() -> tuple[tuple[int, ...], float, list[tuple[tuple[int, ...], float, list[tuple[Point, Point]]]]]:
    """The ground with the radius of its corners, and every line with its color, width and pieces."""
    text = (WEB / "mark.svg").read_text(encoding="utf-8")
    ground = re.search(r'<rect width="32" height="32" rx="([\d.]+)" fill="#(\w{6})"/>', text)
    lines = []
    for path, color, width in re.findall(r'<path d="([^"]+)" fill="none" stroke="#(\w{6})" stroke-width="([\d.]+)"', text):
        pieces, at = [], (0.0, 0.0)
        for letter, numbers in re.findall(r"([Mlv])([^Mlv]*)", path):
            values = [float(n) for n in re.findall(r"-?[\d.]+", numbers)]
            points = [(0.0, values[0])] if letter == "v" else list(zip(values[::2], values[1::2]))
            for n, (x, y) in enumerate(points):
                new = (x, y) if letter == "M" and n == 0 else (at[0] + x, at[1] + y)
                if not (letter == "M" and n == 0):
                    pieces.append((at, new))
                at = new
        lines.append((tuple(bytes.fromhex(color)), float(width), pieces))
    return tuple(bytes.fromhex(ground[2])), float(ground[1]), lines


def drawn(size: int) -> bytes:
    """The pixels, row by row, as red, green, blue and how much covers what is behind."""
    ground, radius, lines = shapes()
    unit, pixels = 32 / size, bytearray()
    for row in range(size):
        for column in range(size):
            x, y = (column + 0.5) * unit, (row + 0.5) * unit
            dx, dy = abs(x - 16) - 16 + radius, abs(y - 16) - 16 + radius
            edge = hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - radius
            color = [float(c) for c in ground]
            for ink, width, pieces in lines:
                away = min(_distance(x, y, a, b) for a, b in pieces) - max(width, 1.6 * unit) / 2  # On a small picture a line keeps a width that can be seen.
                part = min(max(0.5 - away / unit, 0), 1)
                color = [c + (i - c) * part for c, i in zip(color, ink)]
            pixels += bytes([*(round(c) for c in color), round(255 * min(max(0.5 - edge / unit, 0), 1))])
    return bytes(pixels)


def _distance(x: float, y: float, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    along = min(max(((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy), 0), 1)
    return hypot(x - a[0] - along * dx, y - a[1] - along * dy)


def png(size: int, pixels: bytes) -> bytes:
    def part(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    rows = b"".join(b"\0" + pixels[n * size * 4:(n + 1) * size * 4] for n in range(size))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows, 9)) + part(b"IEND", b"")


def icon() -> bytes:
    pictures = [(size, png(size, drawn(size))) for size in SIZES]
    head, at = struct.pack("<HHH", 0, 1, len(pictures)), 6 + 16 * len(pictures)
    for size, data in pictures:
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), at)
        at += len(data)
    return head + b"".join(data for _, data in pictures)


def held(data: bytes) -> dict[int, bytes]:
    """The pixels of each picture in an icon file. The packing differs between versions of zlib, the pixels do not."""
    found = {}
    for n in range(struct.unpack_from("<H", data, 4)[0]):
        width, *_, length, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * n)
        size, picture, rows, at = width or 256, data[offset:offset + length], b"", 8
        while at < len(picture):
            count, name = struct.unpack_from(">I4s", picture, at)
            rows += picture[at + 8:at + 8 + count] if name == b"IDAT" else b""
            at += count + 12
        plain = zlib.decompress(rows)
        found[size] = b"".join(plain[r * (size * 4 + 1) + 1:(r + 1) * (size * 4 + 1)] for r in range(size))
    return found


def main() -> int:
    options = argparse.ArgumentParser(description="Draw the icon of KazProof from its mark.")
    options.add_argument("--check", action="store_true", help="only say whether the file is current")
    if options.parse_args().check:
        current = FILE.is_file() and held(FILE.read_bytes()) == {size: drawn(size) for size in SIZES}
        print(f"{FILE.name} is {'current' if current else 'not current, run python tools/icon.py'}")
        return int(not current)
    FILE.write_bytes(icon())
    print(f"wrote {FILE.name}, {FILE.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
