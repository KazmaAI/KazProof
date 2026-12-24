"""Describe what changed between two snapshots in terms of keys, symbols and visible text, not only files."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from ..compare.values import show
from ..domain.errors import InvalidInput
from ..domain.wire import digest
from ..evidence.view import View
from ..extract.align import align
from ..extract.text import squash, text_digest
from ..sources.manifest import diff

LIMIT = 400  # Characters of a passage kept in a change.
SHARED = 20


@dataclass(frozen=True)
class Change:
    """`effect` separates changes of meaning from layout, comments and pure moves."""

    source: str
    path: str
    kind: str  # added, removed, renamed, modified, moved, unknown, layout or metadata
    entity: str  # file, key, symbol, text or heading
    name: str = ""
    before: str | None = None
    after: str | None = None
    detail: str = ""
    line: int | None = None  # in the new file, or in the old one for a removal
    end_line: int | None = None
    at: str = ""  # the place in a file without lines. The lines are then those of the text that was read out of it

    @property
    def effect(self) -> bool:
        return self.kind not in ("moved", "layout")


@dataclass(frozen=True)
class SourceChange:
    source: str
    before: str | None
    after: str | None
    paths: frozenset[str]  # every path whose entry differs in any way
    trees: bool  # the listing itself or its gaps changed
    changes: tuple[Change, ...]

    @property
    def changed(self) -> bool:
        return bool(self.paths or self.trees)


def _pairs(before: Mapping[str, Any], after: Mapping[str, Any]) -> Iterator[tuple[str, str]]:
    for name in before.keys() - after.keys():
        yield "removed", name
    for name in after.keys() - before.keys():
        yield "added", name
    for name in before.keys() & after.keys():
        if before[name] != after[name]:
            yield "modified", name


def _lines(view: View, path: str, start: int, end: int) -> dict[str, Any]:
    where = view.locate(path, start, end)
    return {"line": where.start_line, "end_line": where.end_line, "at": where.inside if where.reader else ""}


def _keys(view: View, path: str) -> dict[str, tuple[str, Any, int, int]]:
    """Equal keys, for example in repeated CSV rows, are numbered so that none is lost."""
    shift = view.document(path).text.starts[1] if view.media_type(path) == "text/markdown" else 0
    result: dict[str, tuple[str, Any, int, int]] = {}
    for name, node in view.node(path).leaves():
        unique, number = name or "(value)", 1
        while unique in result:
            number += 1
            unique = f"{name} #{number}"
        value = node.plain()
        result[unique] = (digest(value), value, node.start + shift, node.end + shift)
    return result


def _data(old: View, new: View, before: str, after: str) -> Iterator[Change]:
    left, right = _keys(old, before), _keys(new, after)
    for kind, name in _pairs({k: v[0] for k, v in left.items()}, {k: v[0] for k, v in right.items()}):
        yield Change(new.source, after, kind, "key", name, show(left[name][1]) if name in left else None,
                     show(right[name][1]) if name in right else None,
                     **(_lines(new, after, *right[name][2:]) if name in right else _lines(old, before, *left[name][2:])))


def _code(old: View, new: View, before: str, after: str) -> Iterator[Change]:
    left = {s.name: s for s in old.module(before).symbols}
    right = {s.name: s for s in new.module(after).symbols}
    for kind, name in _pairs({k: v.digest for k, v in left.items()}, {k: v.digest for k, v in right.items()}):
        values = [show(side[name].observed) if name in side and side[name].form == "value" else side[name].form if name in side else None
                  for side in (left, right)]
        where = _lines(new, after, right[name].start, right[name].end) if name in right else _lines(old, before, left[name].start, left[name].end)
        yield Change(new.source, after, kind, "symbol", name, *values, **where)


def _text(old: View, new: View, before: str, after: str) -> Iterator[Change]:
    """Align the visible blocks. Their formatting and position in the file do not matter here."""
    sides = []
    for view, path in ((old, before), (new, after)):
        blocks = [b for b in view.document(path).blocks if b.text.strip() or b.status != "parsed"]
        sides.append((blocks, [f"{b.form} {b.status} {text_digest(b.text)}" for b in blocks]))
    (left, one), (right, two) = sides
    for tag, i1, i2, j1, j2 in align(one, two):
        if tag == "equal":
            for a, b in zip(left[i1:i2], right[j1:j2]):
                if a.heading != b.heading:
                    yield Change(new.source, after, "modified", "heading", " > ".join(b.heading), " > ".join(a.heading), " > ".join(b.heading),
                                 f"applies to: {b.text[:120]}", **_lines(new, after, b.start, b.end))
            continue
        olds, news = left[i1:i2], right[j1:j2]
        for index in range(max(len(olds), len(news))):
            a, b = olds[index] if index < len(olds) else None, news[index] if index < len(news) else None
            kind = "modified" if a and b else "added" if b else "removed"
            place = b or a
            yield Change(new.source, after, kind, "text", " > ".join(place.heading), a.text[:LIMIT] if a else None, b.text[:LIMIT] if b else None,
                         place.form, **(_lines(new, after, b.start, b.end) if b else _lines(old, before, a.start, a.end)))


def _within(old: View, new: View, before: str, after: str) -> Iterator[Change]:
    kind = new.media_type(after)
    if kind == "text/x-python":
        found = list(_code(old, new, before, after))
    elif new.is_document(after) and new.document(after).form != "api":
        found = list(_text(old, new, before, after))
        if kind == "text/markdown" and old.document(before).data is not None and new.document(after).data is not None:
            found += _data(old, new, before, after)
    else:
        try:
            found = list(_data(old, new, before, after))
        except InvalidInput:  # No structure to read. The changed lines are still facts.
            found = []
            one, two = (view.text(path).text.splitlines() for view, path in ((old, before), (new, after)))
            for tag, i1, i2, j1, j2 in align(one, two):
                if tag != "equal":
                    name = f"lines {j1 + 1}-{j2}" if j2 > j1 else f"after line {j1}"
                    yield Change(new.source, after, "modified", "text", name, "\n".join(one[i1:i2])[:LIMIT] or None, "\n".join(two[j1:j2])[:LIMIT] or None,
                                 line=max(1, j1 + 1 if j2 > j1 else j1), end_line=max(1, j2))
                    found.append(tag)
            return
    yield from found
    if not found:
        yield Change(new.source, after, "layout", "file", detail="only comments, formatting or order changed")


def _file(old: View, new: View, before: str, after: str) -> Iterator[Change]:
    a, b = old.entries[before], new.entries[after]
    if (a.media_type, a.language) != (b.media_type, b.language):
        yield Change(new.source, after, "metadata", "file", "type or language", f"{a.media_type} {a.language}", f"{b.media_type} {b.language}")
    if (a.content, a.status) == (b.content, b.status):
        return
    try:
        yield from _within(old, new, before, after)
    except InvalidInput as error:
        yield Change(new.source, after, "modified", "file", detail=f"the content changed and could not be compared: {error}")


def _similar(old: View, new: View, removed: Iterable[str], added: Iterable[str]) -> list[tuple[str, str]]:
    """Pair files that moved and changed in one step. Used to describe the change only, evidence never follows a similar file."""
    def lines(view: View, path: str) -> Counter[str]:
        try:
            return Counter(x for x in map(squash, view.text(path).text.splitlines()) if len(x) > 2)
        except InvalidInput:
            return Counter()
    left, right = {p: lines(old, p) for p in removed}, {p: lines(new, p) for p in added}
    holders: dict[str, list[str]] = defaultdict(list)
    for path, content in left.items():
        for line in content:
            holders[line].append(path)
    scores: dict[tuple[str, str], float] = {}
    for path, content in right.items():
        shared: Counter[str] = Counter()
        for line, times in content.items():
            if len(holders[line]) <= SHARED:  # Lines that many files repeat tell nothing about this one.
                for other in holders[line]:
                    shared[other] += min(times, left[other][line])
        for other, common in shared.items():
            score = 2 * common / (left[other].total() + content.total())
            if common > 1 and score >= 0.5 and old.media_type(other) == new.media_type(path):
                scores[other, path] = score
    ranked: dict[tuple[int, str], list[float]] = defaultdict(list)
    for (a, b), score in scores.items():
        ranked[0, a].append(score)
        ranked[1, b].append(score)

    def only_best(side: int, path: str, score: float) -> bool:
        values = ranked[side, path]
        return max(values) == score and values.count(score) == 1
    return sorted((a, b) for (a, b), score in scores.items() if only_best(0, a, score) and only_best(1, b, score))


def compare_views(old: View | None, new: View | None, source: str) -> SourceChange:
    if old is None or new is None:
        known = new or old
        paths = frozenset(known.entries) if known else frozenset()
        change = Change(source, "", "added" if new else "removed", "file", "whole source") if known else None
        return SourceChange(source, old.snapshot if old else None, new.snapshot if new else None, paths, known is not None, (change,) if change else ())
    if old.snapshot == new.snapshot:
        return SourceChange(source, old.snapshot, new.snapshot, frozenset(), False, ())
    left, right = old.entries, new.entries
    paths = {p for p in left.keys() | right.keys() if left.get(p) != right.get(p)}
    found: list[Change] = []
    difference = diff(old.manifest, new.manifest)
    edited = _similar(old, new, difference.removed, difference.added)
    found += [Change(source, p, "added", "file") for p in difference.added if p not in {b for _, b in edited}]
    found += [Change(source, p, "removed", "file") for p in difference.removed if p not in {a for a, _ in edited}]
    for before, after in edited:
        found.append(Change(source, after, "renamed", "file", after, before, after, "and edited"))
        found += _file(old, new, before, after)
    found += [Change(source, b, "renamed", "file", b, a, b) for a, b in difference.renamed]
    found += [Change(source, a, "removed", "file", detail=f"the same content is now in {', '.join(b)}") for a, b in difference.ambiguous]
    found += [Change(source, p, "unknown", "file", detail=new.hidden(p) or f"was not read ({right[p].status})" if p in right or new.hidden(p) else
                     "was not listed") for p in difference.unknown]
    for path in sorted(paths & left.keys() & right.keys() - set(difference.unknown)):
        found += _file(old, new, path, path)
    trees = left.keys() != right.keys() or old.manifest.gaps != new.manifest.gaps
    return SourceChange(source, old.snapshot, new.snapshot, frozenset(paths), trees, tuple(_moves(found, old, new)))


def _moves(found: list[Change], old: View, new: View) -> list[Change]:
    """A definition that left one file and appears unchanged in another one moved. Two candidates stay separate."""
    places: dict[str, dict[str, list[tuple[str, str]]]] = {"removed": defaultdict(list), "added": defaultdict(list)}
    for change in found:
        if change.kind not in places:
            continue
        view = old if change.kind == "removed" else new
        try:
            if change.entity == "symbol":
                symbols = [s for s in view.module(change.path).symbols if s.name == change.name]
            elif change.entity == "file" and view.media_type(change.path) == "text/x-python":
                symbols = view.module(change.path).symbols
            else:
                continue
        except InvalidInput:
            continue
        for symbol in symbols:
            places[change.kind][symbol.name + symbol.digest].append((change.path, symbol.name))
    moved = []
    for key, sources in places["removed"].items():
        targets = places["added"].get(key, [])
        if len(sources) == len(targets) == 1 and sources[0][0] != targets[0][0]:
            moved.append((sources[0], targets[0]))
    gone = {("removed", *a) for a, _ in moved} | {("added", *b) for _, b in moved}
    result = [c for c in found if not (c.entity == "symbol" and (c.kind, c.path, c.name) in gone)]
    return result + [Change(new.source, b[0], "moved", "symbol", b[1], a[0], b[0]) for a, b in sorted(moved)]
