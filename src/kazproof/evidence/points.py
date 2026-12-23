"""What a comparison of whole pages found, and what that says about the statement that they agree."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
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

    def content(self) -> str:
        """Equal for equal differences. Line numbers and explanations do not count."""
        return digest([*[[key(p), p.severity, p.open] for p in self.points], *([self.basis] if self.basis else [])])

    def wire(self) -> dict[str, Any]:
        return {"passages": self.written, "shown": self.found, "points": [{k: v for k, v in plain(p).items() if v not in ("", [], None, False)} for p in self.points],
                "omitted": [{"omission": i, "kind": p.kind, "text": p.text[:300]} for i, p in self.omitted], "notes": self.notes, **({"says": self.says} if self.says else {})}

    def read(self, view: View, path: str) -> None:
        entry = view.entry(path)
        self.reads[f"file:{view.source} {path}"] = entry.blob if entry else None

    def settle(self, name: str, path: str) -> None:
        """The gravest first, each one once and not more than anybody reads."""
        self.points = sorted(dict.fromkeys(self.points), key=lambda p: (p.open, ORDER.index(p.severity), bool(p.view), p.line or 0))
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

    def check(self, kind: str, path: str) -> Examined: ...

    def notes(self) -> list[dict[str, str]]: ...

    def unused(self, used: set[str]) -> Iterator[dict[str, str]]: ...


def key(point: Point) -> str:
    """Identity of a difference while the page around it changes."""
    return digest([point.kind, point.view, point.cause, "" if point.cause and point.kind != "hidden" else tidy(point.text), tidy(point.shown)])


def point_from(data: Mapping[str, Any]) -> Point:
    return Point(**{**data, "heading": tuple(data.get("heading", ()))})


def points_of(observed: Mapping[str, Any]) -> list[Point]:
    return [point_from(p) for p in observed["points"]]


def judge(observed: Mapping[str, Any]) -> Judgment:
    """Any difference contradicts that both pages agree. What could not be checked leaves it open."""
    points = points_of(observed)
    sure, doubt = [p for p in points if not p.open], [p for p in points if p.open]
    told = lambda items: ". ".join(p.told.rstrip(".") for p in items[:TOLD]) + (f". And {len(items) - TOLD} more" if len(items) > TOLD else "")  # noqa: E731
    parts = tuple(Part(subject=(p.text or p.kind)[:300], verdict="insufficient" if p.open else "contradicted", reason=p.told) for p in points)
    if sure:
        return Judgment("disagrees", told(sure) + (f". {len(doubt)} more could not be checked" if doubt else ""), parts=parts)
    if doubt:
        return Judgment("unknown", told(doubt), parts=parts)
    if says := observed.get("says"):
        return Judgment("agrees", says, complete=True)
    return Judgment("agrees", f"readers get what was written, {observed['shown']} of {observed['passages']} passages were compared" if observed["passages"] else "nothing differs", complete=True)


def news(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]:
    """Differences that came or went."""
    before, after = ({key(p): p for p in points_of(x)} for x in (old, new))
    return [f"new: {p.told}" for k, p in after.items() if k not in before] + [f"no longer: {p.told}" for k, p in before.items() if k not in after] or ["the text or the way it was compared changed"]
