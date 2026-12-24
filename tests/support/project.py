"""Build small temporary projects and call the CLI in this process."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from kazproof.interfaces.cli import main
from kazproof.storage import blobs, database

GIT = shutil.which("git")
CONFIG = """schema = 1
project = "sample-help"
languages = ["en", "ar"]
as_of = "2027-07-02T00:00:00Z"
{sources}
{rules}
"""


def source_toml(name: str, kind: str = "files", root: str | None = None, role: str = "publication", extra: str = "") -> str:
    return f'\n[[sources]]\nid = "{name}"\nkind = "{kind}"\nroot = "{root or name}"\nrole = "{role}"\n{extra}\n'


def rule_toml(name: str, question: str, within: str, authority: list[str], targets: list[str], approval: bool = False) -> str:
    return (f'\n[[rules]]\nid = "{name}"\nquestion = "{question}"\nwithin = "{within}"\nauthority = {json.dumps(authority)}\n'
            f'targets = {json.dumps(targets)}\nrequire_approval = {str(approval).lower()}\n')


class ProjectCase(unittest.TestCase):
    """Skips disk flushes, which only matter after a power loss. Storage tests keep them."""

    def setUp(self):
        for target in (patch.object(database, "SYNCHRONOUS", "OFF"), patch.object(blobs.os, "fsync", lambda handle: None)):
            target.start()
            self.addCleanup(target.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.config = self.base / "project.toml"

    def write(self, name: str, content: str | bytes) -> Path:
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
        return path

    def configure(self, *sources: str, rules: str = "") -> None:
        self.write("project.toml", CONFIG.format(sources="".join(sources), rules=rules))

    def cli(self, *args, code: int | tuple[int, ...] | None = 0) -> str:
        """`None` takes every answer of a command that did its work. A refusal or a failure is never one."""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                result = main([str(a) for a in args])
            except SystemExit as stop:
                result = stop.code
        self.stderr = err.getvalue()
        self.assertIn(result, (0, 1, 3) if code is None else code if isinstance(code, tuple) else (code,), f"{args}\n{out.getvalue()}\n{self.stderr}")
        if code is None and "--json" in args and not out.getvalue():  # Work that stopped early ends with 3 as well, and it has no result.
            self.fail(f"no result, exit code {result}: {args}\n{self.stderr}")
        return out.getvalue()

    def run_json(self, *args, code: int = 0) -> dict:
        return json.loads(self.cli(*args, "--json", code=code))

    def result(self, *args, code: int = 0) -> dict:
        return self.run_json(*args, code=code)["result"]

    def git(self, root: str, *args: str) -> str:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_DATE="2027-01-01T00:00:00Z",
                   GIT_COMMITTER_DATE="2027-01-01T00:00:00Z", GIT_AUTHOR_NAME="Fictional", GIT_AUTHOR_EMAIL="writer@example.invalid",
                   GIT_COMMITTER_NAME="Fictional", GIT_COMMITTER_EMAIL="writer@example.invalid")
        done = subprocess.run([GIT, "-c", "core.autocrlf=false", "-c", "core.fileMode=false", "-c", "init.defaultBranch=main", *args],
                              cwd=self.base / root, env=env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, root: str, message: str = "change") -> str:
        if not (self.base / root / ".git").exists():
            self.git(root, "init", "-q")
        self.git(root, "add", "-A")
        self.git(root, "commit", "-q", "--allow-empty", "-m", message)
        return self.git(root, "rev-parse", "HEAD")
