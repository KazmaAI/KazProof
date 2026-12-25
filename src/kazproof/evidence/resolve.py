"""Find the exact place a selector names in a snapshot, and follow it only when one answer exists."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
import re
from typing import Any

from ..domain.errors import InvalidInput
from ..domain.records import Evidence, Locator, Selector
from ..domain.wire import digest, digest_bytes, plain
from ..extract.align import align, carry
from ..extract.api import operations
from ..extract.regions import Document
from ..extract.structured import lookup
from ..extract.text import Text, find, fold, squash, text_digest
from ..sources import select
from ..sources.manifest import Difference, diff
from .receipts import read_receipts
from .view import Unreadable, View

EXCERPT = 800
_WILD = ("*", "?")
_WHOLE = re.compile(r"\w[\u064b-\u065f]*\|[\u064b-\u065f]*\w|\d[.,\u066b\u066c]\|\d|\d\|[.,\u066b\u066c]\d")  # the bar stands where a hit begins or ends


@dataclass(frozen=True)
class Resolution:
    status: str  # resolved, moved, ambiguous, missing or inaccessible
    detail: str = ""
    locator: Locator | None = None
    content: str | None = None
    observed: Any = None
    excerpt: str = ""
    dependencies: Mapping[str, str] = field(default_factory=dict)
    candidates: tuple[str, ...] = ()
    page: str | None = None  # the file that was searched, when it is not where the content was last found

    @property
    def found(self) -> bool:
        return self.status in ("resolved", "moved")


@dataclass(frozen=True)
class Prior:
    """The last accepted resolution and a snapshot in which it holds.

    `latest` is the newest snapshot looked at since the place was lost. Only content that is new since then can be the lost one.
    """

    view: View
    locator: Locator
    content: str | None
    latest: View | None = None
    page: str | None = None  # path in `latest`, if the file was renamed after the loss

    @property
    def seen(self) -> View:
        return self.latest or self.view

    @classmethod
    def of(cls, view: View, evidence: Evidence) -> Prior | None:
        return cls(view, evidence.locator, evidence.content_digest) if evidence.locator and evidence.locator.path else None


@dataclass(frozen=True)
class Hit:
    start: int
    end: int
    observed: Any
    content: str
    chain: tuple[str, ...] = ()
    dependencies: Mapping[str, str] = field(default_factory=dict)
    pointer: str | None = None


def _lines(text: Text) -> list[str]:
    return [text.line(n).rstrip() for n in range(1, text.line_count + 1)]


def carried(prior: Prior, view: View, path: str, start: int, end: int) -> tuple[int, int, bool] | None:
    """Where an inclusive old line range is now, and whether its text is unchanged."""
    old_path = prior.locator.path
    before, after = prior.view.text(old_path), view.text(path)
    if before is after or before.text == after.text:
        return start, end, True
    cache = view.alignments
    name = (prior.view.snapshot, old_path, path)
    if name not in cache:
        cache[name] = align(_lines(before), _lines(after))
    moved = carry(cache[name], start - 1, end)
    return None if moved is None else (moved[0] + 1, moved[1], moved[2])


def changes(prior: Prior, view: View) -> Difference:
    cache = view.differences
    if prior.seen.snapshot not in cache:
        cache[prior.seen.snapshot] = diff(prior.seen.manifest, view.manifest)
    return cache[prior.seen.snapshot]


# One function per selector form. Each yields every place that matches ------------------------

def _chain(document: Document, position: int) -> tuple[str, ...]:
    chain: tuple[str, ...] = ()
    for names, start, _, _ in document.sections():
        if start > position:
            break
        chain = names
    return chain


def quotes(view: View, path: str, quote: str) -> list[Hit]:
    """A quote as a reader sees it. Markup inside the sentence does not hide it, comments do not count. A whole row of a table is a quote as well."""
    text = view.text(path)
    content, wanted = text_digest(quote), squash(quote)
    if not view.is_document(path):
        return [Hit(a, b, text.text[a:b], content) for a, b in text.find(quote)] if wanted in view.searchable(path)[0] else []
    document = view.document(path)
    hits: list[Hit] = []
    for block, plain_text in zip(document.blocks, view.searchable(path), strict=True):
        if wanted not in plain_text or block.status != "parsed" or block.form in ("link", "metadata"):
            continue
        for a, b in find(block.text, quote):
            start, end = block.source(a, b)
            whole = digest([squash(block.text), dict(block.attrs).get("notice")])
            hits.append(Hit(start, end, squash(block.text[a:b]), content, block.heading,
                            {"block": whole, "heading": digest(list(block.heading))}))
    if not hits:
        left_out = [(b.start, b.end) for b in document.blocks if b.status != "parsed" or b.form in ("link", "metadata")]
        for a, b in text.find(quote):
            if not any(s <= a and b <= e for s, e in left_out):
                chain = _chain(document, a)
                hits.append(Hit(a, b, squash(text.text[a:b]), content, chain, {"heading": digest(list(chain))}))
    if not hits:
        hits = [Hit(x.start, x.end, x.text, content, x.heading, {"heading": digest(list(x.heading))}) for x in view.rows(path) if x.is_said(wanted)]
    return [h for h in hits if not any(o is not h and o.start <= h.start and h.end <= o.end and (o.start, o.end) != (h.start, h.end) for o in hits)]


def cut(text: str, start: int, end: int) -> bool:
    """Whether a hit begins or ends within a word or a number. The 30 in 300 or in 30.5 is another number."""
    return any(0 < at < len(text) and _WHOLE.search(text[max(0, at - 3):at] + "|" + text[at:at + 3]) for at in (start, end))


def wording(view: View, where: Locator, recorded: str | None) -> str:
    """The text at a place as a reader sees it, or with its markup if the statement was recorded that way."""
    text = view.text(where.path)
    data = view.body(where.path)
    start = len(data[text.offset:where.start_byte].decode(text.encoding, "replace"))
    raw = data[where.start_byte:where.end_byte].decode(text.encoding, "replace")
    if view.is_document(where.path):
        for block in view.document(where.path).blocks:
            if block.status == "parsed" and block.runs and block.start <= start and start + len(raw) <= block.end and block.form not in ("link", "metadata"):
                shown = squash(block.shown(start, start + len(raw)))
                if shown and (recorded == text_digest(shown) or recorded != text_digest(raw)):
                    return shown
        if recorded != text_digest(raw) and (row := next((x for x in view.rows(where.path) if (x.start, x.end) == (start, start + len(raw))), None)) is not None:
            return spaced if recorded == text_digest(spaced := " ".join(row.cells)) else row.text
    return raw


def _quote(selector: Selector, view: View, path: str, prior: Prior | None) -> Iterable[Hit]:
    return quotes(view, path, selector.quote or "")


def _file(selector: Selector, view: View, path: str, prior: Prior | None) -> Iterable[Hit]:
    entry = view.entry(path)
    view.data(path)
    yield Hit(0, 0, {"size": entry.size}, entry.blob)


def _lined(view: View, path: str) -> None:
    if view.transcript(path) is not None:
        raise Unreadable("this file has no lines or bytes of text, use a quote, heading, cell or page selector")


def _range(selector: Selector, view: View, path: str, prior: Prior | None) -> Iterable[Hit]:
    _lined(view, path)
    text = view.text(path)
    start, end = selector.lines
    if prior is not None and prior.locator.start_line:
        start, end = prior.locator.start_line, prior.locator.end_line
        place = carried(prior, view, path, start, end)
        if place is None:
            yield from _moved_lines(prior, text, start, end)
            return
        start, end = place[0], place[1]
    if end <= text.line_count:
        body = "\n".join(text.line(n).rstrip() for n in range(start, end + 1))
        yield Hit(text.starts[start - 1], text.ends[end - 1], body, digest_bytes(body.encode("utf-8")))


def _moved_lines(prior: Prior, text: Text, start: int, end: int) -> Iterator[Hit]:
    """Deleted here. Follow the block only when it is distinctive enough to compare elsewhere in the file."""
    old = [prior.view.text(prior.locator.path).line(n).rstrip() for n in range(start, end + 1)]
    if len("".join(old).strip()) < 12:
        return
    lines, body = _lines(text), "\n".join(old)
    for at in range(len(lines) - len(old) + 1):
        if lines[at:at + len(old)] == old:
            yield Hit(text.starts[at], text.ends[at + len(old) - 1], body, digest_bytes(body.encode("utf-8")))


def _bytes(selector: Selector, view: View, path: str, prior: Prior | None) -> Iterable[Hit]:
    _lined(view, path)
    data = view.data(path)
    start, end = selector.lines
    if end <= len(data):
        text = view.text(path)
        part = data[start - 1:end]
        first = len(data[text.offset:max(text.offset, start - 1)].decode(text.encoding, "ignore"))
        yield Hit(first, first + len(part.decode(text.encoding, "ignore")), part.decode(text.encoding, "replace"), digest_bytes(part))


def _heading(selector: Selector, view: View, path: str, prior: Prior | None) -> Iterable[Hit]:
    document = view.document(path)
    wanted = [fold(p) for p in selector.key.split(" > ")]
    for chain, start, end, block in document.sections():
        named = selector.key.startswith("#") and dict(block.attrs).get("id") == selector.key[1:]
        if named or [fold(p) for p in chain[-len(wanted):]] == wanted:
            body = document.visible(start, end)
            yield Hit(start, end, body[:4000], text_digest(body), chain[:-1], {"heading": digest(list(chain[:-1]))})


def _key(selector: Selector, view: View, path: str, prior: Prior | None) -> Iterable[Hit]:
    root = view.node(path)
    document = view.document(path) if view.media_type(path) == "text/markdown" else None
    shift = document.text.starts[1] if document else 0
    for node in lookup(root, selector.key):
        value = node.plain()
        yield Hit(node.start + shift, node.end + shift, value, digest(value), pointer=selector.key)


def _symbol(selector: Selector, view: View, path: str, prior: Prior | None) -> Iterable[Hit]:
    for symbol in view.module(path).find(selector.key):
        yield Hit(symbol.start, symbol.end, symbol.observed, symbol.digest, pointer=symbol.name)


def _element(selector: Selector, view: View, path: str, prior: Prior | None) -> Iterable[Hit]:
    for node in view.page(path).select(selector.key):
        shown = squash(node.text())
        yield Hit(node.start, node.end, shown, digest([node.tag, shown]), pointer=selector.key)


def _cell(selector: Selector, view: View, path: str, prior: Prior | None) -> Iterable[Hit]:
    """`Basic | Price` names the row by its first cell and the column by its header. In a file without lines the name of the place does as well, such as `Prices!B4`."""
    row, sep, column = (p.strip() for p in selector.key.partition("|"))
    document, read = view.document(path), view.transcript(path)
    if not sep:
        if read is None:
            raise InvalidInput("a cell key names a row and a column, such as `Basic | Price`")
        for block in document.blocks:
            if block.form == "cell" and block.text and read.area(block.start, block.end).pointer == selector.key:
                shown = squash(block.text)
                yield Hit(block.start, block.end, shown, text_digest(shown), block.heading)
        return
    if document.data is not None and document.form == "data":
        for item in document.data.items:
            cells = list(item.members.items())
            if cells and str(cells[0][1].value) == row and column in item.members:
                node = item.members[column]
                yield Hit(node.start, node.end, node.value, digest(node.value), pointer=selector.key)
        return
    for block in document.blocks:
        if block.form == "cell" and not block.attrs.get("header") and fold(block.attrs["row_name"]) == fold(row) \
                and fold(block.attrs["column_name"]) == fold(column):
            shown = squash(block.text)
            yield Hit(block.start, block.end, shown, text_digest(shown), block.heading, pointer=selector.key)


def _page(selector: Selector, view: View, path: str, prior: Prior | None) -> Iterable[Hit]:
    document = view.document(path)
    first, last = selector.lines
    parts = [b for b in document.blocks if b.attrs.get("page") and first <= b.attrs["page"] <= last]
    if parts:
        body = "\n".join(squash(b.text) for b in parts if b.status == "parsed")
        yield Hit(parts[0].start, parts[-1].end, body[:4000], text_digest(body))


def _receipt(selector: Selector, view: View, path: str, prior: Prior | None) -> Iterable[Hit]:
    text = view.text(path)
    try:
        results = read_receipts(view.data(path), view.media_type(path))
    except InvalidInput as error:
        raise Unreadable(str(error)) from None
    for result in results:
        if result.name == selector.key:
            facts = {k: v for k, v in result.facts.items() if v is not None}
            start = text.starts[min(result.line, text.line_count) - 1]
            yield Hit(start, text.ends[min(result.line, text.line_count) - 1], facts, digest(facts), pointer=result.name)


FORMS: dict[str, Callable[[Selector, View, str, Prior | None], Iterable[Hit]]] = {
    "file": _file, "lines": _range, "bytes": _bytes, "quote": _quote, "heading": _heading, "key": _key, "symbol": _symbol,
    "element": _element, "cell": _cell, "page": _page, "receipt": _receipt}


# Whole-tree questions -----------------------------------------------------------------------

def _keys(view: View, path: str) -> Iterator[str]:
    yield from (k for k, _ in view.node(path).leaves())


def _symbols(view: View, path: str) -> Iterator[str]:
    yield from (s.name for s in view.module(path).symbols if s.public)


def _headings(view: View, path: str) -> Iterator[str]:
    yield from (" > ".join(chain) for chain, *_ in view.document(path).sections())


INVENTORIES: dict[str, Callable[[View, str], Iterator[str]]] = {
    "files": lambda view, path: iter((path,)), "keys": _keys, "symbols": _symbols, "headings": _headings,
    "operations": lambda view, path: (name for name, _ in operations(view.node(path)))}


def _chosen(selector: Selector, view: View) -> list[str]:
    if any(c in selector.path for c in _WILD):
        return [p for p in view.entries if select.matches(selector.path, p)]
    return [selector.path] if selector.path in view.entries else []


def _across(selector: Selector, view: View) -> Resolution:
    paths = _chosen(selector, view)
    if view.manifest.gaps and (blocked := view.hidden(selector.path.partition("*")[0])):
        return Resolution("inaccessible", blocked)
    unread = [p for p in paths if view.entries[p].blob is None]
    if unread:
        return Resolution("inaccessible", f"{unread[0]} was not read ({view.entries[unread[0]].status})")
    where = Locator(path=selector.path if not any(c in selector.path for c in _WILD) else None, pointer=selector.key)
    if selector.form == "inventory":
        reader = INVENTORIES.get(selector.key)
        if reader is None:
            return Resolution("inaccessible", f"unknown inventory {selector.key}, expected one of {', '.join(INVENTORIES)}")
        try:
            names = sorted({n for p in paths for n in reader(view, p)})
        except InvalidInput as error:
            return Resolution("inaccessible", str(error))
        return Resolution("resolved", f"{len(names)} names in {len(paths)} files", where, digest(names), names, ", ".join(names)[:EXCERPT])
    kind, sep, wanted = selector.key.partition(":")
    if not sep or kind not in ("quote", "key", "symbol", "file"):
        return Resolution("inaccessible", "an absence key starts with quote:, key:, symbol: or file:")
    if kind == "file":
        present = [p for p in view.entries if select.matches(wanted, p)]
        return Resolution("resolved", f"{len(present)} files match", where, digest([not present]), not present, ", ".join(present)[:EXCERPT])
    probe = replace(selector, form=kind, key=wanted if kind != "quote" else None, quote=wanted if kind == "quote" else None)
    places = []
    for path in paths:
        try:
            places += [f"{path}:{view.text(path).line_of(h.start)}" for h in FORMS[kind](probe, view, path, None)]
        except InvalidInput as error:
            return Resolution("inaccessible", f"{path}: {error}")
    return Resolution("resolved", f"{len(places)} matches in {len(paths)} files", where, digest([not places]), not places, ", ".join(places)[:EXCERPT])


def _interface(selector: Selector, view: View) -> Resolution:
    """A part of a command line, which several files can define together."""
    if view.manifest.gaps and (blocked := view.hidden("")):
        return Resolution("inaccessible", blocked)
    found = view.interface().describe(selector.key) if selector.form == "interface" else view.interface().try_command(selector.key)
    if found.status != "resolved":
        return Resolution(found.status, found.detail)
    try:
        content = digest(plain(found.observed))
    except InvalidInput as error:
        return Resolution("inaccessible", f"what the program declares cannot be recorded: {error}")
    text = view.text(found.place.path)
    start, end = text.starts[found.place.start - 1], text.ends[found.place.end - 1]
    files = {f"file:{view.source} {p}": view.entries[p].blob for p in sorted(found.files) if p in view.entries and view.entries[p].blob}
    return Resolution("resolved", "", text.locate(start, end, path=found.place.path, pointer=selector.key), content, found.observed,
                      text.text[start:end][:EXCERPT], files)


# Resolution ---------------------------------------------------------------------------------

def _path(selector_path: str, view: View, prior: Prior | None) -> str | Resolution:
    if selector_path in view.entries:
        return selector_path
    if prior is not None:
        old = prior.page or prior.locator.path
        if old in view.entries:
            return old
        difference = changes(prior, view)
        for before, after in difference.renamed:
            if before == old:
                return after
        for before, targets in difference.ambiguous:
            if before == old:
                return Resolution("ambiguous", f"{old} is gone and {len(targets)} new files have its content", candidates=targets)
    if blocked := view.hidden(selector_path):
        return Resolution("inaccessible", blocked)
    return Resolution("missing", f"{selector_path} is not in the snapshot")


def _standing(hits: list[Hit], selector: Selector, view: View, path: str) -> list[Hit]:
    """Those in the part of the file that has this name."""
    document = view.document(path)
    parts = [(b.start, b.end) for b in document.blocks if document.where(b.start, b.end) == selector.at]
    return [h for h in hits if any(a <= h.start and h.end <= b for a, b in parts)]


def _beside(text: Text, first: int, last: int) -> tuple[str, str]:
    """The nearest lines with words before and after these."""
    line = lambda n: squash(text.line(n))  # noqa: E731
    return next(filter(None, map(line, range(first - 1, 0, -1))), ""), next(filter(None, map(line, range(last + 1, text.line_count + 1))), "")


def _around(hit: Hit, text: Text) -> tuple[str, str]:
    return _beside(text, text.line_of(hit.start), text.line_of(max(hit.start, hit.end - 1)))


def _same_place(near: list[Hit], hits: list[Hit], prior: Prior, text: Text, quote: str) -> list[Hit]:
    """These words where they still stand as somebody named them. A comparison of lines alone also pairs equal words of two sections that changed places, so what stands before or after them has to be the same. `near` is what that comparison says."""
    at = prior.locator
    was = _beside(prior.view.text(at.path), at.start_line, at.end_line or at.start_line)
    led = [h for h in hits if was[0] and _around(h, text)[0] == was[0]]  # below the same heading, or beside the same cell
    same = [h for h in near if h in led or _around(h, text) == was or was[1] and _around(h, text)[1] == was[1] and not led]
    if same or len(led) != 1:
        return same
    before = [h for h in quotes(prior.view, at.path, quote) if _around(h, prior.view.text(at.path))[0] == was[0]]
    return led if len(before) == 1 else []


def _whole(hits: list[Hit], selector: Selector, view: View, path: str, prior: Prior | None) -> list[Hit]:
    """Words that are followed never become a part of another word or number: “costs 4” does not stand in “costs 40”. Whoever named such a part keeps it."""
    if selector.form != "quote" or prior is None:
        return hits
    alone = [h for h in hits if not cut(view.text(path).text, h.start, h.end)]
    if len(alone) == len(hits) or prior.locator.path not in prior.view.entries:
        return alone
    before, line = prior.view.text(prior.locator.path), prior.locator.start_line
    named = [h for h in quotes(prior.view, prior.locator.path, selector.quote or "") if line is None or before.line_of(h.start) == line]
    return hits if named and all(cut(before.text, h.start, h.end) for h in named) else alone


def _narrow(hits: list[Hit], selector: Selector, view: View, path: str, prior: Prior | None) -> list[Hit]:
    """Reduce several matches by the named place and the stated context, then by where the earlier one moved to."""
    if selector.at is not None and prior is None:  # Later it is followed. The same name can belong to another part by then.
        return _standing(hits, selector, view, path)
    if selector.context:
        wanted = [fold(c) for c in selector.context]
        inside = [h for h in hits if all(any(w == fold(x) for x in h.chain) for w in wanted)]
        if len(inside) == 1:
            return inside
        hits = inside or hits
    if prior is not None and prior.locator.start_line and prior.locator.path in prior.view.entries:
        place = carried(prior, view, path, prior.locator.start_line, prior.locator.end_line)
        if place:
            text = view.text(path)
            near = [h for h in hits if text.line_of(h.start) <= place[1] and text.line_of(max(h.start, h.end - 1)) >= place[0]]
            if selector.at is not None:  # If the words are gone from a place that somebody named, the same words elsewhere are not what they meant.
                return _same_place(near, hits, prior, text, selector.quote or "")
            if len(near) == 1:
                return near
        elif selector.at is not None:
            return _same_place([], hits, prior, view.text(path), selector.quote or "")
    return hits if selector.at is None else _standing(hits, selector, view, path)


def _elsewhere(selector: Selector, view: View, prior: Prior | None) -> list[tuple[str, Hit]]:
    """A definition or long quote that moved to another changed file without a change in content.

    A file that had it before is no destination, for example another page with the same sentence.
    """
    if prior is None or selector.form not in ("symbol", "quote") or selector.form == "quote" and len(squash(selector.quote or "")) < 20:
        return []
    def same(where: View, path: str) -> list[Hit]:
        try:
            return [h for h in _whole(list(FORMS[selector.form](selector, where, path, None)), selector, where, path, prior) if h.content == prior.content]
        except InvalidInput:
            return []  # A file this form cannot read is no candidate.

    difference = changes(prior, view)
    before = {**{p: p for p in difference.modified}, **{b: a for a, b in difference.renamed}}
    result = []
    for path in sorted({*difference.added, *before}):
        hits = same(view, path)
        if hits and len(hits) > (len(same(prior.seen, before[path])) if path in before else 0):
            result += [(path, h) for h in hits]
    return result


def _result(hit: Hit, view: View, path: str, status: str, detail: str = "") -> Resolution:
    if hit.end:
        locator = view.locate(path, hit.start, hit.end, heading=hit.chain, pointer=hit.pointer)
        excerpt = view.text(path).text[hit.start:hit.end][:EXCERPT]
    else:
        locator, excerpt = Locator(path=path, heading=hit.chain, pointer=hit.pointer), ""
    return Resolution(status, detail, locator, hit.content, hit.observed, excerpt, dict(hit.dependencies))


def resolve(selector: Selector, view: View, prior: Prior | None = None) -> Resolution:
    if selector.form in ("inventory", "absence"):
        return _across(selector, view)
    if selector.form in ("interface", "invocation"):
        return _interface(selector, view)
    path = _path(selector.path, view, prior)
    result = _resolve(selector, view, prior, path)
    if result.found or not isinstance(path, str) or path == (prior.locator.path if prior else selector.path):
        return result
    return replace(result, page=path)


def _resolve(selector: Selector, view: View, prior: Prior | None, path: str | Resolution) -> Resolution:
    problem = path if isinstance(path, Resolution) else None
    hits: list[Hit] = []
    if problem is None:
        entry = view.entries[path]
        if entry.blob is None:
            return Resolution("inaccessible", f"{path} was not read ({entry.status})")
        try:
            hits = _narrow(_whole(list(FORMS[selector.form](selector, view, path, prior)), selector, view, path, prior), selector, view, path, prior)
        except Unreadable as error:
            return Resolution("inaccessible", f"{path}: {error}")
    if len(hits) == 1:
        shifted = selector.form == "lines" and (
            view.text(path).line_of(hits[0].start), view.text(path).line_of(max(hits[0].start, hits[0].end - 1))) != tuple(selector.lines)
        moved = path != selector.path or shifted
        return _result(hits[0], view, path, "moved" if moved else "resolved", f"now in {path}" if path != selector.path else "")
    if hits:
        places = tuple(view.locate(path, h.start, h.end).label() for h in hits)
        return Resolution("ambiguous", f"{len(hits)} places match: {', '.join(places[:10])}", candidates=places)
    if problem is None or problem.status == "missing":
        others = _elsewhere(selector, view, prior)
        if len(others) == 1:
            return _result(others[0][1], view, others[0][0], "moved", f"now in {others[0][0]}")
        if others:
            names = tuple(p for p, _ in others)
            return Resolution("ambiguous", f"gone from {selector.path}, {len(names)} changed files contain it", candidates=names)
    if problem is None and selector.at is not None:  # They can stand elsewhere in the file.
        return Resolution("missing", f"the words do not stand at {selector.at} in {path}{' any more' if prior else ''}")
    return problem or Resolution("missing", f"no {selector.form} matches in {path}")
