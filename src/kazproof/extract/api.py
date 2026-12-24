"""Read the description of a web interface, OpenAPI 3 or Swagger 2, as a page: operations, limits of parameters and fields, and what their texts say.

Every part keeps its place in the file. References are not followed, because what they name is read where it is defined.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
import re
from typing import Any
from urllib.parse import urlsplit

from .markdown import parse_markdown
from .regions import Block, Document, Visible
from .structured import Malformed, Node, join, parse, spelled
from .text import Text

TYPES = {"application/json": "application/vnd.oai.openapi+json", "application/yaml": "application/vnd.oai.openapi+yaml"}
METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace", "query")
# Columns of the table that a reader of the description would see, for what a value may be.
COLUMNS = {"default": "Default", "minimum": "Minimum", "maximum": "Maximum", "exclusiveMinimum": "Greater than", "exclusiveMaximum": "Less than", "minLength": "Minimum length",
           "maxLength": "Maximum length", "minItems": "Minimum number of items", "maxItems": "Maximum number of items", "minProperties": "Minimum number of fields",
           "maxProperties": "Maximum number of fields", "multipleOf": "Multiple of", "enum": "Allowed values"}
NAME, DESCRIPTION = "Name", "Description"
GROUPS = ("schemas", "responses", "parameters", "requestBodies", "headers", "securitySchemes", "definitions", "securityDefinitions", "links")
_SIGN = {"application/json": re.compile(rb'"openapi"\s*:\s*"3\.|"swagger"\s*:\s*"2\.0"'),
         "application/yaml": re.compile(rb"""^(?:\xef\xbb\xbf)?["']?(?:openapi["']?[ \t]*:[ \t]+["']?3\.|swagger["']?[ \t]*:[ \t]+["']?2\.0)""", re.M)}
_LOST = re.compile("[\ud800-\udfff]")
_KEY = re.compile(r""""(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\n]*?(?=\s*:(?:\s|$))|""", re.M)
_PARAMETER = re.compile(r"\\\{[^{}/]+\\\}")


def api_type(data: bytes, media_type: str) -> str:
    """The media type of such a description. Its name says no more than that it is JSON or YAML."""
    if media_type not in TYPES or not _SIGN[media_type].search(data):
        return media_type
    if media_type == "application/json":  # What looks like the sign can be a part of an example.
        try:
            root = parse(Text(data).text, media_type)
        except ValueError:
            return media_type
        if not any(name in root.members for name in ("openapi", "swagger")):
            return media_type
    return TYPES[media_type]


def _map(node: Node | None) -> dict[str, Node]:
    return node.members if node is not None and node.kind == "map" else {}


def _said(node: Node | None) -> bool:
    return node is not None and node.kind == "scalar" and isinstance(node.value, str) and bool(node.value.strip())


# Places --------------------------------------------------------------------------------------

class Spelling:
    """Where the file writes each character of a value."""

    def __init__(self, text: str, node: Node):
        value = node.value if isinstance(node.value, str) else text[node.begin:node.end]
        self.value = _LOST.sub("\ufffd", value).replace("\ufeff", " ")
        self.whole = node.begin, node.end - node.begin
        self.places: list[tuple[int, int]] = []  # start and length of the notation
        written = list(self._written(text[node.begin:node.end], node.begin))
        said = [x for x in value if not x.isspace()]
        if said != [x for x, _, _ in written]:
            self.places = [self.whole] * len(value)  # Only the whole is certain.
            return
        found, last = iter(written), node.begin
        for char in value:
            if char.isspace():
                self.places.append((last, 0))
            else:
                _, start, end = next(found)
                if self.places and self.places[-1] == (last, 0):  # A space can be a line break with the indentation behind it.
                    self.places[-1] = last, start - last
                self.places.append((start, end - start))
                last = end

    @staticmethod
    def _written(raw: str, first: int) -> Iterator[tuple[str, int, int]]:
        """Every character apart from white space."""
        if raw[:1] == '"':
            yield from ((x, first + a, first + b) for x, a, b in spelled(raw) if x and not x.isspace())
            return
        skip = raw.index("\n") if raw[:1] in ("|", ">") and "\n" in raw else 0
        marks, inside = (r"''|\S", raw[1:-1]) if raw[:1] == "'" else (r"\S", raw[skip:])
        first += 1 if raw[:1] == "'" else skip
        yield from ((x[0][0], first + x.start(), first + x.end()) for x in re.finditer(marks, inside))

    def add(self, visible: Visible, start: int = 0, end: int | None = None) -> None:
        end, at = len(self.value) if end is None else end, start
        while at < end:
            place, width = self.places[at]
            stop = at + 1
            while stop < end and (self.places[stop] == (place + stop - at, 1) if width == 1 else self.places[stop] == (place, width) and width):
                stop += 1
            visible.add(self.value[at:stop], place, stop - at if width == 1 else width)
            at = stop

    def range(self, start: int, end: int) -> tuple[int, int]:
        if not self.places:
            return self.whole[0], sum(self.whole)
        first = self.places[min(start, len(self.places) - 1)][0]
        return first, max(first, sum(self.places[max(start, min(end, len(self.places)) - 1) if start < len(self.places) else -1]))


# The page ------------------------------------------------------------------------------------

class _Page:
    """Walks through the file in its order. What no part of the page shows stays a value under its key."""

    def __init__(self, text: Text, root: Node):
        self.source, self.text, self.root = text.text, text, root
        self.blocks: list[Block] = []
        self.problems: list[Block] = []
        self.left_out: Counter[str] = Counter()
        self.shown: set[int] = set()
        self.tables = 0
        self.rows: dict[tuple[int, str], int] = {}
        self.lengths: Counter[int] = Counter()
        for key, node in root.members.items():
            self.part(key, node)
        for key, node in root.leaves():
            if node.kind == "scalar" and id(node) not in self.shown:
                self.blocks.append(Block("value", node.start, node.end, node.value if isinstance(node.value, str) else "", attrs={"key": key, "value": node.value}))
                if key.rpartition(".")[2].strip('"') == "$ref" and not str(node.value).startswith("#"):
                    self.left_out["reference to another file"] += 1
        self.blocks.sort(key=lambda b: b.start)

    def part(self, key: str, node: Node) -> None:
        if key == "info":
            if _said(node.members.get("title")):
                self.line("title", node.members["title"], ())
            self.prose(node.members.get("summary"), ())
            self.prose(node.members.get("description"), ())
        elif key in ("paths", "webhooks"):
            for path, item in _map(node).items():
                self.path(path, item)
        elif key == "components":
            for name, group in _map(node).items():
                self.group(name, group)
        elif key in GROUPS:
            self.group(key, node)
        elif key in ("tags", "servers"):
            for item in node.items:
                name = item.members.get("name")
                if _said(name):
                    self.line("heading", name, (), level=1)
                self.prose(item.members.get("description"), (str(name.value),) if _said(name) else ())
        elif key == "externalDocs":
            self.prose(node.members.get("description"), ())

    # Structure ------------------------------------------------------------------------------

    def key_of(self, node: Node) -> tuple[int, int]:
        """The key that names a value, with its quotes."""
        found = _KEY.match(self.source, node.start)
        return node.start, max(node.start + 1, min(found.end(), max(node.begin, node.start + 1)))

    def heading(self, text: str, node: Node, level: int, chain: tuple[str, ...]) -> tuple[str, ...]:
        """Named by a key of the file."""
        self.blocks.append(Block("heading", *self.key_of(node), text, chain, attrs={"level": level}, codes=((0, len(text)),)))
        return (*chain, text)

    def table(self) -> int:
        self.tables += 1
        return self.tables

    def path(self, path: str, item: Node) -> None:
        chain = self.heading(path, item, 1, ())
        shared = self.table()
        for key, node in _map(item).items():
            if key in METHODS:
                self.operation(f"{key.upper()} {path}", node, chain)
            elif key == "parameters":
                self.parameters(shared, node, chain)
            elif key in ("summary", "description"):
                self.prose(node, chain)

    def operation(self, name: str, node: Node, above: tuple[str, ...]) -> None:
        chain, takes, gives = self.heading(name, node, 2, above), self.table(), self.table()
        for key, child in _map(node).items():
            if key in ("summary", "description"):
                self.prose(child, chain)
            elif key == "parameters":
                self.parameters(takes, child, chain)
            elif key == "requestBody":
                self.body(takes, child, chain)
            elif key == "responses":
                for code, answer in _map(child).items():
                    self.answer(gives, code, answer, chain)
            elif key == "callbacks":
                for event in _map(child).values():
                    for path, item in _map(event).items():
                        for method, inner in _map(item).items():
                            if method in METHODS:
                                self.operation(f"{method.upper()} {path}", inner, chain)

    def group(self, kind: str, node: Node) -> None:
        shared = self.table()
        for name, item in _map(node).items():
            if kind == "parameters":
                self.parameter(shared, item, ())
            elif kind in ("schemas", "definitions", "headers", "requestBodies", "responses", "securitySchemes", "securityDefinitions"):
                chain, table = self.heading(name, item, 1, ()), self.table()
                if kind == "requestBodies":
                    self.body(table, item, chain)
                    continue
                self.prose(item.members.get("description"), chain)
                if kind == "responses":
                    self.content(table, "", item, chain)
                else:
                    self.schema(table, name if kind == "headers" else "", item, chain, told=True)

    def parameters(self, table: int, node: Node, chain: tuple[str, ...]) -> None:
        for item in node.items:
            self.parameter(table, item, chain)

    def parameter(self, table: int, item: Node, chain: tuple[str, ...]) -> None:
        name = item.members.get("name")
        if not _said(name):
            return  # A reference, or not a parameter.
        self.cell(table, name.value, NAME, [name], chain)
        for key, node in item.members.items():
            if key == "description":
                self.prose(node, chain, row=(table, name.value))
            elif key == "schema":
                self.schema(table, "" if _is(item, "in", "body") else name.value, node, chain)
            elif key == "content":
                self.media(table, name.value, node, chain)
            elif key in COLUMNS:
                self.limit(table, name.value, key, node, chain)
            elif key == "items":
                self.schema(table, f"{name.value}[]", node, chain)

    def body(self, table: int, node: Node, chain: tuple[str, ...]) -> None:
        self.prose(node.members.get("description"), chain)
        self.media(table, "", node.members.get("content"), chain)

    def media(self, table: int, name: str, node: Node | None, chain: tuple[str, ...]) -> None:
        for kind in _map(node).values():
            if "schema" in kind.members:
                self.schema(table, name, kind.members["schema"], chain)

    def content(self, table: int, name: str, node: Node, chain: tuple[str, ...]) -> None:
        """What an answer holds."""
        self.media(table, name, node.members.get("content"), chain)
        if "schema" in node.members:
            self.schema(table, name, node.members["schema"], chain)
        for header, item in _map(node.members.get("headers")).items():
            self.key(table, header, item, chain)
            self.schema(table, header, item, chain)

    def answer(self, table: int, code: str, node: Node, chain: tuple[str, ...]) -> None:
        self.key(table, code, node, chain)
        self.prose(node.members.get("description"), chain, row=(table, code))
        self.content(self.table(), "", node, chain)

    def schema(self, table: int, name: str, node: Node, chain: tuple[str, ...], told: bool = False) -> None:
        """The limits of a value and of all fields below it. `told` means that its own description was shown before."""
        for key, child in _map(node).items():
            if key == "description" and not told:
                self.prose(child, chain, row=(table, name) if name else None)
            elif key in COLUMNS:
                self.limit(table, name, key, child, chain)
            elif key == "properties":
                for field, inner in _map(child).items():
                    whole = join(name, field)
                    self.key(table, whole, inner, chain)
                    self.schema(table, whole, inner, chain)
            elif key in ("items", "additionalProperties", "schema") and child.kind == "map":
                self.schema(table, {"items": f"{name}[]", "additionalProperties": f"{name}.*" if name else "*", "schema": name}[key], child, chain)
            elif key in ("allOf", "anyOf", "oneOf"):
                for inner in child.items:
                    self.schema(table, name, inner, chain)

    # Blocks ---------------------------------------------------------------------------------

    def line(self, form: str, node: Node, chain: tuple[str, ...], **attrs: Any) -> None:
        visible = Visible()
        Spelling(self.source, node).add(visible)
        self.shown.add(id(node))
        self.blocks.append(Block(form, node.begin, node.end, visible.text, chain, attrs=attrs, runs=tuple(visible.runs)))

    def place(self, table: int, name: str, column: str) -> dict[str, Any]:
        if (table, name) not in self.rows:
            self.lengths[table] += 1
            self.rows[table, name] = self.lengths[table]
        return {"table": table, "row": self.rows[table, name], "column": 0 if column == NAME else 1, "header": False, "column_name": column, "row_name": name}

    def key(self, table: int, name: str, node: Node, chain: tuple[str, ...]) -> None:
        """A row that a key of the file names."""
        self.blocks.append(Block("cell", *self.key_of(node), name, chain, attrs=self.place(table, name, NAME)))

    def cell(self, table: int, name: str, column: str, nodes: list[Node], chain: tuple[str, ...]) -> None:
        visible = Visible()
        for node in nodes:
            if visible.length:
                visible.add(", ", node.begin, 0)
            Spelling(self.source, node).add(visible)
            self.shown.add(id(node))
        if visible.text.strip():
            self.blocks.append(Block("cell", nodes[0].begin, nodes[-1].end, visible.text, chain, attrs=self.place(table, name, column), runs=tuple(visible.runs)))

    def limit(self, table: int, name: str, key: str, node: Node, chain: tuple[str, ...]) -> None:
        nodes = [x for x in (node.items if node.kind == "list" else [node]) if x.kind == "scalar" and x.value is not None and x.value != ""]
        if nodes:
            self.cell(table, name or (chain[-1] if chain else ""), COLUMNS[key], nodes, chain)

    def prose(self, node: Node | None, chain: tuple[str, ...], row: tuple[int, str] | None = None) -> None:
        """A description can hold Markdown."""
        if not _said(node):
            return
        self.shown.add(id(node))
        spelling, tables = Spelling(self.source, node), self.tables
        inner = parse_markdown(Text(spelling.value.encode("utf-8")), front=False)
        for problem in inner.problems:
            first, last = spelling.range(problem.start, problem.end)
            self.problems.append(replace(problem, start=first, end=last, heading=(*chain, *problem.heading)))
        for block in inner.blocks:
            visible = Visible()
            for index, (at, start, width) in enumerate(block.runs):
                stop = block.runs[index + 1][0] if index + 1 < len(block.runs) else len(block.text)
                if stop - at == width:
                    spelling.add(visible, start, start + width)
                else:
                    first, last = spelling.range(start, start + width)
                    visible.add(block.text[at:stop], first, last - first)
            attrs = dict(block.attrs)
            for name in ("list", "item", "within"):
                if type(attrs.get(name)) is int:
                    attrs[name] = spelling.range(attrs[name], attrs[name] + 1)[0]
            if "table" in attrs:
                attrs["table"] += tables
                self.tables = max(self.tables, attrs["table"])
            if "level" in attrs:
                attrs["level"] += len(chain)
            form = block.form
            if row is not None and form == "paragraph":
                form, attrs = "cell", {**attrs, **self.place(*row, DESCRIPTION)}
            elif row is not None:
                attrs.setdefault("summary", row[1])
            first, last = spelling.range(block.start, block.end)
            self.blocks.append(replace(block, form=form, start=first, end=last, heading=(*chain, *block.heading), attrs=attrs, runs=tuple(visible.runs)))


def _is(node: Node, name: str, value: str) -> bool:
    return (found := node.members.get(name)) is not None and found.value == value


def parse_api(text: Text, media_type: str) -> Document:
    try:
        root = parse(text.text, media_type)
    except Malformed as error:
        return Document("api", text, [], problems=[Block("data", error.position, len(text.text), status="malformed", detail=str(error))])
    page = _Page(text, root)
    return Document("api", text, page.blocks, root, page.problems, [(0, len(text.text))], left_out=page.left_out)


# Names ---------------------------------------------------------------------------------------

def operations(root: Node) -> Iterator[tuple[str, Node]]:
    """`GET /records/{id}` for every operation that a client can call."""
    if not any(name in root.members for name in ("openapi", "swagger")):
        raise Malformed("it is no OpenAPI 3 or Swagger 2 description")
    for path, item in _map(root.members.get("paths")).items():
        yield from ((f"{key.upper()} {path}", node) for key, node in _map(item).items() if key in METHODS)


def bases(root: Node) -> tuple[str, ...]:
    """Paths in front of all operations, which pages often write along."""
    servers = root.members.get("servers")
    found = [str(x.members["url"].value) for x in (servers.items if servers is not None else ()) if "url" in x.members]
    if (base := root.members.get("basePath")) is not None:
        found.append(str(base.value))
    return tuple(dict.fromkeys(p for x in found if (p := _path_of(x))))


def _path_of(address: str) -> str:
    try:
        return urlsplit(address).path.rstrip("/")
    except ValueError:
        return ""


def call_pattern(name: str, before: tuple[str, ...] = ()) -> re.Pattern[str]:
    """Finds an operation in a text, also with the address of a server and with other names for the parameters in its path."""
    method, _, path = name.partition(" ")
    shape = _PARAMETER.sub(r"(?:\\{[^{}/\\s]+\\}|:[\\w-]+|<[^<>/\\s]+>|\\[[^\\[\\]/\\s]+\\])", re.escape(path))
    front = f"(?:{'|'.join(map(re.escape, sorted(before, key=len, reverse=True)))})?" if before else ""
    return re.compile(rf"(?<![\w-]){method}[`\s]+(?:https?://[^\s/]+)?{front}{shape}/?(?![\w/{{:<\[-]|\.\w)")
