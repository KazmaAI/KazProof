"""PowerPoint files as text with places. Much of a slide stands elsewhere: its layout and its master say which text is a title and which one is a list."""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
import re

from .drawing import ADORNING, FOOTERS, PLAIN, UNSEEN, adorning, alternative, diagram, line, unseen
from .numbering import written
from .office import Names, Nest, Node, Package, Relation, chosen, on, said, whole
from .structured import Malformed
from .transcript import Cell, Piece, Place, Scribe, Transcript

VERSION = "1"
GRID = 5_000_000  # places in all tables together, filled or not
TITLES = ("title", "ctrTitle")
FIXED = ("dt", "ftr", "sldNum", "hdr")  # placeholders for what every slide repeats
LIKE = {"ctrTitle": "title", "subTitle": "body", "obj": "body", "chart": "body", "tbl": "body", "clipArt": "body", "dgm": "body", "media": "body", "pic": "body"}  # which placeholder of a master stands behind another kind
_NUMBERED = re.compile("(arabic1|arabic2|arabic|alphaLc|alphaUc|romanLc|romanUc)(Period|ParenR|ParenBoth|Plain|Minus)")
_FORMS = {"arabic": "decimal", "alphaLc": "lowerLetter", "alphaUc": "upperLetter", "romanLc": "lowerRoman", "romanUc": "upperRoman", "arabic1": "arabicAlpha", "arabic2": "arabicAbjad"}
_AROUND = {"Period": "{}.", "ParenR": "{})", "ParenBoth": "({})", "Plain": "{}", "Minus": "{}-"}


@dataclass
class _Back:
    """A layout or a master: what the slides take over from it."""

    root: Node
    named: dict[int, Node] = field(default_factory=dict)  # placeholders by their number
    kinds: dict[str, Node] = field(default_factory=dict)  # and by what they hold
    master: _Back | None = None


@dataclass
class _Run:
    """The last number of a level in a list."""

    form: str
    start: int
    number: int
    fresh: bool = True  # whether it is the first one
    doubt: bool = False  # an empty paragraph stands in between


@dataclass(frozen=True)
class _Frame:
    """Where the inside of a group lies on the slide."""

    left: float = 0
    top: float = 0
    wide: float = 1
    high: float = 1


def read_slides(data: bytes) -> Transcript:
    return _Deck(data).read()


class _Deck:
    def __init__(self, data: bytes):
        self.package = Package(data)
        main = self.package.main("PowerPoint")
        self.main, self.links = main, self.package.relations(main)
        self.root = self.package.tree(main, "p:presentation")
        self.scribe = Scribe("powerpoint", VERSION, unit="slide")
        self.leave, self.problem = self.scribe.leave, self.scribe.problem
        self.backs: dict[str, _Back | None] = {}
        self.repeated: set[str] = set()  # layouts and masters whose own texts are counted already
        self.grid = 0
        size = self.root.first("p:sldSz")
        self.size = (whole(size.attrs.get("cx")), whole(size.attrs.get("cy"))) if size is not None else (0, 0)

    def read(self) -> Transcript:
        listed = self.root.first("p:sldIdLst")
        slides = listed.all("p:sldId") if listed is not None else []
        if not slides:
            raise Malformed("the file has no slides")
        first = whole(self.root.attrs.get("firstSlideNum"), 1, 0, 10**6)
        read = set()
        for number, node in enumerate(slides, first):
            page = number or None
            link = self.links.get(node.attrs.get("r:id", ""))
            if link is None or link.outside or link.kind != "slide" or not self.package.has(link.target) or link.target in read:
                self.problem("malformed", "a slide is missing", Place(f"{self.main} /{listed.step}/{node.step}", page))
                continue
            read.add(link.target)
            try:
                root = self.package.tree(link.target, "p:sld")
                if not on(root.attrs.get("show"), True):
                    self.leave("hidden slides")
                    continue
                _Slide(self, link.target, root, page).read()
            except Malformed as error:
                self.problem("malformed", f"a slide cannot be read, {error}", Place(link.target, page))
        self.leave("macros", sum(x.casefold().endswith("vbaproject.bin") for x in self.package.names))
        return self.scribe.done(len(slides))

    def back(self, links: dict[str, Relation], kind: str) -> tuple[str, _Back | None]:
        """The layout behind a slide, or the master behind a layout."""
        name = next((x.target for x in links.values() if x.kind == kind and not x.outside), "")
        if name and name not in self.backs:
            self.backs[name] = None
            try:
                root = self.package.tree(name, "p:sldLayout" if kind == "slideLayout" else "p:sldMaster")
            except Malformed as error:
                self.problem("malformed", f"a layout cannot be read, so titles and lists can be missing, {error}", Place(name))
                return name, None
            found = self.backs[name] = _Back(root)
            tree = root.first("p:cSld", "p:spTree")
            for node, _ in _shapes(tree, "") if tree is not None else ():
                if (held := _placeholder(node)) is not None:
                    kind_held = held.attrs.get("type", "obj")
                    found.named.setdefault(whole(held.attrs.get("idx")), node)
                    found.kinds.setdefault(LIKE.get(kind_held, kind_held), node)
            if kind == "slideLayout":
                found.master = self.back(self.package.relations(name), "slideMaster")[1]
        return name, self.backs.get(name)


def _shapes(tree: Node, path: str) -> Iterator[tuple[Node, str]]:
    """What stands on a slide, with only one of two versions of the same thing."""
    for node in tree.nodes:
        if node.tag == "mc:AlternateContent":
            if (option := chosen(node)) is not None:
                for inside in option.nodes:
                    yield inside, f"{path}/{node.step}/{option.step}/{inside.step}"
        elif node.tag not in ("p:nvGrpSpPr", "p:grpSpPr", "p:extLst"):
            yield node, f"{path}/{node.step}"


def _about(node: Node) -> Node | None:
    """The element that holds the name and the alternative text of a shape."""
    return next((y for x in node.nodes if x.name.startswith("nv") and (y := x.first("p:cNvPr")) is not None), None)


def _placeholder(node: Node) -> Node | None:
    return next((y for x in node.nodes if x.name.startswith("nv") and (y := x.first("p:nvPr", "p:ph")) is not None), None)


class _Slide:
    def __init__(self, deck: _Deck, part: str, root: Node, page: int | None):
        self.deck, self.part, self.root, self.page = deck, part, root, page
        self.scribe, self.package = deck.scribe, deck.package
        self.leave, self.problem = deck.leave, deck.problem
        self.links = self.package.relations(part)
        self.layout_name, self.layout = deck.back(self.links, "slideLayout")
        self.master = self.layout.master if self.layout is not None else None

    def place(self, path: str) -> Place:
        return Place(f"{self.part} {path}", self.page)

    def read(self) -> None:
        tree = self.root.first("p:cSld", "p:spTree")
        shapes = list(_shapes(tree, "/cSld/spTree")) if tree is not None else []
        titles = [(node, path) for node, path in shapes if self.kind(node) in TITLES and self.seen(node, _Frame())]
        parts, pictures = len(self.scribe.parts), self.scribe.left_out[PLAIN]
        named = [self.title(node, path) for node, path in titles]  # Everything on a slide belongs to its title, also what stands in front of it in the file.
        if not any(named):
            self.scribe.apart()
        done = {id(node) for node, _ in titles}
        for node, path in shapes:
            if id(node) not in done:
                self.shape(node, path, _Frame())
        if len(self.scribe.parts) == parts and self.scribe.left_out[PLAIN] > pictures:
            self.problem("unsupported", "a slide holds only pictures", Place(self.part, self.page))
        self._count()

    # Placeholders ---------------------------------------------------------------------------

    def behind(self, node: Node) -> tuple[str, list[Node]]:
        """What a shape is for, and the shapes of the layout and the master that it takes its looks from."""
        held = _placeholder(node)
        if held is None:
            return "", []
        kind, found = held.attrs.get("type", ""), []
        if self.layout is not None:
            above = self.layout.named.get(whole(held.attrs.get("idx"))) if "idx" in held.attrs else None
            above = above if above is not None else self.layout.kinds.get(LIKE.get(kind or "obj", kind))
            if above is not None:
                found.append(above)
                kind = kind or _placeholder(above).attrs.get("type", "")
        kind = kind or "obj"
        if self.master is not None and (above := self.master.kinds.get(LIKE.get(kind, kind))) is not None:
            found.append(above)
        return kind, found

    def kind(self, node: Node) -> str:
        return self.behind(node)[0]

    def looks(self, node: Node, body: Node, level: int) -> Iterator[Node]:
        """The rules for the paragraphs of a level, the nearest ones first."""
        kind, above = self.behind(node)
        tag = f"a:lvl{level + 1}pPr"
        lists = [body.first("a:lstStyle"), *(x.first("p:txBody", "a:lstStyle") for x in above)]
        if kind and self.master is not None:
            lists.append(self.master.root.first("p:txStyles", "p:bodyStyle"))
        elif not kind:
            lists.append(self.deck.root.first("p:defaultTextStyle"))
        for rules in lists:
            if rules is not None and (found := rules.first(tag)) is not None:
                yield found

    # What a person sees ---------------------------------------------------------------------

    def seen(self, node: Node, frame: _Frame) -> bool:
        if unseen(_about(node)):
            self.leave(UNSEEN)
            return False
        if self._outside(node, frame):
            self.leave("texts and pictures beside a slide")
            return False
        return True

    def _outside(self, node: Node, frame: _Frame) -> bool:
        """Whether a shape lies fully beside the slide, where authors keep what nobody shall see."""
        look = next((x for x in node.nodes if x.tag in ("p:spPr", "p:grpSpPr")), None)
        form = node.first("p:xfrm") if look is None else look.first("a:xfrm")
        box = _box(form)
        if box is None or not all(self.deck.size) or form.attrs.get("rot", "0") != "0":
            return False
        left, top = frame.left + box[0] * frame.wide, frame.top + box[1] * frame.high
        return left > self.deck.size[0] or top > self.deck.size[1] or left + box[2] * frame.wide < 0 or top + box[3] * frame.high < 0

    def title(self, node: Node, path: str) -> bool:
        body = node.first("p:txBody")
        pieces: list[Piece] = []
        for part in body.all("a:p") if body is not None else ():
            place = self.place(f"{path}/{body.step}/{part.step}")
            pieces += [*line(part, place, self), Piece("\n", place)]
        filled = self.scribe.heading(1, pieces)
        self._alternative(node, path)
        return filled

    def shape(self, node: Node, path: str, frame: _Frame) -> None:
        kind = self.kind(node)
        if kind in FIXED:
            if _written(node):
                self.leave(FOOTERS)
            return
        if not self.seen(node, frame):
            return
        named = self._alternative(node, path)
        if node.tag == "p:sp":
            if not self.text(node, path) and not named and not kind and not _written(node):
                self.leave("shapes without a text")
        elif node.tag == "p:grpSp":
            inner = _within(node, frame)
            for item, below in _shapes(node, path):
                self.shape(item, below, inner)
        elif node.tag == "p:graphicFrame":
            self.framed(node, path)
        elif node.tag == "p:pic":
            about = next((x.first("p:nvPr") for x in node.nodes if x.name.startswith("nv")), None)
            if about is not None and any(x.name in ("videoFile", "audioFile", "quickTimeFile", "wavAudioFile", "audioCd") for x in about.nodes):
                self.problem("unsupported", "a video or a sound is not read", self.place(path))
            elif not named:
                self.leave(ADORNING if adorning(_about(node)) else PLAIN)
        elif node.tag == "p:contentPart":
            self.problem("unsupported", "handwriting is not read", self.place(path))
        elif node.tag != "p:cxnSp" and _written(node):
            self.problem("unsupported", f"text in an element {node.name} is not read", self.place(path))

    def _alternative(self, node: Node, path: str) -> bool:
        about = _about(node)
        holder = next((x for x in node.nodes if about is not None and about in x.nodes), None)
        if holder is None:
            return False
        text, where = alternative(about, f"{path}/{holder.step}/{about.step}")
        return bool(text) and self.scribe.add("alt", [Piece(text, self.place(where))])

    # Texts ----------------------------------------------------------------------------------

    def text(self, node: Node, path: str) -> bool:
        """The paragraphs of a shape. Those with a sign or a number in front are a list."""
        body = node.first("p:txBody")
        nest, runs = Nest(self.scribe), {}
        code: list[Piece] = []
        filled = False
        for part in body.all("a:p") if body is not None else ():
            place = self.place(f"{path}/{body.step}/{part.step}")
            props = part.first("a:pPr")
            level = whole(props.attrs.get("lvl"), 0, 0, 8) if props is not None else 0
            rules = list(self.looks(node, body, level))
            pieces = line(part, place, self, moving=True, usual=next((x for rule in rules if (x := _typeface(rule))), ""))
            mark = next((x for rule in (*([props] if props is not None else []), *rules) if (x := _mark(rule)) is not None), None)
            number, label = self._number(mark, level, runs, said(pieces), place)
            if not said(pieces):
                code += [Piece("\n", place)] if code else []
                continue
            filled = True
            marked = mark is not None and mark.tag != "a:buNone"
            if not marked and all(x.code for x in pieces if x.text.strip()):
                code += [*([Piece("\n", place)] if code else []), *pieces]
                continue
            self._code(code, nest)
            if marked:
                nest.item(pieces, level, path, number, label, fresh=number is not None and runs[level].fresh)
            else:
                nest.interrupt()
                self.scribe.add("paragraph", pieces)
        self._code(code, nest)
        return filled

    def _code(self, code: list[Piece], nest: Nest) -> None:
        if code:
            nest.interrupt()
            self.scribe.add("code", code)
            code.clear()

    def _number(self, mark: Node | None, level: int, runs: dict[int, _Run], filled: bool, place: Place) -> tuple[int | None, str | None]:
        """The number in front of a paragraph, counted as PowerPoint does it. An empty paragraph shows none."""
        for deeper in [x for x in runs if x > level]:
            if filled:
                del runs[deeper]
        if mark is None or mark.tag != "a:buAutoNum":
            if filled:
                runs.pop(level, None)
            return None, None
        form, start = mark.attrs.get("type", ""), whole(mark.attrs.get("startAt"), 1, 1, 32767)
        run = runs.get(level)
        if not filled:
            if run is not None:
                run.doubt = True
            return None, None
        if run is None or (run.form, run.start) != (form, start):
            run = runs[level] = _Run(form, start, start)
        else:
            run.number, run.fresh = run.number + 1, False
        shape = _NUMBERED.fullmatch(form)
        shown = written(run.number, _FORMS[shape[1]]) if shape is not None and (run.number <= 26 or not shape[1].startswith("a") or shape[1] == "arabic") else None
        if run.doubt or shown is None:
            self.problem("unsupported", "the number in front of a paragraph is not certain" if run.doubt else "the number in front of a paragraph has a form that is not known here", place)
            return run.number, None
        return run.number, _AROUND[shape[2]].format(shown)

    # Tables, charts and diagrams ------------------------------------------------------------

    def framed(self, node: Node, path: str) -> None:
        graphic = node.first("a:graphic")
        data = graphic.first("a:graphicData") if graphic is not None else None
        if data is None:
            return
        path = f"{path}/{graphic.step}/{data.step}"
        for item, below in _shapes(data, path):
            if item.tag == "a:tbl":
                self.table(item, below)
            elif item.tag == "dgm:relIds":
                nest = Nest(self.scribe)
                for depth, key, pieces in diagram(self.package, self.links, item, self.page, self, self.place(below)):
                    nest.item(pieces, max(0, depth - 1), "diagram")
            elif item.name == "chart":
                self.problem("unsupported", "a chart is not read", self.place(below))
            elif item.tag == "p:oleObj":
                self.leave("embedded objects")
            else:
                self.problem("unsupported", "an object on a slide is not read", self.place(below))

    def table(self, node: Node, path: str) -> None:
        about, rows = node.first("a:tblPr"), node.all("a:tr")
        cells = [row.all("a:tc") for row in rows]
        width = max((len(x) for x in cells), default=0)
        if not width:
            return
        self.deck.grid += width * len(rows)
        if self.deck.grid > GRID:
            self.problem("unsupported", "a table is too large and is not read", self.place(path))
            return
        grid: list[list[Cell | None]] = [[Cell(())] * width for _ in rows]
        room = width * len(rows)  # Merged cells that lie on each other would need more.
        for y, row in enumerate(cells):
            for x, cell in enumerate(row):
                if grid[y][x] is None:
                    if _written(cell):
                        self.leave("texts in cells that a merged cell covers")
                    continue
                wide, high = _reach(cells, y, x)
                room -= wide * high
                if room < 0:
                    wide = high = 1
                for dy in range(high):
                    grid[y + dy][x:x + wide] = [None] * wide
                grid[y][x] = Cell(tuple(self.cell(cell, f"{path}/{rows[y].step}/{cell.step}")), wide, high)
        if width == 1:  # A frame around text, not a table.
            for row in grid:
                self.scribe.add("paragraph", row[0].pieces if row[0] is not None else ())
            return
        named = about is not None and on(about.attrs.get("firstRow")) or _names_columns(grid)
        self.scribe.table(grid, headers=int(named and len(grid) > 1))

    def cell(self, node: Node, path: str) -> Iterator[Piece]:
        body = node.first("a:txBody")
        for part in body.all("a:p") if body is not None else ():
            place = self.place(f"{path}/{body.step}/{part.step}")
            props = part.first("a:pPr")
            if props is not None and props.first("a:buAutoNum") is not None:
                self.leave("numbers of lists in tables")
            yield from line(part, place, self)
            yield Piece("\n", place)

    # What is only counted -------------------------------------------------------------------

    def _count(self) -> None:
        self.leave("addresses of links", sum(x.outside and x.kind == "hyperlink" for x in self.links.values()))
        layouts = [(self.layout_name, self.layout)] if on(self.root.attrs.get("showMasterSp"), True) else []
        if layouts and self.layout is not None and self.master is not None and on(self.layout.root.attrs.get("showMasterSp"), True):
            layouts.append((f"{id(self.master)}", self.master))
        for name, back in layouts:
            tree = back.root.first("p:cSld", "p:spTree") if back is not None and name not in self.deck.repeated else None
            self.deck.repeated.add(name)
            if tree is not None:
                self.leave("texts that a layout repeats on its slides", sum(_placeholder(x) is None and _written(x) for x, _ in _shapes(tree, "")))
        for link in dict.fromkeys(self.links.values()):
            if link.outside or not self.package.has(link.target):
                continue
            try:
                if link.kind == "notesSlide":
                    tree = self.package.tree(link.target, "p:notes").first("p:cSld", "p:spTree")
                    self.leave("notes of the speaker", tree is not None and any(((x := _placeholder(node)) is None or x.attrs.get("type") not in FIXED) and _written(node) for node, _ in _shapes(tree, "")))
                elif link.kind == "comments":
                    self.leave("comments", self._comments(link.target))
            except Malformed as error:
                self.problem("malformed", f"what belongs to a slide cannot be read, {error}", Place(link.target, self.page))

    def _comments(self, part: str) -> int:
        found, names = 0, Names()

        def start(raw: str, _: dict[str, str]) -> None:
            nonlocal found
            found += names(raw)[1] in ("cm", "reply")
        self.package.parse(part, start, lambda _: None, lambda _: None)
        return found


def _box(form: Node | None) -> tuple[int, int, int, int] | None:
    """Left, top, width and height of a shape, if they are said."""
    at, size = (form.first("a:off"), form.first("a:ext")) if form is not None else (None, None)
    if at is None or size is None:
        return None
    return whole(at.attrs.get("x"), 0, -(10**10), 10**10), whole(at.attrs.get("y"), 0, -(10**10), 10**10), whole(size.attrs.get("cx"), 0, 0, 10**10), whole(size.attrs.get("cy"), 0, 0, 10**10)


def _within(node: Node, frame: _Frame) -> _Frame:
    """A group counts its inside in a measure of its own."""
    form = node.first("p:grpSpPr", "a:xfrm")
    box = _box(form)
    at, size = (form.first("a:chOff"), form.first("a:chExt")) if form is not None else (None, None)
    if box is None or at is None or size is None:
        return frame
    wide, high = (box[n] / (whole(size.attrs.get(key), 0, 0, 10**10) or box[n] or 1) for n, key in ((2, "cx"), (3, "cy")))
    left, top = (box[n] - whole(at.attrs.get(key), 0, -(10**10), 10**10) * scale for n, key, scale in ((0, "x", wide), (1, "y", high)))
    return _Frame(frame.left + left * frame.wide, frame.top + top * frame.high, frame.wide * wide, frame.high * high)


def _mark(rule: Node) -> Node | None:
    return next((x for x in rule.nodes if x.tag in ("a:buNone", "a:buChar", "a:buAutoNum", "a:buBlip")), None)


def _typeface(rule: Node) -> str:
    look = rule.first("a:defRPr", "a:latin")
    return look.attrs.get("typeface", "") if look is not None else ""


def _written(node: Node) -> bool:
    return any(x.tag == "a:t" and x.text.strip() for x in node.walk())


def _names_columns(grid: Sequence[Sequence[Cell | None]]) -> bool:
    """Whether a first row that is not marked looks like names: words above numbers. Other programs lose the mark."""
    kinds = [[None if cell is None or not said(cell.pieces) else any(x.isdigit() for p in cell.pieces for x in p.text) for cell in row] for row in grid]
    return not any(kinds[0]) and any(x is not None for x in kinds[0]) and any(kinds[0][n] is False and all(x) for n in range(len(grid[0])) if (x := [row[n] for row in kinds[1:] if row[n] is not None]))


def _reach(cells: Sequence[Sequence[Node]], y: int, x: int) -> tuple[int, int]:
    """How many columns and rows a cell takes. Only cells that say to be covered count, whatever the first one claims."""
    row, node = cells[y], cells[y][x]
    wide = high = 1
    while wide < whole(node.attrs.get("gridSpan"), 1, 1, 1000) and x + wide < len(row) and on(row[x + wide].attrs.get("hMerge")):
        wide += 1
    while high < whole(node.attrs.get("rowSpan"), 1, 1, 10_000) and y + high < len(cells) and x < len(cells[y + high]) and on(cells[y + high][x].attrs.get("vMerge")):
        high += 1
    return wide, high
