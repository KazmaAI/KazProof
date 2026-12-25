"""What a comparison of whole pages found, and what that says about the statement that they agree."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from ..compare.published import Point, tidy
from ..compare.values import Judgment
from ..domain.records import Part
from ..domain.wire import digest, plain
from .view import View

LIMIT, TOLD = 200, 5  # differences of one page that are kept one by one, and that its answer names
ORDER = ("High", "Medium", "Low")


@dataclass
class Examined:
    """`reads` names every file that the answer rests on, with its content or nothing if it is absent."""

    points: list[Point] = field(default_factory=list)
    omitted: list[tuple[str, Point]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    reads: dict[str, str | None] = field(default_factory=dict)
    written: int = 0
    found: int = 0
    says: str = ""  # what it means if nothing differs
    basis: str = ""  # stands for the whole text, if a person has to confirm it
    base: View | None = None  # the written side, of which every file counts even if nothing leads to it
    missed: set[str] = field(default_factory=set)  # files that were looked for and could not be read, each with its source
    blind: set[str | None] = field(default_factory=set)  # views of the page of which nothing can be said now, or None for all of it

    def content(self) -> str:
        """Equal for equal differences. Line numbers and explanations do not count."""
        return digest([*[[key(p), p.severity, p.open] for p in self.points], *([self.basis] if self.basis else [])])

    def wire(self) -> dict[str, Any]:
        return {"passages": self.written, "shown": self.found, "points": [{k: v for k, v in plain(p).items() if v not in ("", [], None, False)} for p in self.points],
                "omitted": [{"omission": i, "kind": p.kind, "text": p.text[:300]} for i, p in self.omitted], "notes": self.notes, **({"says": self.says} if self.says else {})}

    def read(self, view: View, path: str) -> None:
        entry = view.entry(path)
        self.reads[f"file:{view.source} {path}"] = entry.content if entry else None
        if view.unread(path):
            self.missed.add(file_at(view, path))

    def needs(self, view: View, path: str, part: str | None = None) -> None:
        """Read a file without which nothing can be said, or nothing about one view of the page."""
        self.read(view, path)
        if view.unread(path):
            self.blind.add(part)

    def shut(self, point: Point, part: str | None = None) -> None:
        """Tell why nothing can be said."""
        self.points.append(point)
        self.blind.add(part)

    def _lost(self, name: str) -> bool:
        source, _, path = name.partition(" ")
        return name in self.missed or self.base is not None and self.base.source == source and bool(self.base.unread(path))

    def recall(self, before: Iterable[Point]) -> None:
        """Keep open what was wrong earlier and rests on a file that cannot be read now. Not being seen is not being gone."""
        known = {key(p) for p in self.points}
        for point in before:
            if (point.recalled or not point.open) and key(point) not in known and (None in self.blind or point.view in self.blind or any(map(self._lost, point.rests))):
                self.points.append(point if point.recalled else replace(point, open=True, recalled=True, told=f"Not checked again: {point.told}"))
                for name in point.rests:
                    self.reads.setdefault(f"file:{name}", None)

    def settle(self, name: str, path: str) -> None:
        """The gravest first, each one once and not more than anybody reads."""
        self.points = list(dict.fromkeys(self.points))
        several = Counter(key(p) for p in self.points)
        self.points = [replace(p, part=p.told) if several[key(p)] > 1 and not p.cause else p for p in self.points]
        self.points = sorted(self.points, key=lambda p: (p.open, ORDER.index(p.severity), bool(p.view), p.line or 0))
        if len(self.points) > LIMIT:
            rest = self.points[LIMIT:]
            self.points[LIMIT:] = [Point("more", rest[0].severity, name, f"{path} has {len(rest)} more differences", open=all(p.open for p in rest))]


@dataclass(frozen=True)
class Pair:
    """A statement that kazproof makes about two whole pages. `path` is the page that it is about, `place` the one that it is compared with."""

    method: str
    group: str  # the site or the translation that describes the pair
    kind: str
    source: str
    path: str
    other: str
    place: str
    language: str
    text: str
    question: str


class Comparison(Protocol):
    """Two captured sources whose pages belong together."""

    def pairs(self) -> Iterable[Pair]: ...

    def unseen(self, kind: str, path: str) -> str:
        """Why nobody can tell whether a known pair still exists, or nothing if it is gone."""
        ...

    def check(self, kind: str, path: str) -> Examined: ...

    def notes(self) -> list[dict[str, str]]: ...

    def unused(self, used: set[str]) -> Iterator[dict[str, str]]: ...


def file_at(view: View, path: str) -> str:
    return f"{view.source} {path}"


def key(point: Point) -> str:
    """Identity of a difference while the page around it changes."""
    text = point.shown if point.kind == "added" else point.text  # Nothing stands on the other side.
    return digest([point.kind, point.view, point.cause, "" if point.cause and point.kind != "hidden" else tidy(text), tidy(point.shown), *([point.part] if point.part else [])])


def written(point: Point) -> str:
    """What the first page says there. Some differences are about words that only the other one has."""
    return "" if point.kind in ("added", "term", "agreement") else point.text


def point_from(data: Mapping[str, Any]) -> Point:
    return Point(**{"text": "", **data, **{k: tuple(data.get(k, ())) for k in ("heading", "rests")}})


def points_of(observed: Mapping[str, Any]) -> list[Point]:
    return [point_from(p) for p in observed["points"]]


ANSWERS = "points"  # in `extra` of a decision: what people said about single differences, by the beginning of their keys


def said_of(decision: Any) -> dict[str, dict[str, str]]:
    """What people said about single differences of these pages, each with `verdict`, `actor`, `reason` and `at`."""
    extra = plain(getattr(decision, "extra", None)) or {}
    return extra.get(ANSWERS) or {}


def granted(said: Mapping[str, Mapping[str, str]], keys: Iterable[str]) -> bool:
    """Whether a person found every one of these differences right."""
    keys = list(keys)
    return bool(keys) and all(said.get(k, {}).get("verdict") == "supported" for k in keys)


def standing(points: Iterable[Point], said: Mapping[str, Mapping[str, str]]) -> list[Point]:
    """The differences without those that a person found right. Such an answer holds as long as the difference is the same."""
    return [p for p in points if said.get(key(p)[:16], {}).get("verdict") != "supported"]


def judge(observed: Mapping[str, Any], said: Mapping[str, Mapping[str, str]] = {}) -> Judgment:
    """Any difference contradicts that both pages agree. What could not be checked leaves it open."""
    every = points_of(observed)
    points = standing(every, said)
    sure, doubt = [p for p in points if not p.open], [p for p in points if p.open]
    told = lambda items: ". ".join(p.told.rstrip(".") for p in items[:TOLD]) + (f". And {len(items) - TOLD} more" if len(items) > TOLD else "")  # noqa: E731
    parts = tuple(Part(subject=(p.text or p.shown or p.kind)[:300], verdict="insufficient" if p.open else "contradicted", reason=p.told) for p in points)
    if sure:
        return Judgment("disagrees", told(sure) + (f". {len(doubt)} more could not be checked" if doubt else ""), parts=parts)
    if doubt:
        return Judgment("unknown", told(doubt), parts=parts)
    if len(points) < len(every):
        return Judgment("agrees", f"a person found every difference right. There were {len(every)}", complete=True)
    if says := observed.get("says"):
        return Judgment("agrees", says, complete=True)
    return Judgment("agrees", f"readers get what was written, {observed['shown']} of {observed['passages']} passages were compared" if observed["passages"] else "nothing differs", complete=True)


def news(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]:
    """Differences that came or went."""
    before, after = ({key(p): p for p in points_of(x)} for x in (old, new))
    return [f"new: {p.told}" for k, p in after.items() if k not in before] + [f"no longer: {p.told}" for k, p in before.items() if k not in after] or ["the text or the way it was compared changed"]
