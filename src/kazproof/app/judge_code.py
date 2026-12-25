"""Program files in a package for the judge. A passage of a program alone misleads, because a switch, a default or a caller can stand elsewhere, so the files that speak most of the page stand there whole. Looking changes nothing."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath
import re
from typing import Any

from ..domain.errors import InvalidInput
from .judge_queue import Maker
from .judge_sheets import File, lines_of

ROOM, LEAST = 60_000, 20_000  # characters of all that decides in one package, and what programs get of it at least
LARGE = 30_000  # characters of a file from which on only the parts around its hits are shown
BLOCK, BLOCKS = 6_000, 15_000  # characters of one such part, and of all parts of one file
AGAIN, EVERY = 12, 150_000  # files that a judge can ask for once more, and characters of all of them
WANTED = 60_000  # characters of a file that the judge asked for, up to which it stands there whole
LISTED = 200  # rows of the list of files. If there are more, it names the folders
TABLES = (".toml", ".ini", ".cfg", ".conf", ".properties", ".editorconfig")
_CLOSES = re.compile(r"\s*(?:[)\]}]|end\b|fi\b|esac\b|done\b|else\b|except\b|finally\b|catch\b)")


@dataclass
class Shown:
    """What a package has of the programs."""

    whole: list[File] = field(default_factory=list)
    parts: list[File] = field(default_factory=list)
    rows: list[str] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    hostile: list[File] = field(default_factory=list)
    withheld: list[File] = field(default_factory=list)  # that speak to a model, if nobody may read such a text


def weighed(columns: Iterable[Iterable[Mapping[str, Any]]]) -> tuple[Counter[File], dict[File, Counter[int]]]:
    """How much each file has to do with the page: how often and how high it stands among the places of each sentence, and what the rules compared counts more. With the lines of these places."""
    weights: Counter[File] = Counter()
    lines: dict[File, Counter[int]] = defaultdict(Counter)
    for rows in columns:
        for n, p in enumerate(rows):
            source, _, path = p["file"].partition("/")
            worth = 1 / (n + 1) + bool(p["chosen"])
            weights[source, path] += worth
            if p["line"]:
                lines[source, path][p["line"]] += worth
    return weights, lines


def _indent(line: str) -> int:
    return len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())


def block(rows: list[tuple[int, str]], line: int, *, tables: bool = False) -> tuple[int, int]:
    """The first and last index of the function, class or table around a line, as large as there is room."""
    at = max((i for i, (n, _) in enumerate(rows) if n <= line), default=0)
    if tables:
        heads = [i for i, (_, x) in enumerate(rows) if x.lstrip().startswith("[")]
        first = max((i for i in heads if i <= at), default=0)
        return first, min((i for i in heads if i > at), default=len(rows)) - 1
    best = _reach(rows, at)
    depth, start = _indent(rows[at][1]), at
    while depth > 0:
        above = next((i for i in range(start - 1, -1, -1) if _indent(rows[i][1]) < depth), None)
        if above is None:
            break
        start, depth = above, _indent(rows[above][1])
        first, last = _reach(rows, start)
        if sum(len(x) + 1 for _, x in rows[first:last + 1]) > BLOCK:
            break
        best = first, last
    return best


def _reach(rows: list[tuple[int, str]], start: int) -> tuple[int, int]:
    """A line with everything that is deeper than it, the closing line, and what stands directly above it, such as a comment."""
    depth, last = _indent(rows[start][1]), start
    while last + 1 < len(rows) and _indent(rows[last + 1][1]) > depth:
        last += 1
    if last > start and last + 1 < len(rows) and _indent(rows[last + 1][1]) == depth and _CLOSES.match(rows[last + 1][1]):
        last += 1
    first = start
    while first > 0 and start - first < 8 and rows[first - 1][0] == rows[first][0] - 1 and _indent(rows[first - 1][1]) == depth and rows[first - 1][1].lstrip()[:1] in "#/@*-":
        first -= 1
    return first, last


def cut(rows: list[tuple[int, str]], hits: Mapping[int, float], *, tables: bool, room: int) -> list[str]:
    """The parts of a large file around its best places, in the order of the file. Without a place, its beginning."""
    chosen: set[int] = set()
    size = 0
    for line, _ in sorted(hits.items(), key=lambda x: (-x[1], x[0])) or [(rows[0][0], 0)]:
        first, last = block(rows, line, tables=tables)
        more = [i for i in range(first, last + 1) if i not in chosen]
        length = sum(len(rows[i][1]) + 1 for i in more)
        if length > BLOCK:  # Even the smallest part is long, so only the lines beside the place stand here.
            at = max((i for i, (n, _) in enumerate(rows) if n <= line), default=0)
            more = [i for i in range(max(0, at - 20), min(len(rows), at + 21)) if i not in chosen]
            length = sum(len(rows[i][1]) + 1 for i in more)
        if size + length > room:
            continue
        chosen |= set(more)
        size += length
    told, last = [], None
    for i in sorted(chosen):
        if last is None or i != last + 1:
            told.append(f"(from line {rows[i][0]})")
        told.append(rows[i][1])
        last = i
    return told


class Programs:
    """The files of the sources that decide by what a program does, and of those with rules that are too large to stand in every package."""

    def __init__(self, maker: Maker, sources: Collection[str]):
        self.maker, self.sources = maker, sorted(sources)

    def files(self) -> list[File]:
        return [(s, p) for s in self.sources if (view := self.maker.view(s)) is not None for p in sorted(view.entries)]

    def has(self, file: File) -> bool:
        return file[0] in self.sources and (view := self.maker.view(file[0])) is not None and file[1] in view.entries

    def rows(self, file: File) -> list[tuple[int, str]]:
        """Its lines, or nothing if it cannot be read as text."""
        view = self.maker.view(file[0])
        try:
            return [] if view is None or file[1] not in view.entries or view.unread(file[1]) else lines_of(view, file[1])
        except InvalidInput:
            return []

    def show(self, order: Iterable[File], lines: Mapping[File, Mapping[int, float]], *, room: int, large: int, speaks: Any, guarded: bool, mark: str) -> Shown:
        """The files in this order as long as there is room. With `guarded` none is shown that speaks to a model."""
        result = Shown()
        for file in order:
            if not (rows := self.rows(file)):
                continue
            words, size = [x for _, x in rows], sum(len(x) + 1 for _, x in rows)
            hostile = speaks(words)
            if hostile and guarded:
                result.withheld.append(file)
                continue
            whole = size <= min(large, room)
            told = words if whole else cut(rows, lines.get(file, {}), tables=PurePosixPath(file[1]).suffix.lower() in TABLES, room=min(BLOCKS, room)) if size > large else []
            if not told:
                continue
            room -= sum(len(x) + 1 for x in told)
            (result.whole if whole else result.parts).append(file)
            result.hostile += [file] if hostile else []
            result.rows += [f"--- {'/'.join(file)}" + ("" if whole else "  (only the parts that seem to speak of this page)"), *([mark] if hostile else []), *told]
            result.texts += told
        return result

    def listed(self, near: Iterable[File], sources: Collection[str] | None = None) -> list[str]:
        """Every file by its name. If there are too many: the folders with the number of their files, and the files beside those that speak of the page."""
        files = [f for f in self.files() if sources is None or f[0] in sources]
        if len(files) <= LISTED:
            return ["/".join(f) for f in files]
        folders = Counter(("/".join(f)).rpartition("/")[0] for f in files)
        depth = max(x.count("/") for x in folders)
        while len(folders) > LISTED // 2 and depth > 0:
            depth -= 1
            folders = Counter(self._up(f, depth) for f in files)
        beside = {(f[0], f[1].rpartition("/")[0]) for f in near}
        close = [f for f in files if (f[0], f[1].rpartition("/")[0]) in beside][:LISTED // 2]
        return [*(f"{x}/  ({n} {'file' if n == 1 else 'files'})" for x, n in sorted(folders.items())), *(["Files beside those that speak of this page:", *("/".join(f) for f in close)] if close else [])]

    @staticmethod
    def _up(file: File, depth: int) -> str:
        parts = "/".join(file).split("/")[:-1]
        return "/".join(parts[:depth + 1])
