"""Applicability of a statement or its proof. Missing information stays unknown."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
import re
from typing import Any, Literal

from .errors import InvalidInput
from .wire import Structure, Text, Time

DIMENSIONS = ("product", "plan", "version", "edition", "region", "jurisdiction", "language",
              "audience", "tenant", "platform")
ANY = "*"
State = Literal["yes", "no", "unknown"]
_NUMBER = re.compile(r"v?(\d+(?:\.\d+){0,5})")
_WILDCARD = re.compile(r"v?(\d+(?:\.\d+){0,4})\.x")
_BOUND = re.compile(r"(>=|<=|>|<)v?(\d+(?:\.\d+){0,5})")


@dataclass(frozen=True)
class Match:
    state: State
    reasons: tuple[str, ...] = ()


def _key(text: str) -> tuple[int, ...]:
    parts = [int(p) for p in text.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


@dataclass(frozen=True)
class Versions:
    """Interval over dotted numeric versions. None is unbounded."""

    low: tuple[int, ...] | None
    low_open: bool
    high: tuple[int, ...] | None
    high_open: bool

    @classmethod
    def parse(cls, text: str) -> Versions | None:
        """Return None for names such as release-a, which only match exactly."""
        if exact := _NUMBER.fullmatch(text):
            key = _key(exact[1])
            return cls(key, False, key, False)
        if wild := _WILDCARD.fullmatch(text):
            parts = [int(p) for p in wild[1].split(".")]
            return cls(_key(wild[1]), False, tuple([*parts[:-1], parts[-1] + 1]), True)
        if not re.search(r"[<>=]", text):
            return None
        low, low_open, high, high_open = None, False, None, False
        for part in text.split():
            bound = _BOUND.fullmatch(part)
            if not bound:
                raise InvalidInput(f"invalid version range {text!r}")
            key, strict = _key(bound[2]), len(bound[1]) == 1
            if bound[1][0] == ">":
                if low is not None:
                    raise InvalidInput(f"version range {text!r} repeats its lower bound")
                low, low_open = key, strict
            else:
                if high is not None:
                    raise InvalidInput(f"version range {text!r} repeats its upper bound")
                high, high_open = key, strict
        if low is not None and high is not None and (low > high or low == high and (low_open or high_open)):
            raise InvalidInput(f"version range {text!r} is empty")
        return cls(low, low_open, high, high_open)

    def covers(self, other: Versions) -> bool:
        below = self.low is None or (other.low is not None and (
            other.low > self.low or other.low == self.low and (not self.low_open or other.low_open)))
        above = self.high is None or (other.high is not None and (
            other.high < self.high or other.high == self.high and (not self.high_open or other.high_open)))
        return below and above

    def overlaps(self, other: Versions) -> bool:
        def before(a: Versions, b: Versions) -> bool:
            return (a.high is not None and b.low is not None
                    and (a.high < b.low or a.high == b.low and (a.high_open or b.low_open)))
        return not before(self, other) and not before(other, self)


def _compare(dimension: str, mine: tuple[str, ...], wanted: tuple[str, ...]) -> tuple[bool, bool]:
    """Return whether `mine` covers all wanted values, and whether it reaches any of them."""
    if ANY in mine:
        return True, True
    if ANY in wanted:
        return False, True
    if dimension != "version":
        have = {v.casefold() for v in mine}
        want = {v.casefold() for v in wanted}
        return want <= have, bool(want & have)
    ranges = [(v, Versions.parse(v)) for v in mine]
    covered = reached = 0
    for value in wanted:
        target = Versions.parse(value)
        pairs = [(value == v) if target is None or r is None else (r.covers(target), r.overlaps(target))
                 for v, r in ranges]
        covered += any(p is True or isinstance(p, tuple) and p[0] for p in pairs)
        reached += any(p is True or isinstance(p, tuple) and p[1] for p in pairs)
    return covered == len(wanted), reached > 0


@dataclass(frozen=True)
class Scope(Structure):
    dims: Mapping[str, tuple[Text, ...]] = field(default_factory=dict)
    effective_from: Time | None = None
    effective_to: Time | None = None

    def check(self) -> None:
        for name, values in self.dims.items():
            if name not in DIMENSIONS:
                raise InvalidInput(f"unknown scope dimension {name}, expected one of {', '.join(DIMENSIONS)}")
            if not values:
                raise InvalidInput(f"scope {name} needs a value, use * for any")
            if name == "version":
                for value in values:
                    Versions.parse(value)
        if self.effective_from and self.effective_to and self.effective_from >= self.effective_to:
            raise InvalidInput("effective interval must end after it starts")

    @classmethod
    def of(cls, dims: Mapping[str, Any]) -> Scope:
        """Dimensions with one value or a list of values each."""
        return cls(dims={k: tuple(v) if isinstance(v, (list, tuple)) else (v,) for k, v in dims.items()})

    @classmethod
    def written(cls, row: Mapping[str, Any]) -> Scope:
        """Read the hand-written form, where one value needs no list."""
        dims = row.get("scope", {})
        if not isinstance(dims, Mapping):
            raise InvalidInput("scope expected a table")
        return cls(dims={k: (v,) if isinstance(v, str) else tuple(v) if isinstance(v, list) else v for k, v in dims.items()},
                   effective_from=row.get("effective_from"), effective_to=row.get("effective_to"))

    def applies_to(self, target: Scope) -> Match:
        """Can evidence with this scope answer for `target`? One certain exclusion decides."""
        unknown, excluded = [], []
        for name in DIMENSIONS:
            mine, wanted = self.dims.get(name), target.dims.get(name)
            if mine is None and wanted is None:
                continue
            if mine is None:
                unknown.append(f"evidence does not state its {name}")
            elif wanted is None:
                if ANY not in mine:
                    unknown.append(f"statement does not name a {name}, evidence covers {', '.join(mine)}")
            else:
                covered, reached = _compare(name, mine, wanted)
                if not reached:
                    excluded.append(f"{name} {', '.join(mine)} excludes {', '.join(wanted)}")
                elif not covered:
                    unknown.append(f"{name} {', '.join(mine)} covers only part of {', '.join(wanted)}")
        if excluded:
            return Match("no", tuple(excluded))
        return Match("unknown", tuple(unknown)) if unknown else Match("yes")

    def effective(self, moment: str) -> bool:
        """The interval includes its start and excludes its end."""
        return ((self.effective_from is None or self.effective_from <= moment)
                and (self.effective_to is None or moment < self.effective_to))

    def inherit(self, outer: Scope) -> Scope:
        """Fill dimensions that only the surrounding document or source states."""
        return replace(self, dims={**outer.dims, **self.dims},
                       effective_from=self.effective_from or outer.effective_from,
                       effective_to=self.effective_to or outer.effective_to)
