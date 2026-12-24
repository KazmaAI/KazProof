"""Public names of a product, taken from its code and registries, and which names a text or a link speaks about."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
import re

from ..domain.errors import InvalidInput
from ..extract.api import bases, call_pattern, operations
from ..extract.structured import Node, lookup
from ..project import Internal, Registry
from ..sources import select
from .interface import ANY, Interface, label
from .resolve import INVENTORIES
from .view import View

VERSION = "2"
_NAMED = ("name", "id", "key")  # how a row of a registry calls itself
_TOKEN = re.compile(r"[^\s`\"'“”«»(),;:!?=<>{}|\[\]،؛؟]+")


@dataclass(frozen=True)
class Public:
    """One name. `hidden` tells why the product itself does not show it."""

    name: str
    kind: str  # program, command, option, argument or entry
    path: str
    line: int
    hidden: str = ""


@dataclass
class Catalog:
    """The names of one program or registry. `unread` tells which part of it could not be read."""

    name: str
    kind: str  # program or registry
    path: str
    items: list[Public] = field(default_factory=list)
    unread: list[tuple[str, str]] = field(default_factory=list)
    calls: bool = False  # its names are operations such as `GET /records/{id}`
    bases: tuple[str, ...] = ()  # what pages can write in front of their paths


def programs(face: Interface) -> list[Catalog]:
    found: dict[str, Catalog] = {}
    for program in face.programs:
        root = program.root
        catalog = found.setdefault(root.name, Catalog(root.name, "program", root.place.path))
        if root.name in face.twins:
            catalog.unread = [(root.name, "several files define a program of this name")]
            continue
        if not program.complete:
            catalog.unread.append((root.name, "the program was not read to its end"))
        for command in program.commands:
            shy = next((c for c in command.chain if c.hidden), None)
            why = f"{shy.path} is not shown in the help of the program" if shy else ""
            place = command.place or root.place
            catalog.items.append(Public(command.path, "command" if command.parent else "program", place.path, place.start, why))
            catalog.unread += [(command.path, reason) for reason in dict.fromkeys(command.open)]
            for option in command.options:
                if option.ends:
                    continue  # Every program has --help and --version.
                where = option.place or place
                catalog.items.append(Public(f"{command.path} {label(option)}", "argument" if option.positional else "option", where.path, where.start,
                                            why or ("it is not shown in the help of the program" if option.hidden else "")))
    return list(found.values())


def rows_of(node: Node) -> Iterator[tuple[str, Node]]:
    if node.kind == "map":
        yield from node.members.items()
    for item in node.items:
        named = item if item.kind == "scalar" else next((item.members[n] for n in _NAMED if n in item.members and item.members[n].kind == "scalar"), None)
        if named is None or not isinstance(named.value, str):
            raise InvalidInput(f"it has a row without {', '.join(_NAMED[:-1])} or {_NAMED[-1]}")
        yield named.value, item


def shy(node: Node) -> str:
    """A registry can say itself that a name is not for the public."""
    for word, meaning in (("internal", True), ("hidden", True), ("public", False)):
        member = node.members.get(word)
        if member is not None and member.kind == "scalar" and member.value is meaning:
            return f"the registry says {word} = {str(meaning).lower()}"
    return ""


def registry(view: View, spec: Registry) -> Catalog:
    catalog = Catalog(spec.id, "registry", spec.path, calls=spec.names == "operations")
    paths = [p for p in view.entries if select.matches(spec.path, p)]
    if blocked := view.hidden(spec.path.partition("*")[0]):
        catalog.unread.append((spec.path, blocked))
    elif not paths:
        catalog.unread.append((spec.path, "no file has this path"))
    known: dict[str, Public] = {}
    for path in sorted(paths):
        try:
            if catalog.calls:
                root, line = view.node(path), view.text(path).line_of
                rows = [(name, line(node.start), "the description says x-internal = true" if (x := node.members.get("x-internal")) is not None and x.value is True else "") for name, node in operations(root)]
                catalog.bases = tuple(dict.fromkeys((*catalog.bases, *bases(root))))
            elif spec.names != "keys":
                rows = [(name, 1, "") for name in INVENTORIES[spec.names](view, path)]
                if spec.names == "symbols":
                    lines = {s.name: view.text(path).line_of(s.start) for s in view.module(path).symbols}
                    rows = [(name, lines[name], "") for name, _, _ in rows]
            else:
                root = view.node(path)
                line = view.text(path).line_of
                if spec.key is None:
                    rows = [(name, line(node.start), "") for name, node in root.leaves()]
                else:
                    places = lookup(root, spec.key)
                    if not places:
                        raise InvalidInput(f"it has no {spec.key}")
                    rows = [(name, line(node.start), shy(node)) for place in places for name, node in rows_of(place)]
        except InvalidInput as error:
            catalog.unread.append((path, str(error)))
            continue
        for name, at, why in rows:
            known.setdefault(name, Public(f"{spec.id} {name}", "entry", path, at, why))
    catalog.items = [known[n] for n in sorted(known)]
    return catalog


def covers(pattern: str, name: str) -> bool:
    """`records dump` stands for everything below it and `records * --trace` for the option in every command."""
    head, sep, option = pattern.partition(f" {ANY} ")
    if sep:
        return name.startswith(head + " ") and name.endswith(" " + option)
    return name == pattern or name.startswith((pattern + " ", *((pattern + ".",) if " " in pattern else ())))


def excused(internal: Iterable[Internal], name: str) -> Internal | None:
    return next((x for x in internal if any(covers(p, name) for p in x.names)), None)


class Mentions:
    """Finds the names of a registry in a text. A name counts only as a whole word."""

    def __init__(self, catalog: Catalog):
        self.words = {x.name.removeprefix(catalog.name + " "): x.name for x in catalog.items}
        self.phrases = {} if catalog.calls else {w: n for w, n in self.words.items() if not _TOKEN.fullmatch(w)}
        self.calls = [(w.partition(" ")[0], call_pattern(w, catalog.bases), n) for w, n in self.words.items()] if catalog.calls else []

    def of(self, *texts: str) -> set[str]:
        found = set()
        for text in texts:
            for token in _TOKEN.findall(text):
                found.update(self.words[w] for w in (token, token.rstrip(".")) if w in self.words)
            found.update(n for w, n in self.phrases.items() if w in text)
            found.update(n for method, pattern, n in self.calls if method in text and pattern.search(text))
        return found
