"""Read PDF files: every word with its page and its box, in the order of reading.

A PDF only says where letters stand. If the file tells its structure, that is used. Otherwise `layout` finds out what belongs together.
What cannot be read is told with its page. Nothing that the file names is opened, and nothing in it is run.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
import re
from statistics import median
from typing import Any

from .direction import RIGHT
from .layout import POOR, UNTOLD, Block, Note, Sheet, Word, arrange, leftward, rows, write
from .pdf_content import ARTIFACT, Area, Drawn, Matrix, Painter, Picture, Run, around, spoken
from .pdf_fonts import UNKNOWN
from .pdf_objects import File, Ref, Stream
from .pdf_scans import Scan, moved, placed, scan
from .pdf_tags import MISSED, Key, Part, Tree, merged, wild
from .pdf_words import Level, blind, seen, words
from .scans import Recognize, Unrecognized
from .structured import Malformed
from .transcript import Place, Scribe, Transcript

VERSION = "1"
PAGES = 50_000
FEW = 12  # words beside the picture of a page, such as its number
OUTLINES = 100  # shapes on a page without letters
ONLY = "the text of this picture was not recognized"
_BRACKET = re.compile(r"[()\[\]{}«»]")
KINDS = {"Link": "links", "FileAttachment": "attached files", "Popup": "", "Widget": "", "Text": "comments", "Highlight": "comments", "Underline": "comments", "StrikeOut": "comments", "Squiggly": "comments",
         "Caret": "comments", "Ink": "comments", "FreeText": "comments", "Stamp": "comments", "Screen": "films and sounds", "Movie": "films and sounds", "Sound": "films and sounds", "RichMedia": "films and sounds"}


@dataclass(slots=True)
class Leaf:
    """A page. `base` leads from the places in the file to the page as a reader sees it."""

    number: int
    about: dict[str, Any]
    resources: Any
    base: Matrix
    width: float
    height: float
    ref: int = 0
    levels: list[Level] = field(default_factory=list)  # its words, by the direction in which they run
    rules: list[Area] = field(default_factory=list)
    pictures: list[Picture] = field(default_factory=list)
    photos: list[Area] = field(default_factory=list)  # what the program that recognized a picture took for a picture
    notes: list[Note] = field(default_factory=list)


def _leaves(file: File) -> tuple[list[Leaf], int | None]:
    """All pages in their order, and how many the file says it has."""
    root = file.at(file.trailer, "Root", "Pages")
    said = file.at(root, "Count")
    found: list[Leaf] = []
    seen: set[int] = set()
    waiting: list[tuple[Any, dict[str, Any]]] = [(file.table(file.trailer.get("Root")).get("Pages"), {})]
    while waiting and len(found) < PAGES:
        named, above = waiting.pop()
        number = named.number if type(named) is Ref else 0
        if number in seen:
            continue
        if number:
            seen.add(number)
        about = file.resolve(named)
        if not isinstance(about, dict):
            continue
        given = {**above, **{key: about[key] for key in ("Resources", "MediaBox", "CropBox", "Rotate") if about.get(key) is not None}}
        kids = file.resolve(about.get("Kids"))
        if isinstance(kids, list) and about.get("Type") != "Page":
            waiting += [(kid, given) for kid in reversed(kids[:PAGES])]
            file.spend(len(kids) * 200)
        else:
            found.append(_leaf(file, len(found) + 1, about, given, number))
    if not found:  # The tree is damaged, but its pages can still be there.
        for number, value in file.objects():
            if isinstance(value, dict) and value.get("Type") == "Page" and len(found) < PAGES:
                found.append(_leaf(file, len(found) + 1, value, value, number))
    return found, said if type(said) is int else None


def _leaf(file: File, number: int, about: dict[str, Any], given: dict[str, Any], ref: int) -> Leaf:
    def box(key: str) -> Area | None:
        values = file.numbers(given.get(key), 4)
        if not values:
            return None
        a, b, c, d = min(values[0], values[2]), min(values[1], values[3]), max(values[0], values[2]), max(values[1], values[3])
        return (a, b, c, d) if 1 <= c - a <= 100_000 and 1 <= d - b <= 100_000 else None
    paper = box("MediaBox") or (0.0, 0.0, 612.0, 792.0)
    crop = box("CropBox")
    if crop:
        both = max(paper[0], crop[0]), max(paper[1], crop[1]), min(paper[2], crop[2]), min(paper[3], crop[3])
        paper = both if both[0] < both[2] and both[1] < both[3] else paper
    a, b, c, d = paper
    turn = file.resolve(given.get("Rotate"))
    turn = turn % 360 if type(turn) is int else 0
    if turn == 90:
        base, wide, high = (0.0, 1.0, 1.0, 0.0, -b, -a), d - b, c - a
    elif turn == 180:
        base, wide, high = (-1.0, 0.0, 0.0, 1.0, c, -b), c - a, d - b
    elif turn == 270:
        base, wide, high = (0.0, -1.0, -1.0, 0.0, d, c), d - b, c - a
    else:
        base, wide, high = (1.0, 0.0, 0.0, -1.0, -a, d), c - a, d - b
    return Leaf(number, about, given.get("Resources"), base, wide, high, ref)


def _hidden(file: File) -> frozenset[int]:
    """The layers that are switched off when the file is opened."""
    layers = file.table(file.trailer, "Root", "OCProperties")
    usual = file.table(layers, "D")

    def refs(key: str, table: dict[str, Any]) -> set[int]:
        return {x.number for x in file.list(table, key) if type(x) is Ref}
    off = refs("OCGs", layers) - refs("ON", usual) if file.at(usual, "BaseState") == "OFF" else set()
    return frozenset(off | refs("OFF", usual))


def _contents(file: File, leaf: Leaf) -> bytes:
    """The commands of a page. They can be divided at any place between two words."""
    given = file.resolve(leaf.about.get("Contents"))
    parts = []
    for item in given[:10_000] if isinstance(given, list) else [given]:
        stream = file.resolve(item)
        if isinstance(stream, Stream):
            body, waiting, fault = file.unpack(stream)
            parts.append(body)
            if fault or waiting:
                leaf.notes.append(Note(f"a part of the page could not be read, because {fault or 'it is packed like a picture'}", Place(page=leaf.number), "malformed"))
        elif item is not None:
            leaf.notes.append(Note("a part of the page is missing in the file", Place(page=leaf.number), "malformed"))
    return b"\n".join(parts)


# Forms and annotations ------------------------------------------------------------------------------------------------


def _fields(file: File, painter: Painter, leaf: Leaf, left: Counter[str]) -> None:
    """The values of filled fields are drawn over the page. Everything else that is attached to it is only counted."""
    for item in file.list(leaf.about, "Annots")[:20_000]:
        about = file.table(item)
        kind = file.at(about, "Subtype")
        if kind != "Widget":
            left[KINDS.get(kind, "other annotations") if isinstance(kind, str) else "other annotations"] += 1
            continue
        flags = file.at(about, "F")
        if type(flags) is int and flags & 0x22 or painter._layer_off(about.get("OC")):
            left["form fields that cannot be seen"] += 1
            continue
        box = file.numbers(about.get("Rect"), 4)
        if not box:
            continue
        look = file.at(about, "AP", "N")
        if isinstance(look, dict):
            state = file.at(about, "AS")
            look = file.resolve(look.get(state)) if isinstance(state, str) else None
        rect = min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3])
        if isinstance(look, Stream):
            inner = file.numbers(look.about.get("BBox"), 4) or [0, 0, rect[2] - rect[0], rect[3] - rect[1]]
            matrix = tuple(map(float, file.numbers(look.about.get("Matrix"), 6) or (1, 0, 0, 1, 0, 0)))
            a, b, c, d = around(matrix, *inner)
            wide, high = (rect[2] - rect[0]) / (c - a) if c > a else 1.0, (rect[3] - rect[1]) / (d - b) if d > b else 1.0
            painter.over((wide, 0.0, 0.0, high, rect[0] - a * wide, rect[1] - b * high), look)
        else:
            value = _value(file, about)
            if value:
                painter.say(value, rect)


def _value(file: File, about: dict[str, Any]) -> str:
    """The text of a field that has no drawing. Fields inherit from the ones above them."""
    kind = value = None
    for _ in range(20):
        kind = kind or file.at(about, "FT")
        value = value if value is not None else file.at(about, "V")
        flags = file.at(about, "Ff")
        if type(flags) is int and flags & 1 << 13:  # A password.
            return ""
        above = file.at(about, "Parent")
        if not isinstance(above, dict):
            break
        about = above
    if kind not in ("Tx", "Ch"):
        return ""
    if isinstance(value, Stream):
        value = file.unpack(value, 1_000_000)[0]
    values = [file.resolve(x) for x in value] if isinstance(value, list) else [value]
    return "\n".join(spoken(x) for x in values if isinstance(x, bytes))


def _attached(file: File, left: Counter[str]) -> None:
    root = file.table(file.trailer, "Root")

    def names(table: Any) -> int:
        total, waiting, seen = 0, [table], 0
        while waiting and seen < 10_000:
            node = file.table(waiting.pop())
            seen += 1
            total += len(file.list(node, "Names")) // 2
            waiting += file.list(node, "Kids")[:10_000]
        return total
    left["attached files"] += names(file.at(root, "Names", "EmbeddedFiles"))
    left["scripts"] += names(file.at(root, "Names", "JavaScript"))
    for action in (file.table(root, "OpenAction"), *map(file.table, file.table(root, "AA").values())):
        left["scripts"] += file.at(action, "S") == "JavaScript"


# Pages ----------------------------------------------------------------------------------------------------------------


def _covers(pictures: Iterable[Picture], leaf: Leaf) -> float:
    """How much of the page is covered by pictures. Those that lie over each other count twice, but never more than the page."""
    return min(1.0, sum((p.box[2] - p.box[0]) * (p.box[3] - p.box[1]) for p in pictures) / (leaf.width * leaf.height))


def _unseen(leaf: Leaf, drawn: Drawn) -> None:
    """Invisible text is what a program recognized in the picture below it, or it is hidden."""
    hidden = [r for r in drawn.runs if r.unseen]
    if not hidden:
        return
    boxes = [p.box for p in drawn.pictures]

    def over(run: Run) -> bool:
        x, y = seen((run.start + run.end) / 2, run.base - 0.3 * run.size, run.angle)
        return any(a <= x <= c and b <= y <= d for a, b, c, d in boxes)
    lost = {id(r) for r in hidden if not over(r)}
    if lost:
        drawn.left["words that are drawn without being seen"] += sum(r.text != " " for r in hidden if id(r) in lost)
        drawn.runs = [r for r in drawn.runs if id(r) not in lost]
    if any(id(r) not in lost and r.text != " " for r in hidden):
        leaf.notes.append(Note(UNTOLD, Place(page=leaf.number)))


def _waiting(leaf: Leaf, drawn: Drawn) -> list[Picture]:
    """The pictures whose text nobody has read yet."""
    large = [p for p in drawn.pictures if _covers([p], leaf) > 0.02]
    if not large or any(r.unseen for r in drawn.runs):
        return []
    count = sum(len(r.text.split()) for r in drawn.runs)
    return large if not count or count < FEW and _covers(large, leaf) >= 0.5 else []


def _recognized(file: File, leaf: Leaf, drawn: Drawn, recognize: Recognize | None, scribe: Scribe) -> list[Word]:
    """Ask for the text of pictures. Its words get their place on the page and are read like all others."""
    found: list[Word] = []
    for picture in _waiting(leaf, drawn):
        given = scan(file, leaf.number, picture.box, picture.source, picture.matrix, leaf.resources)
        sheet, why = None, given.reason
        if recognize and given.data:
            try:
                sheet = next(iter(recognize(given.data)), None)
                why = "" if sheet else "the program told nothing about it"
            except Unrecognized as error:
                why = str(error)
        drawn.pictures.remove(picture)  # What is told below is no picture that only illustrates something.
        if sheet is None:
            leaf.notes.append(Note(ONLY + (f", because {why}" if why else ""), Place(page=leaf.number, box=given.box)))
            scribe.pictures += bool(given.data)  # Nobody has to try the others again.
            continue
        drawn.left["pictures in which no text was found"] += not sheet.words
        sure = [w.confidence for w in sheet.words if w.confidence is not None]
        if given.turn and sure and median(sure) < POOR:
            leaf.notes.append(Note(f"this picture is stored turned by {given.turn} degrees and its words were hardly recognized. The program has to find the direction of a text by itself", Place(page=leaf.number, box=given.box)))
        matrix, large = placed(picture.matrix, sheet.width or given.width, sheet.height or given.height)
        found += [replace(w, box=moved(w.box, matrix), size=w.size * large, base=None, place=None, confidence=0 if w.confidence is None else w.confidence) for w in sheet.words]
        drawn.rules += [moved(r, matrix) for r in sheet.rules]
        leaf.photos += [moved(x, matrix) for x in sheet.photos]
    return found


def _bands(paints: Iterable[Area], leaf: Leaf) -> list[Area]:
    """The upper and lower edges of coloured areas behind text, such as the head of a table. They divide it like lines. Areas beside each other count as one."""
    rows: dict[tuple[int, int], list[Area]] = {}
    for area in paints:
        if 6 < area[3] - area[1] < 0.5 * leaf.height:
            rows.setdefault((round(area[1]), round(area[3])), []).append(area)
    found = []
    for (top, bottom), areas in rows.items():
        areas.sort()
        left, right = areas[0][0], areas[0][2]
        for a, _, c, _ in [*areas[1:], (float("inf"), 0.0, 0.0, 0.0)]:
            if a <= right + 1.5:
                right = max(right, c)
                continue
            if right - left >= 0.3 * leaf.width:
                found += [(left, top, right, top), (left, bottom, right, bottom)]
            left, right = a, c
    return found


def _unknown(leaf: Leaf) -> None:
    """Signs whose letters the file does not tell. If a page is full of them, one place is enough."""
    found = [w for level in leaf.levels for w in level.words if UNKNOWN in w.text]
    for group in [[w] for w in found] if len(found) <= 5 else [found]:
        count = sum(w.text.count(UNKNOWN) for w in group)
        boxes = [w.place or w.box for w in group]
        box = round(min(b[0] for b in boxes)), round(min(b[1] for b in boxes)), round(max(b[2] for b in boxes)), round(max(b[3] for b in boxes))
        words_ = f" in {len(group):,} words" if len(group) > 1 else ""
        leaf.notes.append(Note(f"the file does not say which letters {count:,} signs{words_} stand for" if count > 1 else "the file does not say which letter a sign stands for", Place(page=leaf.number, box=box)))


def _read(file: File, painter: Painter, leaf: Leaf, recognize: Recognize | None, scribe: Scribe, left: Counter[str]) -> bool:
    """Find the words of one page. Returns whether the way in which it is drawn hides the order of its words."""
    drawn = painter.page(_contents(file, leaf), leaf.resources, leaf.base, leaf.width, leaf.height)
    _fields(file, painter, leaf, left)
    _unseen(leaf, drawn)
    extra = _recognized(file, leaf, drawn, recognize, scribe)
    leaf.levels = words(drawn, leaf.width, leaf.height)
    file.spend(8000 * sum(len(x.words) for x in leaf.levels))
    if extra:
        flat = next((x for x in leaf.levels if not x.angle), None)
        if flat is None:
            leaf.levels.insert(0, flat := Level(0, width=leaf.width, height=leaf.height))
        flat.words += extra
        flat.marks += [None] * len(extra)
    if not leaf.levels and not drawn.pictures and drawn.shapes >= OUTLINES:
        leaf.notes.append(Note(f"it holds {drawn.shapes:,} drawn shapes and no letters, so its text may be drawn as shapes", Place(page=leaf.number)))
    boxes = {p.box for p in drawn.pictures}
    leaf.rules, leaf.pictures = drawn.rules + _bands((p for p in drawn.paints if p not in boxes), leaf), drawn.pictures
    leaf.notes += [Note(x, Place(page=leaf.number), "malformed") for x in dict.fromkeys(drawn.faults)]
    _unknown(leaf)
    left.update(drawn.left)
    return blind(drawn)


# Structure ------------------------------------------------------------------------------------------------------------


def _parts(leaves: Iterable[Leaf], skipped: set[int]) -> dict[Key, Part]:
    """The marked parts of all pages, for the structure that names them."""
    found: dict[Key, Part] = {}
    for leaf in leaves:
        if leaf.number in skipped:
            continue
        for n, level in enumerate(leaf.levels):
            for word, mark in zip(level.words, level.marks):
                if type(mark) is tuple:
                    key = leaf.number, *mark
                    if key not in found:
                        found[key] = Part()
                    found[key].words.append((n, word))
        for picture in leaf.pictures:
            if type(picture.mark) is tuple:
                found.setdefault((leaf.number, *picture.mark), Part()).pictures.append(picture.box)
    return found


def _shapes(leaves: Iterable[Leaf], rights: dict[int, bool]) -> bool:
    """Whether the brackets of this file are named by their shape. In a line to the left, the one that opens looks like the one that closes, and some programs write down what it looks like."""
    shape = letter = 0
    for leaf in leaves:
        if any(RIGHT.search(w.text) and _BRACKET.search(w.text) for level in leaf.levels for w in level.words) and rights[leaf.number]:
            for drawn in ("".join(w.drawn) for level in leaf.levels for w in level.words):
                for bracket in _BRACKET.finditer(drawn):
                    before, after = RIGHT.match(drawn[bracket.start() - 1:bracket.start()]), RIGHT.match(drawn[bracket.end():bracket.end() + 1])
                    if bool(before) != bool(after):
                        shape += bool(after) == (bracket[0] in "([{«")
                        letter += bool(after) != (bracket[0] in "([{«")
    return shape > letter


def _structure(file: File, leaves: list[Leaf], left: Counter[str], turned: bool, rights: dict[int, bool]) -> tuple[list[Block], dict[Key, Part], set[int]]:
    """What the file tells about its structure, the parts that this does not name, and the pages that it covers."""
    if not isinstance(file.at(file.trailer, "Root", "StructTreeRoot"), dict):
        return [], {}, set()
    numbers = {leaf.ref: leaf.number for leaf in leaves if leaf.ref}
    skipped: set[int] = set()
    for _ in range(4):
        parts = _parts(leaves, skipped)
        counts: Counter[int] = Counter()
        missed: Counter[int] = Counter()
        for key, part in parts.items():
            counts[key[0]] += len(part.words)
        for leaf in leaves:
            missed[leaf.number] = sum(mark is None for level in leaf.levels for mark in level.marks)
            counts[leaf.number] += missed[leaf.number]
        named = {key[0] for key in parts}
        tree = Tree(file, numbers, parts, rights, turned)
        blocks = tree.walk()
        for key, part in parts.items():
            missed[key[0]] += len(part.words)
        bad = (wild(blocks) | {n for n in counts if missed[n] > MISSED * counts[n]}) & named
        if not bad:
            left.update(tree.left)
            return blocks, parts, named
        skipped |= bad
    return [], {}, set()


def _sides(file: File, leaves: list[Leaf]) -> dict[int, bool]:
    """Which pages are read to the left. A page that does not tell it follows the one before. The first ones follow the first that tells it, or the language of the file."""
    told: dict[int, bool | None] = {}
    for leaf in leaves:
        words = [w for level in leaf.levels for w, mark in zip(level.words, level.marks) if mark != ARTIFACT]
        if any(RIGHT.search(w.text) for w in words):
            told[leaf.number] = leftward(rows(words))
    language = file.at(file.trailer, "Root", "Lang")
    before = isinstance(language, bytes) and spoken(language)[:2].casefold() in ("ar", "fa", "he", "ur")
    before = next((side for side in told.values() if side is not None), before)
    sides = {}
    for leaf in leaves:
        side = told.get(leaf.number)
        before = before if side is None else side
        sides[leaf.number] = before and leaf.number in told
    return sides


def _rest(leaf: Leaf, parts: dict[Key, Part], covered: bool, left: Counter[str], turned: bool, right: bool) -> list[Sheet]:
    """The page with everything that the structure does not name. Its first sheet carries what has to be told about the page."""
    def free(mark: Any) -> bool:
        return not covered or ((leaf.number, *mark) in parts if type(mark) is tuple else mark != ARTIFACT)
    sheets = []
    for level in leaf.levels:
        kept = [w for w, mark in zip(level.words, level.marks) if free(mark)] if covered else level.words
        if covered:
            left["words that the file marks as decoration"] += sum(mark == ARTIFACT for mark in level.marks)
        if kept:
            rules = [level.turn(r) for r in leaf.rules] if level.angle % 90 == 0 else []
            sheets.append(Sheet(level.width, level.height, kept, rules, turned=turned, number=leaf.number, aside=bool(sheets), around=right))
    if not sheets:
        sheets.append(Sheet(leaf.width, leaf.height, (), number=leaf.number))
    sheets[0].pictures = [p.box for p in leaf.pictures if free(p.mark)]
    sheets[0].photos, sheets[0].notes = leaf.photos, leaf.notes
    return sheets


def read_pdf(data: bytes, recognize: Recognize | None = None) -> Transcript:
    """Read a file. `recognize` is asked for the text of pages that hold only a picture."""
    file = File(data)
    scribe = Scribe("pdf", VERSION, unit="page")
    leaves, said = _leaves(file)
    if not leaves:
        raise Malformed("it holds no page")
    if said is not None and said != len(leaves):
        scribe.problem("malformed", f"the file says that it has {said:,} pages, but {len(leaves):,} were found")
    painter = Painter(file, _hidden(file))
    left: Counter[str] = Counter()
    _attached(file, left)
    if any([_read(file, painter, leaf, recognize, scribe, left) for leaf in leaves]):
        for leaf in leaves:
            for level in leaf.levels:
                for word in level.words:
                    word.loose = True
    rights = _sides(file, leaves)
    turned = _shapes(leaves, rights)
    blocks, parts, covered = _structure(file, leaves, left, turned, rights)
    sheets = [sheet for leaf in leaves for sheet in _rest(leaf, parts, leaf.number in covered, left, turned, rights[leaf.number])]
    for kind, count in left.items():
        if kind:
            scribe.leave(kind, count)
    others = arrange(scribe, sheets)
    write(scribe, merged(blocks, others) if blocks else others)
    return scribe.done(len(leaves))


def scans(data: bytes) -> list[Scan]:
    """The pictures of all pages whose text has to be recognized first."""
    file = File(data)
    painter = Painter(file, _hidden(file))
    found = []
    for leaf in _leaves(file)[0]:
        drawn = painter.page(_contents(file, leaf), leaf.resources, leaf.base, leaf.width, leaf.height)
        found += [scan(file, leaf.number, p.box, p.source, p.matrix, leaf.resources) for p in _waiting(leaf, drawn)]
    return found
