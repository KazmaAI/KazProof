"""Read the pages of the window without a browser: which actions they ask for, which addresses they lead to, and which pages there are.

It understands the part of JavaScript that the pages use. A name can go through small functions and constants on its way:
`const run = (name) => app.start(`care.${name}`)` and `run("check")` ask for `care.check`. What cannot be followed is told and never guessed.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from itertools import count, product
from math import prod
from pathlib import Path
import posixpath
import re

HOLE = "\0"  # stands for what only the running page knows
MARKS = re.compile(r"\.\.\.|=>|\?\.(?!\d)|\?\?=?|[=!]==?|&&=?|\|\|=?|\+\+|--|\*\*|[-+*/%<>]=|.", re.S)
WORD, NUMBER = re.compile(r"[^\W\d][\w$]*|[$#][\w$]*"), re.compile(r"\d[\w.]*")
REGEX = re.compile(r"/(?:[^/\\\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/\w*")
SPACE = re.compile(r"(?:\s|//[^\n]*|/\*.*?\*/)+", re.S)
BEFORE = {"return", "typeof", "case", "in", "of", "do", "else", "void", "delete", "await", "yield"}  # after these words a slash begins a pattern
NO_CALL = {"if", "for", "while", "switch", "catch", "function", "return", "await", "typeof", "super", "import"}
CLOSED = {"(": ")", "[": "]", "{": "}"}
PARAM = re.compile("\1(\\d+):([\\w$]+)\1")  # a parameter of a function, known only where the function is called
MOST = 64  # values of one expression
_NUMBERS = count()


@dataclass(eq=False)
class Node:
    kind: str  # word, number, text, template, regex, mark or group
    text: str
    at: int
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
    returns: list[list[Node]] = field(default_factory=list)


@dataclass(eq=False)
class Call:
    name: str
    owner: str  # what stands before the point, or `?` if that is no single word
    args: list[list[Node]]
    scope: Function | None
    at: int
    module: Module


@dataclass
class Statement:
    names: set[str]
    words: set[str]
    start: int
    end: int


@dataclass
class Page:
    path: str
    hidden: bool
    project: bool
    module: Module
    words: set[str]
    start: int
    end: int


@dataclass
class Use:
    """An action that is asked for, or an address that somebody is led to. `value` can hold holes."""

    kind: str  # ask, start or go
    value: str
    module: Module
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
        self.constants: dict[str, list[tuple[list[Node], Function | None]]] = {}
        self.properties: list[tuple[str, list[Node], Function | None, int]] = []
        self.values: list[tuple[list[Node], Function | None]] = []  # every text, with all that is added to it
        self.imports: dict[str, tuple[str, str]] = {}
        self.pages: list[Page] = []
        self.spoken: set[int] = set()  # where names of texts for a person stand, `t("…")`
        self.texts: set[str] = set()  # all others
        self.statements = list(self._statements())
        self._visit(self.nodes, None)

    # Structure -----------------------------------------------------------------------------------------------------

    def _statements(self) -> Iterator[Statement]:
        """What stands at the outer level: constants, functions and what is done at once."""
        nodes, starts = self.nodes, [0]
        for n, node in enumerate(nodes):
            before = nodes[n - 1] if n else None
            if n and node.kind != "mark" and node.text not in ("from", "else", "catch", "finally") and (before.text in (";", "{") and before.kind in ("mark", "group") or node.kind == "word" and node.text in ("const", "let", "function", "export", "import", "async")
                      and not (before.kind == "word" and before.text in ("export", "async", "default"))):
                starts.append(n)
        for start, end in zip(starts, [*starts[1:], len(nodes)]):
            part = nodes[start:end]
            if not part:
                continue
            words = [x.text for x in part[:4] if x.kind == "word"]
            names = {a.text for a, b in zip(part, part[1:]) if a.kind == "word" and b.kind == "mark" and b.text == "="} | {b.text for a, b in zip(part, part[1:]) if a.text in ("function", "class") and b.kind == "word"}
            if words[:1] == ["import"]:
                self._import(part)
                continue
            yield Statement(names, set(_words(part)), part[0].at, nodes[end].at if end < len(nodes) else len(self.source))

    def _import(self, part: list[Node]) -> None:
        source = next((x.text for x in part if x.kind == "text"), "")
        for group in (x for x in part if x.kind == "group" and x.text == "{"):
            for item in _split(group.inner):
                names = [x.text for x in item if x.kind == "word" and x.text != "as"]
                if names:
                    self.imports[names[-1]] = (posixpath.normpath(posixpath.join(posixpath.dirname(self.name), source)), names[0])

    def _visit(self, nodes: list[Node], scope: Function | None, table: str = "") -> None:
        """`table` is the name of a constant that holds these nodes, such as `const place = { list: (app) => … }`."""
        n = 0
        while n < len(nodes):
            node, after = nodes[n], nodes[n + 1] if n + 1 < len(nodes) else None
            if made := self._function(nodes, n, scope, table):
                n = made
                continue
            if node.kind == "word" and after is not None and after.kind == "mark" and after.text == "=":
                self.constants.setdefault(node.text, []).append((_until(nodes, n + 2, (",", ";")), scope))
            if node.kind == "word" and node.text not in NO_CALL and after is not None and after.kind == "group" and after.text == "(":
                before = nodes[n - 1].text if n else ""
                owner = "" if before not in (".", "?.") else nodes[n - 2].text if n > 1 and nodes[n - 2].kind == "word" and (n == 2 or nodes[n - 3].text not in (".", "?.")) else "?"
                call = Call(node.text, owner, _split(after.inner), scope, node.at, self)
                self.calls.append(call)
                if node.text == "t" and call.args:
                    self.spoken |= {x.at for x in _all(call.args[0])}
            if scope is not None and node.kind == "word" and node.text == "return":
                scope.returns.append(_until(nodes, n + 1, (";",)))
            if node.kind == "text" and node.at not in self.spoken:
                self.texts.add(node.text)
            if node.kind in ("text", "template") or node.kind == "word" and after is not None and after.kind == "group" and after.text == "(" and not (n and nodes[n - 1].text in (".", "?.")):
                self.values.append((_sum(nodes, n), scope))
            if node.kind == "template":
                for part in node.inner:
                    if isinstance(part, list):
                        self._visit(part, scope)
            if node.kind == "group":
                if node.text == "{":
                    self._object(node, scope)
                own = n > 1 and node.text == "{" and nodes[n - 1].kind == "mark" and nodes[n - 1].text == "=" and nodes[n - 2].kind == "word"
                self._visit(node.inner, scope, nodes[n - 2].text if own else "")
            n += 1

    def _object(self, group: Node, scope: Function | None) -> None:
        found: dict[str, list[Node]] = {}
        words: set[str] = set()
        for item in _split(group.inner):
            words |= set(_words(item))
            if len(item) > 2 and item[0].kind in ("word", "text") and item[1].kind == "mark" and item[1].text == ":":
                found[item[0].text] = item[2:]
                self.properties.append((item[0].text, item[2:], scope, item[0].at))
            elif item and (names := [x.text for x in item[:2] if x.kind == "word" and x.text != "async"]):
                found.setdefault(names[0], [])
        path = found.get("path", [])
        if len(path) == 1 and path[0].kind == "text" and path[0].text.startswith("/") and "show" in found and "title" in found:
            yes = [k for k in ("hidden", "project") if [x.text for x in found.get(k, [])] == ["true"]]
            end = max([x.at for x in _all(group.inner)], default=group.at)
            self.pages.append(Page(path[0].text, "hidden" in yes, "project" in yes, self, words, group.at, end))

    def _function(self, nodes: list[Node], n: int, scope: Function | None, table: str) -> int | None:
        """The place behind a function that begins here, or nothing."""
        node, after = nodes[n], nodes[n + 1] if n + 1 < len(nodes) else None
        if after is None:
            return None
        if after.kind == "mark" and after.text == "=>" and (node.kind == "word" or node.kind == "group" and node.text == "("):
            back = n - 1
            while back >= 0 and nodes[back].kind == "word" and nodes[back].text == "async":
                back -= 1
            named = back > 0 and nodes[back].kind == "mark" and nodes[back - 1].kind == "word"
            name = nodes[back - 1].text if named and nodes[back].text == "=" else f"{table}.{nodes[back - 1].text}" if named and table and nodes[back].text == ":" else ""
            block = n + 2 < len(nodes) and nodes[n + 2].kind == "group" and nodes[n + 2].text == "{"
            body = nodes[n + 2].inner if block else _until(nodes, n + 2, (",", ";"))
            self._made(name, [node] if node.kind == "word" else node.inner, body, not block, scope)
            return n + 3 if block else n + 2 + len(body)
        if node.kind == "word" and node.text == "function":
            m = n + 1 + (nodes[n + 1].text == "*")
            name = nodes[m].text if nodes[m].kind == "word" else ""
            m += bool(name)
            if m + 1 < len(nodes) and nodes[m].text == "(" and nodes[m + 1].text == "{":
                self._made(name, nodes[m].inner, nodes[m + 1].inner, False, scope)
                return m + 2
        if node.kind == "word" and node.text not in NO_CALL and after.kind == "group" and after.text == "(" and n + 2 < len(nodes) and nodes[n + 2].kind == "group" and nodes[n + 2].text == "{":
            self._made("", after.inner, nodes[n + 2].inner, False, scope)
            return n + 3
        return None

    def _made(self, name: str, params: list[Node], body: list[Node], short: bool, scope: Function | None) -> None:
        told, hidden = [], set()
        for item in _split(params):
            if item and item[0].kind == "word":
                told.append((item[0].text, item[2:] if len(item) > 2 and item[1].text == "=" else []))
            else:
                told.append(("", []))
                hidden |= set(_words(item))
        made = Function(next(_NUMBERS), name, told, hidden, body, short, scope, self, [body] if short else [])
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
            found.append(Node("group", sign, at, inner))
        elif sign in "\"'":
            to = at + 1
            while source[to] != sign:
                to += 1 + (source[to] == "\\")
            found.append(Node("text", _unescaped(source[at + 1:to]), at))
            to += 1
        elif sign == "`":
            parts, to = _template(source, at + 1)
            found.append(Node("template", "`", at, parts))
        elif match := WORD.match(source, at):
            to = match.end()
            found.append(Node("word", match[0], at))
        elif match := NUMBER.match(source, at):
            to = match.end()
            found.append(Node("number", match[0], at))
        elif sign == "/" and (not found or found[-1].kind == "mark" or found[-1].kind == "word" and found[-1].text in BEFORE) and (match := REGEX.match(source, at)):
            to = match.end()
            found.append(Node("regex", match[0], at))
        else:
            match = MARKS.match(source, at)
            to = match.end()
            found.append(Node("mark", match[0], at))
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


def _words(nodes: list[Node]) -> Iterator[str]:
    """Words that can name something of the module. The key of a value and what stands behind a point cannot."""
    for n, node in enumerate(nodes):
        before, after = nodes[n - 1] if n else None, nodes[n + 1] if n + 1 < len(nodes) else None
        key = after is not None and after.kind == "mark" and after.text == ":" and (before is None or before.kind == "mark" and before.text == ",")
        if node.kind == "word" and not key and not (before is not None and before.kind == "mark" and before.text in (".", "?.")):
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
    """All modules of the window. `uses` holds what they ask for and where they lead."""

    def __init__(self, sources: Mapping[str, str]):
        self.modules = {name: Module(name, text) for name, text in sources.items()}
        self.taken = self._taken("app.js")
        self.pages = [p for m in self.modules.values() for p in m.pages if m.name in self.taken]
        self.forgotten = [p for m in self.modules.values() for p in m.pages if m.name not in self.taken]
        self.known: dict[tuple[int, int, int], set[str]] = {}
        self.uses = list(self._uses())

    @classmethod
    def of(cls, web: Path) -> Script:
        return cls({p.relative_to(web).as_posix(): p.read_text(encoding="utf-8") for p in sorted(web.rglob("*.js"))})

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
        marks = [x.text if x.kind == "mark" else "" for x in nodes]
        if "?" in marks:
            first, level = marks.index("?"), 0
            for n in range(first + 1, len(nodes)):
                if marks[n] == ":" and not level:
                    return _some(go(nodes[first + 1:n]) | go(nodes[n + 1:]))
                level += (marks[n] == "?") - (marks[n] == ":")
            return {HOLE}
        for mark in ("??", "||"):
            if mark in marks:
                return _some(set().union(*(go(p) for p in _split(nodes, mark))))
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
                return self._named(first.text, scope, module)
        made = self._meant(nodes, scope, module)
        if not made or not all(f.returns for f in made):
            return {HOLE}
        return _some({x for f in made for part in f.returns for v in self.value(part, f, f.module) for x in self._filled(v, f, _split(nodes[-1].inner), scope, module)})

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

    def _named(self, name: str, scope: Function | None, module: Module) -> set[str]:
        at = scope
        while at is not None:
            if name in at.hidden:
                return {HOLE}
            if any(name == p for p, _ in at.params):
                return {f"\1{at.ident}:{name}\1"} if at.name else {HOLE}
            at = at.outer
        found, where = module.constants.get(name), module
        if not found and name in module.imports and (other := self.modules.get(module.imports[name][0])):
            found, where = other.constants.get(module.imports[name][1]), other
        return _some(set().union(*(self.value(nodes, inside, where) for nodes, inside in found))) if found else {HOLE}

    def _called(self, name: str, scope: Function | None, module: Module) -> Function | None:
        at = scope
        while at is not None:
            if name in at.hidden or any(name == p for p, _ in at.params):
                return None
            at = at.outer
        if name in module.imports:
            place, name = module.imports[name]
            return next((f for f in self.modules[place].functions if f.name == name and f.outer is None), None) if place in self.modules else None
        around = [scope]
        while around[-1] is not None:
            around.append(around[-1].outer)
        return min((f for f in module.functions if f.name == name and f.outer in around), key=lambda f: around.index(f.outer), default=None)

    def _filled(self, value: str, made: Function, given: list[list[Node]], scope: Function | None, module: Module) -> set[str]:
        """Put what a call hands over in the place of the parameters."""
        names = sorted({m[2] for m in PARAM.finditer(value) if int(m[1]) == made.ident})
        if not names:
            return {value}
        choices = []
        for name in names:
            n = next(k for k, (p, _) in enumerate(made.params) if p == name)
            usual = made.params[n][1]
            choices.append(self.value(given[n], scope, module) if n < len(given) else {PARAM.sub(HOLE, x) for x in self.value(usual, made, made.module)} if usual else {HOLE})
        if prod(map(len, choices)) > MOST:
            choices = [{HOLE}] * len(names)
        return {PARAM.sub(lambda m, told=dict(zip(names, chosen)): told[m[2]] if int(m[1]) == made.ident else m[0], value) for chosen in product(*choices)}

    # Doors: where a name leaves the page ---------------------------------------------------------------------------

    def _uses(self) -> Iterator[Use]:
        queue: list[tuple[str, str, Module, Function | None, int]] = []
        for module in self.modules.values():
            for call in module.calls:
                if call.owner == "app" and call.name in ("ask", "start", "go") and call.args:
                    queue += [(call.name, v, module, call.scope, call.at) for v in self.value(call.args[0], call.scope, module)]
            for name, nodes, scope, at in module.properties:
                if name == "href":
                    queue += [("go", v[1:], module, scope, at) for v in self.value(nodes, scope, module) if v.startswith("#")]
            for nodes, scope in module.constants.get("hash", []):
                queue += [("go", v, module, scope, nodes[0].at) for v in self.value(nodes, scope, module) if nodes]
            for text in module.texts:
                if match := re.fullmatch(r"/api/(ask|start)/([\w.]+)", text):
                    yield Use(match[1], match[2], module, module.source.index(text))
            for nodes, scope in module.values:  # An address can lie in a table, long before somebody goes there.
                for v in self.value(nodes, scope, module):
                    if re.match(r"#?/[\w\0]", v) and not PARAM.search(v) and not re.search(r"[.:]", v):
                        yield Use("seen", v.lstrip("#"), module, nodes[0].at)
        doors: set[tuple[int, str, str]] = set()
        while queue:
            kind, value, module, scope, at = queue.pop()
            if (match := PARAM.search(value)) is None:
                yield Use(kind, value, module, at)
                continue
            made = scope
            while made is not None and made.ident != int(match[1]):
                made = made.outer
            if made is None:
                yield Use(kind, PARAM.sub(HOLE, value), module, at)
                continue
            value = PARAM.sub(lambda m, made=made: m[0] if int(m[1]) == made.ident else HOLE, value)
            if (made.ident, kind, value) in doors:
                continue
            doors.add((made.ident, kind, value))
            before = len(queue)
            for other in self.modules.values():
                for call in other.calls:
                    said = f"{call.owner}.{call.name}" if call.owner else call.name
                    if said in ({made.name} if other is module else {k for k, v in other.imports.items() if v == (module.name, made.name)}) and self._called(said, call.scope, other) is made:
                        queue += [(kind, v, other, call.scope, call.at) for v in self._filled(value, made, call.args, call.scope, other)]
            if len(queue) == before:  # Nobody calls it by its name, so nobody can follow it.
                yield Use(kind, PARAM.sub(HOLE, value), module, at)

    # What belongs to a page ----------------------------------------------------------------------------------------

    def written(self, module: Module) -> set[str]:
        """Everything in a file that could be a name, whole or put together. Texts for a person are no names."""
        return {PARAM.sub(HOLE, v) for nodes, scope in module.values if nodes[0].at not in module.spoken for v in self.value(nodes, scope, module)}

    def _taken(self, name: str) -> set[str]:
        """Files whose `pages` the frame takes over, also those that hand on the pages of another file."""
        found, queue = {name}, [name]
        while queue:
            module = self.modules.get(queue.pop())
            for place, what in module.imports.values() if module else ():
                if what == "pages" and place not in found:
                    found.add(place)
                    queue.append(place)
        return found

    def leads(self, page: Page | None) -> list[Use]:
        """Where a page can lead to. Without a page, where the frame leads that stands around every page."""
        if page is None:
            return [u for u in self.uses if u.kind == "go" and u.module.name == "app.js"]
        reached: set[tuple[str, int]] = set()
        queue = [(page.module, w) for w in page.words]
        while queue:
            module, word = queue.pop()
            if word in module.imports:
                place, word = module.imports[word]
                if place not in self.modules:
                    continue
                module = self.modules[place]
            for part in module.statements:
                if word in part.names and (module.name, part.start) not in reached:
                    reached.add((module.name, part.start))
                    queue += [(module, w) for w in part.words if w != word]
        own = [(m, s.start, s.end) for m, start in reached for s in self.modules[m].statements if s.start == start and not any(p.module.name == m and s.start <= p.start < s.end for p in self.pages)]
        return [u for u in self.uses if u.kind in ("go", "seen") and ((page.start <= u.at <= page.end and u.module is page.module) or any(u.module.name == m and a <= u.at < b for m, a, b in own))]


def _some(found: set[str]) -> set[str]:
    return found if len(found) <= MOST else {HOLE}


def _joined(parts: Iterable[set[str]]) -> set[str]:
    found = {""}
    for part in parts:
        found = _some({a + b for a in found for b in part})
    return found
