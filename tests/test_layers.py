"""Package boundaries that the design promises. The check reads the import statements."""
from __future__ import annotations

import ast
from pathlib import Path
import unittest

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "kazproof"
# Each layer may import itself and everything before it.
ORDER = (("domain",), ("extract",), ("compare",), ("project", "sources"), ("storage",), ("evidence",), ("observe", "review"),
         ("assist",), ("report",), ("app",), ("interfaces",))
RANK = {name: rank for rank, names in enumerate(ORDER) for name in names}
NETWORK = {"socket", "ssl", "http", "urllib.request", "ftplib", "smtplib", "asyncio", "webbrowser", "xmlrpc"}


def imports(path: Path):
    parts = ("kazproof", *path.relative_to(PACKAGE).with_suffix("").parts)
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from ((a.name, node.lineno) for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = list(parts[:-node.level]) if node.level else []
            stem = ".".join([*base, *([node.module] if node.module else [])])
            yield stem, node.lineno
            yield from ((f"{stem}.{a.name}", node.lineno) for a in node.names)


class LayerTests(unittest.TestCase):
    def test_dependencies_point_inward(self):
        wrong = []
        for path in sorted(PACKAGE.rglob("*.py")):
            layer = path.relative_to(PACKAGE).with_suffix("").parts[0]
            if layer not in RANK:
                continue
            for name, line in imports(path):
                parts = name.split(".")
                if parts[0] == "kazproof" and len(parts) > 1 and RANK.get(parts[1], -1) > RANK[layer]:
                    wrong.append(f"{path.relative_to(PACKAGE)}:{line} imports {name}")
        self.assertEqual(wrong, [])

    def test_only_storage_speaks_sql(self):
        wrong = [f"{p.relative_to(PACKAGE)}:{n}" for p in PACKAGE.rglob("*.py") if p.relative_to(PACKAGE).parts[0] != "storage"
                 for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if ".db." in line or "import sqlite3" in line]
        self.assertEqual(wrong, [])

    def test_no_module_opens_a_network_connection(self):
        """Declared exceptions would be listed here, one adapter at a time."""
        wrong = [f"{p.relative_to(PACKAGE)}:{line} {name}" for p in PACKAGE.rglob("*.py") for name, line in imports(p) if name in NETWORK]
        self.assertEqual(wrong, [])

    def test_every_package_has_a_rank(self):
        known = {p.name for p in PACKAGE.iterdir() if p.is_dir() and p.name != "__pycache__"}
        self.assertEqual(known - set(RANK), set())


if __name__ == "__main__":
    unittest.main()
