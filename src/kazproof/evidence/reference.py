"""A table taken from the code, the settings or a registry of a product. What cannot be read for certain gives no table."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..domain.errors import InvalidInput
from ..extract.interface import facts
from ..extract.structured import Node, lookup, scalar_text
from ..project import Internal, Reference
from .interface import Interface, label
from .inventory import excused, rows_of, shy
from .view import View

VERSION = "1"
MOST = 2000


@dataclass(frozen=True)
class Part:
    """`code` stands as it is in the source, `text` is prose from it, and `word` names a word of the page's language with its values."""

    kind: str
    said: str
    values: tuple[str, ...] = ()


Cell = tuple[tuple[Part, ...], ...]  # items of parts


@dataclass
class Table:
    columns: tuple[str, ...]
    rows: list[tuple[Cell, ...]]
    path: str  # the file that states it
    paths: tuple[str, ...]  # every file that it depends on
    left_out: list[tuple[str, str]] = field(default_factory=list)  # names that are not for readers, and why


def code(value: str) -> Part:
    return Part("code", value)


def word(name: str, *values: str) -> Part:
    return Part("word", name, values)


NONE: Cell = ((word("none"),),)
UNSET: Cell = ((word("unset"),),)  # The command line leaves it open. What the program does then is no value that a table could state.


def table(view: View, spec: Reference, internal: Iterable[Internal]) -> Table:
    """Raises InvalidInput with the reason if the source does not show all of it."""
    found = _program(view, spec, internal) if spec.command else _file(view, spec, internal)
    if len(found.rows) > MOST:
        raise InvalidInput(f"it has more than {MOST} rows")
    if not found.rows:
        raise InvalidInput("nothing is left for readers")
    return found


# Programs --------------------------------------------------------------------------------------------------------

def _program(view: View, spec: Reference, internal: Iterable[Internal]) -> Table:
    face: Interface = view.interface()
    if spec.command.split(" ")[0] in face.twins:
        raise InvalidInput(f"several files define a program {spec.command.split(' ')[0]}")
    if spec.command not in face.commands:
        raise InvalidInput(f"there is no command {spec.command}")
    program, command = face.commands[spec.command]
    opened = [f"{c.path}: {reason}" for c in command.chain for reason in c.open]
    if opened or not program.complete:
        raise InvalidInput(opened[0] if opened else "the program was not read to its end")
    out, rows = [], []
    if spec.show == "commands":
        named = [(c.path, c.hidden, {"name": ((code(c.path),),), "meaning": _prose(c.help)}) for c in command.commands.values()]
    else:
        named = [(f"{command.path} {label(o)}", o.hidden, o) for o in command.options if not o.ends]
    for name, hidden, item in named:
        why = excuse.reason if (excuse := excused(internal, name)) else "it is not shown in the help of the program" if hidden else ""
        if why:
            out.append((name, why))
        else:
            rows.append(tuple((item if isinstance(item, Mapping) else _option(facts(command, item), name, label(item)))[c] for c in spec.columns))
    place = command.place or program.root.place
    return Table(spec.columns, rows, place.path, tuple(sorted({place.path, *program.files})), out)


def _prose(text: str | None) -> Cell:
    return ((Part("text", " ".join(text.split())),),) if text and text.strip() else ((word("undescribed"),),)


def _value(value: Any) -> tuple[Part, ...]:
    if value is None:
        return (word("unset"),)
    if isinstance(value, (list, tuple)):
        return tuple(code(scalar_text(v)) for v in value) or (word("none"),)
    return (code(scalar_text(value)),)


def _option(seen: Mapping[str, Any], name: str, shown: str) -> dict[str, Cell]:
    """Every column of one option."""
    if reasons := seen.get("open"):
        raise InvalidInput(f"{name}: {reasons[0]}")
    when = (word("only", seen["only"]),) if "only" in seen else ()
    names = tuple((code(n),) for n in seen.get("names", (shown,)))
    kind = seen["takes"]
    takes = (word("none") if kind == "flag" else word(kind),)
    default: Cell = tuple((*((word("on" if v else "off"),) if isinstance(v := row["value"], bool) else _value(v)), *((word("if", row["when"]),) if "when" in row else ())) for row in seen.get("default", ()))
    low, high = seen.get("least"), seen.get("most")
    limits = [word("between", str(low), str(high))] if low is not None and high is not None else [word("least", str(low))] if low is not None else [word("most", str(high))] if high is not None else []
    allowed: Cell = (*((code(scalar_text(c)),) for c in seen.get("choices", ())), *((x,) for x in limits))
    return {"name": (*names[:-1], (*names[-1], *when)), "takes": (takes, *(((word("repeatable"),),) if seen.get("repeatable") else ())),
            "default": default or (((word("required"),),) if seen.get("required") else UNSET), "allowed": allowed or (NONE if kind == "flag" else ((word("any"),),)), "meaning": _prose(seen.get("meaning"))}


# Files -----------------------------------------------------------------------------------------------------------

def _file(view: View, spec: Reference, internal: Iterable[Internal]) -> Table:
    if spec.path not in view.entries:
        raise InvalidInput(view.hidden(spec.path) or f"there is no {spec.path}")
    root = view.node(spec.path)
    places = lookup(root, spec.key) if spec.key else [root]
    if len(places) != 1:
        raise InvalidInput(f"{spec.path} has {'no' if not places else 'several places for'} {spec.key}")
    out, rows = [], []
    if spec.show == "rows":
        items = list(rows_of(places[0]))
        if missing := next((c for c in spec.columns if c != "name" and not any(c in node.members for _, node in items)), None):
            raise InvalidInput(f"no row has {missing}")
        named = [(name, shy(node), tuple(((code(name),),) if c == "name" else _member(node, c, name) for c in spec.columns)) for name, node in items]
    else:
        named = [(name or spec.key or "", "", tuple(((code(name or spec.key or ""),),) if c == "name" else (_value(_scalar(node)),) for c in spec.columns)) for name, node in places[0].leaves()]
    for name, why, cells in named:
        if excuse := excused(internal, name):
            why = excuse.reason
        if why:
            out.append((name, why))
        else:
            rows.append(cells)
    return Table(spec.columns, rows, spec.path, (spec.path,), out)


def _scalar(node: Node) -> Any:
    return None if node.kind != "scalar" else node.value


def _member(node: Node, name: str, row: str) -> Cell:
    member = node.members.get(name)
    if member is None:
        return NONE
    if member.kind == "list" and all(i.kind == "scalar" for i in member.items):
        return tuple(_value(i.value) for i in member.items) or NONE
    if member.kind != "scalar":
        raise InvalidInput(f"{name} of {row} is not a single value")
    return _prose(member.value) if isinstance(member.value, str) else (_value(member.value),)
