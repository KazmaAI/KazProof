"""Read the pages of the window without a browser: which actions they ask for, which addresses they lead to, and which pages there are.

It understands the part of JavaScript that the pages use. A name can go through small functions and constants on its way:
`const run = (name) => app.start(`care.${name}`)` and `run("check")` ask for `care.check`. What cannot be followed is told and never guessed.

Only code that a page comes to counts, see `Script.leads`. A function that nobody names is no button.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from itertools import count, product
from math import prod
from pathlib import Path
import posixpath
import re
from typing import Any

HOLE = "\0"  # stands for what only the running page knows
MARKS = re.compile(r"\.\.\.|=>|\?\.(?!\d)|\?\?=?|[=!]==?|&&=?|\|\|=?|\+\+|--|\*\*|[-+*/%<>]=|.", re.S)
WORD, NUMBER = re.compile(r"[^\W\d][\w$]*|[$#][\w$]*"), re.compile(r"\d[\w.]*")
REGEX = re.compile(r"/(?:[^/\\\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/\w*")
SPACE = re.compile(r"(?:\s|//[^\n]*|/\*.*?\*/)+", re.S)
BEFORE = {"return", "typeof", "case", "in", "of", "do", "else", "void", "delete", "await", "yield"}  # after these words a slash begins a pattern
NO_CALL = {"if", "for", "while", "switch", "catch", "function", "return", "await", "typeof", "super", "import"}
CLOSED = {"(": ")", "[": "]", "{": "}"}
BEGINS = {"const", "let", "var", "export", "import", "return", "for", "while", "throw", "function"}  # A value has ended before these words, also without a semicolon.
EACH = {"map", "forEach", "filter", "flatMap", "some", "every", "find", "findIndex"}  # They call a function with each member of a list.
KEEPS = {"filter", "slice", "sort", "reverse", "toSorted", "toReversed"}  # They give members of the same list.
QUESTIONS = {"includes", "has", "indexOf"}  # Whoever only asks a list for a name offers nothing.
SAME = {"===", "!==", "==", "!="}
DOORS = ("ask", "start", "go")
PARAM = re.compile("\1(\\d+):([\\w$]+)\1")  # a parameter of a function, known only where the function is called
MOST = 64  # values of one expression
_NUMBERS = count()


@dataclass(eq=False)
class Node:
    kind: str  # word, number, text, template, regex, mark or group
    text: str
    at: int
    end: int
    inner: list = field(default_factory=list)  # nodes of a group, or texts and lists of nodes of a template


@dataclass(eq=False)
class Function:
    ident: int
    name: str
    params: list[tuple[str, list[Node]]]  # name and default. A name is empty if it stands for several
    hidden: set[str]
    body: list[Node]
    short: bool  # the body is the value
    outer: Function | None
    module: Module
    at: int
    each: list[Node] = field(default_factory=list)  # the list whose members it gets, as in `list.map((x) => …)`
    returns: list[list[Node]] = field(default_factory=list)


@dataclass(eq=False)
class Call:
    name: str
    owner: str  # what stands before the point, or `?` if that is no single word
    args: list[list[Node]]
    scope: Function | None
    at: int
    module: Module
    each: list[Node] = field(default_factory=list)  # `list.map(line)` calls `line` with each member of the list


@dataclass(eq=False)
class Named:
    """A constant or function, with the code that belongs to it. Without its name nobody comes to that code."""

    name: str
    member: str  # of a table, such as `list` in `const place = { list: (app) => … }`
    declared: bool
    scope: Function | None
    start: int
    end: int
    module: Module
    nodes: list[Node]


@dataclass(eq=False)
class Mention:
    """A place where a name stands and is used. `member` is what stands behind the point, or `*`."""

    name: str
    member: str
    scope: Function | None
    at: int
    module: Module


@dataclass(eq=False)
class Page:
    path: str
    hidden: bool
    project: bool
    module: Module
    start: int
    end: int


@dataclass(eq=False)
class Use:
    """An action that is asked for, or an address that somebody is led to. `value` can hold holes."""

    kind: str  # ask, start or go
    value: str
    module: Module
    scope: Function | None
    at: int

    @property
    def place(self) -> str:
        return f"{self.module.name}:{self.module.source.count(chr(10), 0, self.at) + 1}"


class Module:
    def __init__(self, name: str, source: str):
        self.name, self.source = name, source
        try:
            self.nodes, _ = _nodes(source, 0, "")
        except ValueError as problem:
            raise ValueError(f"{name}: {problem}") from None
        self.functions: list[Function] = []
        self.calls: list[Call] = []
        self.named: dict[str, list[Named]] = {}
        self.within: dict[Function | None, list[Named]] = {}  # the same by the function around it
        self.parts: dict[tuple[Function | None, str], tuple[str, str]] = {}  # `const { ask: say } = app` gives `say` the member `ask` of `app`
        self.loops: list[tuple[str, list[Node], Function | None, int, int]] = []
        self.mentions: list[Mention] = []
        self.properties: list[tuple[str, list[Node], Function | None, int]] = []
        self.values: list[tuple[list[Node], Function | None]] = []  # every text, with all that is added to it
        self.hashes: list[tuple[list[Node], Function | None]] = []  # what `location.hash` is set to
        self.imports: dict[str, tuple[str, str]] = {}  # file and name there. `*` is the whole file
        self.exports: dict[str, tuple[str, str]] = {}  # what goes out under another name or comes from another file
        self.loads: set[str] = set()
        self.pages: list[Page] = []
        self.spoken: set[int] = set()  # where names of texts for a person stand, `t("…")`
        self.texts: list[tuple[str, Function | None, int]] = []  # all others that say something and do not only compare
        self._visit(self.nodes, None)

    # Structure -----------------------------------------------------------------------------------------------------

    def _outside(self, nodes: list[Node], n: int) -> int | None:
        """The place behind an `import` or a list of `export` that begins here, or nothing."""
        word, after = nodes[n].text, nodes[n + 1] if n + 1 < len(nodes) else None
        if after is None or not (word == "import" and (after.kind in ("word", "text") or after.text in ("{", "*")) or word == "export" and after.kind == "group" and after.text == "{"):
            return None
        stop = next((k for k in range(n + 1, len(nodes)) if nodes[k].text == ";" and nodes[k].kind == "mark" or nodes[k].kind == "text" or k > n + 1 and word == "export" and nodes[k].text != "from"), len(nodes))
        part, source = nodes[n:stop + 1], nodes[stop].text if stop < len(nodes) and nodes[stop].kind == "text" else ""
        place = posixpath.normpath(posixpath.join(posixpath.dirname(self.name), source)) if source else ""
        if place:
            self.loads.add(place)
        for item in (x for group in part if group.kind == "group" for x in _split(group.inner)):
            names = [x.text for x in item if x.kind == "word" and x.text != "as"]
            if names and word == "import":
                self.imports[names[-1]] = (place, names[0])
            elif names:
                self.exports[names[-1]] = (place, names[0])
        if word == "import" and after.text == "*":
            self.imports[nodes[n + 3].text] = (place, "*")
        elif word == "import" and after.kind == "word":
            self.imports[after.text] = (place, "default")
        return stop + (stop < len(nodes) and nodes[stop].kind == "text")

    def _visit(self, nodes: list[Node], scope: Function | None, table: str = "", each: list[Node] | None = None, asked: bool = False) -> None:
        """`table` is the name of a constant that holds these nodes, such as `const place = { list: (app) => … }`. `each` is the list whose members a function here gets. `asked` means that a list is only asked for a name."""
        n, declared = 0, False
        while n < len(nodes):
            node, after = nodes[n], nodes[n + 1] if n + 1 < len(nodes) else None
            before = nodes[n - 1].text if n and nodes[n - 1].kind != "text" else ""
            if node.kind == "word" and scope is None and (behind := self._outside(nodes, n)):
                n = behind
                continue
            if made := self._function(nodes, n, scope, table, each or []):
                n = made
                continue
            opens = after is not None and after.kind == "group" and after.text == "("
            if node.kind == "word" and node.text == "if" and opens and [x.text for x in after.inner] in (["false"], ["0"], ["null"]):  # Nobody comes to what follows.
                n += 3 if n + 2 < len(nodes) and nodes[n + 2].kind == "group" else 2 + len(_until(nodes, n + 2, (";",)))
                continue
            if node.kind in ("word", "mark") and node.text in ("const", "let", "var", ";"):
                declared = node.text != ";"
            if node.kind == "word" and node.text == "class" and after is not None and after.kind == "word" and (body := next((x for x in nodes[n + 1:] if x.kind == "group" and x.text == "{"), None)):
                self._name(after.text, "", True, scope, node.at, body.end, [])
            assigned = after is not None and after.kind == "mark" and after.text == "="
            if node.kind == "word" and assigned and before not in (".", "?."):
                value = _value(nodes, n + 2)
                self._name(node.text, "", declared, scope, value[0].at if value else node.at, value[-1].end if value else node.at, value)
            elif node.text == "hash" and assigned and (value := _value(nodes, n + 2)):
                self.hashes.append((value, scope))
            elif node.kind == "word" and before not in (".", "?.") and not _key(nodes, n):
                self._mention(nodes, n, scope)
            if node.kind == "group" and node.text in "{[" and before in ("const", "let", "var", ",") and (assigned or after is not None and after.text == "of"):
                self._parts(node, nodes[n + 2:n + 4], scope)
            if node.kind == "word" and node.text not in NO_CALL and opens:
                owner = "" if before not in (".", "?.") else "app" if n > 1 and nodes[n - 2].text == "app" else nodes[n - 2].text if n > 1 and nodes[n - 2].kind == "word" and (n == 2 or nodes[n - 3].text not in (".", "?.")) else "?"
                call = Call(node.text, owner, _split(after.inner), scope, node.at, self)
                self.calls.append(call)
                if node.text == "t" and call.args:
                    self.spoken |= {x.at for x in _all(call.args[0])}
            if node.kind == "word" and node.text == "for" and opens:
                self._loop(nodes, n, scope)
            if scope is not None and node.kind == "word" and node.text == "return":
                scope.returns.append(_until(nodes, n + 1, (";",)))
            says = node.at not in self.spoken and not asked and before not in {*SAME, "case"} and not (after is not None and after.kind == "mark" and after.text in SAME)
            if node.kind == "text" and says:
                self.texts.append((node.text, scope, node.at))
            if says and (node.kind in ("text", "template") or node.kind == "word" and opens and before not in (".", "?.")):
                self.values.append((_sum(nodes, n), scope))
            if node.kind == "template":
                for part in node.inner:
                    if isinstance(part, list):
                        self._visit(part, scope)
            if node.kind == "group":
                if node.text == "{":
                    self._object(node, scope)
                own = n > 1 and node.text == "{" and nodes[n - 1].kind == "mark" and nodes[n - 1].text == "=" and nodes[n - 2].kind == "word"
                members = n > 2 and node.text == "(" and before in EACH and nodes[n - 2].text in (".", "?.")
                if members and len(node.inner) == 1 and node.inner[0].kind == "word":
                    self.calls.append(Call(node.inner[0].text, "", [], scope, node.inner[0].at, self, _chain(nodes, n - 3)))
                only = node.text == "[" and after is not None and after.text in (".", "?.") and nodes[n + 2].text in QUESTIONS
                self._visit(node.inner, scope, nodes[n - 2].text if own else "", _chain(nodes, n - 3) if members else None, only)
            n += 1

    def _name(self, name: str, member: str, declared: bool, scope: Function | None, start: int, end: int, nodes: list[Node]) -> None:
        made = Named(name, member, declared, scope, start, end, self, nodes)
        self.named.setdefault(name, []).append(made)
        self.within.setdefault(scope, []).append(made)

    def _mention(self, nodes: list[Node], n: int, scope: Function | None) -> None:
        behind = nodes[n + 2].text if n + 2 < len(nodes) and nodes[n + 1].kind == "mark" and nodes[n + 1].text in (".", "?.") and nodes[n + 2].kind == "word" else "*"
        if behind not in QUESTIONS and not (n and nodes[n - 1].kind == "word" and nodes[n - 1].text == "in" and nodes[0].text not in ("const", "let", "var")):
            self.mentions.append(Mention(nodes[n].text, behind, scope, nodes[n].at, self))

    def _parts(self, group: Node, source: list[Node], scope: Function | None) -> None:
        whole = source[0].text if source and source[0].kind == "word" and (len(source) == 1 or source[1].text in (";", ",")) else ""
        for item in _split(group.inner):
            words = [x.text for x in item[:3] if x.kind == "word"]
            if words:
                local = words[1] if len(words) > 1 and item[1].text == ":" else words[0]
                self.parts[scope, local] = (whole, words[0] if group.text == "{" else "")

    def _loop(self, nodes: list[Node], n: int, scope: Function | None) -> None:
        """`for (const x of list) …`"""
        head, body = nodes[n + 1].inner, nodes[n + 2:]
        if len(head) > 3 and head[1].kind == "word" and head[2].text == "of" and body:
            stop = body[0] if body[0].kind == "group" and body[0].text == "{" else (_until(body, 0, (";",)) or body[:1])[-1]
            self.loops.append((head[1].text, head[3:], scope, nodes[n + 1].end, stop.end))

    def _object(self, group: Node, scope: Function | None) -> None:
        found: dict[str, list[Node]] = {}
        for item in _split(group.inner):
            if len(item) > 2 and item[0].kind in ("word", "text") and item[1].kind == "mark" and item[1].text == ":":
                found[item[0].text] = item[2:]
                self.properties.append((item[0].text, item[2:], scope, item[0].at))
            elif item and (names := [x.text for x in item[:2] if x.kind == "word" and x.text != "async"]):
                found.setdefault(names[0], [])
        path = found.get("path", [])
        if len(path) == 1 and path[0].kind == "text" and path[0].text.startswith("/") and "show" in found and "title" in found:
            yes = [k for k in ("hidden", "project") if [x.text for x in found.get(k, [])] == ["true"]]
            self.pages.append(Page(path[0].text, "hidden" in yes, "project" in yes, self, group.at, group.end))

    def _function(self, nodes: list[Node], n: int, scope: Function | None, table: str, each: list[Node]) -> int | None:
        """The place behind a function that begins here, or nothing."""
        node, after = nodes[n], nodes[n + 1] if n + 1 < len(nodes) else None
        if after is None:
            return None
        if after.kind == "mark" and after.text == "=>" and (node.kind == "word" or node.kind == "group" and node.text == "("):
            back = n - 1
            while back >= 0 and nodes[back].kind == "word" and nodes[back].text == "async":
                back -= 1
            named = back > 0 and nodes[back].kind == "mark" and nodes[back - 1].kind == "word"
            member = nodes[back - 1].text if named and table and nodes[back].text == ":" else ""
            name = nodes[back - 1].text if named and nodes[back].text == "=" else f"{table}.{member}" if member else ""
            block = n + 2 < len(nodes) and nodes[n + 2].kind == "group" and nodes[n + 2].text == "{"
            body = nodes[n + 2].inner if block else _value(nodes, n + 2)
            if member and body:
                self._name(table, member, True, scope, node.at, nodes[n + 2].end if block else body[-1].end, [])
            self._made(name, [node] if node.kind == "word" else node.inner, body, not block, scope, node.at, each if back < 0 else [])
            return n + 3 if block else n + 2 + len(body)
        if node.kind == "word" and node.text == "function":
            m = n + 1 + (nodes[n + 1].text == "*")
            name = nodes[m].text if nodes[m].kind == "word" else ""
            m += bool(name)
            if m + 1 < len(nodes) and nodes[m].text == "(" and nodes[m + 1].text == "{":
                if name and not (n and nodes[n - 1].kind == "mark" and nodes[n - 1].text != ";"):  # Behind another mark it is a value, which needs no name.
                    self._name(name, "", True, scope, node.at, nodes[m + 1].end, [])
                self._made(name, nodes[m].inner, nodes[m + 1].inner, False, scope, node.at)
                return m + 2
        if node.kind == "word" and node.text not in NO_CALL and after.kind == "group" and after.text == "(" and n + 2 < len(nodes) and nodes[n + 2].kind == "group" and nodes[n + 2].text == "{":
            self._made("", after.inner, nodes[n + 2].inner, False, scope, node.at)
            return n + 3
        return None

    def _made(self, name: str, params: list[Node], body: list[Node], short: bool, scope: Function | None, at: int, each: Iterable[Node] = ()) -> None:
        told, hidden = [], set()
        for item in _split(params):
            if item and item[0].kind == "word":
                told.append((item[0].text, item[2:] if len(item) > 2 and item[1].text == "=" else []))
            else:
                told.append(("", []))
                hidden |= set(_words(item))
        made = Function(next(_NUMBERS), name, told, hidden, body, short, scope, self, at, list(each), [body] if short else [])
        self.functions.append(made)
        for _, given in told:
            self._visit(given, scope)
        self._visit(body, made)


# Nodes -----------------------------------------------------------------------------------------------------------------

def _nodes(source: str, at: int, end: str) -> tuple[list[Node], int]:
    """The nodes until the closing bracket, and the place behind it."""
    found: list[Node] = []
    while True:
        if gap := SPACE.match(source, at):
            at = gap.end()
        if at >= len(source):
            if end:
                raise ValueError(f"a bracket is not closed, {end} is missing")
            return found, at
        sign = source[at]
        if sign == end:
            return found, at + 1
        if sign in CLOSED:
            inner, to = _nodes(source, at + 1, CLOSED[sign])
            if found and found[-1].kind == "mark" and found[-1].text == "?." and sign in "([":  # `a?.(b)` is a call as `a(b)` is.
                found.pop()
            found.append(Node("group", sign, at, to, inner))
        elif sign in "\"'":
            to = at + 1
            while source[to] != sign:
                to += 1 + (source[to] == "\\")
            to += 1
            found.append(Node("text", _unescaped(source[at + 1:to - 1]), at, to))
        elif sign == "`":
            parts, to = _template(source, at + 1)
            found.append(Node("template", "`", at, to, parts))
        elif match := WORD.match(source, at):
            to = match.end()
            found.append(Node("word", match[0], at, to))
        elif match := NUMBER.match(source, at):
            to = match.end()
            found.append(Node("number", match[0], at, to))
        elif sign == "/" and (not found or found[-1].kind == "mark" or found[-1].kind == "word" and found[-1].text in BEFORE) and (match := REGEX.match(source, at)):
            to = match.end()
            found.append(Node("regex", match[0], at, to))
        else:
            match = MARKS.match(source, at)
            to = match.end()
            found.append(Node("mark", match[0], at, to))
        at = to


def _template(source: str, at: int) -> tuple[list, int]:
    parts, text = [], ""
    while source[at] != "`":
        if source[at] == "\\":
            text, at = text + _unescaped(source[at:at + 2]), at + 2
        elif source.startswith("${", at):
            inner, at = _nodes(source, at + 2, "}")
            parts += [text, inner]
            text = ""
        else:
            text, at = text + source[at], at + 1
    return [*parts, text], at + 1


def _unescaped(text: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m[1], m[1]), text, flags=re.S)


def _all(nodes: Iterable[Node]) -> Iterator[Node]:
    for node in nodes:
        yield node
        for part in [node.inner] if node.kind == "group" else [x for x in node.inner if isinstance(x, list)]:
            yield from _all(part)


def _key(nodes: list[Node], n: int) -> bool:
    """Whether the name of a value stands here, as in `{ title: "…" }`."""
    before, after = nodes[n - 1] if n else None, nodes[n + 1] if n + 1 < len(nodes) else None
    return after is not None and after.kind == "mark" and after.text == ":" and (before is None or before.kind == "mark" and before.text == ",")


def _words(nodes: list[Node]) -> Iterator[str]:
    """Words that can name something of the module. The key of a value and what stands behind a point cannot."""
    for n, node in enumerate(nodes):
        before = nodes[n - 1] if n else None
        if node.kind == "word" and not _key(nodes, n) and not (before is not None and before.kind == "mark" and before.text in (".", "?.")):
            yield node.text
        for part in [node.inner] if node.kind == "group" else [x for x in node.inner if isinstance(x, list)]:
            yield from _words(part)


def _split(nodes: list[Node], mark: str = ",") -> list[list[Node]]:
    parts: list[list[Node]] = [[]]
    for node in nodes:
        if node.kind == "mark" and node.text == mark:
            parts.append([])
        else:
            parts[-1].append(node)
    return [p for p in parts if p] if mark == "," else parts


def _until(nodes: list[Node], start: int, ends: tuple[str, ...]) -> list[Node]:
    stop = next((n for n in range(start, len(nodes)) if nodes[n].kind == "mark" and nodes[n].text in ends), len(nodes))
    return nodes[start:stop]


def _value(nodes: list[Node], start: int) -> list[Node]:
    """What a name gets. It ends at a comma or semicolon, and also where another statement begins."""
    found = _until(nodes, start, (",", ";"))
    for n, node in enumerate(found):
        if node.kind == "mark" and node.text == "=>" and n + 1 < len(found) and found[n + 1].kind == "group" and found[n + 1].text == "{" and n < 3:
            return found[:n + 2]
        if n and node.kind == "word" and node.text in BEGINS and found[n - 1].kind != "mark" and found[n - 1].text != "async":
            return found[:n]
    return found


def _chain(nodes: list[Node], n: int) -> list[Node]:
    """The whole expression that ends here, such as `LIST.filter(…)`."""
    first = n
    while first > 0:
        node, before = nodes[first], nodes[first - 1]
        if node.kind == "group" and (before.kind == "word" and before.text not in NO_CALL | BEFORE or before.kind == "group") or before.kind == "word" and before.text == "new":
            first -= 1
        elif before.kind == "mark" and before.text in (".", "?.") and first > 1:
            first -= 2
        else:
            break
    return nodes[first:n + 1]


def _sum(nodes: list[Node], n: int) -> list[Node]:
    """The whole addition that this node stands in."""
    def ends(node: Node) -> bool:
        return node.kind == "mark" and node.text not in ("+", ".", "?.")
    first, last = n, n
    while first > 0 and not ends(nodes[first - 1]) and (nodes[first - 1].text == "+" or nodes[first].text == "+"):
        first -= 1
    while last + 1 < len(nodes) and not ends(nodes[last + 1]):
        last += 1
    return nodes[first:last + 1]


# Following names and addresses -----------------------------------------------------------------------------------------

class Script:
    """All modules of the window. `uses` holds what they ask for and where they lead, also in code that no page comes to. `first` are the files that the browser loads by itself."""

    def __init__(self, sources: Mapping[str, str], first: Iterable[str] = ("app.js",)):
        self.modules = {name: Module(name, text) for name, text in sources.items()}
        self.loaded, queue = set(), list(first)
        while queue:
            if (name := queue.pop()) in self.modules and name not in self.loaded:
                self.loaded.add(name)
                queue += self.modules[name].loads
        self.taken = self._taken("app.js")
        self.pages = [p for m in self.modules.values() for p in m.pages if m.name in self.taken]
        self.forgotten = [p for m in self.modules.values() for p in m.pages if m.name not in self.taken]
        self.known: dict[tuple[int, int, int], set[str]] = {}
        self.lists: dict[tuple[int, int, int], set[str] | None] = {}
        self.uses = list(self._uses())
        self.inside: dict[Named, list[Mention]] = {}
        self.first: list[Mention] = []
        for module in self.modules.values():
            for mention in module.mentions:
                around = self._around(module, mention.scope, mention.at)
                for one in around:
                    self.inside.setdefault(one, []).append(mention)
                if not around and module.name in self.loaded:
                    self.first.append(mention)
        self.reached: dict[Page | None, set[Named]] = {}

    @classmethod
    def of(cls, web: Path) -> Script:
        return cls({p.relative_to(web).as_posix(): p.read_text(encoding="utf-8") for p in sorted(web.rglob("*.js"))}, re.findall(r'<script[^>]* src="/([^"]+)"', (web / "index.html").read_text(encoding="utf-8")))

    # The value of an expression ------------------------------------------------------------------------------------

    def value(self, nodes: list[Node], scope: Function | None, module: Module) -> set[str]:
        """All texts that this can be. A hole stands for each part that is not known here."""
        if not nodes:
            return {HOLE}
        name = id(nodes[0]), id(nodes[-1]), id(scope)
        if name not in self.known:
            self.known[name] = {HOLE}  # for a value that is made of itself
            self.known[name] = self._value(nodes, scope, module)
        return self.known[name]

    def _value(self, nodes: list[Node], scope: Function | None, module: Module) -> set[str]:
        def go(part: list[Node]) -> set[str]:
            return self.value(part, scope, module)
        if nodes[0].kind == "word" and nodes[0].text == "await":
            return go(nodes[1:])
        if parts := _either(nodes):
            return _some(set().union(*(go(p) for p in parts)))
        marks = [x.text if x.kind == "mark" else "" for x in nodes]
        if "?" in marks:
            return {HOLE}
        if "&&" in marks:
            return go(_split(nodes, "&&")[-1])
        if "+" in marks:
            return _joined(go(p) for p in _split(nodes, "+"))
        first = nodes[0]
        if len(nodes) == 1:
            if first.kind in ("text", "number"):
                return {first.text}
            if first.kind == "template":
                return _joined({p} if isinstance(p, str) else go(p) for p in first.inner)
            if first.kind == "group" and first.text == "(":
                return go(first.inner)
            if first.kind == "word":
                return self._named(first, scope, module)
        made = self._meant(nodes, scope, module)
        if not made or not all(f.returns for f in made):
            return {HOLE}
        return _some({x for f in made for part in f.returns for v in self.value(part, f, f.module) for x in self._filled(v, f, _split(nodes[-1].inner), scope, module)})

    def items(self, nodes: list[Node], scope: Function | None, module: Module) -> set[str] | None:
        """All texts that a member of this list can be, or nothing if the list is not known here."""
        if not nodes:
            return None
        name = id(nodes[0]), id(nodes[-1]), id(scope)
        if name not in self.lists:
            self.lists[name] = None
            self.lists[name] = self._items(nodes, scope, module)
        return self.lists[name]

    def _items(self, nodes: list[Node], scope: Function | None, module: Module) -> set[str] | None:
        def together(found: Iterable[set[str] | None]) -> set[str] | None:
            every = list(found)
            return None if not every or None in every else set().union(*every)
        if parts := _either(nodes):
            return together(self.items(p, scope, module) for p in parts)
        first, last = nodes[0], nodes[-1]
        if len(nodes) == 1 and first.kind == "group" and first.text == "[":
            return together([set(), *(self.items(p[1:], scope, module) if p[0].text == "..." else self.value(p, scope, module) for p in _split(first.inner))])
        if len(nodes) == 1 and first.kind == "group" and first.text == "(":
            return self.items(first.inner, scope, module)
        if len(nodes) == 1 and first.kind == "word":
            return together(self.items(x.nodes, x.scope, x.module) for x in self._meaning(first.text, scope, module) if x.nodes)
        if last.kind == "group" and last.text == "(" and len(nodes) > 3 and nodes[-2].text in KEEPS and nodes[-3].text in (".", "?."):
            return self.items(nodes[:-3], scope, module)
        if [x.text for x in nodes] == ["new", "Set", "("]:
            return self.items(last.inner, scope, module)
        return None

    def _meant(self, nodes: list[Node], scope: Function | None, module: Module) -> list[Function]:
        """The functions that these nodes can call: `to(…)`, `place.list(…)` or any of `place[key](…)`."""
        shape = "".join({"word": "w", "group": x.text}.get(x.kind, x.text) for x in nodes)
        if shape == "w(":
            found = [self._called(nodes[0].text, scope, module)]
        elif shape == "w.w(":
            found = [self._called(f"{nodes[0].text}.{nodes[2].text}", scope, module)]
        elif shape == "w[(":
            found = [f for f in module.functions if f.name.startswith(f"{nodes[0].text}.")]
        else:
            return []
        return [f for f in found if f is not None]

    def _meaning(self, name: str, scope: Function | None, module: Module) -> list[Named]:
        """What this name stands for here: everything that the nearest variable of this name can hold, or something of another file."""
        around = _outward(scope)
        for place in around:
            if any(x.declared and x.scope is place for x in module.named.get(name, ())):
                return [x for x in module.named[name] if place in _outward(x.scope)]
            if place is not None and (name in place.hidden or any(name == p for p, _ in place.params)) or (place, name) in module.parts:
                return []
        if name in module.named:  # It was declared without a value.
            return module.named[name]
        return self._foreign(*module.imports[name]) if name in module.imports else []

    def _foreign(self, place: str, name: str) -> list[Named]:
        for _ in range(9):
            module = self.modules.get(place)
            if module is None:
                return []
            if name not in module.exports:
                return [x for n, found in module.named.items() if name in (n, "*", "default") for x in found if x.scope is None]
            other, name = module.exports[name]
            if not other:
                return [x for x in module.named.get(name, ()) if x.scope is None]
            place = other
        return []

    def _named(self, node: Node, scope: Function | None, module: Module) -> set[str]:
        name, at, inner = node.text, scope, node.at
        while True:
            for word, nodes, where, start, end in reversed(module.loops):  # The innermost one was read last.
                if word == name and where is at and start <= inner <= end:
                    return self.items(nodes, at, module) or {HOLE}
            if at is None:
                break
            if name in at.hidden:
                return {HOLE}
            if any(name == p for p, _ in at.params):
                return {f"\1{at.ident}:{name}\1"} if at.name else at.each and at.params[0][0] == name and self.items(at.each, at.outer, module) or {HOLE}
            if any(x.declared and x.scope is at for x in module.named.get(name, ())):
                break
            at, inner = at.outer, at.at
        found = [x for x in self._meaning(name, scope, module) if x.nodes]
        return _some(set().union(*(self.value(x.nodes, x.scope, x.module) for x in found))) if found else {HOLE}

    def _called(self, name: str, scope: Function | None, module: Module) -> Function | None:
        around = _outward(scope)
        if any(at is not None and (name in at.hidden or any(name == p for p, _ in at.params)) for at in around):
            return None
        if name in module.imports:
            return next((f for x in self._foreign(*module.imports[name]) for f in x.module.functions if f.outer is None and f.name == x.name and x.start <= f.at < x.end), None)
        return min((f for f in module.functions if f.name == name and f.outer in around), key=lambda f: around.index(f.outer), default=None)

    def _filled(self, value: str, made: Function, given: list[list[Node]], scope: Function | None, module: Module, each: list[Node] | None = None) -> set[str]:
        """Put what a call hands over in the place of the parameters."""
        names = sorted({m[2] for m in PARAM.finditer(value) if int(m[1]) == made.ident})
        if not names:
            return {value}
        choices = []
        for name in names:
            n = next(k for k, (p, _) in enumerate(made.params) if p == name)
            usual = made.params[n][1]
            if each and n == 0:
                choices.append(self.items(each, scope, module) or {HOLE})
                continue
            choices.append(self.value(given[n], scope, module) if n < len(given) else {PARAM.sub(HOLE, x) for x in self.value(usual, made, made.module)} if usual else {HOLE})
        if prod(map(len, choices)) > MOST:
            choices = [{HOLE}] * len(names)
        return {PARAM.sub(lambda m, told=dict(zip(names, chosen)): told[m[2]] if int(m[1]) == made.ident else m[0], value) for chosen in product(*choices)}

    # Doors: where a name leaves the page ---------------------------------------------------------------------------

    def _door(self, call: Call) -> tuple[str, bool] | None:
        """Which door of the frame this call opens, and whether that is sure. Otherwise the name that it is given has to look like one."""
        if call.owner:
            return (call.name, call.owner == "app") if call.name in DOORS else None
        for place in _outward(call.scope):
            if (place, call.name) in call.module.parts:
                whole, member = call.module.parts[place, call.name]
                return (member, whole == "app") if member in DOORS else None
            if place is not None and call.name in place.hidden:
                return (call.name, False) if call.name in DOORS else None
            if place is not None and any(call.name == p for p, _ in place.params):
                return None
        return None

    def _uses(self) -> Iterator[Use]:
        queue: list[tuple[str, bool, str, Module, Function | None, int]] = []
        for module in self.modules.values():
            for call in module.calls:
                if call.args and (door := self._door(call)):
                    queue += [(*door, v, module, call.scope, call.at) for v in self.value(call.args[0], call.scope, module)]
            for name, nodes, scope, at in module.properties:
                if name == "href":
                    queue += [("go", True, v[1:], module, scope, at) for v in self.value(nodes, scope, module) if v.startswith("#")]
            for nodes, scope in module.hashes:
                queue += [("go", True, v, module, scope, nodes[0].at) for v in self.value(nodes, scope, module)]
            for text, scope, at in module.texts:
                if match := re.fullmatch(r"/api/(ask|start)/([\w.]+)", text):
                    yield Use(match[1], match[2], module, scope, at)
            for nodes, scope in module.values:  # An address can lie in a table, long before somebody goes there.
                for v in self.value(nodes, scope, module):
                    if re.match(r"#?/[\w\0]", v) and not PARAM.search(v) and not re.search(r"[.:]", v):
                        yield Use("seen", v.lstrip("#"), module, scope, nodes[0].at)
        doors: set[tuple[int, str, str]] = set()

        def told(kind: str, sure: bool, value: str, *place: Any) -> Iterator[Use]:
            if sure or re.match("/" if kind == "go" else r"[a-z]+\.[\w\0]", value):
                yield Use(kind, value, *place)
        while queue:
            kind, sure, value, module, scope, at = queue.pop()
            if (match := PARAM.search(value)) is None:
                yield from told(kind, sure, value, module, scope, at)
                continue
            made = scope
            while made is not None and made.ident != int(match[1]):
                made = made.outer
            if made is None:
                yield from told(kind, sure, PARAM.sub(HOLE, value), module, scope, at)
                continue
            value = PARAM.sub(lambda m, made=made: m[0] if int(m[1]) == made.ident else HOLE, value)
            if (made.ident, kind, value) in doors:
                continue
            doors.add((made.ident, kind, value))
            before = len(queue)
            for other in self.modules.values():
                for call in other.calls:
                    said = f"{call.owner}.{call.name}" if call.owner else call.name
                    if said in ({made.name} if other is module else other.imports) and self._called(said, call.scope, other) is made:
                        queue += [(kind, sure, v, other, call.scope, call.at) for v in self._filled(value, made, call.args, call.scope, other, call.each)]
            if len(queue) == before:  # Nobody calls it by its name, so nobody can follow it.
                yield from told(kind, sure, PARAM.sub(HOLE, value), module, scope, at)

    # What belongs to a page ----------------------------------------------------------------------------------------

    def _taken(self, name: str) -> set[str]:
        """Files whose `pages` the frame takes over, also those that hand on the pages of another file."""
        found, queue = {name}, [name]
        while queue:
            module = self.modules.get(queue.pop())
            for place, what in (*module.imports.values(), *module.exports.values()) if module else ():
                if what == "pages" and place and place not in found:
                    found.add(place)
                    queue.append(place)
        return found

    def _around(self, module: Module, scope: Function | None, at: int, *, runs: bool = False) -> list[Named]:
        """The constants and functions that somebody has to name before this place matters.

        What a function does to fill a constant is done in any case. At the outer level that is only true for a call, `runs`, because a table does nothing by itself.
        """
        found, direct = [], True
        while True:
            if not direct or scope is None and not runs:
                found += [x for x in module.within.get(scope, ()) if x.start <= at < x.end]
            if scope is None:
                return found
            at, scope, direct, runs = scope.at, scope.outer, False, False

    def _page_at(self, module: Module, at: int) -> Page | None:
        return next((p for p in module.pages if p.start <= at < p.end), None)

    def _reach(self, page: Page | None) -> set[Named]:
        """Everything that a page comes to by its names, or without a page, what the frame does by itself."""
        if page not in self.reached:
            found: set[Named] = set(self._around(page.module, None, page.start)) if page else set()
            queue = [x for x in page.module.mentions if page.start <= x.at < page.end] if page else list(self.first)
            seen: set[Mention] = set()
            while queue:
                mention = queue.pop()
                if mention in seen or self._page_at(mention.module, mention.at) not in (None, page) or not found.issuperset(self._around(mention.module, mention.scope, mention.at)):
                    continue
                seen.add(mention)
                for one in self._targets(mention):
                    if one not in found:
                        found.add(one)
                        queue += self.inside.get(one, ())
            self.reached[page] = found
        return self.reached[page]

    def _targets(self, mention: Mention) -> list[Named]:
        name, member, module = mention.name, mention.member, mention.module
        if module.imports.get(name, ("", ""))[1] == "*" and not self._shadowed(mention):
            return self._foreign(module.imports[name][0], member)
        return [x for x in self._meaning(name, mention.scope, module) if x.member in ("", member) or member == "*"]

    def _shadowed(self, mention: Mention) -> bool:
        return any(place is not None and (mention.name in place.hidden or any(mention.name == p for p, _ in place.params)) for place in _outward(mention.scope))

    def leads(self, page: Page | None) -> list[Use]:
        """What a page asks for and where it leads, in code that it comes to. Without a page, what the frame does that stands around every page."""
        found = self._reach(page)
        return [u for u in self.uses if self._matters(u.module, u.scope, u.at, page, found, runs=u.kind != "seen")]

    def _matters(self, module: Module, scope: Function | None, at: int, page: Page | None, found: set[Named], *, runs: bool = False) -> bool:
        around, own = self._around(module, scope, at, runs=runs), self._page_at(module, at)
        return module.name in self.loaded and own in (None, page) and found.issuperset(around) and (page is None or bool(around) or own is page)

    def idle(self) -> list[tuple[str, str]]:
        """Place and name of each function in the file of a page to which neither a page nor the frame comes."""
        reached = set().union(*(self._reach(page) for page in (None, *self.pages)))
        return [(f"{m.name}:{m.source.count(chr(10), 0, f.at) + 1}", x.member or x.name) for m in self.modules.values() if m.pages for f in m.functions if f.name
                for x in m.within.get(f.outer, ()) if x.start <= f.at < x.end and f.name in (x.name, f"{x.name}.{x.member}") and x not in reached]

    def alive(self) -> set[Use]:
        """What the frame or any page asks for."""
        return {u for page in (None, *self.pages) for u in self.leads(page)}

    def offered(self, module: Module) -> set[str]:
        """Every text in the code of the pages that could be a part of a name. A text that is only compared with something offers nothing."""
        return {text for text, scope, at in module.texts if at not in module.spoken and self._anywhere(module, scope, at)}

    def written(self, module: Module) -> set[str]:
        """Everything there that could be a name, whole or put together. Texts for a person are no names."""
        return {PARAM.sub(HOLE, v) for nodes, scope in module.values if nodes[0].at not in module.spoken and self._anywhere(module, scope, nodes[0].at) for v in self.value(nodes, scope, module)}

    def _anywhere(self, module: Module, scope: Function | None, at: int) -> bool:
        return any(self._matters(module, scope, at, page, self._reach(page)) for page in (None, *self.pages))


def _outward(scope: Function | None) -> list[Function | None]:
    found = [scope]
    while found[-1] is not None:
        found.append(found[-1].outer)
    return found


def _either(nodes: list[Node]) -> list[list[Node]]:
    """The values of which this is one: `a ? b : c`, `a ?? b` and `a || b`."""
    marks = [x.text if x.kind == "mark" else "" for x in nodes]
    if "?" in marks:
        first, level = marks.index("?"), 0
        for n in range(first + 1, len(nodes)):
            if marks[n] == ":" and not level:
                return [nodes[first + 1:n], nodes[n + 1:]]
            level += (marks[n] == "?") - (marks[n] == ":")
        return []
    return next((_split(nodes, x) for x in ("??", "||") if x in marks), [])


def _some(found: set[str]) -> set[str]:
    return found if len(found) <= MOST else {HOLE}


def _joined(parts: Iterable[set[str]]) -> set[str]:
    found = {""}
    for part in parts:
        found = _some({a + b for a in found for b in part})
    return found
