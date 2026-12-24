"""Word files as text with places. What the program computes, such as headings and the numbers of lists, is computed here in the same way."""
from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
import re

from .drawing import ADORNING, COMPLEX, PLAIN, STRUCK, UNSEEN, adorning, alternative, diagram, formula, unseen
from .numbering import Mark, Numbering
from .office import Nest, Node, Package, Relation, chosen, fixed, moved, on, said, signs, whole
from .structured import Malformed
from .transcript import Cell, Piece, Place, Scribe, Transcript

VERSION = "1"
GRID = 5_000_000  # places in all tables together, filled or not
LONG_CHAIN = 100  # styles that build on each other

HIDDEN = "hidden texts"
INSERTED, DELETED = "tracked insertions that were read as text", "tracked deletions"
_HEADING = re.compile(r"(?:heading|\u00fcberschrift|titre|t\u00edtulo|titolo|kop|rubrik|overskrift|otsikko|nag\u0142\u00f3wek|\u0437\u0430\u0433\u043e\u043b\u043e\u0432\u043e\u043a|ba\u015fl\u0131k|(?:\u0627\u0644)?\u0639\u0646\u0648\u0627\u0646) ?([1-9])", re.I)
_TITLES = {"title", "titel", "titre", "t\u00edtulo", "titolo", "\u0627\u0644\u0639\u0646\u0648\u0627\u0646"}
_CODES = re.compile(r"\b(?:code|source text|verbatim|preformatted|programlisting|listing|quelltext)\b", re.I)
_LISTED = re.compile(r"(?:toc|index|table of (?:figures|authorities)|contents) ?\d*(?: heading)?", re.I)
_PICTURED = re.compile(r"\s*(?:figure|fig\b|image|picture|illustration|chart|photo|diagram|abbildung|abb\b|(?:\u0627\u0644)?(?:\u0634\u0643\u0644|\u0635\u0648\u0631\u0629|\u0631\u0633\u0645))", re.I)
_LISTS = ("TOC", "TOA", "INDEX")  # fields that build a list of what stands elsewhere in the document
_DATES = ("DATE", "TIME")  # A program fills them in anew each time.
_SILENT = frozenset("XE TC TA RD SET ASK ADVANCE PRIVATE PRINT NEXT NEXTIF SKIPIF BOOKMARK COMMENTS".split())  # fields that never show anything
_THROUGH = frozenset("w:hyperlink w:smartTag w:customXml w:dir w:bdo w:sdtContent w:ins w:moveTo".split())
_GONE = frozenset("w:del w:moveFrom".split())
_QUIET = frozenset("""w:pPr w:rPr w:tblPr w:tblGrid w:tblPrEx w:trPr w:tcPr w:sectPr w:sdtPr w:sdtEndPr w:smartTagPr w:customXmlPr w:bookmarkStart w:bookmarkEnd w:proofErr w:permStart w:permEnd w:commentRangeStart w:commentRangeEnd
    w:moveFromRangeStart w:moveFromRangeEnd w:moveToRangeStart w:moveToRangeEnd w:customXmlInsRangeStart w:customXmlInsRangeEnd w:customXmlDelRangeStart w:customXmlDelRangeEnd w:customXmlMoveFromRangeStart w:customXmlMoveFromRangeEnd
    w:customXmlMoveToRangeStart w:customXmlMoveToRangeEnd w:commentReference w:annotationRef w:footnoteRef w:endnoteRef w:separator w:continuationSeparator w:lastRenderedPageBreak w:softHyphen w:delText w:delInstrText""".split())
_SPACE = {"w:tab": "\t", "w:ptab": "\t", "w:br": "\n", "w:cr": "\n", "w:noBreakHyphen": "-"}


@dataclass
class _Style:
    ident: str
    name: str
    based: str
    look: Node | None
    about: Node | None


@dataclass(frozen=True)
class _Look:
    hidden: bool = False
    struck: bool = False
    bold: bool = False
    font: str = ""
    complex: str = ""  # the font for Arabic and its neighbours
    raised: str = ""
    code: bool = False


@dataclass
class _Field:
    words: list[str] = field(default_factory=list)  # its instruction
    form: Node | None = None
    result: bool = False  # whether its result follows
    shown: bool = False  # whether that result is text of the document

    @property
    def kind(self) -> str:
        return ("".join(self.words).split(None, 1) or [""])[0].upper()


@dataclass
class _Story:
    """The fields that are open in one text. They can reach over many paragraphs."""

    loose: set[int]
    fields: list[_Field] = field(default_factory=list)
    muted: int = 0  # open fields whose text is not shown
    lists: int = 0  # open fields that build a list of headings or words
    carried: list[Piece] = field(default_factory=list)  # what belongs to the paragraph that follows

    def open(self) -> bool:
        """The result of the last field begins."""
        last = self.fields[-1]
        kind = last.kind
        last.result, last.shown = True, kind not in _DATES
        self.muted -= last.shown
        self.lists += kind in _LISTS
        return last.shown

    def begin(self, field: _Field) -> None:
        self.fields.append(field)
        self.muted += 1

    def end(self) -> _Field:
        last = self.fields.pop()
        self.muted -= not last.shown
        self.lists -= last.result and last.kind in _LISTS
        return last


@dataclass
class _Line:
    form: str
    pieces: list[Piece]
    mark: Mark | None = None
    level: int = 0
    area: str | None = None
    bold: bool = False
    aside: bool = False  # from a text box
    pictured: bool = False  # a caption that names something else than a table


@dataclass
class _Table:
    rows: list[list[Cell | None]]
    headers: int


@dataclass
class _Gap:
    reason: str
    detail: str
    place: Place


class _Picture:
    """Marks where a picture stands, because the words below it belong to it and not to the next table."""


_Event = _Line | _Table | _Gap | _Picture


@dataclass
class _Talk:
    """What was read of one paragraph so far."""

    place: Place
    path: str
    style: str
    pieces: list[Piece] = field(default_factory=list)
    after: list[_Event] = field(default_factory=list)
    notes: list[tuple[str, str]] = field(default_factory=list)
    listed: bool = False
    plain: bool = False  # some of its text is not code
    light: bool = False  # some of its text is not bold


def read_word(data: bytes) -> Transcript:
    return _Word(data).read()


class _Word:
    def __init__(self, data: bytes):
        self.package = Package(data)
        self.part = self.main = self.package.main("Word")
        self.links = self.package.relations(self.main)
        self.scribe = Scribe("word", VERSION)
        self.leave = self.scribe.leave
        self.out: list[_Event] = []
        self.story = _Story(set())
        self.listing = self.pictures = self.grid = 0
        self.missing = False
        self.told: set[tuple[str, str]] = set()
        self.telling = ""  # which text is read now: the document itself, its notes or its text boxes
        self.usual = _Look()  # of plain text
        self.styles: dict[str, _Style] = {}
        self.normal = ""
        self.defaults: Node | None = None
        self.bases: dict[tuple[str, str], _Look] = {}
        self._read_styles()
        root = self._other("numbering", "w:numbering", "the numbers of lists")
        self.numbering = Numbering(root, self.lists)
        self.notes: dict[tuple[str, str], tuple[str, Node, str]] = {}
        for kind in ("footnote", "endnote"):
            if (found := self._other(f"{kind}s", f"w:{kind}s", f"{kind}s")) is not None:
                part = self._target(f"{kind}s")
                self.notes.update({(kind, x.attrs.get("w:id", "")): (part, x, f"/{kind}s/{x.step}") for x in found.all(f"w:{kind}") if x.attrs.get("w:type", "normal") == "normal"})

    def problem(self, reason: str, detail: str, place: Place = Place()) -> None:
        self.out.append(_Gap(reason, detail, place))

    # Other parts ----------------------------------------------------------------------------

    def _target(self, kind: str) -> str:
        return next((x.target for x in self.links.values() if x.kind == kind and not x.outside), "")

    def _other(self, kind: str, root: str, what: str) -> Node | None:
        """A part that adds something to the document. Without it the rest can still be read."""
        name = self._target(kind)
        if not name:
            return None
        try:
            return self.package.tree(name, root)
        except Malformed as error:
            self.problem("malformed", f"{what} cannot be read, {error}", Place(name))
            return None

    def _read_styles(self) -> None:
        self.lists: dict[str, str] = {}
        root = self._other("styles", "w:styles", "the styles, which say what is a heading,")
        if root is None:
            return
        self.defaults = root.first("w:docDefaults", "w:rPrDefault", "w:rPr")
        for node in root.all("w:style"):
            kind, ident = node.attrs.get("w:type", "paragraph"), node.attrs.get("w:styleId", "")
            value = lambda name: x.attrs.get("w:val", "") if (x := node.first(name)) is not None else ""  # noqa: B023, E731
            if kind == "numbering":
                if (num := node.first("w:pPr", "w:numPr", "w:numId")) is not None:
                    self.lists[ident] = num.attrs.get("w:val", "")
            elif kind in ("paragraph", "character"):
                self.styles[f"{kind[0]}:{ident}"] = _Style(ident, value("w:name"), value("w:basedOn"), node.first("w:rPr"), node.first("w:pPr"))
                if kind == "paragraph" and on(node.attrs.get("w:default")) and not self.normal:
                    self.normal = ident
        self.usual = self._base("", "")

    def chain(self, ident: str, kind: str = "p") -> Iterator[_Style]:
        """A style and those that it builds on, the nearest first."""
        seen: set[str] = set()
        while ident not in seen and len(seen) < LONG_CHAIN and (style := self.styles.get(f"{kind}:{ident}")) is not None:
            seen.add(ident)
            yield style
            ident = style.based

    # Looks ----------------------------------------------------------------------------------

    def _base(self, style: str, letters: str) -> _Look:
        """How the styles of a paragraph and of some of its letters look together."""
        found = self.bases.get((style, letters))
        if found is None:
            of, own = [x.look for x in self.chain(style or self.normal) if x.look is not None], [x.look for x in self.chain(letters, "c") if x.look is not None]
            base = [self.defaults] if self.defaults is not None else []

            def toggled(*names: str) -> bool:
                """A style of letters that is hidden inside a paragraph that is hidden is visible again, that is how Word reads two of them."""
                says = lambda looks: next((on(x.attrs.get("w:val"), True) for look in looks for name in names if (x := look.first(name)) is not None), False)  # noqa: E731
                return says(of) != says(own) or says(base)
            layers = [*own, *of, *base]
            raised = next((x.attrs.get("w:val", "") for look in layers if (x := look.first("w:vertAlign")) is not None), "")
            coded = any(_CODES.search(x.name) for x in self.chain(letters, "c"))
            found = self.bases[style, letters] = _Look(toggled("w:vanish"), toggled("w:strike", "w:dstrike"), toggled("w:b"), _font(layers, "ascii") or "", _font(layers, "cs") or "", raised, coded)
        return found

    def look(self, props: Node | None, style: str) -> _Look:
        if props is None:
            return self._base(style, "")
        direct = {x.tag: x for x in props.nodes}
        base = self._base(style, direct["w:rStyle"].attrs.get("w:val", "") if "w:rStyle" in direct else "")
        toggle = lambda name, usual: on(direct[name].attrs.get("w:val"), True) if name in direct else usual  # noqa: E731
        struck = toggle("w:strike", base.struck) or toggle("w:dstrike", False)
        font, other = (_font([props], x) for x in ("ascii", "cs"))
        whole_run = "w:rtl" in direct and on(direct["w:rtl"].attrs.get("w:val"), True) or "w:cs" in direct and on(direct["w:cs"].attrs.get("w:val"), True)
        font, other = base.font if font is None else font, base.complex if other is None else other
        raised = direct["w:vertAlign"].attrs.get("w:val", "") if "w:vertAlign" in direct else base.raised
        if not raised and "w:position" in direct and "w:sz" in direct:  # LibreOffice writes small letters above or below the line in this way.
            height = whole(direct["w:position"].attrs.get("w:val"), 0, -3168, 3168)
            raised = "superscript" if height > 0 else "subscript" if height else ""
        return _Look(toggle("w:vanish", base.hidden), struck, toggle("w:b", base.bold), other if whole_run else font, other, raised, base.code)

    def coded(self, look: _Look, text: str) -> bool:
        """Whether letters look like code. A document that is written in such a font as a whole says nothing with it."""
        if look.code:
            return True
        font, usual = (look.complex, self.usual.complex) if COMPLEX.search(text) else (look.font, self.usual.font)
        return fixed(font) and not fixed(usual)

    # Paragraphs -----------------------------------------------------------------------------

    def place(self, path: str) -> Place:
        return Place(f"{self.part} {path}")

    def paragraph(self, node: Node, path: str, kind: str) -> None:
        about = node.first("w:pPr")
        named = about.first("w:pStyle") if about is not None else None
        style = named.attrs.get("w:val", "") if named is not None else self.normal
        place = self.place(path)
        if named is not None and f"p:{style}" not in self.styles and not self.missing:
            self.missing = True
            self.problem("malformed", "a paragraph names a style that the file does not define", place)
        ending = about.first("w:rPr") if about is not None else None
        gone = ending is not None and (ending.first("w:del") is not None or ending.first("w:moveFrom") is not None)
        if ending is not None and (ending.first("w:ins") is not None or ending.first("w:moveTo") is not None):
            self.leave(INSERTED)
        if gone:
            self.leave(DELETED)
        talk = _Talk(place, path, style)
        self.inline(node, path, talk)
        shown = said(talk.pieces)
        dropped = about is not None and (x := about.first("w:framePr")) is not None and x.attrs.get("w:dropCap", "none") != "none"
        if gone or dropped and shown:  # Its text goes on in the next paragraph.
            self.story.carried += talk.pieces
            self._follow(talk)
            return
        mark = self._mark(about, style)
        pieces, self.story.carried = [*self.story.carried, *talk.pieces], []
        if said(pieces):
            self.out.append(self._line(pieces, talk, about, style, mark, kind))
        elif self._is_code(style):
            self.out.append(_Line("blank", []))
        self._follow(talk)

    def _follow(self, talk: _Talk) -> None:
        self.out += talk.after
        for note in talk.notes:
            self.note(note, talk.place)

    def _is_code(self, style: str) -> bool:
        return any(_CODES.search(x.name) and "caption" not in x.name.casefold() for x in self.chain(style))

    def _line(self, pieces: list[Piece], talk: _Talk, about: Node | None, style: str, mark: Mark | None, kind: str) -> _Line:
        if mark is not None and mark.number is not None and (mark.label is None or mark.doubt):
            self.problem("unsupported", "the number in front of a paragraph is not certain" if mark.doubt else "the number in front of a paragraph has a form that is not known here", talk.place)
            mark = Mark(mark.key, mark.depth, mark.number, None, mark.fresh)
        if mark is not None and not mark.shown:
            mark = None
        names = [x.name.casefold() for x in self.chain(style)]
        area = "navigation" if talk.listed or self.listing or names and _LISTED.fullmatch(names[0]) else None
        line = _Line("item" if mark else "paragraph", pieces, mark, 0, area, not talk.light, kind == "box")
        if kind == "note":
            line.form = "footnote"
        elif "caption" in names:
            line.form, line.pictured = "caption", bool(_PICTURED.match("".join(x.text for x in pieces)))
        elif (not talk.plain or self._is_code(style)) and mark is None:
            line.form = "code"
        elif kind == "text" and not area and (level := self._heading(about, style)):
            line.form, line.level = "heading", level
        return line

    def _heading(self, about: Node | None, style: str) -> int:
        """The level of a heading, or 0. The paragraph itself says it, or its style, or one that the style builds on. The built-in styles for headings cannot be overruled."""
        if (own := next(self.chain(style), None)) is not None and (found := re.fullmatch("heading ([1-9])", own.name.casefold())):
            return int(found[1])
        for source in (about, *(x for x in self.chain(style))):
            node = source.about if isinstance(source, _Style) else source
            if node is not None and (level := node.first("w:outlineLvl")) is not None:
                return (whole(level.attrs.get("w:val"), 9) + 1) % 10 if whole(level.attrs.get("w:val"), 9) <= 9 else 0
            if isinstance(source, _Style):
                if found := _HEADING.fullmatch(source.name.strip()):
                    return int(found[1])
                if source.name.strip().casefold() in _TITLES:
                    return 1
        return 0

    def _mark(self, about: Node | None, style: str) -> Mark | None:
        """Count the paragraph in its list."""
        direct = about.first("w:numPr") if about is not None else None
        value = lambda node, name: x.attrs.get("w:val", "") if node is not None and (x := node.first(name)) is not None else None  # noqa: E731
        num, depth = value(direct, "w:numId"), value(direct, "w:ilvl")
        if num is None or depth is None:
            chain = list(self.chain(style))
            props = next((x for y in chain if y.about is not None and (x := y.about.first("w:numPr")) is not None and value(x, "w:numId") is not None), None)
            if (usual := value(props, "w:numId")) is not None:
                linked = next((n for x in chain if (n := self.numbering.depth(usual, x.ident)) is not None), None)
                num, depth = usual if num is None else num, (value(props, "w:ilvl") if linked is None else str(linked)) if depth is None else depth
        return None if num in (None, "", "0") else self.numbering.count(num, whole(depth, 0, 0, 8), self.telling)

    # Inside of a paragraph ------------------------------------------------------------------

    def inline(self, node: Node, path: str, talk: _Talk) -> None:
        for item in node.nodes:
            tag = item.tag
            if tag == "w:r":
                self.run(item, path, talk)
            elif tag in _QUIET:
                pass
            elif tag in _GONE:
                self.leave(DELETED)
            elif tag in _THROUGH:
                if tag in ("w:ins", "w:moveTo"):
                    self.leave(INSERTED)
                elif "r:id" in item.attrs and tag == "w:hyperlink":
                    self.leave("addresses of links")
                self.inline(item, f"{path}/{item.step}", talk)
            elif tag == "w:sdt":
                self.control(item, f"{path}/{item.step}", lambda inside, below: self.inline(inside, below, talk))
            elif tag == "w:fldSimple":
                self.story.begin(_Field([item.attrs.get("w:instr", "")]))
                self._opened(talk)
                self.inline(item, f"{path}/{item.step}", talk)
                self.story.end()
            elif tag in ("m:oMath", "m:oMathPara"):
                self._formula(item, path, talk)
            elif tag == "mc:AlternateContent":
                if (option := chosen(item)) is not None:
                    self.inline(option, f"{path}/{item.step}/{option.step}", talk)
            else:
                self._unknown(item, talk.place)

    def control(self, node: Node, path: str, read: Callable[[Node, str], None]) -> None:
        """A control that holds content. The text that only asks for content is not a part of the document."""
        about, inside = node.first("w:sdtPr"), node.first("w:sdtContent")
        if inside is None:
            return
        if about is not None and (x := about.first("w:showingPlcHdr")) is not None and on(x.attrs.get("w:val"), True):
            self.leave("empty fields of forms")
            return
        gallery = about.first("w:docPartObj", "w:docPartGallery") if about is not None else None
        listing = gallery is not None and gallery.attrs.get("w:val", "") in ("Table of Contents", "Bibliographies Index", "Table of Figures")
        self.listing += listing
        read(inside, f"{path}/{inside.step}")
        self.listing -= listing

    def _formula(self, node: Node, path: str, talk: _Talk) -> None:
        if not self._reading:
            return
        for item, where in [(x, f"{path}/{node.step}/{x.step}") for x in node.all("m:oMath")] if node.tag == "m:oMathPara" else [(node, f"{path}/{node.step}")]:
            text = formula(item, self.place(where), self)
            talk.pieces += [Piece(" ", talk.place), Piece(text, talk.place), Piece(" ", talk.place)] if node.tag == "m:oMathPara" else [Piece(text, talk.place)]
            talk.plain = talk.light = True

    def _unknown(self, node: Node, place: Place) -> None:
        if any(x.name in ("t", "delText") and x.text.strip() for x in node.walk()):
            self.problem("unsupported", f"text in an element {node.name} is not read", place)

    def run(self, node: Node, path: str, talk: _Talk) -> None:
        self._parts(node, f"{path}/{node.step}", talk, self.look(node.first("w:rPr"), talk.style))

    @property
    def _reading(self) -> bool:
        """Whether text here is a result that Word shows, and not the instruction of a field."""
        return not self.story.muted

    def _parts(self, node: Node, path: str, talk: _Talk, look: _Look) -> None:
        for item in node.nodes:
            tag = item.tag
            if tag == "w:t":
                self._write(item.text, talk, look)
            elif tag in _SPACE:
                self._write(_SPACE[tag], talk, look)
            elif tag in _QUIET:
                pass
            elif tag == "w:fldChar":
                self._field(item, talk, look)
            elif tag == "w:instrText":
                if self.story.fields and not self.story.fields[-1].result:
                    self.story.fields[-1].words.append(item.text)
            elif tag == "w:sym":
                code = item.attrs.get("w:char", "")
                self._write(chr(int(code, 16)) if re.fullmatch("[0-9A-Fa-f]{1,4}", code) else "\ue000", talk, look, item.attrs.get("w:font", ""))
            elif not self._reading:
                pass
            elif look.hidden:
                self.leave(HIDDEN)
            elif tag in ("w:footnoteReference", "w:endnoteReference"):
                talk.notes.append((item.name.removesuffix("Reference"), item.attrs.get("w:id", "")))
            elif tag in ("w:drawing", "w:pict", "w:object"):
                self.drawn(item, f"{path}/{item.step}", talk)
            elif tag == "mc:AlternateContent":
                if (option := chosen(item)) is not None:
                    self._parts(option, f"{path}/{item.step}/{option.step}", talk, look)
            elif tag == "w:ruby":
                if (base := item.first("w:rubyBase")) is not None:
                    self.inline(base, f"{path}/{item.step}/{base.step}", talk)
                self.leave("readings above words")
            elif item.name == "contentPart":
                self.leave(PLAIN)
            elif tag in ("w:pgNum", "w:dayShort", "w:monthShort", "w:yearShort", "w:dayLong", "w:monthLong", "w:yearLong"):
                self.problem("unsupported", "a number or date that a program fills in is not read", talk.place)
            else:
                self._unknown(item, talk.place)

    def _write(self, text: str, talk: _Talk, look: _Look, font: str | None = None) -> None:
        if not text or not self._reading:
            return
        if look.hidden or look.struck:
            if text.strip():
                self.leave(HIDDEN if look.hidden else STRUCK)
            return
        text, lost = signs(text, look.font if font is None else font)
        if lost:
            self.problem("unsupported", "a sign has no known letter", talk.place)
        if look.raised in ("superscript", "subscript"):
            text = moved(text, look.raised == "superscript")
        code = font is None and self.coded(look, text)
        if text.strip():
            talk.plain, talk.light = talk.plain or not code, talk.light or not look.bold
            talk.listed = talk.listed or self.story.lists > 0
        talk.pieces.append(Piece(text, talk.place, code))

    # Fields ---------------------------------------------------------------------------------

    def begin(self, root: Node) -> _Story:
        """A text that stands on its own, such as a note. Fields that have no end are found first, otherwise they would swallow the rest."""
        begun, loose = [], []
        waiting = [root]
        while waiting:
            node = waiting.pop()
            if node.tag == "w:fldChar":
                kind = node.attrs.get("w:fldCharType")
                if kind == "begin":
                    begun.append(node)
                elif not begun:
                    loose.append(node)
                elif kind == "end":
                    begun.pop()
            elif node.tag == "mc:AlternateContent":
                waiting += [x] if (x := chosen(node)) is not None else []
            elif node.tag not in _GONE and (node.tag != "w:txbxContent" or node is root):
                waiting += reversed(node.nodes)
        before, self.story = self.story, _Story({id(x) for x in (*begun, *loose)})
        return before

    def _field(self, node: Node, talk: _Talk, look: _Look) -> None:
        kind, story = node.attrs.get("w:fldCharType"), self.story
        if id(node) in story.loose:
            self.problem("malformed", "a field has no beginning or no end", talk.place)
        elif kind == "begin":
            story.begin(_Field(form=node.first("w:ffData")))
        elif kind == "separate" and story.fields and not story.fields[-1].result:
            self._opened(talk)
        elif kind == "end" and story.fields:
            ended = story.end()
            if not ended.result and self._reading:
                self._filled(ended, talk, look)

    def _opened(self, talk: _Talk) -> None:
        shown = self.story.open()
        if not shown and self.story.muted == 1:
            self.problem("unsupported", "a date that a program fills in anew each time is not read", talk.place)
        elif self.story.fields[-1].kind == "HYPERLINK":
            self.leave("addresses of links")

    def _filled(self, field: _Field, talk: _Talk, look: _Look) -> None:
        """A field without a stored result. Boxes and choices of forms store their value beside it."""
        box = field.form.first("w:checkBox") if field.form is not None else None
        choice = field.form.first("w:ddList") if field.form is not None else None
        if box is not None:
            says = box.first("w:checked")
            says = box.first("w:default") if says is None else says
            self._write("\u2612" if says is not None and on(says.attrs.get("w:val"), True) else "\u2610", talk, look, "")
        elif choice is not None:
            entries, at = choice.all("w:listEntry"), choice.first("w:result")
            at = choice.first("w:default") if at is None else at
            number = whole(at.attrs.get("w:val"), 0, 0) if at is not None else 0
            self._write(entries[number].attrs.get("w:val", "") if number < len(entries) else "", talk, look)
        elif field.kind and field.kind not in _SILENT:
            self.problem("unsupported", "a field has no stored result", talk.place)

    # Pictures and shapes --------------------------------------------------------------------

    def drawn(self, node: Node, path: str, talk: _Talk) -> None:
        """Pictures, charts and text boxes. Their texts follow the paragraph that holds them."""
        before, self.out = self.out, []
        if node.tag == "w:drawing":
            for frame in node.nodes:
                below = f"{path}/{frame.step}"
                about = frame.first("wp:docPr")
                if unseen(about):
                    self.leave(UNSEEN)
                elif (held := frame.first("a:graphic", "a:graphicData")) is not None:
                    text, where = alternative(about, f"{below}/{about.step}" if about is not None else below)
                    self._alternative(text, where)
                    for item in held.nodes:
                        self.figure(item, f"{below}/{frame.first('a:graphic').step}/{held.step}/{item.step}", about, bool(text.strip()))
        else:
            self.old(node, path, talk)
        talk.after += self.out
        self.out = before

    def _alternative(self, text: str, where: str) -> None:
        if text.strip():
            self.out += [_Picture(), _Line("alt", [Piece(text, self.place(where))])]

    def figure(self, node: Node, path: str, about: Node | None, named: bool) -> None:
        """One shape of a drawing. `named` says that an alternative text around it was read already."""
        tag = node.tag
        if tag == "mc:AlternateContent":
            if (option := chosen(node)) is not None:
                for item in option.nodes:
                    self.figure(item, f"{path}/{option.step}/{item.step}", about, named)
        elif tag in ("wpg:wgp", "wpg:grpSp", "wpc:wpc", "a:graphicFrame", "wpg:graphicFrame"):
            for item in node.nodes:
                self.figure(item, f"{path}/{item.step}", item.first("pic:nvPicPr", "pic:cNvPr") if item.tag == "pic:pic" else item.first("wps:cNvPr"), False)
        elif tag in ("a:graphic", "a:graphicData"):
            for item in node.nodes:
                self.figure(item, f"{path}/{item.step}", about, named)
        elif tag == "pic:pic":
            self.pictures += 1
            text, _ = alternative(about, path)
            if unseen(about):
                self.leave(UNSEEN)
            elif not named and text:
                self._alternative(*alternative(about, f"{path}/nvPicPr[1]/cNvPr[1]"))
            else:
                self.out.append(_Picture())
                self.leave(ADORNING if adorning(about) else PLAIN, not named)
        elif tag == "wps:wsp":
            inside = node.first("wps:txbx", "w:txbxContent")
            if inside is not None:
                self.box(inside, f"{path}/txbx[1]/{inside.step}")
            elif not named:
                self.leave("shapes without a text")
        elif tag in ("c:chart", "cx:chart"):
            self.out.append(_Picture())
            self.problem("unsupported", "a chart is not read", self.place(path))
        elif tag == "dgm:relIds":
            for depth, key, pieces in diagram(self.package, self._links(), node, None, self, self.place(path)):
                self.out.append(_Line("item", pieces, Mark(f"diagram {path}", max(0, depth - 1), None, None, False), aside=True))
        elif tag not in ("wpg:cNvPr", "wpg:cNvGrpSpPr", "wpg:grpSpPr", "wps:cNvPr", "wpg:cNvFrPr", "wpg:xfrm", "wpc:bg", "wpc:whole", "wpc:extLst", "wpg:extLst"):
            self.pictures += 1
            self.leave(PLAIN, not named)
            self._unknown(node, self.place(path))

    def _links(self) -> dict[str, Relation]:
        return self.links if self.part == self.main else self.package.relations(self.part)

    def old(self, node: Node, path: str, talk: _Talk) -> None:
        """Pictures and text boxes as older versions of Word store them."""
        source = next((x for x in node.nodes if x.tag == "o:OLEObject"), None)
        program = source.attrs.get("ProgID", "") if source is not None else ""
        if program.startswith("Equation"):
            self.problem("unsupported", "a formula is not read", self.place(path))
            talk.pieces.append(Piece("\ufffc", talk.place))
            talk.plain = talk.light = True
            return
        if node.tag == "w:object" or source is not None:
            self.leave("embedded objects")
        waiting: list[tuple[Node, str, Node | None]] = [(x, f"{path}/{x.step}", None) for x in reversed(node.nodes)]
        while waiting:
            item, below, around = waiting.pop()
            if re.search(r"visibility\s*:\s*hidden", item.attrs.get("style", "")):
                self.leave(UNSEEN)
                continue
            if item.tag == "v:textbox":
                if (inside := item.first("w:txbxContent")) is not None:
                    self.box(inside, f"{below}/{inside.step}")
            elif item.tag == "v:textpath" and item.attrs.get("string", "").strip():
                self.out.append(_Line("paragraph", [Piece(item.attrs["string"], self.place(f"{below}/@string"))], aside=True))
            elif item.tag == "v:imagedata":
                self.pictures += 1
                text = around.attrs.get("alt", "") if around is not None else ""
                if text.strip():
                    self._alternative(text, f"{below.rpartition('/')[0]}/@alt")
                elif node.tag != "w:object":
                    self.out.append(_Picture())
                    self.leave(PLAIN)
            elif item.tag not in ("v:shapetype", "o:OLEObject"):
                waiting += [(x, f"{below}/{x.step}", item) for x in reversed(item.nodes)]

    def box(self, node: Node, path: str) -> None:
        before, outer = self.begin(node), self.telling
        self.telling = "box"
        self.blocks(node, path, "box")
        self.story, self.telling = before, outer

    # Blocks ---------------------------------------------------------------------------------

    def blocks(self, node: Node, path: str, kind: str = "text") -> None:
        for item in node.nodes:
            tag, below = item.tag, f"{path}/{item.step}"
            if tag == "w:p":
                self.paragraph(item, below, kind)
            elif tag == "w:tbl":
                self.table(item, below, kind)
            elif tag in _QUIET:
                pass
            elif tag == "w:sdt":
                self.control(item, below, lambda inside, deeper: self.blocks(inside, deeper, kind))
            elif tag in _GONE:
                self.leave(DELETED)
            elif tag in _THROUGH:
                self.blocks(item, below, kind)
            elif tag == "mc:AlternateContent":
                if (option := chosen(item)) is not None:
                    self.blocks(option, f"{below}/{option.step}", kind)
            elif tag in ("m:oMathPara", "m:oMath"):
                talk = _Talk(self.place(below), below, self.normal)
                self._formula(item, path, talk)
                self.out.append(_Line("paragraph", talk.pieces))
            elif tag == "w:altChunk":
                self.problem("unsupported", "a part in another format is not read", self.place(below))
            else:
                self._unknown(item, self.place(below))

    def note(self, key: tuple[str, str], place: Place) -> None:
        found = self.notes.pop(key, None)
        if found is None:
            if key not in self.told:
                self.problem("malformed", f"the text of a {key[0]} is missing", place)
            return
        self.told.add(key)
        part, node, path = found
        before, outer = self.begin(node), (self.part, self.telling)
        self.part, self.telling = part, key[0]
        self.blocks(node, path, "note")
        (self.part, self.telling), self.story = outer, before

    # Tables ---------------------------------------------------------------------------------

    def members(self, node: Node, path: str, tag: str) -> Iterator[tuple[Node, str]]:
        """The rows of a table or the cells of a row. Controls can stand around them."""
        for item in node.nodes:
            below = f"{path}/{item.step}"
            if item.tag == tag:
                yield item, below
            elif item.tag == "w:sdt" and (inside := item.first("w:sdtContent")) is not None:
                yield from self.members(inside, f"{below}/{inside.step}", tag)
            elif item.tag in ("w:customXml", "w:ins", "w:moveTo"):
                yield from self.members(item, below, tag)
            elif item.tag not in _QUIET:
                self._unknown(item, self.place(below))

    def table(self, node: Node, path: str, kind: str) -> None:
        rows, leading, starts = [], True, set()
        headers = 0
        for row, below in self.members(node, path, "w:tr"):
            about = row.first("w:trPr")
            flag = lambda name: about is not None and (x := about.first(name)) is not None and on(x.attrs.get("w:val"), True)  # noqa: B023, E731
            if flag("w:del"):
                self.leave(DELETED)
                continue
            if flag("w:ins"):
                self.leave(INSERTED)
            if flag("w:hidden"):
                self.leave("hidden rows of tables")
                continue
            skipped = about.first("w:gridBefore") if about is not None else None
            at, cells = whole(skipped.attrs.get("w:val"), 0, 0, 1000) if skipped is not None else 0, []
            for cell, inside in self.members(row, below, "w:tc"):
                props = cell.first("w:tcPr")
                span = props.first("w:gridSpan") if props is not None else None
                merged = props.first("w:vMerge") if props is not None else None
                aside = props.first("w:hMerge") if props is not None else None
                width = whole(span.attrs.get("w:val"), 1, 1, 1000) if span is not None else 1
                if aside is not None and aside.attrs.get("w:val", "continue") == "continue" and cells:
                    cells[-1][1] = at + width
                    self._covered(cell)
                else:
                    cells.append([at, at + width, cell, inside, merged is not None, merged is not None and merged.attrs.get("w:val", "continue") == "continue"])
                    starts.add(at)
                at += width
            leading = leading and flag("w:tblHeader")
            headers += leading
            rows.append(cells)
        rows = [x for x in rows if x]
        if not rows:
            return
        order = {start: n for n, start in enumerate(sorted(starts))}
        ends = sorted(starts)
        self.grid += sum(order[x[-1][0]] + 1 for x in rows)
        if len(order) == 1 or self.grid > GRID:  # A frame around text, not a table.
            if self.grid > GRID:
                self.problem("unsupported", "a table is too large and is read as text", self.place(path))
            for cells in rows:
                for _, _, cell, inside, _, covered in cells:
                    if covered:
                        self._covered(cell)
                    else:
                        self.blocks(cell, inside, kind)
            return
        self._grid(node, rows, order, ends, headers)

    def _covered(self, cell: Node) -> None:
        if any(x.tag == "w:t" and x.text.strip() for x in cell.walk()):
            self.leave("texts in cells that a merged cell covers")

    def _grid(self, node: Node, rows: Sequence[list], order: dict[int, int], ends: Sequence[int], headers: int) -> None:
        """Cells can begin anywhere, so the columns are the places where any cell begins."""
        after: list[_Event] = []
        grid: list[list[Cell | None]] = []
        reach: dict[int, tuple[int, int]] = {}  # column: row and end of the cell that can go on below
        heavy = []
        for y, cells in enumerate(rows):
            line: list[Cell | None] = []
            bold, below = True, {}
            for start, end, cell, inside, merged, covered in cells:
                x = order[start]
                width = max(1, bisect_left(ends, end) - x)
                line += [None] * (x - len(line))
                if covered and x in reach and reach[x][1] == width:
                    top = reach[x][0]
                    old = grid[top][x]
                    grid[top][x] = Cell(old.pieces, old.columns, y - top + 1)
                    self._covered(cell)
                    line += [None] * width
                    below[x] = reach[x]
                    continue
                pieces, strong = self._cell(cell, inside, after)
                bold = bold and strong
                line += [Cell(tuple(pieces), width), *[None] * (width - 1)]
                if merged:
                    below[x] = y, width
            reach = below
            grid.append(line)
            heavy.append(bold and any(x and said(x.pieces) for x in line))
        if len(grid) == 1:
            headers = 0
        elif headers:
            headers = headers if headers < len(grid) else 1
        else:
            look = node.first("w:tblPr", "w:tblLook")
            unmarked = look is not None and not (on(look.attrs["w:firstRow"]) if "w:firstRow" in look.attrs else int(look.attrs["w:val"], 16) & 0x20 if re.fullmatch("[0-9A-Fa-f]{1,4}", look.attrs.get("w:val", "")) else True)
            headers = int(not unmarked or heavy[0] and not heavy[1])
        self.out.append(_Table(grid, headers))
        self.out += after

    def _cell(self, node: Node, path: str, after: list[_Event]) -> tuple[list[Piece], bool]:
        """The text of a cell. What cannot stand in it, such as another table, follows after the table."""
        before, self.out = self.out, []
        self.blocks(node, path, "cell")
        found, self.out = self.out, before
        pieces, bold = [], True
        for event in found:
            if isinstance(event, _Line) and event.form not in ("alt", "footnote") and not event.aside:
                if event.pieces:
                    pieces += [*event.pieces, Piece("\n", event.pieces[-1].place)]
                    bold = bold and event.bold
                if event.mark is not None and event.mark.number is not None:
                    self.leave("numbers of lists in tables")
            else:
                after.append(event)
        return pieces, bold

    # Writing --------------------------------------------------------------------------------

    def read(self) -> Transcript:
        root = self.package.tree(self.main, "w:document")
        body = root.first("w:body")
        if body is None:
            raise Malformed("the document has no text")
        self.begin(body)
        self.blocks(body, "/body")
        if said(self.story.carried):
            self.out.append(_Line("paragraph", self.story.carried))
        self._count()
        self._tell()
        if not self.scribe.parts and self.pictures:
            self.scribe.problem("unsupported", "the document holds only pictures", Place(self.main))
        return self.scribe.done()

    def _count(self) -> None:
        self.leave("notes that no text mentions", sum(any(x.tag == "w:t" and x.text.strip() for x in node.walk()) for _, node, _ in self.notes.values()))
        if (root := self._other("comments", "w:comments", "the comments")) is not None:
            self.leave("comments", len(root.all("w:comment")))
        for relation in dict.fromkeys(self.links.values()):
            if relation.kind in ("header", "footer") and not relation.outside:
                try:
                    root = self.package.tree(relation.target, "w:hdr" if relation.kind == "header" else "w:ftr")
                except Malformed as error:
                    self.problem("malformed", f"a {relation.kind} cannot be read, {error}", Place(relation.target))
                    continue
                self.leave("headers and footers", any(x.tag == "w:t" and x.text.strip() or x.tag in ("v:textpath", "w:fldSimple", "w:instrText") for x in root.walk()))
        self.leave("macros", sum(x.casefold().endswith("vbaproject.bin") for x in self.package.names))

    def _tell(self) -> None:
        nest, aside, scribe, out = Nest(self.scribe), Nest(self.scribe), self.scribe, self.out
        index, before = 0, None
        pending: list[Piece] | None = None
        while index < len(out):
            event = out[index]
            index += 1
            if isinstance(event, _Gap):
                scribe.problem(event.reason, event.detail, event.place)
                continue
            if isinstance(event, _Table):
                nest.interrupt()
                scribe.table(event.rows, headers=event.headers, caption=pending or ())
                before, pending = event if pending is None else None, None
                continue
            if isinstance(event, _Picture):
                before = event
                continue
            if event.form == "blank":
                continue
            label = event.mark.label if event.mark is not None and event.mark.number is not None else None
            if event.form == "code":
                pieces = list(event.pieces)
                while index < len(out) and isinstance(out[index], _Line) and out[index].form in ("code", "blank"):
                    pieces += [Piece("\n", pieces[-1].place), *out[index].pieces]
                    index += 1
                nest.interrupt()
                scribe.add("code", pieces)
            elif event.form == "caption":
                nest.interrupt()
                following = next((x for x in out[index:index + 50] if not isinstance(x, _Gap)), None)
                if isinstance(following, _Table) and not isinstance(before, _Picture) and not event.pictured:
                    pending = event.pieces
                else:
                    scribe.add("caption", event.pieces, label=label, table=scribe.tables if isinstance(before, _Table) and not event.pictured else None)
            elif event.form == "heading":
                nest.close()
                scribe.heading(event.level, event.pieces, label=label)
            elif event.form == "item" and event.mark is not None:
                (aside if event.aside else nest).item(event.pieces, event.mark.depth, event.mark.key, event.mark.number, event.mark.label, event.mark.fresh)
            else:
                if event.form == "paragraph":
                    (aside if event.aside else nest).interrupt()
                scribe.add(event.form, event.pieces, area=event.area, label=label)
            before = None


def _font(looks: Sequence[Node], kind: str) -> str | None:
    """The font of the nearest look that names one. A font of the theme has no name here, and counts as an ordinary one."""
    for look in looks:
        if (fonts := look.first("w:rFonts")) is not None:
            if f"w:{kind}Theme" in fonts.attrs or kind == "cs" and "w:cstheme" in fonts.attrs:
                return ""
            if f"w:{kind}" in fonts.attrs:
                return fonts.attrs[f"w:{kind}"]
    return None
