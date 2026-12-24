"""Follow Python code far enough to know its values, without running it.

Every construct that is not understood becomes `Opaque`. Nothing is guessed, imported or executed, and the work is bounded.
"""
from __future__ import annotations

import ast
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import replace
from decimal import Decimal
import posixpath
from typing import Any, Protocol

from ..domain.errors import InvalidInput
from .python import Module, known, literal
from .structured import Node
from .symbolic import (LOST, REST, Cases, Class, Content, Ended, Env, Exhausted, External, FilePath, First, Frame, Function, Given, Instance, Method, ModuleRef, Opaque,
                       Place, Refusal, Scope, Setting, Sink, Test, convert, first, leaves, numeric, plain_data, spoil)

DEPTH = 14  # nested calls that carry a tracked value
SHALLOW = 4  # nested calls that only compute something
STEPS = 60_000  # expressions and statements for one entry point
MANY = 500  # items of a loop or a table


class Files(Protocol):
    """The part of a snapshot this reader needs."""

    entries: Mapping[str, Any]

    def module(self, path: str) -> Module: ...

    def node(self, path: str) -> Node: ...


_LOADERS = {"tomllib.load", "tomllib.loads", "tomli.load", "tomli.loads", "json.load", "json.loads", "yaml.safe_load", "yaml.load", "toml.load", "toml.loads"}
_TEXT = {"lower", "upper", "strip", "title", "capitalize", "replace", "split", "removeprefix", "removesuffix", "casefold", "lstrip", "rstrip", "splitlines"}
_CHANGES = {"append", "extend", "insert", "remove", "pop", "clear", "sort", "reverse", "update", "setdefault", "popitem", "add", "discard"}
_STOP = {"sys.exit", "os._exit", "builtins.exit", "builtins.quit"}
_OPERATORS = {ast.Eq: "eq", ast.NotEq: "ne", ast.Lt: "lt", ast.LtE: "le", ast.Gt: "gt", ast.GtE: "ge", ast.In: "in", ast.NotIn: "out"}
_FLIPPED = {"lt": "gt", "gt": "lt", "le": "ge", "ge": "le", "eq": "eq", "ne": "ne"}


class Flow:
    """One reading of a source. Subclasses teach it libraries through `call_external`, `attribute` and `decorated`."""

    def __init__(self, files: Files):
        self.files = files
        self.scopes: dict[str, Scope] = {}
        self.touched: set[str] = set()  # files whose content decided something
        self.heap: dict[tuple[int, str], Any] = {}  # attributes of instances
        self.tests: list[Test] = []  # conditions around the current statement
        self.sink = Sink()
        self.steps, self.calls = STEPS, []
        self.path = ""
        self.started: str | None = None  # the module that runs as a script
        self.made: list[Any] = []  # objects stay alive, because their identity is a key
        self._configs: dict[str, Any] = {}

    # Libraries override these -------------------------------------------------------------------

    def tracked(self, value: Any) -> bool:
        """Worth following into a function, because it says something about the interface."""
        return any(isinstance(v, Given) for v in leaves(value))

    def call_external(self, callee: External, args: list[Any], named: dict[str, Any], node: ast.Call) -> Any:
        return Opaque(callee.name)

    def call_method(self, owner: Any, name: str, args: list[Any], named: dict[str, Any], node: ast.Call) -> Any:
        return Opaque(name)

    def attribute(self, owner: Any, name: str, node: ast.AST) -> Any:
        return Opaque(name)

    def decorated(self, function: Function, decorator: Any) -> Any:
        return function

    def assign_attribute(self, owner: Any, name: str, value: Any) -> None:
        self.heap[id(owner), name] = value

    def compared(self, test: Test) -> bool | None:
        return None

    @property
    def carried(self) -> dict[Any, Any]:
        """State that belongs to a branch, next to local names."""
        return self.heap

    # Files ------------------------------------------------------------------------------------------

    def place(self, node: ast.AST) -> Place:
        return Place(self.path, node.lineno, node.end_lineno or node.lineno)

    def source(self, node: ast.AST) -> str:
        return self.files.module(self.path).source(node)[:200]

    def python(self, name: str, start: str, level: int = 0) -> str | None:
        """The file of an imported module, looked up from the importing file outwards."""
        parts = tuple(name.split(".")) if name else ()
        base = posixpath.dirname(start)
        for _ in range(max(0, level - 1)):
            base = posixpath.dirname(base)
        bases = [base]
        while not level and bases[-1]:
            bases.append(posixpath.dirname(bases[-1]))
        if not level:
            bases.append("src")
        for place in bases:
            stem = posixpath.join(place, *parts) if parts else place
            for path in (f"{stem}.py", posixpath.join(stem, "__init__.py")):
                if path in self.files.entries and (path != start or level):
                    return path
        return None

    def module(self, path: str) -> Scope:
        if path not in self.scopes:
            scope = self.scopes[path] = Scope(path)
            scope.names.update({"__file__": FilePath(path), "__name__": "__main__" if path == self.started else posixpath.splitext(posixpath.basename(path))[0]})
            try:
                tree = self.files.module(path).tree
            except InvalidInput:
                return scope
            self.touched.add(path)
            changing, filled = _changed(tree)
            before, self.path, tests, self.tests = self.path, path, self.tests, []
            try:
                self.block(tree.body, Frame(scope))
            except Ended:
                pass
            finally:
                self.path, self.tests = before, tests
            scope.names.update({n: Opaque(n) for n in changing if n in scope.names})
            for name in filled:
                spoil(scope.names.get(name))
        return self.scopes[path]

    def config(self, path: str | None) -> Any:
        if path is None:
            return Setting(None, ())
        if path not in self._configs:
            try:
                self._configs[path] = self.files.node(path).plain()
            except InvalidInput:
                self._configs[path] = Opaque(path)
        self.touched.add(path)
        return Setting(path, (), self._configs[path])

    def file(self, value: Any) -> str | None:
        """The one file of the source that a path expression names."""
        if isinstance(value, str):
            value = FilePath(value, False)
        if not isinstance(value, FilePath):
            return None
        if value.exact:
            return value.path if value.path in self.files.entries else None
        near = posixpath.normpath(posixpath.join(posixpath.dirname(self.path), value.path))
        return near if near in self.files.entries else value.path if value.path in self.files.entries else None

    # Statements ----------------------------------------------------------------------------------------

    def step(self) -> None:
        self.steps -= 1
        if self.steps < 0:
            raise Exhausted

    def block(self, body: Iterable[ast.stmt], frame: Frame) -> None:
        for node in body:
            self.step()
            handler = getattr(self, "do_" + type(node).__name__, None)
            if handler is not None:
                handler(node, frame)

    def do_Expr(self, node: ast.Expr, frame: Frame) -> None:
        self.value(node.value, frame.scope)

    def do_Import(self, node: ast.Import, frame: Frame) -> None:
        for alias in node.names:
            head = alias.name if alias.asname else alias.name.split(".")[0]
            path = self.python(head, self.path)
            frame.scope.names[alias.asname or head] = ModuleRef(path) if path else External(head)

    def do_ImportFrom(self, node: ast.ImportFrom, frame: Frame) -> None:
        path = self.python(node.module or "", self.path, node.level)
        for alias in node.names:
            name = alias.asname or alias.name
            if path is None:
                frame.scope.names[name] = External(f"{node.module or ''}.{alias.name}".lstrip("."))
                continue
            if alias.name == "*":
                frame.scope.names.update({k: v for k, v in self.module(path).names.items() if not k.startswith("_")})
                continue
            found = self.module(path).names.get(alias.name)
            if found is None and alias.name not in self.module(path).names:
                inner = self.python(alias.name, posixpath.join(posixpath.dirname(path), "_"), 1) if path.endswith("__init__.py") or not node.module else None
                found = ModuleRef(inner) if inner else Opaque(alias.name)
            frame.scope.names[name] = found

    def do_FunctionDef(self, node: ast.FunctionDef, frame: Frame) -> None:
        value: Any = Function(node, self.path, frame.scope)
        for item in reversed(node.decorator_list):
            value = self.decorated(value, self.value(item, frame.scope)) if isinstance(value, Function) else value
        frame.scope.names[node.name] = value

    do_AsyncFunctionDef = do_FunctionDef

    def do_ClassDef(self, node: ast.ClassDef, frame: Frame) -> None:
        inner = Scope(self.path, frame.scope)
        found = Class(node, self.path, inner, tuple(self.value(b, frame.scope) for b in node.bases))
        try:
            self.block(node.body, Frame(inner))
        except Ended:
            pass
        frame.scope.names[node.name] = found

    def bind(self, target: ast.AST, value: Any, scope: Scope) -> None:
        if isinstance(target, ast.Name) and target.id in scope.shared:  # `global` in a function
            self.module(scope.path).names[target.id] = value if not self.tests else Opaque(target.id)
        elif isinstance(target, ast.Name):
            scope.names[target.id] = value
        elif isinstance(target, ast.Attribute):
            self.assign_attribute(self.value(target.value, scope), target.attr, value)
        elif isinstance(target, (ast.Tuple, ast.List)):
            items = list(value) if isinstance(value, (list, tuple)) and len(value) == len(target.elts) and not any(isinstance(t, ast.Starred) for t in target.elts) else None
            for index, item in enumerate(target.elts):
                self.bind(item.value if isinstance(item, ast.Starred) else item, items[index] if items else Opaque(self.source(target)), scope)
        elif isinstance(target, ast.Subscript):
            owner, key = self.value(target.value, scope), self.value(target.slice, scope)
            if isinstance(owner, dict) and plain_data(key) and not isinstance(key, (list, dict)) and not self.tests:
                owner[key] = value
            else:
                spoil(owner)

    def do_Global(self, node: ast.Global, frame: Frame) -> None:
        frame.scope.shared |= {*node.names}
        for name in node.names:
            frame.scope.names.pop(name, None)

    def do_Assign(self, node: ast.Assign, frame: Frame) -> None:
        value = self.value(node.value, frame.scope)
        for target in node.targets:
            self.bind(target, value, frame.scope)

    def do_AnnAssign(self, node: ast.AnnAssign, frame: Frame) -> None:
        if node.value is not None:
            self.bind(node.target, self.value(node.value, frame.scope), frame.scope)

    def do_AugAssign(self, node: ast.AugAssign, frame: Frame) -> None:
        joined = ast.copy_location(ast.BinOp(node.target, node.op, node.value), node)
        self.bind(node.target, self.value(joined, frame.scope), frame.scope)

    def do_Return(self, node: ast.Return, frame: Frame) -> None:
        frame.returns.append((tuple(self.tests), self.value(node.value, frame.scope) if node.value else None))
        raise Ended

    def do_Raise(self, node: ast.Raise, frame: Frame) -> None:
        error = self.value(node.exc, frame.scope) if node.exc else None
        name = self.source(node.exc.func if isinstance(node.exc, ast.Call) else node.exc) if node.exc else ""
        said = [self.value(a, frame.scope) for a in node.exc.args] if isinstance(node.exc, ast.Call) else []
        self.refuse(name or str(error), next((s for s in said if isinstance(s, str)), None), node)

    def refuse(self, error: str, message: str | None, node: ast.AST) -> None:
        ways = [()]
        for test in self.tests:
            ways = [(*way, t) for way in ways for t in test.ways][:MANY]
        self.sink.refusals += [Refusal(way, error, message, self.place(node)) for way in ways]
        raise Ended

    def do_Break(self, node: ast.AST, frame: Frame) -> None:
        raise Ended

    do_Continue = do_Break

    def do_With(self, node: ast.With, frame: Frame) -> None:
        for item in node.items:
            value = self.value(item.context_expr, frame.scope)
            if item.optional_vars is not None:
                self.bind(item.optional_vars, value, frame.scope)
        self.block(node.body, frame)

    do_AsyncWith = do_With

    def do_Try(self, node: ast.Try, frame: Frame) -> None:
        ended = False
        try:
            self.block([*node.body, *node.orelse], frame)
        except Ended:
            ended = True
        for handler in node.handlers:
            self.branch(handler.body, Test(f"after {self.source(handler.type) if handler.type else 'an error'}"), frame, keep=False)
        self.block(node.finalbody, frame)
        if ended:
            raise Ended

    do_TryStar = do_Try

    def do_For(self, node: ast.For, frame: Frame) -> None:
        items = self.value(node.iter, frame.scope)
        if isinstance(items, dict):
            items = list(items)
        if isinstance(items, (list, tuple)) and len(items) <= MANY:
            for item in items:
                self.bind(node.target, item, frame.scope)
                try:
                    self.block(node.body, frame)
                except Ended:
                    if frame.returns and not self.tests:
                        raise
        else:
            self.bind(node.target, Opaque(self.source(node.target)), frame.scope)
            self.branch(node.body, Test(f"for each {self.source(node.target)}"), frame)
        self.block(node.orelse, frame)

    do_AsyncFor = do_For

    def do_While(self, node: ast.While, frame: Frame) -> None:
        self.value(node.test, frame.scope)
        self.branch(node.body, Test(f"while {self.source(node.test)}"), frame)

    def do_If(self, node: ast.If, frame: Frame) -> None:
        self.fork(self.test(node.test, frame.scope), node.body, node.orelse, frame)

    def do_Match(self, node: ast.Match, frame: Frame) -> None:
        subject = self.value(node.subject, frame.scope)
        def follow(cases: list[ast.match_case]) -> None:
            if not cases:
                return
            case = cases[0]
            patterns = case.pattern.patterns if isinstance(case.pattern, ast.MatchOr) else [case.pattern]
            wanted = [self.value(p.value, frame.scope) for p in patterns if isinstance(p, ast.MatchValue)]
            text = f"{self.source(node.subject)} is {' or '.join(self.source(p) for p in patterns)}"
            if isinstance(case.pattern, ast.MatchAs) and case.pattern.pattern is None and case.guard is None:
                return self.block(case.body, frame)
            if len(wanted) == len(patterns) and case.guard is None:
                test = Test(text, subject, "eq", wanted[0]) if len(wanted) == 1 else Test(text, subject, "in", tuple(wanted))
            else:
                test = Test(text)
            self.fork(self.settle(test), case.body, lambda: follow(cases[1:]), frame)
        follow(node.cases)

    # Branches -------------------------------------------------------------------------------------------

    def branch(self, body: Any, test: Test, frame: Frame, *, keep: bool = True) -> tuple[bool, dict, dict]:
        """Run a block that may or may not happen. Returns whether it ended, its names and its other state."""
        names, state = dict(frame.scope.names), dict(self.carried)
        self.tests.append(test)
        ended = False
        try:
            if callable(body):
                body()
            else:
                self.block(body, frame)
        except Ended:
            ended = True
        finally:
            self.tests.pop()
        after = dict(frame.scope.names), dict(self.carried)
        frame.scope.names.clear()
        frame.scope.names.update(names)
        self.carried.clear()
        self.carried.update(state)
        if keep and not ended:
            self.merge(frame.scope.names, names, after[0], test)
            self.merge(self.carried, state, after[1], test)
        return ended, *after

    def fork(self, test: Test | bool, body: Any, other: Any, frame: Frame) -> None:
        if isinstance(test, bool):
            chosen = body if test else other
            return chosen() if callable(chosen) else self.block(chosen, frame)
        ended, names, state = self.branch(body, test, frame, keep=False)
        stopped, names2, state2 = self.branch(other, test.opposite, frame, keep=False)
        if ended and stopped:
            raise Ended
        target = frame.scope.names
        if ended or stopped:
            kept = (names2, state2) if ended else (names, state)
            target.clear()
            target.update(kept[0])
            self.carried.clear()
            self.carried.update(kept[1])
            return None
        for store, left, right in ((target, names, names2), (self.carried, state, state2)):
            store.clear()
            store.update(right)
            self.merge(store, right, left, test)
        return None

    def merge(self, target: dict, before: dict, after: dict, test: Test) -> None:
        for name, value in after.items():
            old = before[name] if name in before else self.unset(name)
            if value is old or type(value) is type(old) and not isinstance(value, (Function, Class, Instance)) and value == old:
                continue
            target[name] = self.joined(test, value, old)

    def unset(self, name: Any) -> Any:
        """The value before the first assignment."""
        return Opaque(str(name))

    def joined(self, test: Test, then: Any, other: Any) -> Any:
        """`if x is None: x = y` means the first of both that is set."""
        for wanted, found, kept in (("unset", then, other), ("set", other, then)):
            if test.operator == wanted and kept == test.subject:
                return self.noted(first(kept, found))
        # `y if cond else x` where x is only its earlier self narrowed.
        return self.noted(Cases(((test, then), (test.opposite, other))))

    def noted(self, value: Any) -> Any:
        if isinstance(value, First) and isinstance(value.values[0], Given) or isinstance(value, Cases) and self.tracked(value):
            self.sink.notes.append((tuple(self.tests), value))
        return value

    # Conditions ------------------------------------------------------------------------------------------

    def settle(self, test: Test) -> Test | bool:
        """A condition on known data has an answer."""
        left, right = test.subject, test.value
        found = self.compared(test)
        if found is not None:
            return found
        if not test.operator or not plain_data(left) or not plain_data(right):
            return test
        if test.operator in ("unset", "set"):
            return (left is None) is (test.operator == "unset")
        try:
            return {"eq": lambda: left == right, "ne": lambda: left != right, "lt": lambda: left < right, "le": lambda: left <= right, "gt": lambda: left > right,
                    "ge": lambda: left >= right, "in": lambda: left in right, "out": lambda: left not in right}[test.operator]()
        except TypeError:
            return test

    def test(self, node: ast.AST, scope: Scope) -> Test | bool:
        self.step()
        text = self.source(node)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            inner = self.test(node.operand, scope)
            return not inner if isinstance(inner, bool) else inner.opposite
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            left, right = self.value(node.left, scope), self.value(node.comparators[0], scope)
            kind = type(node.ops[0])
            if kind in (ast.Is, ast.IsNot, ast.Eq, ast.NotEq) and right is None:
                return self.settle(Test(text, left, "unset" if kind in (ast.Is, ast.Eq) else "set"))
            operator = _OPERATORS.get(kind, "eq" if kind is ast.Is else "ne" if kind is ast.IsNot else "")
            if not isinstance(right, tuple) and self.tracked(right) and not self.tracked(left) and operator in _FLIPPED:
                left, right, operator = right, left, _FLIPPED[operator]
            return self.settle(Test(text, left, operator, right))
        if isinstance(node, ast.BoolOp):
            parts = [self.test(v, scope) for v in node.values]
            wanted = isinstance(node.op, ast.And)
            if any(p is (not wanted) for p in parts):
                return not wanted
            parts = [p for p in parts if not isinstance(p, bool)]
            return wanted if not parts else parts[0] if len(parts) == 1 else Test(text, parts=tuple(parts) if wanted else (), either=() if wanted else tuple(parts))
        if isinstance(node, ast.Compare):  # `low <= value <= high`
            sides = [node.left, *node.comparators]
            pairs = [ast.copy_location(ast.Compare(a, [op], [b]), node) for a, op, b in zip(sides, node.ops, sides[1:])]
            return self.test(ast.copy_location(ast.BoolOp(ast.And(), pairs), node), scope)
        value = self.value(node, scope)
        if plain_data(value):
            return bool(value)
        return Test(text, value, "set")

    # Expressions -----------------------------------------------------------------------------------------

    def value(self, node: ast.AST | None, scope: Scope) -> Any:
        if node is None:
            return None
        self.step()
        plain = literal(node) if isinstance(node, (ast.Constant, ast.UnaryOp)) else None
        if isinstance(node, ast.Constant):
            return plain if known(plain) else Opaque(self.source(node))
        handler = getattr(self, "of_" + type(node).__name__, None)
        if handler is None:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.expr):
                    self.value(child, scope)
            return Opaque(self.source(node))
        return handler(node, scope)

    def of_Name(self, node: ast.Name, scope: Scope) -> Any:
        return scope.find(node.id)

    def _items(self, nodes: Iterable[ast.AST], scope: Scope) -> list[Any] | None:
        result: list[Any] = []
        for item in nodes:
            if isinstance(item, ast.Starred):
                inner = self.value(item.value, scope)
                if not isinstance(inner, (list, tuple, dict)):
                    return None
                result += list(inner)
            else:
                result.append(self.value(item, scope))
        return result

    def of_Tuple(self, node: ast.Tuple, scope: Scope) -> Any:
        items = self._items(node.elts, scope)
        return Opaque(self.source(node)) if items is None else tuple(items)

    def of_List(self, node: ast.List, scope: Scope) -> Any:
        items = self._items(node.elts, scope)
        return Opaque(self.source(node)) if items is None else items

    of_Set = of_Tuple

    def of_Dict(self, node: ast.Dict, scope: Scope) -> Any:
        result: dict[Any, Any] = {}
        for key, value in zip(node.keys, node.values):
            found = self.value(value, scope)
            if key is None:
                if isinstance(found, dict) and LOST not in found:
                    result.update(found)
                elif not self.layered(result, found):
                    return Opaque(self.source(node))
                continue
            name = self.value(key, scope)
            if not plain_data(name) or isinstance(name, (list, dict)):
                return Opaque(self.source(node))
            result[name] = found
        return result

    def of_JoinedStr(self, node: ast.JoinedStr, scope: Scope) -> Any:
        parts = []
        for item in node.values:
            value = self.value(item.value if isinstance(item, ast.FormattedValue) else item, scope)
            if not isinstance(value, (str, int, Decimal)) or isinstance(item, ast.FormattedValue) and (item.format_spec or item.conversion not in (-1, 115)):
                return Opaque(self.source(node))
            parts.append(str(value))
        return "".join(parts)

    def of_UnaryOp(self, node: ast.UnaryOp, scope: Scope) -> Any:
        if isinstance(node.op, ast.Not):
            found = self.test(node.operand, scope)
            return not found if isinstance(found, bool) else Opaque(self.source(node))
        value = self.value(node.operand, scope)
        if isinstance(node.op, ast.USub) and isinstance(value, (int, Decimal)):
            return -value
        return Opaque(self.source(node))

    def of_BinOp(self, node: ast.BinOp, scope: Scope) -> Any:
        left, right = self.value(node.left, scope), self.value(node.right, scope)
        if isinstance(node.op, ast.Div) and isinstance(left, FilePath):
            return replace(left, path=posixpath.normpath(posixpath.join(left.path, right))) if isinstance(right, str) else Opaque(self.source(node))
        numbers = all(isinstance(v, (int, Decimal)) and not isinstance(v, bool) for v in (left, right))
        try:
            if isinstance(node.op, ast.Add) and (numbers or type(left) is type(right) and isinstance(left, (str, list, tuple))):
                return left + right
            if numbers and isinstance(node.op, ast.Sub):
                return left - right
            if numbers and isinstance(node.op, ast.Mult) and max(abs(left), abs(right)) < 10 ** 30:
                return left * right
            if numbers and right and isinstance(node.op, ast.FloorDiv):
                return left // right
            if isinstance(node.op, ast.BitOr) and isinstance(left, dict) and LOST not in left:
                table = dict(left)
                if isinstance(right, dict) and LOST not in right:
                    return table | right
                if self.layered(table, right):
                    return table
        except (TypeError, ArithmeticError):
            pass
        return Opaque(self.source(node))

    def of_BoolOp(self, node: ast.BoolOp, scope: Scope) -> Any:
        values = [self.value(v, scope) for v in node.values]
        if isinstance(node.op, ast.Or):
            chain = []
            for value in values:
                if plain_data(value):
                    if value:
                        return self.noted(first(*chain, value))
                    if value is values[-1] and not chain:
                        return value
                    if value is values[-1] and value not in (None,):
                        chain.append(value)
                    continue
                chain.append(value)
            return self.noted(first(*chain))
        kept = [v for v in values if not (plain_data(v) and v)]
        return values[-1] if not kept else kept[0] if len(kept) == 1 and plain_data(kept[0]) else Opaque(self.source(node))

    def of_Compare(self, node: ast.Compare, scope: Scope) -> Any:
        found = self.test(node, scope) if len(node.ops) == 1 else [self.value(n, scope) for n in (node.left, *node.comparators)]
        return found if isinstance(found, bool) else Opaque(self.source(node))

    def of_IfExp(self, node: ast.IfExp, scope: Scope) -> Any:
        test = self.test(node.test, scope)
        if isinstance(test, bool):
            return self.value(node.body if test else node.orelse, scope)
        self.tests.append(test)
        then = self.value(node.body, scope)
        self.tests[-1] = test.opposite
        other = self.value(node.orelse, scope)
        self.tests.pop()
        return self.joined(test, then, other)

    def of_NamedExpr(self, node: ast.NamedExpr, scope: Scope) -> Any:
        value = self.value(node.value, scope)
        self.bind(node.target, value, scope)
        return value

    def of_Lambda(self, node: ast.Lambda, scope: Scope) -> Any:
        return Function(node, self.path, scope)

    def of_Await(self, node: ast.Await, scope: Scope) -> Any:
        return self.value(node.value, scope)

    def _comprehended(self, node: Any, scope: Scope) -> Iterator[Scope] | None:
        inner = Scope(self.path, scope)
        def follow(rest: list[ast.comprehension]) -> Iterator[Scope]:
            if not rest:
                yield inner
                return
            items = self.value(rest[0].iter, inner)
            items = list(items) if isinstance(items, dict) else items
            if not isinstance(items, (list, tuple)) or len(items) > MANY:
                raise LookupError
            for item in items:
                self.bind(rest[0].target, item, inner)
                tests = [self.test(t, inner) for t in rest[0].ifs]
                if any(not isinstance(t, bool) for t in tests):
                    raise LookupError
                if all(tests):
                    yield from follow(rest[1:])
        return follow(node.generators)

    def of_ListComp(self, node: ast.ListComp, scope: Scope) -> Any:
        try:
            return [self.value(node.elt, s) for s in self._comprehended(node, scope)]
        except LookupError:
            return Opaque(self.source(node))

    of_GeneratorExp = of_SetComp = of_ListComp

    def of_DictComp(self, node: ast.DictComp, scope: Scope) -> Any:
        try:
            return {self.value(node.key, s): self.value(node.value, s) for s in self._comprehended(node, scope)}
        except (LookupError, TypeError):
            return Opaque(self.source(node))

    def of_Subscript(self, node: ast.Subscript, scope: Scope) -> Any:
        owner, key = self.value(node.value, scope), self.value(node.slice, scope)
        return self.item(owner, key, self.source(node))

    def item(self, owner: Any, key: Any, text: str, default: Any = Opaque()) -> Any:
        if isinstance(owner, External) and owner.name == "os.environ":
            return Env(key) if isinstance(key, str) else Opaque(text)
        if isinstance(owner, Setting):
            if not isinstance(key, str):
                return Opaque(text)
            inside = owner.value
            found = inside.get(key, Opaque("missing")) if isinstance(inside, dict) else Opaque(text)
            return Setting(owner.path, (*owner.keys, key), found)
        if isinstance(owner, dict):
            if LOST in owner:
                return Opaque(text)
            if plain_data(key) and not isinstance(key, (list, dict)):
                if key not in owner and REST in owner:
                    return first(self.item(owner[REST], key, text), None if isinstance(default, Opaque) else default)
                return owner.get(key, default)
            if self.tracked(key) or any(isinstance(v, (Env, Setting)) for v in leaves(key)):
                return self.noted(Cases(tuple((Test(f"{text} for {k}", key, "eq", k), v) for k, v in list(owner.items())[:MANY]))) if owner else Opaque(text)
        if isinstance(owner, (list, tuple, str)) and isinstance(key, int) and -len(owner) <= key < len(owner):
            return owner[key] if isinstance(owner, str) or LOST not in owner else Opaque(text)
        return Opaque(text)

    def of_Attribute(self, node: ast.Attribute, scope: Scope) -> Any:
        return self.member(self.value(node.value, scope), node.attr, node)

    def member(self, owner: Any, name: str, node: ast.AST) -> Any:
        if isinstance(owner, External):
            return External(f"{owner.name}.{name}")
        if isinstance(owner, ModuleRef):
            names = self.module(owner.path).names
            if name in names:
                return names[name]
            inner = self.python(name, posixpath.join(posixpath.dirname(owner.path), "_"), 1) if owner.path.endswith("__init__.py") else None
            return ModuleRef(inner) if inner else Opaque(name)
        if isinstance(owner, Instance):
            if (id(owner), name) in self.heap:
                return self.heap[id(owner), name]
            found = owner.of.member(name)
            return replace(found, bound=owner) if isinstance(found, Function) else found
        if isinstance(owner, Class):
            return owner.member(name)
        if isinstance(owner, FilePath) and name in ("parent", "name", "stem"):
            return FilePath(posixpath.dirname(owner.path), owner.exact) if name == "parent" else posixpath.basename(owner.path) if name == "name" else posixpath.splitext(posixpath.basename(owner.path))[0]
        if isinstance(owner, (str, list, tuple, dict, FilePath, Content, Setting, First, Cases, Env)):
            return Method(owner, name)
        return self.attribute(owner, name, node)

    # Calls -----------------------------------------------------------------------------------------------

    def of_Call(self, node: ast.Call, scope: Scope) -> Any:
        callee = self.value(node.func, scope)
        args = self._items(node.args, scope)
        named: dict[str, Any] = {}
        for item in node.keywords:
            value = self.value(item.value, scope)
            if item.arg:
                named[item.arg] = value
            elif isinstance(value, dict):
                named.update({k: v for k, v in value.items() if isinstance(k, str)})
            else:
                named["**"] = value
        if args is None:
            args, named["*"] = [], Opaque(self.source(node))
        return self.call(callee, args, named, node)

    def call(self, callee: Any, args: list[Any], named: dict[str, Any], node: ast.Call) -> Any:
        if isinstance(callee, Cases):  # One of several functions, each under its condition.
            results = []
            for test, target in callee.items:
                state = dict(self.carried)
                self.tests.append(test)
                try:
                    results.append((test, self.call(target, args, named, node)))
                except Ended:
                    pass
                finally:
                    self.tests.pop()
                    self.carried.clear()
                    self.carried.update(state)
            return Cases(tuple(results)) if results else Opaque(self.source(node))
        if isinstance(callee, Function):
            return self.enter(callee, args, named, node)
        if isinstance(callee, Class):
            made = Instance(callee)
            start = callee.member("__init__")
            if isinstance(start, Function):
                self.enter(replace(start, bound=made), args, named, node)
            else:
                fields = [s.target.id for s in callee.node.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)]
                self.heap.update({(id(made), k): v for k, v in [*zip(fields, args), *named.items()]})
            self.made.append(made)
            return made
        if isinstance(callee, Method):
            return self.known_method(callee.owner, callee.name, args, named, node)
        if isinstance(callee, External):
            return self.known_function(callee, args, named, node)
        return self.call_method(callee, "", args, named, node)

    def enter(self, function: Function, args: list[Any], named: dict[str, Any], node: ast.AST | None = None) -> Any:
        text = self.source(node) if node is not None else ""
        args, named = [*function.preset[0], *args], {**dict(function.preset[1]), **named}
        serious = any(self.tracked(v) for v in (*args, *named.values(), function.bound))
        if (len(self.calls) >= (DEPTH if serious else SHALLOW) or sum(f is function.node for f in self.calls) > 1):
            self.handed_over(text or "code that is not followed", args, named)
            for item in ast.walk(function.node):
                if isinstance(item, ast.Global):
                    self.module(function.path).names.update({n: Opaque(n) for n in item.names})
            return Opaque(text)
        scope = Scope(function.path, function.closure)
        rules = function.node.args
        names = [a.arg for a in (*rules.posonlyargs, *rules.args)]
        before, self.path = self.path, function.path
        self.calls.append(function.node)
        height = len(self.tests)
        try:
            for name, default in zip(reversed(names), reversed(rules.defaults)):
                scope.names[name] = self.value(default, function.closure)
            for item, default in zip(rules.kwonlyargs, rules.kw_defaults):
                scope.names[item.arg] = self.value(default, function.closure) if default is not None else Opaque(item.arg)
            method = isinstance(function.bound, (Instance, Class)) and not any(isinstance(d, ast.Name) and d.id == "staticmethod" for d in getattr(function.node, "decorator_list", ()))
            given = [function.bound, *args] if method else list(args)
            for name in names:
                scope.names.setdefault(name, Opaque(name))
            scope.names.update(zip(names, given))
            if rules.vararg:
                scope.names[rules.vararg.arg] = tuple(given[len(names):]) if "*" not in named else Opaque(rules.vararg.arg)
            allowed = {*names, *(a.arg for a in rules.kwonlyargs)}
            scope.names.update({k: v for k, v in named.items() if k in allowed})
            if rules.kwarg:
                scope.names[rules.kwarg.arg] = {k: v for k, v in named.items() if k not in allowed} if "**" not in named else Opaque(rules.kwarg.arg)
            if isinstance(function.node, ast.Lambda):
                return self.value(function.node.body, scope)
            frame = Frame(scope)
            ended = False
            try:
                self.block(function.node.body, frame)
            except Ended:
                ended = True
            results = [(tests[height:], value) for tests, value in frame.returns]
            if not results:
                if ended:
                    raise Ended  # It only ever raises.
                return None
            if len(results) == 1 and not results[0][0]:
                return results[0][1]
            if any(len(tests) > 1 for tests, _ in results):
                return Opaque(text)
            return Cases(tuple((tests[0] if tests else Test("otherwise"), value) for tests, value in results))
        finally:
            self.calls.pop()
            self.path = before
            del self.tests[height:]

    def known_method(self, owner: Any, name: str, args: list[Any], named: dict[str, Any], node: ast.Call) -> Any:
        text = self.source(node)
        if isinstance(owner, (Setting, dict)) and name == "get" and args:
            default = args[1] if len(args) > 1 else named.get("default")
            found = self.item(owner, args[0], text, default)
            if isinstance(owner, Setting) and isinstance(found, Setting):
                if isinstance(owner.value, dict) and not isinstance(found.value, Opaque):
                    return found
                return found if isinstance(default, dict) and not default else first(found, default)
            return found
        if isinstance(owner, First) and name == "get":
            return first(*(self.known_method(v, name, args, named, node) for v in owner.values if v != {}))
        if isinstance(owner, dict):
            if name == "items" and not args:
                return tuple(owner.items())
            if name in ("keys", "values") and not args:
                return tuple(getattr(owner, name)())
            if name == "copy" and not args:
                return dict(owner)
            if name == "update" and len(args) == 1 and not named and self.layered(owner, args[0]):
                return None
            if name in _CHANGES:
                spoil(owner)
            return Opaque(text)
        if isinstance(owner, list):
            if name == "append" and len(args) == 1 and not self.tests:
                owner.append(args[0])
                return None
            if name in _CHANGES:
                spoil(owner)
            return Opaque(text)
        if isinstance(owner, str) and plain_data(args) and plain_data(named):
            if name == "join" and len(args) == 1 and isinstance(args[0], (list, tuple)) and all(isinstance(a, str) for a in args[0]):
                return owner.join(args[0])
            if name in _TEXT:
                try:
                    return getattr(owner, name)(*args, **named)
                except (TypeError, ValueError):
                    pass
            return Opaque(text)
        if isinstance(owner, FilePath):
            if name in ("with_name", "joinpath") and args and all(isinstance(a, str) for a in args):
                return replace(owner, path=posixpath.normpath(posixpath.join(posixpath.dirname(owner.path) if name == "with_name" else owner.path, *args)))
            if name in ("resolve", "absolute", "expanduser"):
                return owner
            if name in ("read_text", "read_bytes", "open"):
                return Content(self.file(owner))
            return Opaque(text)
        if isinstance(owner, Content):
            return owner if name in ("read", "decode") else Opaque(text)
        if name in _TEXT and isinstance(owner, (First, Cases, Env)):
            return convert(owner, lambda v: getattr(v, name)() if isinstance(v, str) and not args else Opaque(text))
        return Opaque(text)

    def known_function(self, callee: External, args: list[Any], named: dict[str, Any], node: ast.Call) -> Any:
        name, text = callee.name, self.source(node)
        head = args[0] if args else None
        if name in ("os.environ.get", "os.getenv") and isinstance(head, str):
            return first(Env(head), args[1] if len(args) > 1 else named.get("default"))
        if name in ("builtins.int", "builtins.float", "decimal.Decimal") and len(args) == 1:
            return convert(head, numeric("int" if name.endswith("int") else "float"))
        if name in ("builtins.str", "os.fspath", "os.path.expanduser") and len(args) == 1:
            return convert(head, lambda v: str(v) if isinstance(v, (str, int, Decimal)) else v if isinstance(v, FilePath) else Opaque(text))
        if name in ("pathlib.Path", "pathlib.PurePath") and args:
            if isinstance(head, FilePath):
                return head
            return FilePath(posixpath.join(*args), False) if all(isinstance(a, str) for a in args) else Opaque(text)
        if name in ("os.path.dirname", "os.path.abspath", "os.path.realpath", "os.path.join") and isinstance(head, FilePath):
            if name.endswith("dirname"):
                return FilePath(posixpath.dirname(head.path), head.exact)
            return replace(head, path=posixpath.normpath(posixpath.join(head.path, *args[1:]))) if all(isinstance(a, str) for a in args[1:]) else Opaque(text)
        if name == "builtins.open" and args:
            return Content(self.file(head))
        if name in _LOADERS and args:
            return self.config(head.path) if isinstance(head, Content) else Setting(None, ())
        if name in ("builtins.list", "builtins.tuple", "builtins.sorted", "builtins.set", "builtins.frozenset") and len(args) == 1:
            items = list(head) if isinstance(head, (list, tuple, dict)) else None
            if items is not None and plain_data(items):
                try:
                    return sorted(items) if name.endswith(("sorted", "set")) else tuple(items) if name.endswith("tuple") else items
                except TypeError:
                    pass
            return Opaque(text)
        if name == "builtins.dict" and (not args or isinstance(head, dict) and len(args) == 1):
            return {**(head or {}), **named}
        if name == "builtins.range" and args and all(type(a) is int for a in args) and len(args) < 4 and (len(args) < 3 or args[2]):
            return tuple(range(*args)) if len(range(*args)) <= MANY else Opaque(text)
        if name in ("builtins.len", "builtins.min", "builtins.max") and args and plain_data(args):
            try:
                return {"len": len, "min": min, "max": max}[name[9:]](*args)
            except (TypeError, ValueError):
                return Opaque(text)
        if name == "functools.partial" and isinstance(head, Function):
            return replace(head, preset=((*head.preset[0], *args[1:]), (*head.preset[1], *named.items())))
        if name in _STOP:
            code = head if args else None
            if code in (None, 0) or not plain_data(code):
                raise Ended
            self.refuse(name, code if isinstance(code, str) else None, node)
        if not name.startswith("builtins.") and name not in ("json.dumps", "copy.copy", "copy.deepcopy"):
            self.handed_over(name, args, named)
        return self.call_external(callee, args, named, node)

    def layered(self, table: dict[Any, Any], more: Any) -> bool:
        """Put the values of a second table over the first. A file only replaces what it contains."""
        if isinstance(more, dict) and LOST not in more and not self.tests:
            table.update(more)
            return True
        if not isinstance(more, Setting) or LOST in table:
            return False
        inside = more.value if isinstance(more.value, dict) else None
        for key, old in list(table.items()):
            if isinstance(key, str) and (inside is None or key in inside):
                table[key] = first(Setting(more.path, (*more.keys, key), inside[key] if inside else Opaque(key)), old)
        table[REST] = more
        return True

    def handed_over(self, name: str, args: list[Any], named: dict[str, Any]) -> None:
        """Lists and tables given to unknown code can come back changed."""
        for value in (*args, *named.values()):
            spoil(value)


def _changed(tree: ast.Module) -> tuple[set[str], set[str]]:
    """Module names that functions assign again, and those whose content functions change."""
    again, filled = set(), set()
    for function in ast.walk(tree):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        own = {a.arg for a in (*function.args.posonlyargs, *function.args.args, *function.args.kwonlyargs)}
        own |= {n.id for n in ast.walk(function) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        for item in ast.walk(function):
            if isinstance(item, ast.Global):
                again |= {*item.names}
            elif isinstance(item, ast.Call) and isinstance(item.func, ast.Attribute) and item.func.attr in _CHANGES and isinstance(item.func.value, ast.Name):
                filled |= {item.func.value.id} - own
            elif isinstance(item, ast.Subscript) and isinstance(item.ctx, (ast.Store, ast.Del)) and isinstance(item.value, ast.Name):
                filled |= {item.value.id} - own
    return again, filled


def finish(flow: Flow, action: Callable[[], Any], most: int = 1) -> bool:
    """Run one entry point within its own budget, a multiple of the usual one. Returns whether it was followed to the end."""
    flow.steps, flow.tests, flow.calls = STEPS * most, [], []
    try:
        action()
    except Ended:
        pass
    except (Exhausted, RecursionError):
        return False
    return True
