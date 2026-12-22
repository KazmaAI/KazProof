"""Values that code can have, as far as they are known without running it."""
from __future__ import annotations

import ast
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from typing import Any


@dataclass(frozen=True)
class Place:
    path: str
    start: int
    end: int


# Values. Plain Python data stands for itself. --------------------------------------------------------------

@dataclass(frozen=True)
class Opaque:
    """Only running the code would show it."""

    text: str = ""


@dataclass(frozen=True)
class Env:
    name: str


@dataclass(frozen=True)
class Setting:
    """A value of a configuration file. `path` is the file if it belongs to the source."""

    path: str | None
    keys: tuple[str, ...]
    value: Any = Opaque()


@dataclass(frozen=True)
class Given:
    """What a person passes on the command line."""

    dest: str


@dataclass(frozen=True)
class First:
    """The first of these that is set."""

    values: tuple[Any, ...]


@dataclass(frozen=True)
class Test:
    """A condition on a tracked value, or only its source text."""

    text: str
    subject: Any = None
    operator: str = ""  # eq, ne, lt, le, gt, ge, unset, set, in or out
    value: Any = None
    parts: tuple[Test, ...] = ()  # all of them have to hold
    either: tuple[Test, ...] = ()  # one of them has to hold

    @property
    def opposite(self) -> Test:
        turned = {"eq": "ne", "ne": "eq", "lt": "ge", "ge": "lt", "gt": "le", "le": "gt", "unset": "set", "set": "unset", "in": "out", "out": "in"}
        return replace(self, text=self.text[4:] if self.text.startswith("not ") else f"not {self.text}", operator=turned.get(self.operator, ""),
                       parts=tuple(t.opposite for t in self.either), either=tuple(t.opposite for t in self.parts))

    @property
    def ways(self) -> tuple[Test, ...]:
        """Simpler conditions that each are enough."""
        return tuple(w for t in self.either for w in t.ways) if self.either else (self,)


@dataclass(frozen=True)
class Cases:
    """A value that depends on conditions."""

    items: tuple[tuple[Test, Any], ...]


@dataclass(frozen=True)
class External:
    """Something defined outside of the source, by its full name."""

    name: str


@dataclass(frozen=True)
class FilePath:
    """A path below the source, or a text that names a file."""

    path: str
    exact: bool = True


@dataclass(frozen=True)
class Content:
    path: str | None


@dataclass(eq=False)
class Function:
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda
    path: str
    closure: Scope
    bound: Any = None  # the instance a method belongs to
    marks: list[Any] = field(default_factory=list)  # what decorators left on it
    preset: tuple[tuple[Any, ...], tuple[tuple[str, Any], ...]] = ((), ())


@dataclass(eq=False)
class Class:
    node: ast.ClassDef
    path: str
    scope: Scope
    bases: tuple[Any, ...] = ()

    def member(self, name: str) -> Any:
        if name in self.scope.names:
            return self.scope.names[name]
        for base in self.bases:
            if isinstance(base, Class) and not isinstance(found := base.member(name), Opaque):
                return found
        return Opaque(name)


@dataclass(eq=False)
class Instance:
    of: Class


@dataclass(eq=False)
class ModuleRef:
    path: str


@dataclass(frozen=True)
class Method:
    owner: Any
    name: str


class Scope:
    def __init__(self, path: str, parent: Scope | None = None):
        self.path, self.parent, self.names = path, parent, {}
        self.shared: set[str] = set()  # names that belong to the module

    def find(self, name: str) -> Any:
        scope: Scope | None = self
        while scope is not None:
            if name in scope.names:
                return scope.names[name]
            scope = scope.parent
        return External(f"builtins.{name}")


class Exhausted(Exception):
    """The budget of one entry point is used up."""


class Ended(Exception):
    """Control left the block."""


@dataclass
class Refusal:
    """The code stops with an error under this condition."""

    tests: tuple[Test, ...]
    error: str
    message: str | None
    place: Place


@dataclass
class Sink:
    """What the code behind one entry point showed."""

    notes: list[tuple[tuple[Test, ...], Any]] = field(default_factory=list)  # every fallback that starts with a given value
    refusals: list[Refusal] = field(default_factory=list)


@dataclass
class Frame:
    scope: Scope
    returns: list[tuple[tuple[Test, ...], Any]] = field(default_factory=list)


def leaves(value: Any) -> Iterator[Any]:
    if isinstance(value, First):
        for item in value.values:
            yield from leaves(item)
    elif isinstance(value, Cases):
        for test, item in value.items:
            yield from leaves(test.subject)
            yield from leaves(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from leaves(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from leaves(item)
    else:
        yield value


def convert(value: Any, change: Callable[[Any], Any]) -> Any:
    """Apply a conversion such as int() to every possible value and keep where it comes from."""
    if isinstance(value, First):
        return First(tuple(convert(v, change) for v in value.values))
    if isinstance(value, Cases):
        return Cases(tuple((t, convert(v, change)) for t, v in value.items))
    if isinstance(value, Setting):
        return replace(value, value=convert(value.value, change))
    if isinstance(value, (Env, Given, Opaque)) or value is None:
        return value
    return change(value)


def first(*values: Any) -> Any:
    flat: list[Any] = []
    for value in values:
        for item in value.values if isinstance(value, First) else (value,):
            if item is not None and item not in flat:
                flat.append(item)
    return flat[0] if len(flat) == 1 else First(tuple(flat)) if flat else None


LOST = Opaque("changed while it runs")
REST = Opaque("every other key")  # A table that a file extended has it, with the file as its value.


def spoil(value: Any) -> None:
    """Code that is not followed can have changed this list or table."""
    if isinstance(value, dict):
        value.clear()
        value[LOST] = LOST
    elif isinstance(value, list):
        value[:] = [LOST]


def plain_data(value: Any) -> bool:
    if isinstance(value, (list, tuple)):
        return all(plain_data(v) for v in value)
    if isinstance(value, dict):
        return all(plain_data(v) for v in value.values())
    return value is None or isinstance(value, (bool, int, str, Decimal))


def numeric(kind: str) -> Callable[[Any], Any]:
    def change(value: Any) -> Any:
        try:
            if isinstance(value, (bool, int, str, Decimal)):
                return int(value) if kind == "int" else Decimal(str(int(value) if isinstance(value, bool) else value))
        except (ValueError, InvalidOperation):
            pass
        return Opaque(f"{kind}({value!r})"[:80])
    return change
