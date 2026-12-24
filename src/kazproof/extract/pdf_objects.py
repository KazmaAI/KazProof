"""The parts of a PDF file: its notation, where each object stands, and the filters around its data. Nothing here knows what a page is.

The file is untrusted. Sizes that it declares are never believed, every loop has an end, and work that grows faster than the file is counted against a budget.
"""
from __future__ import annotations

import base64
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from itertools import islice
import re
from typing import Any, NamedTuple
import zlib

from .structured import Malformed

DEEP = 100  # arrays and tables inside of each other
MANY = 2_000_000  # values in one object
HOPS = 20  # references that lead to references
LARGEST = 64_000_000  # bytes of one stream after its filters
BUDGET = 10_000_000_000  # about one for each nanosecond of work
SHARE = 30_000  # and so much more for each byte of the file. An honest page needs a tenth of it.
HELD = 100_000_000  # bytes behind the values that are kept for later
PICTURES = {"DCTDecode": "JPEG", "JPXDecode": "JPEG 2000", "CCITTFaxDecode": "fax", "JBIG2Decode": "JBIG2"}
SHORT = {"AHx": "ASCIIHexDecode", "A85": "ASCII85Decode", "LZW": "LZWDecode", "Fl": "FlateDecode", "RL": "RunLengthDecode", "CCF": "CCITTFaxDecode", "DCT": "DCTDecode"}

_BLANK = rb"[\0\t\n\f\r ]"
_REGULAR = rb"[^\0\t\n\f\r ()<>\[\]{}/%]"
SKIP = _BLANK + rb"*+(?:%[^\r\n]*+" + _BLANK + rb"*+)*+"
# Number, name, simple string, hex string, table, end of table, array, end of array, word, other string, anything else.
TOKEN = re.compile(SKIP + rb"(?:([+-]*+(?:\d++\.?+\d*+|\.\d++))|/(" + _REGULAR + rb"*+)|\(([^()\\\r]*+)\)|<([0-9A-Fa-f]*+)>|(<<)|(>>)|(\[)|(\])|(" + _REGULAR + rb"++)|(\()|(.)|\Z)", re.S)  # The end counts as one, or many blanks before it would be tried again from each of them.
NUMBER, NAME, STRING, HEX, TABLE, TABLE_END, ARRAY, ARRAY_END, WORD, OPEN, OTHER = range(1, 12)
_HEADER = re.compile(SKIP + rb"(\d{1,10})" + _BLANK + rb"++(\d{1,10})" + _BLANK + rb"*+obj")
_REFERENCE = re.compile(_BLANK + rb"++(\d{1,10})" + _BLANK + rb"++R(?!" + _REGULAR + rb")")
_STREAM = re.compile(SKIP + rb"stream(?:\r\n|\n|\r)?")
_ENDING = re.compile(_BLANK + rb"*+endstream")
_PAIR = re.compile(rb"(\d{1,10})" + _BLANK + rb"++(\d{1,10})(?!\d)")
_LITERAL = re.compile(rb"[()\\\r]")
_ESCAPE = re.compile(rb"\\(?:([0-7]{1,3})|(\r\n|\r|\n)|(.))|\r\n?", re.S)
_ESCAPES = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}
_CODE = re.compile(rb"#([0-9A-Fa-f]{2})")
_ANY = re.compile(rb"(?<![0-9])(\d{1,10})" + _BLANK + rb"++(\d{1,10})" + _BLANK + rb"*+obj(?![a-z])|(?<![a-z])(trailer)")


class Name(str):
    __slots__ = ()


class Word(str):
    """A bare word of the notation, such as an operator of a page."""

    __slots__ = ()


class Ref(NamedTuple):
    number: int
    generation: int = 0


@dataclass(eq=False)
class Stream:
    """`fault` is set if the end of its data had to be searched for."""

    about: dict[str, Any]
    data: bytes
    start: int
    end: int
    ref: int = 0

    @property
    def raw(self) -> bytes:
        return self.data[self.start:self.end]


class Exhausted(Malformed):
    """The file asks for more work than any honest file does."""


# Notation ------------------------------------------------------------------------------------------------------------


def number(text: bytes) -> int | float:
    if text[1:2] in (b"-", b"+"):
        text = text[:1] + text.lstrip(b"+-")
    if len(text) < 16 and b"." not in text:
        return int(text)
    value = float(text)
    return value if -1e15 < value < 1e15 else 0


def name(text: bytes) -> Name:
    if b"#" in text:
        text = _CODE.sub(lambda m: bytes((int(m[1], 16),)), text)
    try:
        return Name(text.decode("utf-8"))
    except UnicodeDecodeError:
        return Name(text.decode("latin-1"))


def unhex(text: bytes) -> bytes:
    return bytes.fromhex((text + b"0" if len(text) % 2 else text).decode("ascii"))


def literal(data: bytes, at: int, limit: int = 1_000_000) -> tuple[bytes, int]:
    """A string with escapes or inner brackets. `at` stands behind its opening bracket."""
    depth, here, stop = 1, at, min(len(data), at + limit)
    while True:
        found = _LITERAL.search(data, here, stop)
        if not found:
            raise Malformed("a text has no end", stop)
        here = found.end()
        sign = found[0]
        if sign == b"(":
            depth += 1
            if depth > DEEP:
                raise Malformed("brackets are nested too deeply", here)
        elif sign == b")":
            depth -= 1
            if not depth:
                break
        elif sign == b"\\":
            here += 1

    def plain(found: re.Match[bytes]) -> bytes:
        if found[1]:
            return bytes((int(found[1], 8) & 255,))
        return b"" if found[2] else _ESCAPES.get(found[3], found[3]) if found[3] else b"\n"
    return _ESCAPE.sub(plain, data[at:here - 1]), here


def parse(data: bytes, at: int = 0) -> tuple[Any, int]:
    """One value and where it ends. A word that is no value is given back as `Word`."""
    stack: list[tuple[int, list[Any]]] = []
    count = 0
    match = TOKEN.match
    while True:
        found = match(data, at)
        if not found or not found.lastindex:
            raise Malformed("a value has no end", len(data))
        at = found.end()
        kind = found.lastindex
        value: Any
        if kind == NUMBER:
            value = number(found[1])
            if not stack and type(value) is int and (rest := _REFERENCE.match(data, at)):
                value, at = Ref(value, int(rest[1])), rest.end()
        elif kind == NAME:
            value = name(found[2])
        elif kind == STRING:
            value = found[3]
        elif kind == HEX:
            value = unhex(found[4])
        elif kind == TABLE or kind == ARRAY:
            if len(stack) >= DEEP:
                raise Malformed("values are nested too deeply", at)
            stack.append((kind, []))
            continue
        elif kind == ARRAY_END or kind == TABLE_END:
            if not stack:
                raise Malformed("a bracket closes nothing", at)
            opened, items = stack.pop()
            if opened == ARRAY:
                value = items
                if kind == TABLE_END:  # The array was never closed.
                    if not stack:
                        raise Malformed("a bracket closes nothing", at)
                    stack[-1][1].append(value)
                    value = _table(stack.pop()[1])
            else:
                value = _table(items)
        elif kind == WORD:
            word = found[9]
            if word == b"R" and stack:
                items = stack[-1][1]
                if len(items) > 1 and type(items[-1]) is int and type(items[-2]) is int:
                    value = Ref(items[-2], items[-1])
                    del items[-2:]
                else:
                    value = None
            elif word in (b"true", b"false"):
                value = word == b"true"
            elif word == b"null":
                value = None
            elif stack and word in (b"endobj", b"stream", b"endstream"):
                raise Malformed("a value has no end", at)
            else:
                value = Word(word.decode("latin-1"))
        elif kind == OPEN:
            value, at = literal(data, at)
        elif found[11] == b"<":  # A hex string with signs that do not belong there.
            end = data.find(b">", at, at + 1_000_000)
            if end < 0:
                raise Malformed("a text has no end", at)
            value, at = unhex(re.sub(rb"[^0-9A-Fa-f]", b"", data[at:end])), end + 1
        else:
            value = None  # A stray sign.
        if not stack:
            return value, at
        count += 1
        if count > MANY:
            raise Malformed("an object holds too many values", at)
        stack[-1][1].append(value)


def _table(items: Sequence[Any]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    n = 0
    while n + 1 < len(items):
        if type(items[n]) is Name:
            found.setdefault(items[n], items[n + 1])
            n += 2
        else:
            n += 1
    return found


# Filters --------------------------------------------------------------------------------------------------------------


def inflate(data: bytes, limit: int) -> tuple[bytes, str]:
    """What can be unpacked, and what was wrong. A stream without its check sum is whole, one with a wrong check sum is not to be trusted."""
    for bits, body in ((15, data), (-15, data[2:]), (-15, data)):
        engine, parts, size, fault = zlib.decompressobj(bits), [], 0, ""
        at, step = 0, 65536
        waiting = b""
        while size <= limit and not engine.eof and (waiting or at < len(body)):
            if not waiting:
                waiting = body[at:at + step]
                at += len(waiting)
            before = engine.copy() if step > 1 else None
            try:
                part = engine.decompress(waiting, min(limit + 1 - size, 1 << 20))
                waiting = engine.unconsumed_tail
            except zlib.error:
                if before is None:
                    fault = "its packed data is damaged"
                    break
                # Take the signs before the damage one by one.
                at -= len(waiting)
                engine, step, waiting = before, 1, b""
                continue
            parts.append(part)
            size += len(part)
        if size > limit:
            return b"".join(parts)[:limit], f"it unpacks to more than {limit:,} bytes"
        if size or not fault:
            break
    if not fault and not engine.eof and bits > 0 and data:
        whole = zlib.decompressobj(-15)
        rest = whole.decompress(data[2:], limit + 1)
        fault = "" if whole.eof and len(rest) == size else "its packed data ends too early"
    return b"".join(parts), fault


def unlzw(data: bytes, limit: int, early: int = 1) -> tuple[bytes, str]:
    out, table = bytearray(), [bytes((n,)) for n in range(256)] + [b"", b""]
    wide, held, bits, last = 9, 0, 0, b""
    for byte in data:
        held = held << 8 | byte
        bits += 8
        if bits < wide:
            continue
        bits -= wide
        code = held >> bits
        held &= (1 << bits) - 1
        if code == 256:
            del table[258:]
            wide, last = 9, b""
            continue
        if code == 257:
            return bytes(out), ""
        if code < len(table):
            piece = table[code]
        elif code == len(table) and last:
            piece = last + last[:1]
        else:
            return bytes(out), "its packed data is damaged"
        out += piece
        if len(out) > limit:
            return bytes(out[:limit]), f"it unpacks to more than {limit:,} bytes"
        if last and len(table) < 4096:
            table.append(last + piece[:1])
        last = piece
        size = len(table) + early
        wide = 9 if size < 512 else 10 if size < 1024 else 11 if size < 2048 else 12
    return bytes(out), ""


def _hex(data: bytes, limit: int) -> tuple[bytes, str]:
    body = data.partition(b">")[0].translate(None, b"\0\t\n\f\r ")
    good = re.match(rb"[0-9A-Fa-f]*", body)[0]
    return unhex(good), "" if len(good) == len(body) else "its data is damaged"


def _base85(data: bytes, limit: int) -> tuple[bytes, str]:
    body = data.partition(b"~")[0].translate(None, b"\0\t\n\f\r \v").removeprefix(b"<~")
    if len(body) > limit or body.count(b"z") * 4 > limit:
        return b"", f"it unpacks to more than {limit:,} bytes"
    try:
        return base64.a85decode(body), ""
    except ValueError:
        return b"", "its data is damaged"


def _runs(data: bytes, limit: int) -> tuple[bytes, str]:
    out, at = bytearray(), 0
    while at < len(data):
        size = data[at]
        if size == 128:
            return bytes(out), ""
        if size < 128:
            out += data[at + 1:at + 2 + size]
            at += 2 + size
        else:
            out += data[at + 1:at + 2] * (257 - size)
            at += 2
        if len(out) > limit:
            return bytes(out[:limit]), f"it unpacks to more than {limit:,} bytes"
    return bytes(out), ""


def unpredict(data: bytes, kind: int, colors: int, bits: int, columns: int) -> tuple[bytes, str]:
    """Values that were stored as the difference to their neighbour."""
    if not (1 <= colors <= 32 and bits in (1, 2, 4, 8, 16) and 1 <= columns <= 10_000_000):
        return b"", "its data is stored in a way that is not possible"
    step, wide = max(1, colors * bits // 8), (colors * bits * columns + 7) // 8
    if kind == 2:
        if bits != 8:
            return b"", f"its data is stored as differences of {bits} bits"
        out = bytearray(data)
        for start in range(0, len(out), wide):
            for n in range(start + step, min(start + wide, len(out))):
                out[n] = (out[n] + out[n - step]) & 255
        return bytes(out), ""
    parts, last = [], bytes(wide)
    for start in range(0, len(data), wide + 1):
        mode, row = data[start], bytearray(data[start + 1:start + 1 + wide])
        size = len(row)
        if mode == 1:
            for n in range(step, size):
                row[n] = (row[n] + row[n - step]) & 255
        elif mode == 2:
            row = bytearray([(a + b) & 255 for a, b in zip(row, last)])
        elif mode == 3:
            for n in range(size):
                row[n] = (row[n] + ((row[n - step] if n >= step else 0) + last[n] >> 1)) & 255
        elif mode == 4:
            for n in range(size):
                a, b, c = (row[n - step], last[n], last[n - step]) if n >= step else (0, last[n], 0)
                p = a + b - c
                x, y, z = abs(p - a), abs(p - b), abs(p - c)
                row[n] = (row[n] + (a if x <= y and x <= z else b if y <= z else c)) & 255
        elif mode:
            return b"".join(parts), "its data is damaged"
        parts.append(bytes(row))
        last = bytes(row) if size == wide else bytes(row) + bytes(wide - size)
    return b"".join(parts), ""


# The file -------------------------------------------------------------------------------------------------------------


class File:
    """Objects by their number. An object that is missing or damaged is `None`, as the format says."""

    def __init__(self, data: bytes):
        self.data, self.shift = data, data.find(b"%PDF-", 0, 1024)
        if self.shift < 0:
            raise Malformed("it does not begin like a PDF file")
        self.budget = BUDGET + SHARE * len(data)
        self.places: dict[int, tuple[int, int, int]] = {}  # 0 is free, 1 has a position and a generation, 2 a container and an index
        self.trailer: dict[str, Any] = {}
        self.repaired = False  # whether the list of objects had to be made by searching
        self.lost = 0  # objects that are named and could not be read
        self._known: dict[int, Any] = {}
        self._open: set[int] = set()
        self._boxes: dict[int, tuple[bytes, dict[int, int]]] = {}
        self._weight = 0  # of the values and boxes that are kept
        self._no_end = len(data) + 1  # from here on, no stream ends
        try:
            self._tables()
        except Malformed:
            self.places.clear()
        if not self._usable():
            self.repair()
        if self.trailer.get("Encrypt") is not None:
            raise Malformed("it is encrypted, so only a program with its password can read it")

    def spend(self, amount: int) -> None:
        self.budget -= amount
        if self.budget < 0:
            raise Exhausted("it is built so that reading it would never end")

    # Where the objects stand ----------------------------------------------------------------

    def _usable(self) -> bool:
        if self.trailer.get("Encrypt") is not None:
            return True
        root = self.at(self.trailer, "Root")
        return isinstance(root, dict) and isinstance(self.at(root, "Pages"), dict)

    def _tables(self) -> None:
        """Every list of objects, the newest first. What a newer list says is never changed by an older one."""
        found = re.compile(rb"startxref" + SKIP + rb"(\d{1,15})").match(self.data, max(0, self.data.rfind(b"startxref")))
        if not found:
            raise Malformed("the place of its objects is missing")
        if _ANY.search(self.data, found.end()):
            raise Malformed("an update is not complete")  # The list would only tell what stood there before.
        waiting, seen = [int(found[1])], set()
        while waiting:
            start = waiting.pop(0)
            if start in seen:
                continue
            seen.add(start)
            about, places = self._section(start)
            for key, value in about.items():
                self.trailer.setdefault(key, value)
            hidden = about.get("XRefStm")
            if type(hidden) is int and hidden not in seen:  # Files for old and new programs have two lists. What the old one calls free can stand in the new one.
                seen.add(hidden)
                more = self._section(hidden)[1]
                places = {**more, **{n: p for n, p in places.items() if p[0] or n not in more}}
            for number, place in places.items():
                self.places.setdefault(number, place)
            before = about.get("Prev")
            if type(before) in (int, float) and 0 <= before < len(self.data):
                waiting.append(int(before))

    def _section(self, start: int) -> tuple[dict[str, Any], dict[int, tuple[int, int, int]]]:
        for at in dict.fromkeys((start + self.shift, start)):
            if not 0 <= at < len(self.data):
                continue
            head = re.compile(SKIP + rb"xref(?=" + _BLANK + rb")").match(self.data, at)
            if head:
                return self._classic(head.end())
            if _HEADER.match(self.data, at):
                value = self._object(at)[1]
                if isinstance(value, Stream) and value.about.get("Type") == "XRef":
                    return value.about, self._packed(value)
        raise Malformed("the list of its objects is not where the file says")

    def _classic(self, at: int) -> tuple[dict[str, Any], dict[int, tuple[int, int, int]]]:
        places: dict[int, tuple[int, int, int]] = {}
        start = at
        part = re.compile(SKIP + rb"(\d{1,10})" + _BLANK + rb"++(\d{1,10})(?=" + _BLANK + rb")")
        entry = re.compile(_BLANK + rb"*+(\d{1,20})" + _BLANK + rb"++(\d{1,10})" + _BLANK + rb"++([nf])")
        while head := part.match(self.data, at):
            first, count = int(head[1]), int(head[2])
            at = head.end()
            for number in range(first, first + count):
                line = entry.match(self.data, at)
                if not line:
                    break
                at = line.end()
                places[number] = (1, int(line[1]), int(line[2])) if line[3] == b"n" and int(line[1]) else (0, 0, 0)  # Nothing stands at the very beginning.
        self.spend((at - start) * 50)
        word = re.compile(SKIP + rb"trailer").match(self.data, at)
        if not word:
            raise Malformed("the list of its objects has no end")
        about = parse(self.data, word.end())[0]
        if not isinstance(about, dict):
            raise Malformed("the list of its objects has no end")
        if 0 not in places and places.get(1, (1,))[0] == 0 and len(places) > 1:
            places = {number - 1: place for number, place in places.items()}  # Some programs count from one.
        return about, places

    def _packed(self, stream: Stream) -> dict[int, tuple[int, int, int]]:
        body, _, fault = self.unpack(stream)
        wide, size = stream.about.get("W"), stream.about.get("Size")
        if fault or not isinstance(wide, list) or len(wide) < 3 or any(type(x) is not int or not 0 <= x <= 8 for x in wide) or not sum(wide):
            raise Malformed("the list of its objects is damaged")
        index = stream.about.get("Index")
        if not isinstance(index, list) or any(type(x) is not int or x < 0 for x in index):
            index = [0, size if type(size) is int else 0]
        places, at, step = {}, 0, sum(wide)
        a, b = wide[0], wide[0] + wide[1]
        for first, count in zip(index[::2], index[1::2]):
            for number in range(first, first + min(count, (len(body) - at) // step)):
                row = body[at:at + step]
                at += step
                places[number] = (int.from_bytes(row[:a], "big") if a else 1, int.from_bytes(row[a:b], "big"), int.from_bytes(row[b:b + wide[2]], "big"))
        return places

    def repair(self) -> None:
        """Search for every object. The last one with a number counts, as after an update."""
        if self.repaired:
            return
        self.repaired = True
        self._known.clear()
        self._boxes.clear()
        self.places, self.trailer, roots = {}, {}, []
        at = 0
        while found := _ANY.search(self.data, at):
            at = found.end()
            try:
                if found[3]:
                    value = parse(self.data, at)[0]
                    if isinstance(value, dict):
                        self.trailer.update(value)
                    continue
                number = int(found[1])
                self.places[number] = (1, found.start() - self.shift, int(found[2]))
                self._known.pop(number, None)
                _, value, at = self._object(found.start())
            except Exhausted:
                raise
            except Malformed as error:
                self.spend(max(0, error.position - at) * 200)
                continue
            about = value.about if isinstance(value, Stream) else value if isinstance(value, dict) else {}
            kind = about.get("Type")
            if kind == "Catalog":
                roots.append(Ref(number))
            elif kind == "XRef":
                self.trailer.update({k: v for k, v in about.items() if k in ("Root", "Encrypt", "Info", "ID")})
            elif kind == "ObjStm" and isinstance(value, Stream):
                for inner in self._box(number, value)[1]:
                    self.places[inner] = (2, number, 0)
                    self._known.pop(inner, None)
        if not isinstance(self.at(self.trailer, "Root"), dict):
            roots += [Ref(n) for n, place in self.places.items() if place[0] == 2 and isinstance(value := self.get(Ref(n)), dict) and value.get("Type") == "Catalog"]
            if roots:
                self.trailer["Root"] = roots[-1]

    # Objects --------------------------------------------------------------------------------

    def _object(self, at: int) -> tuple[int, Any, int]:
        head = _HEADER.match(self.data, at)
        if not head:
            raise Malformed("an object is not where the file says", at)
        value, end = parse(self.data, head.end())
        self._keep(end - at)
        if type(value) is Word:
            value = None
        if isinstance(value, dict) and (mark := _STREAM.match(self.data, end)):
            start = mark.end()
            value = Stream(value, self.data, start, self._end(value, start), int(head[1]))
            end = value.end
        return int(head[1]), value, end

    def _end(self, about: dict[str, Any], start: int) -> int:
        size = self.resolve(about.get("Length"))
        if type(size) is int and 0 <= size <= len(self.data) - start and _ENDING.match(self.data, start + size):
            return start + size
        end = -1
        if start < self._no_end:
            end = self.data.find(b"endstream", start)
            self.spend((end if end >= 0 else len(self.data)) - start)
            if end < 0:
                self._no_end = start
        if end < 0:
            return start + size if type(size) is int and 0 <= size <= len(self.data) - start else len(self.data)
        if self.data[end - 2:end] == b"\r\n" and end - 2 >= start:
            return end - 2
        return end - 1 if end > start and self.data[end - 1] in b"\r\n" else end

    def get(self, ref: Ref) -> Any:
        number = ref.number
        if number in self._known:
            return self._known[number]
        place = self.places.get(number, (0, 0, 0))
        if not place[0] or number in self._open or len(self._open) > DEEP // 2:
            return None
        self._open.add(number)
        try:
            value = self._load(number, place)
        except Exhausted:
            raise
        except Malformed:
            value = None
            self.lost += 1
        finally:
            self._open.discard(number)
        self._known[number] = value
        return value

    def _load(self, number: int, place: tuple[int, int, int]) -> Any:
        if place[0] == 1:
            for at in dict.fromkeys((place[1] + self.shift, place[1])):
                head = _HEADER.match(self.data, at) if at < len(self.data) else None
                if head and int(head[1]) == number:
                    return self._object(at)[1]
        elif place[0] == 2:
            box = self.get(Ref(place[1])) if place[1] != number else None
            if isinstance(box, Stream):
                body, starts = self._box(place[1], box)
                if number in starts:
                    value, end = parse(body, starts[number])
                    self._keep(end - starts[number])
                    return None if type(value) is Word else value
        if self.repaired:
            raise Malformed("an object is not where the file says")
        self.repair()
        return self._load(number, self.places[number]) if self.places.get(number, (0,))[0] else None

    def _keep(self, size: int) -> None:
        """Values are kept until they weigh too much. Then each of them is read again when it is needed."""
        self.spend(size * 150 + 50)
        self._weight += size
        if self._weight > HELD:
            self._known.clear()
            self._boxes.clear()
            self._weight = size

    def _box(self, number: int, box: Stream) -> tuple[bytes, dict[int, int]]:
        """The objects that are packed together in one stream, and where each of them begins."""
        if number not in self._boxes:
            body = self.unpack(box)[0]
            first = self.resolve(box.about.get("First"))
            starts: dict[int, int] = {}
            if type(first) is int and 0 <= first <= len(body):
                for pair in islice(_PAIR.finditer(body, 0, first), MANY // 4):
                    starts[int(pair[1])] = first + int(pair[2])
            self._keep(len(body) + 100 * len(starts))
            self._boxes[number] = body, starts
        return self._boxes[number]

    def resolve(self, value: Any) -> Any:
        hops = 0
        while type(value) is Ref:
            hops += 1
            if hops > HOPS:
                return None
            value = self.get(value)
        return value

    def at(self, table: Any, *keys: str) -> Any:
        """The value behind some keys, with every reference followed."""
        value = self.resolve(table)
        for key in keys:
            if isinstance(value, Stream):
                value = value.about
            if not isinstance(value, dict):
                return None
            value = self.resolve(value.get(key))
        return value

    def table(self, value: Any, *keys: str) -> dict[str, Any]:
        found = self.at(value, *keys)
        return found.about if isinstance(found, Stream) else found if isinstance(found, dict) else {}

    def list(self, value: Any, *keys: str) -> list[Any]:
        found = self.at(value, *keys)
        return found if isinstance(found, list) else []

    def numbers(self, value: Any, count: int) -> list[float] | None:
        found = [self.resolve(x) for x in self.list(value)[:count]]
        return found if len(found) == count and all(type(x) in (int, float) for x in found) else None

    def objects(self) -> Iterator[tuple[int, Any]]:
        for number in sorted(self.places):
            yield number, self.get(Ref(number))

    # Data -----------------------------------------------------------------------------------

    def filters(self, about: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
        names, params = (self.at(about, long) if long in about else self.at(about, short) for long, short in (("Filter", "F"), ("DecodeParms", "DP")))
        names = [self.resolve(x) for x in names] if isinstance(names, list) else [names] if names is not None else []
        params = [self.resolve(x) for x in params] if isinstance(params, list) else [params]
        return [(SHORT.get(n, n) if isinstance(n, str) else "", p if isinstance(p, dict) else {}) for n, p in zip(names, params + [None] * len(names))]

    def unpack(self, stream: Stream, limit: int = LARGEST) -> tuple[bytes, list[tuple[str, dict[str, Any]]], str]:
        """The data, the filters that only a program for pictures can take away, and what was wrong."""
        if isinstance(self.resolve(stream.about.get("F")), (bytes, dict)):
            return b"", [], "its data is in another file"
        body, waiting, fault = stream.raw, self.filters(stream.about), ""
        if len(waiting) > 10:
            return b"", [], "it is packed too many times"
        while waiting and waiting[0][0] not in PICTURES:
            kind, params = waiting.pop(0)
            body, wrong = self._filter(kind, params, body, limit)
            self.spend(len(body) * 5)
            fault = fault or wrong
        return body, waiting, fault

    def _filter(self, kind: str, params: dict[str, Any], body: bytes, limit: int) -> tuple[bytes, str]:
        if kind == "Crypt" and self.resolve(params.get("Name")) in (None, "Identity"):
            return body, ""
        steps: dict[str, Callable[[bytes, int], tuple[bytes, str]]] = {"ASCIIHexDecode": _hex, "ASCII85Decode": _base85, "RunLengthDecode": _runs, "FlateDecode": inflate, "LZWDecode": unlzw}
        if kind not in steps:
            return b"", f"it is packed with {kind or 'an unknown filter'}, which is not known"
        self.spend(len(body) * (150 if kind in ("LZWDecode", "RunLengthDecode") else 2))
        if kind not in ("FlateDecode", "LZWDecode"):
            return steps[kind](body, limit)
        values = {key: self.resolve(params.get(key)) for key in ("Predictor", "Colors", "BitsPerComponent", "Columns", "EarlyChange")}
        whole = {key: value for key, value in values.items() if type(value) is int}
        body, fault = unlzw(body, limit, 0 if whole.get("EarlyChange") == 0 else 1) if kind == "LZWDecode" else inflate(body, limit)
        if whole.get("Predictor", 1) > 1:
            self.spend(len(body) * 100)
            body, wrong = unpredict(body, whole["Predictor"], whole.get("Colors", 1), whole.get("BitsPerComponent", 8), whole.get("Columns", 1))
            fault = fault or wrong
        return body, fault
