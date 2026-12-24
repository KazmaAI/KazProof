"""Read hOCR, the usual answer of programs that recognize characters: words with their boxes and how sure the program was."""
from __future__ import annotations

from html.parser import HTMLParser
import re
from statistics import median

from .direction import RIGHT
from .layout import Sheet, Word, compose
from .structured import Malformed
from .text import squash
from .transcript import Box, Scribe, Transcript

VERSION = "1"
TYPE = "text/vnd.hocr+html"
KINDS = {"ocr_page": "page", **dict.fromkeys(("ocr_line", "ocrx_line", "ocr_header", "ocr_footer", "ocr_caption", "ocr_textfloat"), "line"), **dict.fromkeys(("ocrx_word", "ocr_word"), "word"),
         "ocr_separator": "rule", **dict.fromkeys(("ocr_photo", "ocr_image", "ocr_linedrawing"), "picture")}
VOID = ("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr")
DEEPEST = 200
_BOX = re.compile(r"(?:^|;)\s*bbox\s+(-?\d{1,9})\s+(-?\d{1,9})\s+(-?\d{1,9})\s+(-?\d{1,9})\s*(?:;|$)")
_SURE = re.compile(r"(?:^|;)\s*x_wconf\s+(\d{1,3})(?:\.\d+)?\s*(?:;|$)")
_SIZE = re.compile(r"(?:^|;)\s*x_f?size\s+(\d{1,6}(?:\.\d+)?)")
_STANDS = re.compile(r"(?:^|;)\s*baseline\s+(-?\d{1,3}(?:\.\d+)?)\s+(-?\d{1,6}(?:\.\d+)?)")
_TALL = re.compile(r"[A-Zbdfhkl0-9]")
_UPRIGHT = 0.7  # the height of capital letters and digits in most typefaces, as a part of the size
_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')


class _Reader(HTMLParser):
    """Collects the words of each page. A word whose program does not say how sure it was counts as a guess."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.sheets: list[Sheet] = []
        self.open: list[tuple[str, str]] = []  # each element around this place, and what it stands for
        self.page: Box | None = None
        self.words: list[Word] = []
        self.rules: list[Box] = []
        self.pictures: list[Box] = []
        self.line: tuple[Box, float, int, tuple[float, float] | None] | None = None  # box, size of its letters, the number of words before it, and the line on which they stand
        self.lines = 0  # on all pages so far
        self.word: tuple[Box, int] | None = None
        self.said: list[str] = []
        self.bold = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in VOID:
            return
        values = dict(attrs)
        kind = next((KINDS[n] for n in (values.get("class") or "").split() if n in KINDS), "")
        if kind:
            self.enter(kind, _QUOTED.sub('""', values.get("title") or ""))
        self.open.append((tag, kind))
        if len(self.open) > DEEPEST:
            raise Malformed("its elements are nested too deeply")

    def enter(self, kind: str, title: str) -> None:
        found = _BOX.search(title)
        left, top, right, bottom = (int(x) for x in found.groups()) if found else (0, 0, -1, -1)
        if left > right or top > bottom:
            raise Malformed(f"a {kind} has no box")
        if (kind == "page") != (self.page is None):
            raise Malformed("a page stands in another page" if self.page else f"a {kind} stands outside of any page")
        if kind == "page":
            self.page, self.words, self.rules, self.pictures = (left, top, right, bottom), [], [], []
            return
        x, y, *_ = self.page
        box = left - x, top - y, right - x, bottom - y
        if kind == "line":
            size = _SIZE.search(title)
            self.lines += 1
            stands = _STANDS.search(title)
            self.line, self.said = (box, float(size[1]) if size else float(bottom - top), len(self.words), (float(stands[1]), float(stands[2])) if stands else None), []
        elif kind == "word":
            sure = _SURE.search(title)
            self.word, self.said, self.bold = (box, min(100, int(sure[1])) if sure else 0), [], False
        else:
            (self.rules if kind == "rule" else self.pictures).append(box)

    def handle_data(self, data: str) -> None:
        if self.word or self.line:
            self.said.append(data)
            self.bold = self.bold or any(tag in ("strong", "b") for tag, _ in self.open)

    def handle_endtag(self, tag: str) -> None:
        if any(name == tag for name, _ in self.open):
            while self.open:
                name, kind = self.open.pop()
                self.leave(kind)
                if name == tag:
                    break

    @staticmethod
    def measure(words: list[Word], told: float) -> None:
        """The size of the letters. Programs estimate it badly in short lines, but tall letters show it. In Arabic lines the height at which they stand is not known well enough."""
        tall = [] if any(RIGHT.search(w.text) for w in words) else [w.foot - w.box[1] for w in words if w.foot is not None and _TALL.search(w.text)]
        size = median(tall) / _UPRIGHT if tall else 0
        if told / 2 < size < 2 * told:
            for word in words:
                word.size = round(size, 1)

    def leave(self, kind: str) -> None:
        text = squash("".join(self.said)) if kind in ("word", "line") else ""
        if kind == "word" and self.word:
            box, sure = self.word
            if text:
                foot = None
                if self.line and self.line[3]:
                    (left, _, _, bottom), (rise, above) = self.line[0], self.line[3]
                    foot = bottom + above + rise * ((box[0] + box[2]) / 2 - left)
                self.words.append(Word(text, box, self.line[1] if self.line else float(box[3] - box[1]), confidence=sure, bold=self.bold, foot=foot, line=self.lines if self.line else 0))
            self.word, self.said = None, []
        elif kind == "line" and self.line:
            box, size, before, _ = self.line
            if text and len(self.words) == before:  # Some programs only tell whole lines.
                self.words.append(Word(text, box, size, confidence=0, bold=self.bold))
            self.measure(self.words[before:], size)
            self.line, self.said = None, []
        elif kind == "page" and self.page:
            left, top, right, bottom = self.page
            self.sheets.append(Sheet(right - left, bottom - top, tuple(self.words), tuple(self.rules), photos=tuple(self.pictures)))
            self.page = None


def read_sheets(data: bytes) -> list[Sheet]:
    """Every page with its words. The unit is a pixel of the picture."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Malformed("it is no UTF-8 text") from None
    reader = _Reader()
    reader.feed(text)
    reader.close()
    if reader.open and any(kind for _, kind in reader.open):
        raise Malformed("it ends in the middle of a page")
    if not reader.sheets:
        raise Malformed("it holds no page")
    return reader.sheets


def read_hocr(data: bytes) -> Transcript:
    """A file that somebody made with such a program."""
    scribe, sheets = Scribe("hocr", VERSION, unit="page"), read_sheets(data)
    compose(scribe, sheets)
    scribe.leave("page without any recognized text", sum(not s.words for s in sheets))
    return scribe.done(len(sheets))
