"""From the codes in a PDF file to letters, and how wide each of them is.

Every font of a PDF has codes of its own. A code becomes a letter only if the file says which one it is, or if everybody knows it. Everything else is `UNKNOWN`, and the page says where that stands.
Letters are kept in the order in which they stand on the page. So several letters to the left behind one code are turned around here, and the line turns them back.
"""
from __future__ import annotations

from bisect import bisect_right
from functools import cached_property
import re
import struct
from typing import Any
import unicodedata

from .direction import RIGHT
from .pdf_names import CHARACTER_SETS, CODES, DINGBATS, REACH, STANDARD, SYMBOL, WINGDINGS, common, letters as named_letters, width as common_width
from .pdf_objects import ARRAY, ARRAY_END, HEX, NAME, NUMBER, OPEN, STRING, TOKEN, WORD, File, Name, Stream, literal, name as read_name, number as read_number, unhex

UNKNOWN = "\ufffd"
MANY = 200_000  # codes that one table can name one by one
_JOINED = re.compile("[\ufb00-\ufb06\ufb13-\ufb17\ufb1d-\ufdfb\ufe70-\ufefc]")  # several letters as one sign, and the shapes of Arabic letters
_SILENT = re.compile("[\x00-\x08\x0e-\x1f\x7f-\x9f\u200b\u2060\ufeff\u202a-\u202e\u2066-\u2069]")
_PRIVATE = re.compile("[\ue000-\uf8ff\U000f0000-\U0010ffff]")
_FIXED = re.compile(r"mono(?!type)|courier|consol|menlo|typewriter|cmtt|inconsolata|(?<!bar)code", re.I)
_BOLD = re.compile(r"bold|black|heavy|demi(?!talic)", re.I)
_WMODE = re.compile(rb"/WMode\s+1\s+def")


def spelled(text: str) -> str:
    """Usual letters instead of their shapes, and nothing that cannot be seen."""
    text = _JOINED.sub(lambda m: unicodedata.normalize("NFKC", m[0]).replace(" ", ""), text)
    return _SILENT.sub("", text)


def drawn(text: str) -> str:
    """The letters behind one code in the order in which they stand on the page."""
    return text[::-1] if len(text) > 1 and RIGHT.search(text) and not re.search(r"[A-Za-z0-9]", text) else text


class Table(dict):
    """Asks for a value once and keeps it."""

    def __init__(self, ask: Any):
        super().__init__()
        self.ask = ask

    def __missing__(self, key: int) -> Any:
        value = self[key] = self.ask(key)
        return value


class Spans:
    """Ranges of codes, each with a first value."""

    def __init__(self) -> None:
        self.found: list[tuple[int, int, int, Any]] = []  # length of the code, first, last, value
        self.sorted = True

    def add(self, size: int, low: int, high: int, value: Any) -> None:
        if len(self.found) < MANY:
            self.found.append((size, low, high, value))
            self.sorted = False

    def get(self, size: int, code: int) -> tuple[int, Any] | None:
        if not self.sorted:
            self.found.sort(key=lambda x: x[:2])
            self.sorted = True
        at = bisect_right(self.found, (size, code, float("inf"))) - 1
        for n in range(at, max(-1, at - 8), -1):
            wide, low, high, value = self.found[n]
            if wide == size and low <= code <= high:
                return code - low, value
        return None


class Codes:
    """A character map: which codes there are, how long each one is, and what stands behind it."""

    def __init__(self, data: bytes):
        self.single: dict[tuple[int, int], str] = {}
        self.spans, self.glyphs = Spans(), Spans()
        self.sizes: list[tuple[int, int, int]] = []  # length, first and last code
        self.upright = bool(_WMODE.search(data))
        held: list[Any] = []
        inner: list[Any] | None = None
        at = 0
        while found := TOKEN.match(data, at):
            at, kind = found.end(), found.lastindex
            value: Any
            if kind == HEX:
                value = unhex(found[4])
            elif kind == NUMBER:
                value = read_number(found[1])
            elif kind == NAME:
                value = read_name(found[2])
            elif kind == WORD:
                word = found[9]
                if word.startswith(b"end") and inner is None:
                    self._take(word, held)
                held, inner = [], None
                continue
            elif kind == ARRAY:
                inner = []
                continue
            elif kind == ARRAY_END:
                if inner is not None:
                    held.append(inner)
                inner = None
                continue
            elif kind == STRING:
                value = found[3]
            elif kind == OPEN:
                value, at = literal(data, at)
            else:
                continue
            target = held if inner is None else inner
            if len(target) < 3 * MANY:
                target.append(value)

    def _take(self, word: bytes, held: list[Any]) -> None:
        if word == b"endcodespacerange":
            for low, high in zip(held[::2], held[1::2]):
                if type(low) is type(high) is bytes and len(low) == len(high) and 1 <= len(low) <= 4 and len(self.sizes) < 100:
                    self.sizes.append((len(low), int.from_bytes(low, "big"), int.from_bytes(high, "big")))
        elif word == b"endbfchar":
            for code, value in zip(held[::2], held[1::2]):
                if type(code) is bytes and 1 <= len(code) <= 4 and (text := self._text(value)) is not None and len(self.single) < MANY:
                    self.single[len(code), int.from_bytes(code, "big")] = text
        elif word == b"endbfrange":
            for low, high, value in zip(held[::3], held[1::3], held[2::3]):
                if type(low) is type(high) is bytes and 1 <= len(low) == len(high) <= 4:
                    first, last = int.from_bytes(low, "big"), int.from_bytes(high, "big")
                    if isinstance(value, list):
                        for code, item in zip(range(first, last + 1), value):
                            if (text := self._text(item)) is not None and len(self.single) < MANY:
                                self.single[len(low), code] = text
                    elif text := self._text(value):
                        self.spans.add(len(low), first, last, text)
        elif word in (b"endcidchar", b"endcidrange"):
            step = 2 if word == b"endcidchar" else 3
            for n in range(0, len(held) - step + 1, step):
                low, high, value = held[n], held[n + step - 2], held[n + step - 1]
                if type(low) is type(high) is bytes and 1 <= len(low) == len(high) <= 4 and type(value) is int:
                    self.glyphs.add(len(low), int.from_bytes(low, "big"), int.from_bytes(high, "big"), value)

    @staticmethod
    def _text(value: Any) -> str | None:
        if isinstance(value, Name):
            return named_letters(value)
        if not isinstance(value, bytes):
            return None
        if len(value) == 1:
            return chr(value[0])
        return value[:200].decode("utf-16-be", "replace") if len(value) % 2 == 0 else None

    def letters(self, size: int, code: int) -> str | None:
        """The text of a code. Files that count the length of their codes wrongly are common, so another length is tried as well."""
        for wide in (size, 3 - size) if size < 3 else (size,):
            if (text := self.single.get((wide, code))) is not None:
                return text
            if found := self.spans.get(wide, code):
                step, text = found
                last = ord(text[-1]) + step
                return text[:-1] + chr(last) if last < 0x110000 and not 0xD800 <= last < 0xE000 else UNKNOWN
        return None

    def glyph(self, size: int, code: int) -> int | None:
        found = self.glyphs.get(size, code)
        return found[0] + found[1] if found else None


# Embedded fonts -------------------------------------------------------------------------------------------------------


def _tables(data: bytes) -> dict[bytes, bytes]:
    if data[:4] == b"ttcf":
        return {}
    count = struct.unpack_from(">H", data, 4)[0]
    found = {}
    for n in range(min(count, 100)):
        tag, _, start, size = struct.unpack_from(">4sIII", data, 12 + 16 * n)
        found[tag] = data[start:start + size]
    return found


def _signs(table: bytes) -> dict[int, int]:
    """Codes to glyphs."""
    form = struct.unpack_from(">H", table)[0]
    found: dict[int, int] = {}
    if form == 0:
        found = dict(enumerate(table[6:262]))
    elif form == 4:
        count = struct.unpack_from(">H", table, 6)[0] // 2
        ends, starts, moves, jumps = (struct.unpack_from(f">{count}H", table, at) for at in (14, 16 + 2 * count, 16 + 4 * count, 16 + 6 * count))
        base = 16 + 6 * count
        for n, (low, high, move, jump) in enumerate(zip(starts, ends, moves, jumps)):
            if len(found) > MANY or high < low:
                break
            for code in range(low, high + 1):
                if not jump:
                    glyph = code + move & 0xFFFF
                else:
                    at = base + 2 * n + jump + 2 * (code - low)
                    glyph = struct.unpack_from(">H", table, at)[0] if at + 2 <= len(table) else 0
                    glyph = glyph + move & 0xFFFF if glyph else 0
                if glyph and code != 0xFFFF:
                    found[code] = glyph
    elif form == 6:
        first, count = struct.unpack_from(">HH", table, 6)
        found = {first + n: glyph for n, glyph in enumerate(struct.unpack_from(f">{min(count, (len(table) - 10) // 2)}H", table, 10))}
    elif form == 12:
        count = struct.unpack_from(">I", table, 12)[0]
        for n in range(min(count, (len(table) - 16) // 12)):
            low, high, glyph = struct.unpack_from(">III", table, 16 + 12 * n)
            for code in range(low, min(high + 1, low + MANY - len(found), 0x110000)):
                found[code] = glyph + code - low
    return {code: glyph for code, glyph in found.items() if glyph}


class Outlines:
    """The table of an embedded TrueType font that says which glyph belongs to which letter."""

    def __init__(self, data: bytes):
        self.kinds: dict[tuple[int, int], dict[int, int]] = {}
        try:
            table = _tables(data).get(b"cmap", b"")
            for n in range(min(struct.unpack_from(">H", table, 2)[0], 20) if table else 0):
                platform, encoding, start = struct.unpack_from(">HHI", table, 4 + 8 * n)
                self.kinds[platform, encoding] = _signs(table[start:])
        except (struct.error, IndexError, OverflowError):
            pass

    @cached_property
    def letter(self) -> dict[int, str]:
        """The letter of each glyph. Only tables of Unicode say it."""
        found: dict[int, str] = {}
        for kind in ((3, 10), (0, 4), (0, 6), (3, 1), (0, 3), (0, 1), (0, 0), (0, 2)):
            for code, glyph in self.kinds.get(kind, {}).items():
                sign = chr(code)
                if glyph not in found or _JOINED.match(found[glyph]) or _PRIVATE.match(found[glyph]):
                    if not 0xD800 <= code < 0xE000:
                        found[glyph] = sign
        return found

    def named(self, code: int) -> int | None:
        """The glyph that a program shows for a code without any other table."""
        symbols, plain = self.kinds.get((3, 0), {}), self.kinds.get((1, 0), {})
        for value in (0xF000 + code, code, 0xF100 + code, 0xF200 + code):
            if value in symbols:
                return symbols[value]
        return plain.get(code)


_BUILT = re.compile(rb"dup\s+(\d{1,3})\s*/([^\s/]+)\s+put")


def _own_names(data: bytes) -> dict[int, str]:
    """The names that a Type 1 font gives to its codes itself. They stand in its part that is not packed."""
    clear = data[:data.find(b"eexec")] if b"eexec" in data[:200_000] else data[:20_000]
    if not data.startswith((b"%!", b"\x80\x01")):
        return {}
    if re.search(rb"/Encoding\s+StandardEncoding\s+def", clear):
        return {code: f"uni{ord(sign):04X}" for code, sign in STANDARD.items()}
    return {int(m[1]): m[2].decode("latin-1") for m in _BUILT.finditer(clear) if int(m[1]) < 256}


# A font of the file ---------------------------------------------------------------------------------------------------


def _amount(value: Any, usual: float = 0.0) -> float:
    return float(value) if type(value) in (int, float) else usual


class Font:
    """`letters` and `wide` answer for the signs that `split` makes from the codes, one sign for each code."""

    def __init__(self, file: File, about: dict[str, Any]):
        kind = file.at(about, "Subtype")
        inner = file.list(about, "DescendantFonts")
        self.below_: dict[str, Any] = file.table(inner[0]) if kind == "Type0" and inner else {}
        self.single = kind != "Type0"  # whether each code is one byte
        self.shapes = kind == "Type3"  # whether its letters are little drawings
        look = file.table(self.below_ or about, "FontDescriptor")
        base = file.at(about, "BaseFont")
        self.name = str(base) if isinstance(base, str) else ""
        self.common = common(self.name) if kind != "Type3" else ""
        flags = file.at(look, "Flags")
        self.flags = flags if type(flags) is int else 0
        plain = self.name.partition("+")[2] or self.name
        self.bold = bool(_BOLD.search(plain)) or _amount(file.at(look, "FontWeight")) >= 600 or bool(self.flags & 1 << 18)
        self.blank: set[str] = set()
        self.cut: re.Pattern[str] | None = None
        self.held: dict[str, bytes] = {}  # the codes behind signs, if they differ in length
        self.known: dict[bytes, str] = {}
        self._read_program(file, look)
        self._read_codes(file, about)
        self._read_widths(file, about, look)
        self.letters: dict[int, str] = Table(self._letter)
        self.wide: dict[str, float] = Table(self._wide)
        self.code = bool(_FIXED.search(plain)) or bool(self.flags & 1) or self._even()

    # What the file says ---------------------------------------------------------------------

    def _read_program(self, file: File, look: dict[str, Any]) -> None:
        self.outlines: Outlines | None = None
        self.own: dict[int, str] = {}
        self.embedded = False
        for key in ("FontFile2", "FontFile3", "FontFile"):
            stream = file.at(look, key)
            if isinstance(stream, Stream):
                self.embedded = True
                self._program = file, stream
                if key == "FontFile2" or key == "FontFile3" and file.at(stream, "Subtype") == "OpenType":
                    self.outlines = Outlines(file.unpack(stream)[0])
                elif key == "FontFile":
                    self.own = _own_names(file.unpack(stream, 2_000_000)[0])
                break

    def _read_codes(self, file: File, about: dict[str, Any]) -> None:
        given = file.at(about, "ToUnicode")
        self.given = Codes(file.unpack(given, 8_000_000)[0]) if isinstance(given, Stream) else None
        coding = file.at(about, "Encoding")
        self.map: Codes | None = None
        self.charset, self.upright, self.sizes = "", False, []
        self.names: dict[int, str] = {}
        self.base: dict[int, str] | None = None
        self.glyphs: bytes = b""
        if self.single:
            table = file.table(coding) if not isinstance(coding, str) else {}
            base = coding if isinstance(coding, str) else file.at(table, "BaseEncoding")
            self.base = CODES.get(base) if isinstance(base, str) else None
            self.plain = coding is None or not self.base and not table
            at = 0
            for item in file.list(table, "Differences")[:2000]:
                item = file.resolve(item)
                if type(item) is int:
                    at = item
                elif isinstance(item, str):
                    self.names[at] = item
                    at += 1
            if self.base is None and self.common in ("Symbol", "ZapfDingbats"):
                self.base = SYMBOL if self.common == "Symbol" else DINGBATS
            elif self.base is None and re.search("wingdings$", self.name, re.I):
                self.base = WINGDINGS
            elif self.base is None and not self.own and not self.outlines and not (self.embedded or self.flags & 4 and not self.common) and not self.shapes:
                self.base = STANDARD
            return
        if isinstance(coding, Stream):
            self.map = Codes(file.unpack(coding, 8_000_000)[0])
            self.upright = self.map.upright or file.at(coding, "WMode") == 1
            self.sizes = self.map.sizes
        elif isinstance(coding, str):
            self.upright = coding.endswith("-V") or coding == "V"
            stem = re.sub("-[HV]$", "", coding)
            self.charset = CHARACTER_SETS.get(stem, "") or ("utf-16-be" if "UTF16" in stem or "UCS2" in stem else "")
            self.unknown = not self.charset and stem != "Identity"
        glyphs = file.at(self.below_, "CIDToGIDMap")
        if isinstance(glyphs, Stream):
            self.glyphs = file.unpack(glyphs, 200_000)[0]

    def _read_widths(self, file: File, about: dict[str, Any], look: dict[str, Any]) -> None:
        self.unit = 0.001
        self.above, self.below = 0.95, -0.35
        if self.shapes:
            matrix = file.numbers(about.get("FontMatrix"), 6) or [0.001, 0, 0, 0.001, 0, 0]
            box = file.numbers(about.get("FontBBox"), 4) or [0, 0, 0, 0]
            self.unit = abs(matrix[0]) or 0.001
            up = abs(matrix[3]) or 0.001
            if box[3] > box[1]:
                self.above, self.below = min(3.0, box[3] * up), max(-3.0, box[1] * up)
        elif self.common in REACH:
            self.above, self.below = REACH[self.common]
        for key, side in (("Ascent", "above"), ("Descent", "below")):
            value = _amount(file.at(look, key)) / 1000
            if 0 < abs(value) < 3 and not self.shapes and not (self.common and not look):
                setattr(self, side, abs(value) if side == "above" else -abs(value))
        if self.single:
            first = file.at(about, "FirstChar")
            first = first if type(first) is int else 0
            self.widths = {first + n: _amount(file.resolve(x)) for n, x in enumerate(file.list(about, "Widths")[:1000])}
            self.missing = _amount(file.at(look, "MissingWidth"))
            return
        self.missing = _amount(file.at(self.below_, "DW"), 1000.0)
        self.widths = self._pairs(file, file.list(self.below_, "W"), 1)
        if self.upright:
            usual = file.numbers(self.below_.get("DW2"), 2) or [880, -1000]
            self.fall = abs(usual[1]) / 1000 or 1.0

    @staticmethod
    def _pairs(file: File, items: list[Any], step: int) -> dict[int, float]:
        found: dict[int, float] = {}
        n = 0
        while n + 1 < len(items) and len(found) < MANY:
            first, second = file.resolve(items[n]), file.resolve(items[n + 1])
            if type(first) is not int:
                n += 1
            elif isinstance(second, list):
                found.update((first + k, _amount(file.resolve(x))) for k, x in enumerate(second[:MANY]))
                n += 2
            elif type(second) is int and n + 2 < len(items):
                value = _amount(file.resolve(items[n + 2]))
                found.update(dict.fromkeys(range(first, min(second + 1, first + MANY - len(found))), value))
                n += 3
            else:
                n += 1
        return found

    # Codes ----------------------------------------------------------------------------------

    def split(self, text: bytes) -> str:
        """One sign for each code."""
        if self.single:
            return text.decode("latin-1")
        if not self.charset and all(size == 2 for size, _, _ in self.sizes):
            if len(text) % 2:
                text += b"\0"
            try:
                return text.decode("utf-16-be")
            except UnicodeDecodeError:
                return "".join(chr(text[n] << 8 | text[n + 1]) for n in range(0, len(text), 2))
        found = []
        at = 0
        while at < len(text):
            size = self._length(text, at)
            code = text[at:at + size]
            sign = self.known.get(code)
            if sign is None:
                sign = self.known[code] = chr(0x100 + len(self.known) % 0xD000)
                self.held[sign] = code
            found.append(sign)
            at += size
        return "".join(found)

    def spaces(self, signs: str) -> int:
        """How many of the codes are the one byte that the distance between words is added to."""
        return signs.count(" ") if self.single else sum(self.held.get(sign) == b" " for sign in signs)

    def _length(self, text: bytes, at: int) -> int:
        if self.charset == "utf-16-be":
            return 4 if 0xD8 <= text[at] < 0xDC else 2
        if self.charset:
            return 2 if text[at] >= 0x81 and text[at] != 0xFF and not (self.charset == "cp932" and 0xA0 <= text[at] < 0xE0) else 1
        for size, low, high in sorted(self.sizes):
            code = text[at:at + size]
            if len(code) == size and all(a <= b <= c for a, b, c in zip(low.to_bytes(size, "big"), code, high.to_bytes(size, "big"))):
                return size
        return min((size for size, _, _ in self.sizes), default=1)

    def _codes(self, sign: str) -> tuple[int, int, int]:
        """The length of a code, the code itself, and the number of its glyph in the font."""
        if self.single:
            return 1, ord(sign), ord(sign)
        if sign in self.held:
            code = self.held[sign]
            size, value = len(code), int.from_bytes(code, "big")
        elif ord(sign) > 0xFFFF:  # Two codes that Python joined to one letter.
            size, value = 4, int.from_bytes(sign.encode("utf-16-be"), "big")
        else:
            size, value = 2, ord(sign)
        glyph = self.map.glyph(size, value) if self.map else value
        return size, value, glyph if glyph is not None else 0

    def _letter(self, code: int) -> str:
        """What a sign says, in the order of the page. A blank becomes one blank."""
        sign = chr(code)
        text = self._meaning(sign)
        if text is None or text and _PRIVATE.search(text):
            text = self._symbol(sign, text) or UNKNOWN
        if text.isspace():
            self.blank.add(sign)
            self.cut = re.compile("([" + re.escape("".join(sorted(self.blank))) + "]+)")
            return " "
        text = spelled(text)
        return drawn(" ".join(text.split()) if " " in text else text)

    def _meaning(self, sign: str) -> str | None:
        size, code, glyph = self._codes(sign)
        if size == 4 and ord(sign) > 0xFFFF and not self.charset:
            parts = [self._meaning_of(2, x, x) for x in (code >> 16, code & 0xFFFF)]
            return "".join(x if x is not None else UNKNOWN for x in parts)
        return self._meaning_of(size, code, glyph, sign)

    def _meaning_of(self, size: int, code: int, glyph: int, sign: str = "") -> str | None:
        if self.given and (text := self.given.letters(size, code)) is not None:
            if text and not text.strip("\0\ufffd"):
                text = None
            elif text or not self.single:
                return text
        if self.single:
            return self._simple(code)
        if self.charset:
            return self.held.get(sign, b"").decode(self.charset, "ignore") or None
        if self.outlines:
            if self.glyphs:
                pair = self.glyphs[2 * glyph:2 * glyph + 2]
                glyph = int.from_bytes(pair, "big") if len(pair) == 2 else 0
            return self.outlines.letter.get(glyph)
        return None

    def _simple(self, code: int) -> str | None:
        """Fonts whose codes are one byte. Names in the file count more than tables of the font."""
        if code in self.names:
            return named_letters(self.names[code])
        if self.base is not None and (not self.outlines or not self.flags & 4 or self.names) and code in self.base:
            return self.base[code]
        if code in self.own:
            return named_letters(self.own[code])
        if self.outlines:
            glyph = self.outlines.named(code)
            if glyph is None and (3, 1) in self.outlines.kinds:
                return None if self.base is None else self.base.get(code)
            if glyph and (text := self.outlines.letter.get(glyph)):
                return text
            if self.base is not None and code in self.base:
                return self.base[code]
            if (1, 0) in self.outlines.kinds and not self.flags & 4 and code in self.outlines.kinds[1, 0]:
                return CODES["MacRomanEncoding"].get(code)
        return None

    def _symbol(self, sign: str, text: str | None) -> str | None:
        """Fonts such as Wingdings put their signs into a range of Unicode that has no meaning of its own."""
        table = WINGDINGS if re.search("wingdings$", self.name, re.I) else SYMBOL if self.common == "Symbol" or re.search(r"\+?Symbol(MT)?$", self.name) else None
        if not table:
            return None
        code = ord(text) & 0xFF if text and len(text) == 1 else ord(sign) & 0xFF if self.single else -1
        return table.get(code)

    # Widths ---------------------------------------------------------------------------------

    def _wide(self, sign: str) -> float:
        """In parts of the size of the font."""
        _, code, glyph = self._codes(sign)
        if self.upright:
            return self.fall
        if self.single:
            if code in self.widths:
                return self.widths[code] * self.unit
            if self.common and not self.widths:
                return common_width(self.common, self.letters[ord(sign)]) / 1000
            return self.missing * self.unit
        return self.widths.get(glyph, self.missing) / 1000

    def _even(self) -> bool:
        """Whether narrow and wide letters have the same width, as in code."""
        if self.shapes or self.upright or not self.single:
            if self.single or not self.given:
                return False
            found = {}
            for (size, code), text in self.given.single.items():
                if text in ("i", "l", "m", "w", "W", "M"):
                    found[text] = self.widths.get(code)
            values = set(found.values())
            return len(found) > 2 and len(values) == 1 and None not in values
        texts = {self._simple(code) if not self.given else self.given.letters(1, code): wide for code, wide in self.widths.items()}
        values = [texts[x] for x in ("i", "l", "m", "w", "W", "M") if texts.get(x)]
        return len(values) > 2 and max(values) - min(values) < 1
