"""Python definitions without running them. Comments and documentation strings do not change a digest."""
from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
import io
import tokenize
from typing import Any
import warnings

from ..domain.wire import digest_bytes
from .structured import Malformed
from .text import Text


@dataclass(frozen=True)
class Symbol:
    name: str
    form: str  # function, class or value
    start: int
    end: int
    digest: str
    observed: Any
    public: bool


_NO_VALUE = object()


def literal(node: ast.AST | None) -> Any:
    """A constant as exact data, or _NO_VALUE when only execution could tell."""
    if isinstance(node, ast.Constant):
        value = node.value
        if isinstance(value, float):
            text = repr(value)
            return Decimal(text) if text not in ("inf", "nan") else _NO_VALUE
        return value if value is None or isinstance(value, (bool, int, str)) else _NO_VALUE
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = literal(node.operand)
        return -value if isinstance(value, (int, Decimal)) and not isinstance(value, bool) else _NO_VALUE
    if isinstance(node, (ast.Tuple, ast.List)):
        items = [literal(x) for x in node.elts]
        return _NO_VALUE if _NO_VALUE in items else items
    if isinstance(node, ast.Set):
        items = [literal(x) for x in node.elts]
        return _NO_VALUE if _NO_VALUE in items or not all(isinstance(x, str) for x in items) else sorted(items)
    if isinstance(node, ast.Dict):
        keys, values = [literal(k) if k else _NO_VALUE for k in node.keys], [literal(v) for v in node.values]
        return dict(zip(keys, values)) if all(isinstance(k, str) for k in keys) and _NO_VALUE not in values else _NO_VALUE
    return _NO_VALUE


def known(value: Any) -> bool:
    return value is not _NO_VALUE


class Module:
    """Parsed source with character positions."""

    def __init__(self, text: Text):
        self.text = text
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                self.tree = ast.parse(text.text)
            self._comments = [(t.start, t.end) for t in tokenize.generate_tokens(io.StringIO(text.text, newline="").readline)
                              if t.type == tokenize.COMMENT]
        except SyntaxError as error:
            raise Malformed(f"not valid Python here: {error.msg}, line {error.lineno}") from None
        except (ValueError, RecursionError, MemoryError, tokenize.TokenError) as error:
            raise Malformed(f"cannot parse Python: {type(error).__name__}") from None
        self.symbols = list(self._collect(self.tree.body, ""))

    def position(self, line: int, column: int) -> int:
        """Python counts columns in UTF-8 bytes."""
        raw = self.text.line(line)
        return self.text.starts[line - 1] + (column if raw.isascii() else len(raw.encode("utf-8")[:column].decode("utf-8", "ignore")))

    def span(self, node: ast.AST) -> tuple[int, int]:
        first = min([node, *getattr(node, "decorator_list", [])], key=lambda n: (n.lineno, n.col_offset))
        start = self.position(first.lineno, first.col_offset)
        if first is not node:
            start = self.text.text.rindex("@", 0, start + 1)
        return start, self.position(node.end_lineno, node.end_col_offset)

    def code(self, node: ast.AST) -> str:
        """Source without comments, documentation strings and blank lines."""
        start, end = self.span(node)
        cuts = [(self.text.starts[a[0] - 1] + a[1], self.text.starts[b[0] - 1] + b[1]) for a, b in self._comments]
        for item in ast.walk(node):
            body = getattr(item, "body", None)
            if (isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str)):
                cuts.append(self.span(body[0]))
        parts, at = [], start
        for a, b in sorted(cuts):
            if a >= at and b <= end:
                parts.append(self.text.text[at:a])
                at = b
        parts.append(self.text.text[at:end])
        return "\n".join(line.rstrip() for line in "".join(parts).splitlines() if line.strip())

    def _collect(self, body: list[ast.stmt], prefix: str, conditional: bool = False) -> Iterator[Symbol]:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + node.name
                form = "class" if isinstance(node, ast.ClassDef) else "function"
                yield self._symbol(node, name, form, {"signature": self.signature(node)})
                if form == "class":
                    yield from self._collect(node.body, name + ".")
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                value = literal(node.value)
                for target in targets:
                    if isinstance(target, ast.Name):
                        yield self._symbol(node, prefix + target.id, "value",
                                           value if known(value) else {"expression": self.source(node.value) if node.value else None})
            else:
                for part in ("body", "orelse", "finalbody"):
                    if not isinstance(node, (ast.For, ast.While, ast.AsyncFor)):
                        yield from self._collect(getattr(node, part, []), prefix)
                for handler in getattr(node, "handlers", []):
                    yield from self._collect(handler.body, prefix)

    def _symbol(self, node: ast.stmt, name: str, form: str, observed: Any) -> Symbol:
        start, end = self.span(node)
        return Symbol(name, form, start, end, digest_bytes(self.code(node).encode("utf-8")), observed,
                      not any(p.startswith("_") for p in name.split(".")))

    def source(self, node: ast.AST) -> str:
        start, end = self.span(node)
        return " ".join(self.text.text[start:end].split())

    def signature(self, node: ast.AST) -> str:
        if isinstance(node, ast.ClassDef):
            return f"class {node.name}({', '.join(self.source(b) for b in node.bases)})"
        a = node.args
        defaults = [None] * (len(a.posonlyargs + a.args) - len(a.defaults)) + list(a.defaults)
        parts = []
        for index, (arg, default) in enumerate(zip(a.posonlyargs + a.args, defaults)):
            parts.append(arg.arg + (f"={self.source(default)}" if default else ""))
            if a.posonlyargs and index == len(a.posonlyargs) - 1:
                parts.append("/")
        if a.vararg or a.kwonlyargs:
            parts.append("*" + (a.vararg.arg if a.vararg else ""))
        parts += [arg.arg + (f"={self.source(d)}" if d else "") for arg, d in zip(a.kwonlyargs, a.kw_defaults)]
        if a.kwarg:
            parts.append("**" + a.kwarg.arg)
        return f"{node.name}({', '.join(parts)})"

    def find(self, name: str) -> list[Symbol]:
        return [s for s in self.symbols if s.name == name]
