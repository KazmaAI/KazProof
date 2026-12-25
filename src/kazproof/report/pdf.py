"""Write a document as PDF: pages that can be printed, searched and copied, with links and an outline. Nothing in it runs or opens an address.

The pages use fonts of the computer that writes them, see `fonts`. The parts of the file have no time and no random number, so the same report and the same fonts give the same pages.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from hashlib import sha256
import zlib

from ..domain.errors import InvalidInput
from .document import Block, Card, Code, Document, Excerpt, Facts, Heading, Items, Link, Mark, Name, Paragraph, Quote, Row, Table, Text, inlines, reading, spoken, texts, visible
from .fonts import Shelf
from .texts import Words
from .typeset import INK, SOFT, TONES, Line, Press, Setter, Span, Style, Used, clean, complex_script

WIDTH, HEIGHT, SIDE, TOP, FOOT = 595.28, 841.89, 42.0, 40.0, 46.0
INNER = WIDTH - 2 * SIDE
RULE, BAND = "0.835 0.855 0.878", "0.961 0.969 0.976"
SCALES = (1.0, 0.95, 0.9, 0.85, 0.82)  # how much smaller a brief report may get to fit on one page
TALL = 14  # lines of a row that is worth dividing


@dataclass
class Strip:
    """Something that stays together on one page. Places are measured from its upper left corner."""

    height: float
    lines: list[tuple[float, float, Line]] = field(default_factory=list)
    boxes: list[tuple[float, float, float, float, str]] = field(default_factory=list)
    gap: float = 0.0  # above it, except at the top of a page
    keep: bool = False  # on one page with the next one
    head: "Strip | None" = None  # what is repeated above it on a new page
    anchors: tuple[str, ...] = ()
    outline: tuple[int, str] | None = None
    bar: str = ""  # the colour at the side of a card
    opens: bool = False  # whether the card begins here


@dataclass
class Page:
    body: list[str] = field(default_factory=list)
    links: list[tuple[float, float, float, float, Link]] = field(default_factory=list)


class Layout:
    """Cuts a document into strips and puts them on pages."""

    def __init__(self, document: Document, setter: Setter, scale: float = 1.0):
        self.document, self.setter, self.scale = document, setter, scale
        self.rtl = document.direction == "rtl"
        self.body = Style("regular", 9.3 * scale)
        self.cell = Style("regular", 8.4 * scale)

    def _paragraph(self, text: Text, style: Style, x: float, width: float, leading: float = 1.42, end: bool = False, first: float = 0.0) -> tuple[list[tuple[float, float, Line]], float]:
        """The lines at their places, and how high they are together."""
        step = style.size * leading
        lines = self.setter.lines(text, style, width)
        return [(x + (width - line.width if self.rtl != end else 0.0), first + n * step + style.size * 1.06, line) for n, line in enumerate(lines)], len(lines) * step

    def _flow(self, text: Text, style: Style, x: float, width: float, **about: object) -> Iterator[Strip]:
        """One strip for each line. The first two and the last two stay together."""
        lines, height = self._paragraph(text, style, x, width)
        step = height / len(lines)
        for n, (at, _, line) in enumerate(lines):
            yield Strip(step, [(at, style.size * 1.06, line)], gap=float(about.get("gap", 0.0)) if n == 0 else 0.0, keep=bool(about.get("keep")) or len(lines) > 1 and n in (0, len(lines) - 2))  # type: ignore[arg-type]

    def strips(self, blocks: Iterable[Block], x: float = 0.0, width: float = INNER) -> Iterator[Strip]:
        s = self.scale
        for block in blocks:
            if isinstance(block, Heading):
                size, gap = {2: (12.6 * s, 13 * s), 3: (10.8 * s, 9 * s)}.get(block.level, (9.8 * s, 7 * s))
                lines, height = self._paragraph(block.text, Style("bold", size), x, width, 1.3)
                strip = Strip(height + 3 * s, lines, gap=gap, keep=True, anchors=(block.anchor,) if block.anchor else (), outline=(block.level, spoken(block.text, self.document.direction)))
                if block.level == 2:
                    strip.boxes.append((x, height + 1 * s, width, 0.6, RULE))
                yield strip
            elif isinstance(block, Paragraph):
                style = Style("regular", (10.2 if block.tone == "lead" else 8.8 if block.tone == "note" else 9.3) * s, SOFT if block.tone == "note" else INK)
                inset = 9.0 if block.tone == "warning" else 0.0
                for strip in self._flow(block.text, style, x + (0 if self.rtl else inset), width - inset, gap=4 * s):
                    if inset:
                        strip.boxes.append((x + (width - 2.4 if self.rtl else 0), 0, 2.4, strip.height, TONES["medium"]))
                    yield strip
            elif isinstance(block, Items):
                for row in block.rows:
                    for n, strip in enumerate(self._flow(row, self.body, x + (0 if self.rtl else 11), width - 11, gap=2.5 * s)):
                        if n == 0:
                            strip.lines += self._paragraph(("•",), self.body, x + (width - 9 if self.rtl else 2), 7)[0]
                        yield strip
            elif isinstance(block, Facts):
                yield from self._table(Table((), tuple(Row(pair) for pair in block.rows), widths=(24, 76)), x, width, facts=True)
            elif isinstance(block, Excerpt):
                yield from self._excerpt(block, x, width)
            elif isinstance(block, Card):
                yield from self._card(block, x, width)
            else:
                yield from self._table(block, x, width)

    def _card(self, card: Card, x: float, width: float) -> Iterator[Strip]:
        inset, color = 10.0, TONES.get(card.tone, SOFT)
        left, room = x + (0 if self.rtl else inset), width - inset
        lines, height = self._paragraph(card.title, Style("bold", 10 * self.scale), left, room, 1.35)
        yield Strip(height + 2, lines, gap=12 * self.scale, keep=True, anchors=(card.anchor,) if card.anchor else (), outline=(3, spoken(card.title, self.document.direction)), bar=color, opens=True)
        for n, block in enumerate(card.blocks):
            for strip in self.strips((block,), left, room):
                yield replace(strip, bar=color, keep=strip.keep or n == 0 and isinstance(block, Paragraph))  # A title and what belongs to it never stand alone at the end of a page.

    def _excerpt(self, block: Excerpt, x: float, width: float) -> Iterator[Strip]:
        style, rtl = Style("mono", 7.8 * self.scale), reading(block.text) == "rtl"
        lines = [line for row in block.text.splitlines() or [""] for line in self.setter.set([Span(clean(row).translate(self.setter.codes), style, code=True)], width - 12, int(rtl))]
        step = style.size * 1.42
        for n, line in enumerate(lines):
            above, below = 3.0 if n == 0 else 0.0, 3.0 if n == len(lines) - 1 else 0.0
            yield Strip(step + above + below, [(x + (width - 6 - line.width if rtl else 6), above + style.size * 1.06, line)], [(x, 0, width, step + above + below, BAND)], gap=4 * self.scale if n == 0 else 0.0, keep=len(lines) > 1 and n in (0, len(lines) - 2))

    def _columns(self, table: Table, width: float, pad: float, size: int, facts: bool) -> list[float]:
        """The shares of the table, except that no column is too narrow for its longest word if others have room to spare."""
        shares = table.widths or (1,) * size
        wide = [width * w / sum(shares) for w in shares]
        if facts:
            return wide
        bold = replace(self.cell, face="bold")
        needs = [min(width * 0.3, 2 * pad + 0.5 + max([self.setter.widest(table.columns[n], bold), *(self.setter.widest(r.cells[n], self.cell) for r in table.rows)])) for n in range(size)]
        lacking = sum(max(0.0, need - has) for need, has in zip(needs, wide))
        spare = sum(max(0.0, has - need) for need, has in zip(needs, wide))
        if not lacking:
            return wide
        part = min(1.0, lacking / spare) if spare else 0.0
        given = part * spare / lacking
        return [has - (has - need) * part if has > need else has + (need - has) * given for need, has in zip(needs, wide)]

    def _table(self, table: Table, x: float, width: float, facts: bool = False) -> Iterator[Strip]:
        size = len(table.columns) or 2
        pad, above = 0.0 if facts else 3.5, 1.5 * self.scale if facts else 2.6 * self.scale
        wide = self._columns(table, width, pad, size, facts)
        starts = [x + sum(wide[:n]) for n in range(size)]
        if self.rtl:
            starts = [x + width - sum(wide[:n + 1]) for n in range(size)]
        step = (self.body if facts else self.cell).size * 1.4

        def cells(row: Sequence[Text], style: Style) -> list[list[Line]]:
            return [self.setter.lines(c, replace(style, color=SOFT) if facts and n == 0 else style, wide[n] - 2 * pad - (6 if facts and n == 0 else 0)) for n, c in enumerate(row)]

        def strip(found: list[list[Line]], start: int, stop: int, style: Style, last: bool) -> Strip:
            made = Strip(2 * above * (0.5 * (start == 0) + 0.5 * last) + max(min(len(c), stop) - start for c in found) * step)
            top = above if start == 0 else 0.0
            for n, column in enumerate(found):
                for at, line in enumerate(column[start:stop]):
                    end = self.rtl != (n in table.numbers)
                    room = wide[n] - 2 * pad
                    made.lines.append((starts[n] + pad + (room - line.width if end else 0.0), top + at * step + style.size * 1.06, line))
            return made
        head = None
        if table.columns:
            style = replace(self.cell, face="bold")
            found = cells(table.columns, style)
            head = strip(found, 0, max(map(len, found)), style, True)
            head.boxes.append((x, 0, width, head.height, BAND))
            yield replace(head, gap=5 * self.scale, keep=True)
        for number, row in enumerate(table.rows):
            total = table.totals and number == len(table.rows) - 1
            style = replace(self.body if facts else self.cell, face="bold" if total else "regular")
            found = cells(row.cells, style)
            tall = max(map(len, found))
            pieces = [(0, tall)] if tall <= TALL else [(n, min(n + TALL // 2, tall)) for n in range(0, tall, TALL // 2)]
            for start, stop in pieces:
                made = strip(found, start, stop, style, stop == tall)
                made.head, made.anchors = head, row.anchors if start == 0 else ()
                made.gap = 4 * self.scale if facts and number == 0 and start == 0 else 0.0
                if not facts and stop == tall:
                    made.boxes.append((x, made.height - 0.5, width, 0.5, RULE))
                if total and start == 0:
                    made.boxes.append((x, 0, width, 0.8, SOFT))
                yield made

    def pages(self) -> tuple[list[Page], dict[str, tuple[int, float]], list[tuple[int, str, int, float]]]:
        """The pages, where each anchor stands, and the outline with its places."""
        title, height = self._paragraph((Name(self.document.title),), Style("bold", 16.5 * self.scale), 0, INNER, 1.25)
        waiting = [Strip(height + 4, title, keep=True), *self.strips(self.document.blocks)]
        pages, places, outline = [Page()], {}, []
        bottom = HEIGHT - FOOT
        y = TOP

        def put(item: Strip) -> None:
            nonlocal y
            gap = item.gap if y > TOP else 0.0
            if item.bar:
                over = 0.0 if item.opens else gap
                self._box(pages[-1], (INNER - 3 if self.rtl else 0, -over, 3, item.height + over, item.bar), y + gap)
            y += gap
            for box in item.boxes:
                self._box(pages[-1], box, y)
            for x, at, line in item.lines:
                self._line(pages[-1], x, y + at, line)
            for anchor in item.anchors:
                places.setdefault(anchor, (len(pages) - 1, y))
            if item.outline:
                outline.append((*item.outline, len(pages) - 1, y))
            y += item.height
        n = 0
        while n < len(waiting):
            stop = n
            while waiting[stop].keep and stop + 1 < len(waiting):
                stop += 1
            group = waiting[n:stop + 1]
            need = sum(x.height for x in group) + sum(x.gap for x in group) - (group[0].gap if y == TOP else 0)
            if y > TOP and y + need > bottom and need <= bottom - TOP:
                pages.append(Page())
                y = TOP
            for item in group:
                if y > TOP and y + item.gap + item.height > bottom + 0.01:
                    pages.append(Page())
                    y = TOP
                if y == TOP and item.head is not None:
                    put(replace(item.head, bar=item.bar))
                put(item)
            n = stop + 1
        for number, page in enumerate(pages, 1):
            self._footer(page, number, len(pages))
        return pages, places, outline

    def _footer(self, page: Page, number: int, count: int) -> None:
        style = Style("regular", 7.5, SOFT)
        self._box(page, (0, 0, INNER, 0.5, RULE), HEIGHT - FOOT + 12)
        for words, room, end in ((Name(self.document.title), INNER - 80, self.rtl), (f"{number} / {count}", 80, not self.rtl)):
            line = self.setter.lines((words,), style, room)[0]
            self._line(page, INNER - line.width if end else 0.0, HEIGHT - FOOT + 24, line)

    @staticmethod
    def _box(page: Page, box: tuple[float, float, float, float, str], y: float) -> None:
        x, top, width, height, color = box
        page.body.append(f"{color} rg {SIDE + x:.2f} {HEIGHT - y - top - height:.2f} {width:.2f} {height:.2f} re f")

    @staticmethod
    def _line(page: Page, x: float, y: float, line: Line) -> None:
        for run in line.runs:
            page.body.append(f"BT {run.color} rg /F{run.font} {run.size:.3f} Tf {SIDE + x + run.x:.2f} {HEIGHT - y + run.rise:.2f} Td <{run.codes}> Tj ET")
        for start, stop, link in line.links:
            page.links.append((SIDE + x + start, HEIGHT - y - 2, SIDE + x + stop, HEIGHT - y + 8, link))


# The file -------------------------------------------------------------------------------------------------------------


def _string(text: str) -> str:
    """A text outside of the pages, such as a title. In hex, so that no sign of it can end the string."""
    return f"<{(chr(0xFEFF) + text).encode('utf-16-be', 'replace').hex().upper()}>"


class File:
    """Numbered objects, and where each of them begins."""

    def __init__(self) -> None:
        self.objects: list[bytes] = []

    def reserve(self) -> int:
        self.objects.append(b"")
        return len(self.objects)

    def add(self, body: str, number: int | None = None) -> int:
        number = number or self.reserve()
        self.objects[number - 1] = body.encode("latin-1")
        return number

    def stream(self, data: bytes, about: str = "") -> int:
        packed = zlib.compress(data, 9)
        number = self.reserve()
        self.objects[number - 1] = f"<</Filter/FlateDecode/Length {len(packed)}{about}>>\nstream\n".encode("latin-1") + packed + b"\nendstream"
        return number

    def write(self, root: int, info: int) -> bytes:
        out, places = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"), []
        for number, body in enumerate(self.objects, 1):
            places.append(len(out))
            out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
        start, ident = len(out), sha256(bytes(out)).hexdigest()[:32]
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(places) + 1) + b"".join(b"%010d 00000 n \n" % x for x in places)
        out += f"trailer\n<</Size {len(places) + 1}/Root {root} 0 R/Info {info} 0 R/ID[<{ident}><{ident}>]>>\nstartxref\n{start}\n%%EOF\n".encode("latin-1")
        return bytes(out)


def _font(file: File, used: Used) -> int:
    """The font with the glyphs in use. A code of a page means a glyph and the letters that it was set for."""
    font, scale = used.font, 1000 / used.font.units
    data, numbers = font.subset(g for g, _ in used.known)
    name = "".join(chr(65 + int(x, 16)) for x in sha256(data).hexdigest()[:6]) + f"+{font.name}"
    content = file.stream(data, f"/Length1 {len(data)}")
    box = " ".join(f"{x * scale:.0f}" for x in font.box)
    about = file.add(f"<</Type/FontDescriptor/FontName/{name}/Flags 4/FontBBox[{box}]/ItalicAngle 0/Ascent {font.ascent * scale:.0f}/Descent {font.descent * scale:.0f}/CapHeight {font.ascent * scale * 0.75:.0f}/StemV 80/FontFile2 {content} 0 R>>")
    glyphs = bytearray(2)
    for glyph, _ in used.known:
        glyphs += numbers[glyph].to_bytes(2, "big")
    places = file.stream(bytes(glyphs))
    widths = " ".join(f"{font.widths[g] * scale:.2f}" for g, _ in used.known)
    inner = file.add(f"<</Type/Font/Subtype/CIDFontType2/BaseFont/{name}/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/FontDescriptor {about} 0 R/DW 0/W[1[{widths}]]/CIDToGIDMap {places} 0 R>>")
    pairs = [f"<{n:04X}> <{text.encode('utf-16-be').hex().upper()}>" for (_, text), n in used.known.items()]
    blocks = "".join(f"{len(part)} beginbfchar\n{chr(10).join(part)}\nendbfchar\n" for part in (pairs[n:n + 100] for n in range(0, len(pairs), 100)))
    letters = file.stream(("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo <</Registry (Adobe) /Ordering (UCS) /Supplement 0>> def\n/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
                           f"1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n{blocks}endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n").encode("ascii"))
    return file.add(f"<</Type/Font/Subtype/Type0/BaseFont/{name}/Encoding/Identity-H/DescendantFonts[{inner} 0 R]/ToUnicode {letters} 0 R>>")


def _outline(file: File, entries: Sequence[tuple[int, str, int, float]], pages: Sequence[int]) -> int | None:
    """Sections, and under each the cards that it holds."""
    tops: list[tuple[tuple[int, str, int, float], list[tuple[int, str, int, float]]]] = []
    for entry in entries:
        if entry[0] == 2 or not tops:
            tops.append((entry, []))
        else:
            tops[-1][1].append(entry)
    if not tops:
        return None
    root = file.reserve()

    def chain(items: Sequence[tuple[int, str, int, float]], parent: int, inner: Sequence[Sequence[tuple[int, str, int, float]]]) -> tuple[int, int]:
        numbers = [file.reserve() for _ in items]
        for n, (_, title, page, y) in enumerate(items):
            more = ""
            if n < len(inner) and inner[n]:
                first, last = chain(inner[n], numbers[n], ())
                more = f"/First {first} 0 R/Last {last} 0 R/Count -{len(inner[n])}"
            around = (f"/Prev {numbers[n - 1]} 0 R" if n else "") + (f"/Next {numbers[n + 1]} 0 R" if n + 1 < len(items) else "")
            file.add(f"<</Title {_string(title)}/Parent {parent} 0 R{around}{more}/Dest[{pages[page]} 0 R/XYZ null {HEIGHT - y + 4:.2f} null]>>", numbers[n])
        return numbers[0], numbers[-1]
    first, last = chain([x for x, _ in tops], root, [x for _, x in tops])
    return file.add(f"<</Type/Outlines/First {first} 0 R/Last {last} 0 R/Count {len(tops)}>>", root)


def _missing(document: Document, press: Press, words: Words) -> tuple[Document, dict[int, str]]:
    """Signs that no font has get a code instead, and the first page says so. The words of the report itself must all be there."""
    parts = [x for text in (x for b in document.blocks for x in texts(b)) for x in inlines(text)]
    own = {sign for x in parts for sign in (x if isinstance(x, str) else x.text if isinstance(x, Mark) else "")}
    foreign = {sign for x in parts if isinstance(x, (Quote, Name, Code)) for sign in clean(x.text)} | {sign for b in _excerpts(document.blocks) for sign in clean(b.text)} | set(clean(document.title))
    if lost := press.lacking(sorted(own | set("[U+0123456789ABCDEF]"))):
        raise InvalidInput(f"no font was found that can write this report in {words.english}, it lacks {len(lost)} signs such as U+{ord(min(lost)):04X}. Name a TrueType font with --font")
    lost = press.lacking(sorted(foreign - own))
    notes = []
    if lost:
        first = min(lost)
        count = words("sign", count=1) if len(lost) == 1 else words("signs", count=len(lost))
        notes.append(Paragraph(words("no font", signs=count, example=Code(f"[U+{ord(first):04X}]")), "note"))
    if any(complex_script(x) for x in foreign - lost):
        notes.append(Paragraph(words("unjoined"), "note"))
    return replace(document, blocks=(*notes, *document.blocks)), {ord(x): f"[U+{ord(x):04X}]" for x in lost}


def _excerpts(blocks: Iterable[Block]) -> Iterator[Excerpt]:
    for block in blocks:
        if isinstance(block, Excerpt):
            yield block
        elif isinstance(block, Card):
            yield from _excerpts(block.blocks)


def write(document: Document, *, words: Words, shelf: Shelf, moment: str, detailed: str = "") -> bytes:
    """`detailed` is the file that holds the anchors, if this one is the brief report."""
    press = Press(shelf)
    document, codes = _missing(document, press, words)
    setter = Setter(press, document.direction, codes)
    for scale in SCALES if document.brief else SCALES[:1]:
        pages, places, outline = Layout(document, setter, scale).pages()
        if len(pages) == 1:
            break
    file = File()
    root, tree, info = file.reserve(), file.reserve(), file.reserve()
    fonts = "".join(f"/F{n} {_font(file, used)} 0 R" for n, used in enumerate(press.used))
    resources = file.add(f"<</Font<<{fonts}>>>>")
    numbers = [file.reserve() for _ in pages]
    for number, page in zip(numbers, pages):
        links = []
        for x0, y0, x1, y1, link in page.links:
            goal = _string(link.anchor)
            if link.detailed and detailed:
                goal = f"/A<</S/GoToR/F<</Type/Filespec/F({detailed})/UF({detailed})>>/D{goal}>>"
            elif link.anchor in places:
                goal = f"/Dest{goal}"
            else:
                continue
            links.append(f"<</Type/Annot/Subtype/Link/Rect[{x0:.2f} {y0:.2f} {x1:.2f} {y1:.2f}]/Border[0 0 0]{goal}>>")
        notes = f"/Annots[{''.join(links)}]" if links else ""
        content = file.stream("\n".join(page.body).encode("ascii"))
        file.add(f"<</Type/Page/Parent {tree} 0 R/MediaBox[0 0 {WIDTH} {HEIGHT}]/Resources {resources} 0 R/Contents {content} 0 R{notes}>>", number)
    file.add(f"<</Type/Pages/Count {len(pages)}/Kids[{' '.join(f'{n} 0 R' for n in numbers)}]>>", tree)
    names = " ".join(f"{_string(a)}[{numbers[page]} 0 R/XYZ null {HEIGHT - y + 4:.2f} null]" for a, (page, y) in sorted(places.items(), key=lambda x: x[0].encode("utf-16-be")))
    sections = _outline(file, outline, numbers) if not document.brief else None
    file.add(f"<</Type/Catalog/Pages {tree} 0 R/Lang({document.language})/ViewerPreferences<</DisplayDocTitle true/Direction/{'R2L' if document.direction == 'rtl' else 'L2R'}>>/Names<</Dests<</Names[{names}]>>>>"
             f"{f'/Outlines {sections} 0 R/PageMode/UseOutlines' if sections else ''}>>", root)
    when = "".join(x for x in moment if x.isdigit())[:14]
    file.add(f"<</Title {_string(visible(document.title))}/Producer(KazProof)/CreationDate(D:{when}Z)>>", info)
    return file.write(root, info)
