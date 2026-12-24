"""Package boundaries that the design promises. The check reads the import statements."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys
import unittest

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "kazproof"
# Each layer may import itself and everything before it.
ORDER = (("domain",), ("extract",), ("compare",), ("project", "permissions", "sources"), ("storage",), ("evidence",), ("observe", "review"),
         ("assist",), ("execute",), ("report",), ("app",), ("interfaces",))
RANK = {name: rank for rank, names in enumerate(ORDER) for name in names}
READER = "sources/fetch.py"  # reads published sites
MODEL = "assist/remote.py"  # asks a permitted model, over the connection of the reader
CONSOLE = "interfaces/cli.py"  # shows a file that was just written in the browser of the person who asked for it
WINDOW = "interfaces/window/server.py"  # listens on this computer only, for the page of this person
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

    def test_two_modules_open_a_connection(self):
        """Any import of a network module counts, also of a part such as `http.client`. Each of the two is imported in one place, behind the check of the permission. The window listens, and a second start asks the first one at 127.0.0.1."""
        found = [(p.relative_to(PACKAGE).as_posix(), name) for p in PACKAGE.rglob("*.py") for name, _ in imports(p)]
        self.assertEqual({p for p, name in found if name in NETWORK or name.partition(".")[0] in NETWORK if name != "webbrowser"}, {READER, MODEL, WINDOW})
        self.assertEqual({p for p, name in found if name == "webbrowser"}, {CONSOLE})
        self.assertEqual({p for p, name in found if name == "kazproof.sources.fetch"}, {"app/capture.py", MODEL})
        self.assertEqual({p for p, name in found if name == "kazproof.assist.remote"}, {"app/asking.py"})
        self.assertEqual({p for p, name in found if name == "kazproof.interfaces.window.server"}, {CONSOLE})

    def test_reading_local_files_loads_no_network_module(self):
        code = "import sys, kazproof.interfaces.cli, kazproof.app.capture, kazproof.app.asking; print(sorted({'socket', 'ssl', 'http.client', 'kazproof.sources.fetch', 'kazproof.assist.remote'} & sys.modules.keys()))"
        done = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(PACKAGE.parent)!r}); {code}"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.stdout.strip(), "[]", done.stderr)

    def test_every_package_has_a_rank(self):
        known = {p.name for p in PACKAGE.iterdir() if p.is_dir() and p.name != "__pycache__"}
        self.assertEqual(known - set(RANK), set())


if __name__ == "__main__":
    unittest.main()
