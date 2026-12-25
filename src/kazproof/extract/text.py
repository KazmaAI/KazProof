"""Decoded content with exact positions. Lines end at LF, CRLF or CR, as in common editors."""
from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterator
import re
import unicodedata

from ..domain.errors import InvalidInput
from ..domain.records import Locator
from ..domain.wire import digest_bytes

_BREAK = re.compile(r"\r\n|\r|\n")
_SPACE = re.compile(r"\s+")
# Invisible direction and joining marks never change what a sentence states.
_MARKS = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff\u200b"))
_MARK = re.compile("[" + "".join(map(chr, _MARKS)) + "]")


class Undecodable(InvalidInput):
    """The bytes are not text in a supported encoding."""


def squash(text: str) -> str:
    """Collapse white space for comparison. Letters, digits and punctuation stay as written."""
    return _SPACE.sub(" ", text.translate(_MARKS)).strip()


def fold(text: str) -> str:
    """Case and compatibility folding for retrieval only, never for a verdict."""
    return squash(unicodedata.normalize("NFKC", text)).casefold()


class Text:
    def __init__(self, data: bytes):
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            self.encoding, self.offset = "utf-16-le" if data[:1] == b"\xff" else "utf-16-be", 2
        else:
            self.encoding, self.offset = "utf-8", 3 if data.startswith(b"\xef\xbb\xbf") else 0
        try:
            self.text = data[self.offset:].decode(self.encoding)
        except UnicodeDecodeError as error:
            raise Undecodable(f"not valid {self.encoding} at byte {self.offset + error.start}") from None
        self.starts = [0]
        self.ends = []
        for found in _BREAK.finditer(self.text):
            self.ends.append(found.start())
            self.starts.append(found.end())
        if self.starts[-1] == len(self.text) and len(self.starts) > 1:
            self.starts.pop()  # A final line break ends the last line and does not start another.
        else:
            self.ends.append(len(self.text))
        self._bytes: list[int] | None = None

    @property
    def line_count(self) -> int:
        return len(self.starts)

    def line(self, number: int) -> str:
        return self.text[self.starts[number - 1]:self.ends[number - 1]]

    def lines(self, start: int, end: int) -> str:
        """Text of an inclusive line range with normalized line ends."""
        return "\n".join(self.line(n) for n in range(start, end + 1))

    def line_of(self, position: int) -> int:
        return bisect_right(self.starts, position)

    def byte_of(self, position: int) -> int:
        if self._bytes is None:
            total, table = self.offset, []
            for index, start in enumerate(self.starts):
                table.append(total)
                stop = self.starts[index + 1] if index + 1 < len(self.starts) else len(self.text)
                total += len(self.text[start:stop].encode(self.encoding))
            self._bytes = table
        line = self.line_of(position)
        return self._bytes[line - 1] + len(self.text[self.starts[line - 1]:position].encode(self.encoding))

    def position_of(self, byte: int) -> int:
        """The character at a byte of the file."""
        self.byte_of(0)
        line = bisect_right(self._bytes, max(byte, self.offset)) - 1
        stop = self.starts[line + 1] if line + 1 < len(self.starts) else len(self.text)
        whole = self.text[self.starts[line]:stop].encode(self.encoding)
        return self.starts[line] + len(whole[:max(byte, self.offset) - self._bytes[line]].decode(self.encoding))

    def locate(self, start: int, end: int, **extra) -> Locator:
        """Locator for a character range. The end is exclusive in bytes and inclusive in lines."""
        return Locator(start_line=self.line_of(start), end_line=self.line_of(max(start, end - 1)),
                       start_byte=self.byte_of(start), end_byte=self.byte_of(end), **extra)

    def find(self, quote: str) -> Iterator[tuple[int, int]]:
        return find(self.text, quote)


def find(text: str, quote: str) -> Iterator[tuple[int, int]]:
    """Exact wording with flexible white space and invisible marks. Matches never overlap."""
    words = squash(quote).split(" ")
    if not words[0]:
        return
    if _MARK.search(text):
        marks = f"{_MARK.pattern}*"
        gap = rf"(?:{marks}\s+)+{marks}"
        pattern = gap.join(marks.join(map(re.escape, word)) if len(quote) < 400 else re.escape(word) for word in words)
    else:
        pattern = r"\s+".join(map(re.escape, words))
    for found in re.finditer(pattern, text):
        yield found.span()


def text_digest(text: str) -> str:
    return digest_bytes(squash(text).encode("utf-8"))


def blanked(text: str, code: str, filler: str) -> str:
    """The text without a name that stands in it. The value `a` is no part of `default`, but the name in `files` may have been marked as `file`."""
    if not code:
        return text
    bound = lambda at: 0 <= at < len(text) and text[at].isascii() and (text[at].isalnum() or text[at] == "_")  # noqa: E731
    parts, done = [], 0  # A pattern for every name of a long page would take most of the time of its comparison.
    at = text.find(code)
    while at >= 0:
        if bound(at - 1) or bound(at + len(code)):
            at = text.find(code, at + 1)
            continue
        parts += [text[done:at], filler]
        done = at + len(code)
        at = text.find(code, done)
    return "".join([*parts, text[done:]]) if parts else text.replace(code, filler)


def spots(text: str, code: str) -> Iterator[tuple[int, int]]:
    """Every place of a name, one behind the other."""
    at = text.find(code) if code else -1
    while at >= 0:
        yield at, at + len(code)
        at = text.find(code, at + len(code))
