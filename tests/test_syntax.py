"""The oldest supported Python has to read every file. Newer versions accept more inside f-strings, so running the tests there proves nothing."""
from __future__ import annotations

import ast
import io
from pathlib import Path
import re
import sys
import token
import tokenize
import unittest

ROOT = Path(__file__).resolve().parents[1]
OLDEST = (3, 11)


def newer_strings(source: str) -> list[int]:
    """Lines with an f-string that has its own quotes, a backslash or a comment anywhere in an expression, also inside of another string."""
    found, outer = [], []
    for item in tokenize.generate_tokens(io.StringIO(source).readline):
        name = token.tok_name[item.type]
        if name == "FSTRING_START":
            quote = item.string.lstrip("rRfFbBuU")
            if any(q in quote for q in outer):
                found.append(item.start[0])
            outer.append(quote)
        elif name == "FSTRING_END":
            outer.pop()
        elif outer and name in ("STRING", "COMMENT"):
            if name == "COMMENT" or "\\" in item.string or any(q in item.string for q in outer):
                found.append(item.start[0])
        elif name == "FSTRING_MIDDLE" and len(outer) > 1 and ("\\" in item.string or any(q in item.string for q in outer[:-1])):
            found.append(item.start[0])
        elif outer and name in ("NL", "NEWLINE") and len(outer[-1]) == 1:
            found.append(item.start[0])
    return found


def unused(tree: ast.Module) -> list[str]:
    """Names that a module imports and never mentions. A quoted annotation and `__all__` mention them, any other text does not."""
    names = {(a.asname or a.name).split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) and getattr(n, "module", "") != "__future__" for a in n.names}
    told = [a for n in ast.walk(tree) for a in (getattr(n, "annotation", None), getattr(n, "returns", None)) if isinstance(a, ast.AST)]
    told += [n.value for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in n.targets)]
    quoted = {w for a in told for n in ast.walk(a) if isinstance(n, ast.Constant) and isinstance(n.value, str) for w in re.findall(r"\w+", n.value)}
    return sorted(names - {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} - quoted)


def starts(source: str) -> bool:
    """Whether a test file runs its tests when somebody starts it by its path, after everything in it is defined."""
    last = ast.parse(source).body[-1:]
    return bool(last) and ast.unparse(last[0]).startswith("if __name__ == '__main__':\n") and "unittest.main()" in ast.unparse(last[0])


class SyntaxTests(unittest.TestCase):
    def test_every_test_file_runs_by_its_path(self):
        self.assertEqual([p.name for p in sorted((ROOT / "tests").glob("test_*.py")) if not starts(p.read_text(encoding="utf-8"))], [])
        self.assertTrue(starts("import unittest\nif __name__ == \"__main__\":\n    unittest.main()\n"))
        for wrong in ("", "import unittest\n", "if __name__ == '__main__':\n    pass\n", "if __name__ == '__main__':\n    unittest.main()\nclass Later: pass\n"):
            self.assertFalse(starts(wrong), wrong)

    def test_every_import_is_used(self):
        wrong = [f"{p.relative_to(ROOT).as_posix()} {x}" for folder in ("src", "tools", "tests") for p in sorted((ROOT / folder).rglob("*.py")) if p.name != "__init__.py" for x in unused(ast.parse(p.read_text(encoding="utf-8")))]
        self.assertEqual(wrong, [])
        self.assertEqual(unused(ast.parse("from x import a, b, c, d\n__all__ = ['d']\ndef f(y: 'a') -> 'list[b]':\n    'Here c is a word.'")), ["c"])
        self.assertEqual(unused(ast.parse("import a, b.c\nfrom d import e as f\nb.c(1)")), ["a", "f"])

    def test_every_file_reads_with_the_oldest_python(self):
        wrong = []
        for path in sorted(p for folder in ("src", "tools", "tests") for p in (ROOT / folder).rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            ast.parse(source, str(path), feature_version=OLDEST)
            if hasattr(token, "FSTRING_START"):
                wrong += [f"{path.relative_to(ROOT).as_posix()}:{line}" for line in newer_strings(source)]
        self.assertEqual(wrong, [])

    @unittest.skipUnless(sys.version_info >= (3, 12), "older versions refuse these strings themselves")
    def test_newer_strings_are_found(self):
        for text in ("f'{a[\"x\"]}'", "f\"{a['x']}\"", "f'''{a['x']}'''", "f\"{f'{a}'}\"", "f'\\n{a}'", "f\"\"\"{a['\"']}\"\"\"", "f\"{f'a{b}c'}\\n\""):
            self.assertEqual(newer_strings(text + "\n"), [], text)
        for text in ("f'{a['x']}'", "f\"{'\\n'.join(a)}\"", "f\"{f\"{a}\"}\"", "f'{a\n}'", "f\"{a.get(b, '[\"x\"]')}\"", "f\"{f'a\"{b}'}\"", "f\"{f'a\\n{b}'}\""):
            self.assertEqual(newer_strings(text + "\n"), [1], text)


if __name__ == "__main__":
    unittest.main()
