"""Shapes, pictures and diagrams. Word, Excel and PowerPoint store them in the same way."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
import re
from typing import Protocol

from .office import Node, Package, Relation, chosen, fixed, linear, moved, on, signs, whole
from .structured import Malformed
from .transcript import Piece, Place

COMPLEX = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")  # letters of Arabic, Hebrew and their neighbours. They use a font of their own.
STRUCK = "texts that are crossed out"
UNSEEN = "hidden pictures and shapes"
PLAIN = "pictures without an alternative text"
ADORNING = "pictures that only decorate"
FOOTERS = "dates, footers and numbers of slides"
POINTS = 100_000


class Report(Protocol):
    def leave(self, kind: str, count: int = 1) -> None: ...

    def problem(self, reason: str, detail: str, place: Place = ...) -> None: ...


def alternative(node: Node | None, path: str) -> tuple[str, str]:
    """The alternative text of a picture or shape, and where it stands."""
    for key in ("descr", "title"):
        if node is not None and (text := node.attrs.get(key, "")).strip():
            return text, f"{path}/@{key}"
    return "", path


def unseen(node: Node | None) -> bool:
    return node is not None and on(node.attrs.get("hidden"))


def adorning(node: Node | None) -> bool:
    """Whether the author said that a picture says nothing."""
    listed = node.first("a:extLst") if node is not None else None
    return listed is not None and any(on(x.attrs.get("val"), True) for x in listed.walk() if x.tag == "adec:decorative")


def formula(node: Node, place: Place, report: Report) -> str:
    """The text of a formula if it is a plain line. Otherwise a sign that something stands here, so that the sentence is not read as whole."""
    if (text := linear(node)) is not None:
        return text
    report.problem("unsupported", "a formula is not read", place)
    return "\ufffc"


def line(node: Node, place: Place, report: Report, *, moving: bool = False, usual: str = "") -> list[Piece]:
    """The text of one paragraph. `usual` is the font of what names none. `moving` leaves out the numbers and dates that a program fills in, if nothing else stands there."""
    pieces: list[Piece] = []
    filled = dated = other = False
    for item in node.nodes:
        if item.tag == "mc:AlternateContent":
            option = chosen(item)
            item = next((x for x in option.nodes), item) if option is not None else item
        if item.tag == "a:br":
            pieces.append(Piece("\n", place))
        elif item.tag in ("a:r", "a:fld"):
            text = "".join(x.text for x in item.all("a:t"))
            look = item.first("a:rPr")
            attrs = look.attrs if look is not None else {}
            if not text:
                continue
            if attrs.get("strike") in ("sngStrike", "dblStrike"):
                report.leave(STRUCK)
                continue
            if item.tag == "a:fld":
                kind = item.attrs.get("type", "").casefold()
                if kind.startswith("datetime"):
                    dated = True
                    continue
                filled, other = filled or kind == "slidenum", other or kind != "slidenum"
            elif text.strip():
                other = True
            font = _font(look, text) or usual
            text, lost = signs(text, font)
            if lost:
                report.problem("unsupported", "a sign has no known letter", place)
            if raised := whole(attrs.get("baseline", "").rstrip("%") or None, 0, -(10**6)):
                text = moved(text, raised > 0)
            pieces.append(Piece(text, place, fixed(font)))
        elif item.tag == "a14:m":
            pieces.append(Piece(formula(next((x for x in item.nodes), item), place, report), place))
            other = True
        elif item.tag not in ("a:pPr", "a:endParaRPr") and any(x.name == "t" and x.text.strip() for x in item.walk()):
            report.problem("unsupported", f"text in an element {item.name} is not read", place)
    if moving and not other and (filled or dated):
        report.leave(FOOTERS)
        return []
    if dated:
        report.problem("unsupported", "a date that a program fills in anew each time is not read", place)
    return pieces


def _font(look: Node | None, text: str) -> str:
    if look is None:
        return ""
    name = lambda tag: x.attrs.get("typeface", "") if (x := look.first(tag)) is not None else ""  # noqa: E731
    if signs(text)[1] and name("a:sym"):
        return name("a:sym")
    return name("a:cs") if COMPLEX.search(text) else name("a:latin")


def diagram(package: Package, links: Mapping[str, Relation], node: Node, page: int | None, report: Report, place: Place) -> Iterator[tuple[int, str, list[Piece]]]:
    """The entries of a diagram as a list: how deep each one stands, its ID and its text. Their order is the one that the text pane of the diagram shows."""
    source = links.get(node.attrs.get("r:dm", ""))
    if source is None or source.outside or not package.has(source.target):
        report.problem("malformed", "the text of a diagram is missing", place)
        return
    try:
        root = package.tree(source.target, "dgm:dataModel")
    except Malformed as error:
        report.problem("malformed", f"a diagram cannot be read, {error}", place)
        return
    points, below = {}, {}
    for number, group in enumerate(root.all("dgm:ptLst"), 1):
        for point in group.all("dgm:pt"):
            points[point.attrs.get("modelId", "")] = point, f"/ptLst[{number}]/{point.step}"
    for group in root.all("dgm:cxnLst"):
        for link in group.all("dgm:cxn"):
            if link.attrs.get("type", "parOf") == "parOf":
                below.setdefault(link.attrs.get("srcId", ""), []).append((whole(link.attrs.get("srcOrd")), link.attrs.get("destId", "")))
    waiting = [(0, key) for key, (point, _) in points.items() if point.attrs.get("type") == "doc"]
    seen, entries = set(), []
    while waiting:
        depth, key = waiting.pop()
        if key in seen or key not in points or len(seen) > POINTS:
            continue
        seen.add(key)
        point, path = points[key]
        if point.attrs.get("type", "node") in ("node", "asst"):
            entries.append((min(depth, 50), key, _words(point, Place(f"{source.target} {path}", page), report)))
        waiting += [(depth + 1, child) for _, child in sorted(below.get(key, ()), key=lambda x: x[0], reverse=True)]
    yield from ((depth, key, pieces) for depth, key, pieces in entries if any(x.text.strip() for x in pieces))
    rest = [Place(f"{source.target} {path}", page) for key, (point, path) in points.items() if key not in seen and point.attrs.get("type", "node") != "pres" and _written(point)]
    if rest:
        report.problem("unsupported", f"{len(rest)} text{'s' if len(rest) > 1 else ''} beside the entries of a diagram {'are' if len(rest) > 1 else 'is'} not read", rest[0])


def _written(point: Node) -> bool:
    return any(x.tag == "a:t" and x.text.strip() for x in point.walk())


def _words(point: Node, place: Place, report: Report) -> list[Piece]:
    pieces: list[Piece] = []
    for body in point.all("dgm:t"):
        for part in body.all("a:p"):
            pieces += [*line(part, Place(f"{place.where}/{body.step}/{part.step}", place.page), report), Piece("\n", place)]
    return pieces
