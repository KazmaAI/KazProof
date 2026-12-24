"""Parse data files into values with exact positions. Unsupported syntax is an error, never a guess."""
from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
import json
from json.decoder import scanstring
import re
import tomllib
from typing import Any

from ..domain.errors import InvalidInput

DEPTH = 64


class Malformed(InvalidInput):
    """The text breaks its declared format, or uses syntax this reader does not interpret."""

    def __init__(self, message: str, position: int = 0):
        super().__init__(message)
        self.position = position


@dataclass
class Node:
    """A value and the character range that states it, including its key."""

    kind: str  # map, list or scalar
    start: int
    end: int
    value: Any = None
    members: dict[str, Node] = field(default_factory=dict)
    items: list[Node] = field(default_factory=list)
    begin: int = -1  # where the value itself starts, without its key

    def __post_init__(self) -> None:
        if self.begin < 0:
            self.begin = self.start

    def plain(self) -> Any:
        if self.kind == "map":
            return {k: v.plain() for k, v in self.members.items()}
        if self.kind == "list":
            return [v.plain() for v in self.items]
        return self.value

    def leaves(self, prefix: str = "") -> Iterator[tuple[str, Node]]:
        """Every scalar or empty container with its key."""
        if self.kind == "map" and self.members:
            for name, child in self.members.items():
                yield from child.leaves(join(prefix, name))
        elif self.kind == "list" and self.items:
            for index, child in enumerate(self.items):
                yield from child.leaves(f"{prefix}[{_label(child, index)}]")
        else:
            yield prefix, self


def _label(node: Node, index: int) -> str:
    """Prefer an identifying member over a position, which changes whenever a row is inserted."""
    for name in ("id", "name", "key"):
        child = node.members.get(name)
        if child is not None and child.kind == "scalar" and isinstance(child.value, str) and re.fullmatch(r"[^\]\"]+", child.value):
            return f"{name}={child.value}"
    return str(index)


def join(prefix: str, name: str) -> str:
    part = name if re.fullmatch(r"[^\s.\[\]\"]+", name) else '"' + name.replace('"', '\\"') + '"'
    return f"{prefix}.{part}" if prefix else part


_SEGMENT = re.compile(r'\.?(?:"((?:[^"\\]|\\.)*)"|\[(\d+)\]|\[([^\]=]+)=([^\]]*)\]|([^\s.\[\]"][^.\[\]"]*))')


def parse_key(key: str) -> list[Any]:
    """`plans[id=basic].days`, `items[0]` and `"dotted.name".value`."""
    parts, at = [], 0
    while at < len(key):
        found = _SEGMENT.match(key, at)
        if not found or (at == 0) == found[0].startswith("."):
            if not found or found[2] is None and found[3] is None or at == 0:
                raise InvalidInput(f"invalid key {key!r}")
        if found[1] is not None:
            parts.append(re.sub(r"\\(.)", r"\1", found[1]))
        elif found[2] is not None:
            parts.append(int(found[2]))
        elif found[3] is not None:
            parts.append((found[3], found[4]))
        else:
            parts.append(found[5].strip())
        at = found.end()
    if not parts:
        raise InvalidInput("a key cannot be empty")
    return parts


def lookup(node: Node, key: str) -> list[Node]:
    """All nodes a key can mean. A flat file may use a dotted name as one key."""
    def walk(at: Node, rest: list[Any]) -> Iterator[Node]:
        if not rest:
            yield at
        elif isinstance(rest[0], int):
            if at.kind == "list" and rest[0] < len(at.items):
                yield from walk(at.items[rest[0]], rest[1:])
        elif isinstance(rest[0], tuple):
            name, wanted = rest[0]
            for item in at.items:
                child = item.members.get(name)
                if child is not None and child.kind == "scalar" and scalar_text(child.value) == wanted:
                    yield from walk(item, rest[1:])
        elif at.kind == "map":
            for size in range(1, len(rest) + 1):
                names = rest[:size]
                if not all(isinstance(n, str) for n in names):
                    break
                child = at.members.get(".".join(names))
                if child is not None:
                    yield from walk(child, rest[size:])
    return list(walk(node, parse_key(key)))


def scalar_text(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _add(node: Node, name: str, child: Node, position: int) -> None:
    if name in node.members:
        raise Malformed(f"the key {name} appears twice", position)
    node.members[name] = child


# JSON --------------------------------------------------------------------------------------

_WS = re.compile(r"[ \t\r\n]*")
_NUMBER = re.compile(r"-?(?:0|[1-9]\d*)(\.\d+)?([eE][+-]?\d+)?")
_WORDS = {"true": True, "false": False, "null": None}


def _json_value(text: str, at: int, depth: int) -> Node:
    if depth > DEPTH:
        raise Malformed("the data is nested too deeply", at)
    char = text[at:at + 1]
    if char == "{" or char == "[":
        node = Node("map" if char == "{" else "list", at, at)
        close = "}" if char == "{" else "]"
        at = _WS.match(text, at + 1).end()
        while text[at:at + 1] != close:
            if node.members or node.items:
                if text[at:at + 1] != ",":
                    raise Malformed("expected a comma", at)
                at = _WS.match(text, at + 1).end()
            begin, name = at, None
            if char == "{":
                if text[at:at + 1] != '"':
                    raise Malformed("expected a quoted key", at)
                name, at = _json_string(text, at)
                at = _WS.match(text, at).end()
                if text[at:at + 1] != ":":
                    raise Malformed("expected a colon", at)
                at = _WS.match(text, at + 1).end()
            child = _json_value(text, at, depth + 1)
            at = _WS.match(text, child.end).end()
            if name is None:
                node.items.append(child)
            else:
                child.start = begin
                _add(node, name, child, begin)
        node.end = at + 1
        return node
    if char == '"':
        value, end = _json_string(text, at)
        return Node("scalar", at, end, value)
    if found := _NUMBER.match(text, at):
        return Node("scalar", at, found.end(), Decimal(found[0]) if found[1] or found[2] else int(found[0]))
    for word, value in _WORDS.items():
        if text.startswith(word, at):
            return Node("scalar", at, at + len(word), value)
    raise Malformed("expected a value", at)


def _json_string(text: str, at: int) -> tuple[str, int]:
    try:
        return scanstring(text, at + 1, True)
    except ValueError:
        raise Malformed("invalid text value", at) from None


def parse_json(text: str) -> Node:
    node = _json_value(text, _WS.match(text).end(), 0)
    end = _WS.match(text, node.end).end()
    if end != len(text):
        raise Malformed("unexpected content after the value", end)
    return node


def parse_jsonl(text: str) -> Node:
    result, at = Node("list", 0, len(text)), 0
    while (at := _WS.match(text, at).end()) < len(text):
        node = _json_value(text, at, 0)
        rest = re.compile(r"[ \t\r]*(\n|$)").match(text, node.end)
        if not rest:
            raise Malformed("expected one value on each line", node.end)
        result.items.append(node)
        at = rest.end()
    return result


# TOML --------------------------------------------------------------------------------------

_TOML_KEY = re.compile(r"""[ \t]*(?:([A-Za-z0-9_-]+)|("(?:[^"\\\n]|\\.)*")|('[^'\n]*'))[ \t]*(\.)?""")
_TOML_SKIP = re.compile(r'"""(?:[^\\]|\\.)*?"{3,5}|\'\'\'.*?\'{3,5}|"(?:[^"\\\n]|\\.)*"|\'[^\'\n]*\'|#[^\n]*|[\[{]|[\]}]|\n', re.S)


def _toml_name(text: str, at: int) -> tuple[list[str], int]:
    names = []
    while found := _TOML_KEY.match(text, at):
        names.append(found[1] or tomllib.loads("k = " + (found[2] or found[3]))["k"])
        at = found.end()
        if not found[4]:
            return names, at
    raise Malformed("expected a key", at)


def _toml_end(text: str, at: int) -> int:
    depth = 0
    for found in _TOML_SKIP.finditer(text, at):
        token = found[0]
        if token in "[{":
            depth += 1
        elif token in "]}":
            depth -= 1
        elif token == "\n" and not depth or token.startswith("#") and not depth:
            return len(text[:found.start()].rstrip()) if token == "\n" else at + len(text[at:found.start()].rstrip())
    return len(text.rstrip())


def _simple(value: Any) -> Any:
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    return value


def _tree(value: Any, path: tuple[Any, ...], places: dict[tuple[Any, ...], tuple[int, int]], outer: tuple[int, int]) -> Node:
    span = places.get(path, outer)
    if isinstance(value, dict):
        node = Node("map", *span, members={k: _tree(v, (*path, k), places, span) for k, v in value.items()})
        inner = list(node.members.values())
    elif isinstance(value, list):
        node = Node("list", *span, items=[_tree(v, (*path, i), places, span) for i, v in enumerate(value)])
        inner = node.items
    else:
        return Node("scalar", *span, _simple(value))
    if path in places and inner:
        node.end = max(node.end, *(n.end for n in inner))
    elif inner and path:
        node.start, node.end = min(n.start for n in inner), max(n.end for n in inner)
    return node


@dataclass(frozen=True)
class Entry:
    """One place of a TOML text that opens a table or states a value. `path` counts the rows of repeated tables."""

    path: tuple[Any, ...]
    names: int  # of the path, as many as this place writes itself
    start: int
    value: int  # where the value begins, the end for a table
    end: int
    table: bool = False


def toml_entries(text: str) -> Iterator[Entry]:
    """The places in their order. The text has to be valid, with one sign for the end of a line."""
    counts: dict[tuple[Any, ...], int] = {}
    table: tuple[Any, ...] = ()

    def inside(names: list[str], many: bool) -> tuple[Any, ...]:
        path: tuple[Any, ...] = ()
        for index, name in enumerate(names):
            path = (*path, name)
            if many and index == len(names) - 1:
                counts[path] = counts.get(path, 0) + 1
            if path in counts:
                path = (*path, counts[path] - 1)
        return path

    at = 0
    while at < len(text):
        skip = re.compile(r"[ \t]*(?:#[^\n]*)?(?:\n|$)").match(text, at)
        if skip:
            at = max(skip.end(), at + 1)
            continue
        at = re.compile(r"[ \t]*").match(text, at).end()
        if text[at] == "[":
            many = text.startswith("[[", at)
            names, end = _toml_name(text, at + 1 + many)
            table = inside(names, many)
            end = text.index("]", end) + 1 + many
            yield Entry(table, len(names), at, end, end, True)
        else:
            names, value = _toml_name(text, at)
            end = _toml_end(text, value + 1)
            yield Entry((*table, *names), len(names), at, re.compile(r"[ \t]*").match(text, value + 1).end(), end)
        newline = text.find("\n", end)
        at = len(text) if newline < 0 else newline + 1


def has_notes(text: str) -> bool:
    """Whether a value of a TOML text holds a comment."""
    return any(found[0].startswith("#") for found in _TOML_SKIP.finditer(text))


def parse_toml(text: str) -> Node:
    text = text.replace("\r\n", " \n")  # Equal length, so positions stay valid.
    try:
        data = tomllib.loads(text, parse_float=Decimal)
    except (tomllib.TOMLDecodeError, RecursionError, InvalidOperation) as error:
        raise Malformed(str(error)) from None
    places: dict[tuple[Any, ...], tuple[int, int]] = {}
    for entry in toml_entries(text):
        for size in range(1, 1 if entry.table else entry.names):
            places.setdefault(entry.path[:size - entry.names], (entry.start, entry.end))
        places[entry.path] = (entry.start, entry.end)
    return _tree(data, (), places, (0, len(text)))


# Line formats -------------------------------------------------------------------------------

def _lines(text: str) -> Iterator[tuple[int, str]]:
    for found in re.finditer(r"[^\r\n]+", text):
        yield found.start(), found[0]


def unescape(text: str) -> str:
    """Resolve the escapes that property files and string tables share. Unknown ones stand for their character."""
    plain = {"n": "\n", "t": "\t", "r": "\r", "f": "\f"}
    text = re.sub(r"\\(?:[uU]([0-9A-Fa-f]{4})|([\s\S]))", lambda m: chr(int(m[1], 16)) if m[1] else plain.get(m[2], m[2]), text)
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")  # Two escapes can name one character.


def parse_properties(text: str) -> Node:
    """Java property files with continued lines and escapes."""
    root, lines, at = Node("map", 0, len(text)), list(_lines(text)), 0
    while at < len(lines):
        start, line = lines[at]
        at += 1
        body = line.lstrip()
        if not body or body[0] in "#!":
            continue
        end = start + len(line.rstrip())
        while re.search(r"(?<!\\)(?:\\\\)*\\$", body) and at < len(lines):
            body, end = body[:-1] + lines[at][1].lstrip(), lines[at][0] + len(lines[at][1].rstrip())
            at += 1
        found = re.match(r"((?:\\.|[^\s=:\\])+)(?:\s*[=:]\s*|\s+|$)", body)
        if not found:
            raise Malformed("expected a key and a value", start)
        _add(root, unescape(found[1]), Node("scalar", start, end, unescape(body[found.end():])), start)
    return root


def _unquote(value: str) -> str:
    return value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'" else value


def parse_ini(text: str) -> Node:
    root = Node("map", 0, len(text))
    section, last = root, None
    for start, line in _lines(text):
        body = line.strip()
        if not body or body[0] in "#;":
            continue
        end = start + len(line.rstrip())
        if line[0] in " \t" and last is not None:
            last.value, last.end = f"{last.value}\n{body}", end
        elif body[0] == "[":
            if not body.endswith("]"):
                raise Malformed("invalid section", start)
            section, last = Node("map", start, end), None
            _add(root, body[1:-1].strip(), section, start)
        else:
            found = re.match(r"([^=:]+?)\s*[=:]\s*(.*)", body)
            if not found:
                raise Malformed("expected a key and a value", start)
            last = Node("scalar", start, end, _unquote(found[2]))
            _add(section, found[1], last, start)
            section.end = end
    return root


def parse_env(text: str) -> Node:
    root = Node("map", 0, len(text))
    for start, line in _lines(text):
        body = line.strip()
        if not body or body[0] in "#!":
            continue
        found = re.fullmatch(r"(?:export\s+)?([^\s=:]+)\s*[=:]\s*(.*)", body)
        if not found:
            raise Malformed("expected a key and a value", start)
        value = found[2]
        if value[:1] not in ('"', "'"):
            value = re.sub(r"(?<!\s)\s+#.*$", "", value)
        _add(root, found[1], Node("scalar", start, start + len(line.rstrip()), _unquote(value)), start)
    return root


def parse_table(text: str, delimiter: str) -> Node:
    """Rows as objects named by the header. Every row must have the declared width."""
    mark = re.escape(delimiter)
    cell = re.compile(rf'(?:"((?:[^"]|"")*)"|([^{mark}\r\n"]*))({mark}|\r\n|\r|\n|$)')
    rows, row, at = [], [], 0
    while at < len(text):
        found = cell.match(text, at)
        if not found:
            raise Malformed("invalid quoting in a table row", at)
        quoted = found[1] is not None
        value = found[1].replace('""', '"') if quoted else found[2]
        row.append(Node("scalar", at, found.start(3), value))
        at = found.end()
        if found[3] == delimiter:
            if at == len(text):
                row.append(Node("scalar", at, at, ""))
            else:
                continue
        if len(row) > 1 or row[0].value or quoted:
            rows.append(row)
        row = []
    if not rows:
        raise Malformed("the table has no header")
    names = [c.value for c in rows[0]]
    if len(set(names)) != len(names):
        raise Malformed("the header repeats a column name", rows[0][0].start)
    result = Node("list", 0, len(text))
    for cells in rows[1:]:
        if len(cells) != len(names):
            raise Malformed(f"a row has {len(cells)} cells, the header has {len(names)}", cells[0].start)
        result.items.append(Node("map", cells[0].start, cells[-1].end, members=dict(zip(names, cells))))
    return result


# YAML ---------------------------------------------------------------------------------------

_YAML_KEY = re.compile(r"""("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s#&*!|>%@`"'\[\]{},?:-](?:[^:#]|:(?=\S)|(?<=\S)#)*?|-(?=\S)(?:[^:#]|:(?=\S))*?)(?<!\s)\s*:(?=\s|$)""")
_YAML_COMMENT = re.compile(r"(?:^|\s)#.*$")
_YAML_QUOTED = re.compile(r""""(?:[^"\\]|\\.)*"|'(?:[^']|'')*'(?!')""")
_YAML_ESCAPE = re.compile(r"\\u[dD][89abAB][0-9a-fA-F]{2}\\u[dD][c-fC-F][0-9a-fA-F]{2}|\\u[0-9a-fA-F]{4}|\\x[0-9a-fA-F]{2}|\\U[0-9a-fA-F]{8}|\\.", re.S)
_YAML_ESCAPES = {"0": "\0", "a": "\a", "b": "\b", "t": "\t", "\t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r", "e": "\x1b", " ": " ", '"': '"', "/": "/", "\\": "\\", "N": "\x85", "_": "\xa0", "L": "\u2028", "P": "\u2029"}
_YAML_ENDS = {'"': re.compile(r"""(?:[^"\\]|\\.)*\""""), "'": re.compile(r"(?:[^']|'')*'(?!')")}  # a line in which quoted text ends


class _Yaml:
    """Block mappings, sequences, scalars, text that goes on in the next lines, and one-line flow values. Anchors, tags and merges are refused."""

    def __init__(self, text: str):
        self.text = text
        self.rows: list[tuple[int, int, str]] = []  # indent, start of content, content
        self.raw = list(_all_lines(text))
        self.begins = [start for start, _ in self.raw]
        for start, line in self.raw:
            body = line.strip(" ")
            if not body.strip() or body.startswith("#"):
                continue
            indent = len(line) - len(line.lstrip(" "))
            self.rows.append((indent, start + indent, line[indent:].rstrip()))
        if self.rows and self.rows[0][2] == "---":
            self.rows.pop(0)
        for indent, start, body in self.rows:
            if indent == 0 and (body in ("---", "...") or body.startswith(("%", "--- "))):  # Further inside it is text.
                raise Malformed("several documents or directives are not supported", start)
        self.at = 0

    def parse(self) -> Node:
        if not self.rows:
            return Node("scalar", 0, 0, None)
        node = self.block(self.rows[0][0], 0)
        if self.at < len(self.rows):
            raise Malformed("inconsistent indentation", self.rows[self.at][1])
        return node

    def block(self, indent: int, depth: int) -> Node:
        if depth > DEPTH:
            raise Malformed("the data is nested too deeply", self.rows[self.at][1])
        _, start, body = self.rows[self.at]
        if body.startswith("\t"):
            raise Malformed("tabs cannot indent YAML", start)
        if body == "-" or body.startswith("- "):
            node = Node("list", start, start)
            while self.at < len(self.rows) and self.rows[self.at][0] == indent and (self.rows[self.at][2] + " ").startswith("- "):
                node.items.append(self.entry(indent, depth))
                node.end = node.items[-1].end
            return node
        if not _YAML_KEY.match(body):
            self.at += 1
            return self.scalar(body, start, indent - 1)
        node = Node("map", start, start)
        while self.at < len(self.rows) and self.rows[self.at][0] == indent:
            _, start, body = self.rows[self.at]
            found = _YAML_KEY.match(body)
            if not found:
                raise Malformed("expected a key", start)
            name = self.value(found[1], start).value
            if name == "<<":
                raise Malformed("merge keys are not supported", start)
            child = self.member(body[found.end():], start + found.end(), indent, depth)
            child.start = start
            _add(node, scalar_text(name), child, start)
            node.end = child.end
        return node

    def entry(self, indent: int, depth: int) -> Node:
        _, start, body = self.rows[self.at]
        rest = body[1:]
        inner = len(rest) - len(rest.lstrip(" ")) + 1
        content = body[inner:]
        if content and not content.startswith("#") and (_YAML_KEY.match(content) or content.startswith("- ")):
            self.rows[self.at] = (indent + inner, start + inner, content)
            node = self.block(indent + inner, depth + 1)
        else:
            node = self.member(rest, start + 1, indent, depth, listed=True)
        node.start = start
        return node

    def member(self, rest: str, start: int, indent: int, depth: int, *, listed: bool = False) -> Node:
        """The value after a colon or dash, on the same line or in the indented block below."""
        self.at += 1
        lead = len(rest) - len(rest.lstrip(" "))
        body, start = rest[lead:], start + lead
        if body and not body.startswith("#"):
            return self.scalar(body, start, indent)
        if self.at < len(self.rows):
            below = self.rows[self.at]
            if below[0] > indent or below[0] == indent and not listed and (below[2] + " ").startswith("- "):
                return self.block(below[0], depth + 1)
        return Node("scalar", start, start, None)

    def scalar(self, body: str, start: int, indent: int) -> Node:
        if found := re.fullmatch(r"([|>])([+-]?)\s*(#.*)?", body):
            return self.literal(found[1], found[2], start, indent)
        deeper = self.at < len(self.rows) and self.rows[self.at][0] > indent
        if not _YAML_QUOTED.match(body) if body[0] in "\"'" else deeper and body[0] not in "[{":
            return self.continued(body, start, indent)
        return self.value(body, start)

    def continued(self, body: str, start: int, indent: int) -> Node:
        """Text that goes on in the lines below. A line break becomes a space, and empty lines stay as line breaks."""
        mark = body[0] if body[0] in "\"'" else ""
        if not mark and (": " in body or body.endswith(":")):
            raise Malformed("a nested key needs its own line", start)
        parts, empty, end, last = [body], 0, start, start
        index = bisect_right(self.begins, start)
        while index < len(self.raw):
            at, line = self.raw[index]
            said = line.strip(" \t")
            if not said:
                empty += 1
            elif len(line) - len(line.lstrip(" ")) <= indent:
                break
            elif not mark and (parts[-1] != _YAML_COMMENT.sub("", parts[-1]).rstrip() or said.startswith("#")):
                raise Malformed("a comment inside of text that goes on in the next line", at)
            elif not mark and (": " in said or said.endswith(":")):
                raise Malformed("a nested key needs its own line", at)
            else:
                parts += ["\\n" * empty if empty and mark == '"' else "\n" * empty if empty else "" if mark == '"' and _odd(parts[-1]) else " ", said]
                if mark == '"' and parts[-2] == "":
                    parts[-3] = parts[-3][:-1]  # The break was escaped, so it does not count.
                closed = _YAML_ENDS[mark].match(said) if mark else None
                empty, last = 0, at + len(line)
                end = at + line.index(said) + len(closed[0] if closed else said if mark else _YAML_COMMENT.sub("", said).rstrip())
                if closed:
                    break
            index += 1
        while self.at < len(self.rows) and self.rows[self.at][1] < last:
            self.at += 1
        if self.at < len(self.rows) and self.rows[self.at][0] > indent:
            raise Malformed("inconsistent indentation", self.rows[self.at][1])
        whole = "".join(parts)
        if mark and not _YAML_QUOTED.match(whole):
            raise Malformed("quoted text does not end", start)
        if mark:
            node = self.value(whole, start)
            return Node("scalar", start, end, node.value)
        whole = _YAML_COMMENT.sub("", whole).rstrip()
        if whole[:1] in ("&", "*", "!", "@", "`", "%", "|", ">"):
            self.plain(whole, start)
        return Node("scalar", start, end, whole)

    def literal(self, style: str, chomp: str, start: int, indent: int) -> Node:
        index = bisect_right(self.begins, start)
        lines, width, end = [], None, start + 1
        while index < len(self.raw):
            at, line = self.raw[index]
            own = len(line) - len(line.lstrip(" "))
            if line.strip():
                if own <= indent or width is not None and own < width:
                    break
                width = own if width is None else width
                end = at + len(line)
            lines.append(line[width or 0:] if line.strip() else "")
            index += 1
        while self.at < len(self.rows) and self.rows[self.at][1] < end:
            self.at += 1
        body = "\n".join(lines).rstrip("\n") if chomp != "+" else "\n".join(lines)
        if style == ">":
            body = re.sub(r"(?<!\n)\n(?=[^\s\n])", " ", body)
            body = re.sub(r"\n(\n+)", r"\1", body)
        return Node("scalar", start, end, body + ("" if chomp == "-" or not body else "\n"))

    def value(self, body: str, start: int) -> Node:
        if body[0] in "[{":
            node, end = self.flow(body, 0, start, 0)
            if _YAML_COMMENT.sub("", body[end:]).strip():
                raise Malformed("unexpected content after a value", start + end)
            return node
        if body[0] in "\"'":
            value, end = self.quoted(body, 0, start)
            if _YAML_COMMENT.sub("", body[end:]).strip():
                raise Malformed("unexpected content after quoted text", start + end)
            return Node("scalar", start, start + end, value)
        body = _YAML_COMMENT.sub("", body).rstrip()
        return Node("scalar", start, start + len(body), self.plain(body, start))

    def quoted(self, body: str, at: int, start: int) -> tuple[str, int]:
        found = _YAML_QUOTED.match(body, at)
        if not found:
            raise Malformed("quoted text does not end", start + at)
        inner = found[0][1:-1]
        if body[at] == "'":
            return inner.replace("''", "'"), found.end()
        return _YAML_ESCAPE.sub(lambda x: yaml_escape(x[0]) or self.fail(start + at, "this escape is not supported"), inner), found.end()

    @staticmethod
    def fail(start: int, message: str) -> Any:
        raise Malformed(message, start)

    def plain(self, body: str, start: int) -> Any:
        if body[:1] in ("&", "*", "!", "@", "`", "%", "|", ">"):
            raise Malformed("anchors, aliases, tags and reserved marks are not supported", start)
        if body in ("", "~", "null", "Null", "NULL"):
            return None
        if body in ("true", "True", "TRUE", "false", "False", "FALSE"):
            return body[0] in "tT"
        if re.fullmatch(r"[-+]?\d+", body):
            return int(body)
        if re.fullmatch(r"[-+]?(\.\d+|\d+(\.\d*)?)([eE][-+]?\d+)?", body):
            return Decimal(body)
        if re.fullmatch(r"0x[0-9a-fA-F]+|0o[0-7]+", body):
            return int(body, 0)
        if ": " in body or body.endswith(":"):
            raise Malformed("a nested key needs its own line", start)
        return body

    def flow(self, body: str, at: int, start: int, depth: int) -> tuple[Node, int]:
        if depth > DEPTH:
            raise Malformed("the data is nested too deeply", start + at)
        mapping = body[at] == "{"
        node, close, begin = Node("map" if mapping else "list", start + at, start + at), "}" if mapping else "]", at
        at += 1
        while True:
            at = re.compile(r"\s*").match(body, at).end()
            if at >= len(body):
                raise Malformed("a flow value must end on its line", start + begin)
            if body[at] == close:
                node.end = start + at + 1
                return node, at + 1
            first = at
            name = None
            if mapping:
                if body[at] in "\"'":
                    name, at = self.quoted(body, at, start)
                else:
                    found = re.compile(r"[^:,{}\[\]]+").match(body, at) or self.fail(start + at, "expected a key")
                    name, at = found[0].strip(), found.end()
                found = re.compile(r"\s*:\s*").match(body, at) or self.fail(start + at, "expected a colon")
                at = found.end()
            if body[at:at + 1] in ("[", "{"):
                child, at = self.flow(body, at, start, depth + 1)
            elif body[at:at + 1] in ('"', "'"):
                here = at
                value, at = self.quoted(body, at, start)
                child = Node("scalar", start + here, start + at, value)
            else:
                found = re.compile(r"[^,\[\]{}]*").match(body, at)
                child = Node("scalar", start + at, start + at + len(found[0].rstrip()), self.plain(found[0].strip(), start + at))
                at = found.end()
            if name is None:
                node.items.append(child)
            else:
                child.start = start + first
                _add(node, name, child, start + first)
            at = re.compile(r"\s*").match(body, at).end()
            if body[at:at + 1] == ",":
                at += 1
            elif body[at:at + 1] != close:
                raise Malformed("expected a comma", start + at)


def yaml_escape(text: str) -> str:
    """The character behind an escape in double quotes, or nothing if there is none. JSON knows some of them."""
    if len(text) == 12:
        return json.loads(f'"{text}"')
    if len(text) > 2:
        code = int(text[2:], 16)
        return chr(code) if code <= 0x10FFFF else ""
    return _YAML_ESCAPES.get(text[1:], "")


def spelled(raw: str) -> Iterator[tuple[str, int, int]]:
    """Each character of a text in double quotes, with the start and the end of its notation."""
    at = 1
    for found in _YAML_ESCAPE.finditer(raw, 1, len(raw) - 1):
        yield from ((raw[i], i, i + 1) for i in range(at, found.start()))
        yield yaml_escape(found[0]), found.start(), found.end()
        at = found.end()
    yield from ((raw[i], i, i + 1) for i in range(at, len(raw) - 1))


def _odd(text: str) -> bool:
    """Whether a line of quoted text ends with a mark that escapes the line break."""
    return (len(text) - len(text.rstrip("\\"))) % 2 == 1


def _all_lines(text: str) -> Iterator[tuple[int, str]]:
    at = 0
    for line in re.split(r"(\r\n|\r|\n)", text):
        if line not in ("\r\n", "\r", "\n"):
            yield at, line
        at += len(line)


def parse_yaml(text: str) -> Node:
    return _Yaml(text).parse()


PARSERS: dict[str, Callable[[str], Node]] = {
    "application/vnd.oai.openapi+json": parse_json, "application/vnd.oai.openapi+yaml": parse_yaml,
    "application/json": parse_json, "application/jsonl": parse_jsonl, "application/toml": parse_toml,
    "application/yaml": parse_yaml, "text/x-ini": parse_ini, "text/x-env": parse_env, "text/x-java-properties": parse_properties,
    "text/csv": lambda t: parse_table(t, ","), "text/tab-separated-values": lambda t: parse_table(t, "\t"),
}


def parse(text: str, media_type: str) -> Node:
    if media_type not in PARSERS:
        raise Malformed(f"{media_type} holds no structured keys")
    try:
        return PARSERS[media_type](text)
    except (ValueError, ArithmeticError) as error:  # Python reads numbers of many thousand digits only on demand.
        if isinstance(error, InvalidInput):
            raise
        raise Malformed(f"it holds a value that cannot be read: {str(error).partition(';')[0][:100] or type(error).__name__}") from None
