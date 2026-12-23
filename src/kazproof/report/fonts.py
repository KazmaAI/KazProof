"""Read TrueType fonts, as far as a PDF needs: which glyph a sign has, how wide it is, and a copy with only the glyphs in use."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from functools import cached_property
import os
from pathlib import Path
import struct
import sys

from ..domain.errors import InvalidInput

LIMIT = 64 * 1024 * 1024
# Regular, bold and for code. The first family that is installed is used, the others and the ones below lend the signs that it lacks.
FAMILIES = (("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSansMono.ttf"), ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf", "NotoSansMono-Regular.ttf"), ("segoeui.ttf", "segoeuib.ttf", "consola.ttf"),
            ("Arial.ttf", "Arial Bold.ttf", "Courier New.ttf"), ("arial.ttf", "arialbd.ttf", "cour.ttf"), ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationMono-Regular.ttf"))
LENDERS = ("tahoma.ttf", "Arial Unicode.ttf", "ARIALUNI.TTF", "DroidSansFallbackFull.ttf", "msyh.ttc", "malgun.ttf", "msgothic.ttc", "wqy-microhei.ttc", "NotoSansHebrew-Regular.ttf", "seguisym.ttf", "Nirmala.ttc", "NotoSansDevanagari-Regular.ttf",
           "NotoSansThai-Regular.ttf", "LeelawUI.ttf", "unifont.ttf")


class Font:
    """One font file. Every offset comes from the file, so each read is checked by `struct`."""

    def __init__(self, data: bytes, label: str):
        self.data, self.label = data, label
        try:
            start = struct.unpack_from(">I", data, 12)[0] if data[:4] == b"ttcf" else 0
            if data[start:start + 4] not in (b"\0\1\0\0", b"true"):
                raise InvalidInput(f"{label} is no TrueType font")
            self.tables = {}
            for n in range(struct.unpack_from(">H", data, start + 4)[0]):
                tag, _, at, size = struct.unpack_from(">4sIII", data, start + 12 + 16 * n)
                if at + size > len(data):
                    raise InvalidInput(f"{label} is damaged, a part of it is missing")
                self.tables[tag.decode("latin-1")] = data[at:at + size]
            if missing := [x for x in ("head", "hhea", "maxp", "hmtx", "loca", "glyf", "cmap") if x not in self.tables]:
                raise InvalidInput(f"{label} is no TrueType font with outlines, it has no part {missing[0]}")
            self.units, = struct.unpack_from(">H", self.tables["head"], 18)
            self.box = struct.unpack_from(">4h", self.tables["head"], 36)
            self.ascent, self.descent = struct.unpack_from(">2h", self.tables["hhea"], 4)
            self.count, = struct.unpack_from(">H", self.tables["maxp"], 4)
            self.bold = bool(struct.unpack_from(">H", self.tables["head"], 44)[0] & 1)
            self.fixed = len(self.tables.get("post", b"")) >= 16 and self.tables["post"][12:16] != bytes(4)
            rights = struct.unpack_from(">H", self.tables["OS/2"], 8)[0] if len(self.tables.get("OS/2", b"")) > 10 else 0
            if not self.units or not self.count:
                raise InvalidInput(f"{label} is damaged")
            measured, = struct.unpack_from(">H", self.tables["hhea"], 34)
            metrics = [x for x, _ in struct.iter_unpack(">Hh", self.tables["hmtx"][:4 * measured])]
            self.widths = metrics + metrics[-1:] * (self.count - len(metrics))
            long, = struct.unpack_from(">h", self.tables["head"], 50)
            places = struct.unpack_from(f">{self.count + 1}{'I' if long else 'H'}", self.tables["loca"])
            self.places = places if long else tuple(2 * x for x in places)
            self.signs = self._signs()
        except (struct.error, IndexError):
            raise InvalidInput(f"{label} is damaged and cannot be read as a font") from None
        self.embeddable = (rights & 0x000E) != 0x0002 and not rights & 0x0200
        self.divisible = not rights & 0x0100

    @cached_property
    def name(self) -> str:
        """The PostScript name, with nothing in it that has a meaning in a PDF."""
        table = self.tables.get("name", b"")
        try:
            _, count, text = struct.unpack_from(">3H", table)
            for n in range(count):
                platform, _, _, kind, size, at = struct.unpack_from(">6H", table, 6 + 12 * n)
                if kind == 6:
                    words = table[text + at:text + at + size].decode("utf-16-be" if platform in (0, 3) else "latin-1", "replace")
                    if found := "".join(x for x in words if x.isascii() and (x.isalnum() or x in "-_")):
                        return found[:60]
        except struct.error:
            pass
        return "Font"

    def _signs(self) -> dict[int, int]:
        table = self.tables["cmap"]
        found = {}
        for n in range(struct.unpack_from(">H", table, 2)[0]):
            platform, coding, at = struct.unpack_from(">HHI", table, 4 + 8 * n)
            found[platform, coding] = at
        at = next((found[x] for x in ((3, 10), (0, 6), (0, 4), (3, 1), (0, 3), (0, 2), (0, 1), (0, 0)) if x in found), None)
        if at is None:
            raise InvalidInput(f"{self.label} does not say which signs it holds")
        form, = struct.unpack_from(">H", table, at)
        if form == 12:
            groups, signs, end = struct.unpack_from(">I", table, at + 12)[0], {}, -1
            if groups * 12 > len(table):
                raise InvalidInput(f"{self.label} is damaged")
            for first, last, glyph in struct.iter_unpack(">3I", table[at + 16:at + 16 + 12 * groups]):
                if not end < first <= last <= 0x10FFFF:  # In order, so that a damaged table cannot name the same signs again and again.
                    raise InvalidInput(f"{self.label} is damaged, its list of signs has no order")
                signs.update((first + n, glyph + n) for n in range(min(last - first + 1, self.count - glyph)))
                end = last
            return signs
        if form != 4:
            raise InvalidInput(f"{self.label} lists its signs in the form {form}, which is not supported")
        half = struct.unpack_from(">H", table, at + 6)[0] // 2
        ends = struct.unpack_from(f">{half}H", table, at + 14)
        starts, moved = struct.unpack_from(f">{half}H", table, at + 16 + 2 * half), struct.unpack_from(f">{half}H", table, at + 16 + 4 * half)
        base = at + 16 + 6 * half
        offsets = struct.unpack_from(f">{half}H", table, base)
        signs = {}
        if any(first <= last for last, first in zip(ends, starts[1:])):
            raise InvalidInput(f"{self.label} is damaged, its list of signs has no order")
        for n in range(half):
            for code in range(starts[n], ends[n] + 1):
                if code == 0xFFFF:
                    continue
                glyph = code
                if offsets[n]:
                    where = base + 2 * n + offsets[n] + 2 * (code - starts[n])
                    glyph = struct.unpack_from(">H", table, where)[0] if where + 2 <= len(table) else 0
                    if not glyph:
                        continue
                if 0 < (glyph := glyph + moved[n] & 0xFFFF) < self.count:
                    signs[code] = glyph
        return signs

    def outline(self, glyph: int) -> bytes:
        return self.tables["glyf"][self.places[glyph]:self.places[glyph + 1]]

    def bounds(self, glyph: int) -> tuple[int, int, int, int] | None:
        """The corners of a glyph, or none for a blank."""
        found = self.outline(glyph)
        return struct.unpack_from(">4h", found, 2) if len(found) >= 10 else None

    @staticmethod
    def _parts(outline: bytes) -> Iterator[tuple[int, int]]:
        """Where a composed glyph names another one, and which."""
        if len(outline) < 10 or struct.unpack_from(">h", outline)[0] >= 0:
            return
        at, more = 10, True
        while more:
            flags, glyph = struct.unpack_from(">2H", outline, at)
            yield at + 2, glyph
            at += 4 + (4 if flags & 1 else 2) + (2 if flags & 8 else 4 if flags & 0x40 else 8 if flags & 0x80 else 0)
            more = bool(flags & 0x20)

    def subset(self, glyphs: Iterable[int]) -> tuple[bytes, dict[int, int]]:
        """A font with these glyphs alone, and their new numbers. The whole file if its rights ask for that."""
        if not self.divisible:
            if self.data[:4] == b"ttcf":
                raise InvalidInput(f"{self.label} may only be embedded as a whole, which its collection does not allow")
            return self.data, {g: g for g in glyphs}
        try:
            wanted = [0, *sorted(set(glyphs) - {0})]
            known = set(wanted)
            for glyph in wanted:  # grows while it runs
                for _, part in self._parts(self.outline(glyph)):
                    if part not in known:
                        known.add(part)
                        wanted.append(part)
            numbers = {old: new for new, old in enumerate(wanted)}
            body, places, metrics = bytearray(), [0], bytearray()
            for glyph in wanted:
                outline = bytearray(self.outline(glyph))
                for at, part in self._parts(bytes(outline)):
                    struct.pack_into(">H", outline, at, numbers[part])
                body += outline + bytes(-len(outline) % 4)
                places.append(len(body))
                bounds = self.bounds(glyph)
                metrics += struct.pack(">Hh", self.widths[glyph], bounds[0] if bounds else 0)
        except (struct.error, IndexError):
            raise InvalidInput(f"{self.label} is damaged, one of its glyphs cannot be read") from None
        head, hhea, maxp = bytearray(self.tables["head"]), bytearray(self.tables["hhea"]), bytearray(self.tables["maxp"])
        struct.pack_into(">I", head, 8, 0)
        struct.pack_into(">h", head, 50, 1)
        struct.pack_into(">H", hhea, 34, len(wanted))
        struct.pack_into(">H", maxp, 4, len(wanted))
        kept = {"head": bytes(head), "hhea": bytes(hhea), "maxp": bytes(maxp), "hmtx": bytes(metrics), "glyf": bytes(body), "loca": struct.pack(f">{len(places)}I", *places), **{x: self.tables[x] for x in ("cvt ", "fpgm", "prep") if x in self.tables}}
        return _file(kept), numbers


def _sum(data: bytes) -> int:
    data += bytes(-len(data) % 4)
    return sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF


def _file(tables: dict[str, bytes]) -> bytes:
    size = len(tables)
    power = size.bit_length() - 1
    head = struct.pack(">4s4H", b"\0\1\0\0", size, 16 << power, power, 16 * size - (16 << power))
    at, entries, body, places = 12 + 16 * size, b"", b"", {}
    for tag in sorted(tables):
        data = tables[tag]
        places[tag] = at + len(body)
        entries += struct.pack(">4s3I", tag.encode("latin-1"), _sum(data), at + len(body), len(data))
        body += data + bytes(-len(data) % 4)
    found = bytearray(head + entries + body)
    struct.pack_into(">I", found, places["head"] + 8, (0xB1B0AFBA - _sum(bytes(found))) & 0xFFFFFFFF)
    return bytes(found)


def folders() -> list[Path]:
    """Where the operating system keeps its fonts."""
    home = Path.home()
    if sys.platform == "win32":
        return [Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "Fonts", Path(os.environ.get("LOCALAPPDATA", str(home))) / "Microsoft/Windows/Fonts"]
    if sys.platform == "darwin":
        return [Path("/System/Library/Fonts"), Path("/Library/Fonts"), home / "Library/Fonts"]
    return [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), home / ".local/share/fonts", home / ".fonts"]


def installed(roots: Sequence[Path]) -> dict[str, Path]:
    """The wanted files that are there, by name. The first folder wins."""
    wanted = {x.casefold() for x in (*(x for family in FAMILIES for x in family), *LENDERS)}
    found: dict[str, Path] = {}
    for root in roots:
        for folder, inner, names in os.walk(root):
            inner.sort()
            for name in sorted(names):
                if name.casefold() in wanted:
                    found.setdefault(name.casefold(), Path(folder, name))
    return found


def load(path: Path) -> Font:
    try:
        if path.stat().st_size > LIMIT:
            raise InvalidInput(f"{path.name} is too large for a font")
        return Font(path.read_bytes(), path.name)
    except OSError:
        raise InvalidInput(f"the font {path.name} cannot be read") from None


class Shelf:
    """The fonts of one run. They are opened when a sign needs them, and in the same order each time."""

    def __init__(self, given: Sequence[Path] = (), roots: Sequence[Path] | None = None):
        self.given = [load(x) for x in given]
        if refused := next((f for f in self.given if not f.embeddable), None):
            raise InvalidInput(f"{refused.label} may not be embedded in a document, choose another font")
        self.found = installed(folders() if roots is None else roots)
        self.opened: dict[str, Font | None] = {}
        family = next((x for x in FAMILIES if x[0].casefold() in self.found), None)
        self.family = family
        rest = [x for f in FAMILIES if f is not family for x in f[:1]]
        wanted = {"regular": lambda f: not f.bold and not f.fixed, "bold": lambda f: f.bold and not f.fixed, "mono": lambda f: f.fixed and not f.bold}
        self.chains = {style: [*sorted(self.given, key=lambda f: not wanted[style](f)), *([n for n in (family[at], family[0]) if n.casefold() in self.found] if family else []), *rest, *LENDERS] for at, style in enumerate(("regular", "bold", "mono"))}

    def _open(self, item: Font | str) -> Font | None:
        if isinstance(item, Font):
            return item
        key = item.casefold()
        if key not in self.opened:
            self.opened[key] = None
            if key in self.found:
                try:
                    font = load(self.found[key])
                    self.opened[key] = font if font.embeddable else None
                except InvalidInput:
                    pass  # A broken or foreign file among the installed ones is no reason to stop, the next one is tried.
        return self.opened[key]

    def fonts(self, style: str) -> Iterator[Font]:
        seen = set()
        for item in self.chains[style]:
            font = self._open(item)
            if font is not None and id(font) not in seen:
                seen.add(id(font))
                yield font

    def pick(self, signs: str, style: str) -> Font | None:
        """The first font that has all of these signs."""
        codes = [ord(x) for x in signs]
        return next((f for f in self.fonts(style) if all(c in f.signs for c in codes)), None)
