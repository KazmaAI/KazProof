"""KazProof reads its own guides and its own program. What the guides say has to fit this version."""
from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import timedelta
import io
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

import commands as reference
from kazproof.app import upcoming
from kazproof.interfaces import agent
from kazproof.interfaces.cli import main, parser
from kazproof.project import load_project
from kazproof.report import board, xlsx
from kazproof.sources import connector
from kazproof.storage import database, store
from kazproof.storage.store import Store

WRONG = """# A page with mistakes

Only the test adds it. Without it, nobody would know whether the audit looks at anything.

## kazproof next

`--limit` defaults to 7.

`--everything` shows the rest.

```sh
kazproof review decide project.toml claim:a --verdict maybe --reason Checked --actor me
```
"""


class AuditTests(unittest.TestCase):
    """One audit answers all questions, because it takes a while."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        shutil.copyfile(ROOT / "kazproof.toml", base / "kazproof.toml")
        shutil.copytree(ROOT / "src/kazproof", base / "src/kazproof", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "docs", base / "docs")
        (base / "docs/WRONG.md").write_text(WRONG, encoding="utf-8", newline="\n")
        cls.config = base / "kazproof.toml"
        cls.run_json("init", 0)
        cls.run_json("snapshot", 0)
        cls.run_json("extract", 0)
        cls.inventory = cls.run_json("inventory", 0)
        cls.audit = cls.run_json("audit", 3)
        with Store.open(load_project(cls.config).state, readonly=True) as kept:
            decisions = [kept.get(d) for f in kept.heads("finding") for d in f.decisions]
            cls.wrong = sorted((kept.get(d.occurrence).path, d.reason) for d in decisions)

    @classmethod
    def run_json(cls, command: str, code: int, *more: str) -> dict:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            found = main([command, *more, str(cls.config), "--json"])
        assert found == code, (command, found, err.getvalue(), out.getvalue()[:2000])
        return json.loads(out.getvalue())["result"]

    def test_only_the_wrong_page_is_wrong(self):
        self.assertEqual([x for x in self.wrong if x[0] != "WRONG.md"], [])
        self.assertEqual(len(self.wrong), 3, self.wrong)
        for said in ("the default of --limit is 3, not 7", "has no option --everything", "maybe"):
            self.assertTrue(any(said in reason for _, reason in self.wrong), (said, self.wrong))

    def test_every_name_stands_in_a_guide(self):
        catalog, = self.inventory["catalogs"]
        self.assertEqual((catalog["name"], catalog["unread"]), ("kazproof", []))
        self.assertGreater(len(self.inventory["names"]), 600)
        self.assertEqual([n["name"] for n in self.inventory["names"] if n["status"] == "undocumented"], [])

    def test_much_is_compared(self):
        self.assertEqual(self.audit["never_read"], [])
        self.assertGreater(self.audit["state"]["verdicts"]["supported"], 900)


class PageTests(unittest.TestCase):
    def test_the_list_of_commands_is_current(self):
        for edition in (reference.ENGLISH, reference.ARABIC):
            with self.subTest(edition.name):
                self.assertEqual(edition.page.read_text(encoding="utf-8"), reference.page(edition), "run python tools/commands.py")

    def test_every_sentence_of_the_list_has_an_arabic_one(self):
        """The table holds what the program says now, each sentence once, with the same options and numbers."""
        told, said = reference.sentences(), reference.ARABIC.sentences
        self.assertGreater(len(told), 400)
        self.assertEqual([x for x in told if x not in said], [], "write them in tools/commands.ar.json")
        self.assertEqual([x for x in said if x not in told], [], "the program no longer says this")
        for english, arabic in said.items():
            with self.subTest(english):
                self.assertRegex(arabic, "[\u0621-\u064a]")
                for pattern in (r"--[a-z][\w-]*", r"\d+"):
                    self.assertEqual(sorted(set(re.findall(pattern, english))), sorted(set(re.findall(pattern, arabic))))

    def test_a_sentence_without_arabic_stops_the_tool(self):
        first, *others = reference.ARABIC.sentences.items()
        with mock.patch.object(reference, "ARABIC", replace(reference.ARABIC, sentences=dict(others))), mock.patch.object(sys, "argv", ["commands.py", "--check"]):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(reference.main(), 1)
        self.assertEqual(out.getvalue(), f"no Arabic in commands.ar.json: {first[0]}\n")

    def test_options_stand_in_code_once(self):
        for text, shown in (("With --a", "With `--a`"), ("`x --a` and --b-c | d", "`x --a` and `--b-c` \\| d"), ("100%% of `--a`", "100% of `--a`")):
            self.assertEqual(reference._cell(text), shown)

    def test_the_list_is_the_same_with_every_python(self):
        """Python 3.11 calls an argument required that may be missing."""
        for nargs, options, told in (("*", {}, "none"), ("?", {}, "none"), ("+", {}, "required"), (None, {}, "required"), ("*", {"default": ["all"]}, "`['all']`")):
            action = argparse.ArgumentParser().add_argument("id", nargs=nargs, **options)
            for says in (action.required, True):
                action.required = says
                with self.subTest(nargs=nargs, says=says):
                    self.assertEqual(reference._default(action), told)

    def test_commands_that_are_easily_confused_name_each_other(self):
        told = {name: (text, {a.dest: a.help for a in command._actions}) for name, text, command in reference.commands(parser())}
        for one, other in (("status", "workspace status"), ("documents", "sources"), ("history", "runs")):
            for name, far in ((one, other), (other, one)):
                self.assertTrue(told[f"kazproof {name}"][0].endswith(f"use kazproof {far}"), name)
        self.assertIn("kazproof documents", told["kazproof sources"][1]["entries"])
        self.assertIn("between its beginning and its end", told["kazproof runs"][1]["id"])
        self.assertIn("records that it wrote", told["kazproof history"][1]["number"])

    def test_every_option_is_described(self):
        for name, text, command in reference.commands(parser()):
            with self.subTest(name):
                self.assertTrue(text)
                self.assertEqual([a.dest for a in command._actions if not a.help or a.help == argparse.SUPPRESS], [])

    def test_the_numbers_are_those_of_the_code(self):
        self.assertEqual(store.LEASE, timedelta(minutes=10))
        for page, sentence in (
                ("FORMATS.md", f"## Workspace state, format {database.VERSION}\n"), ("FORMATS.md", "attempt and a ten-minute lease"),
                ("FORMATS.md", f"A message has at most {agent.LINE:,} bytes and a result {agent.RESULT:,} characters"),
                ("FORMATS.md", f"An answer has at most {connector.LARGEST // 1024**2} MiB"), ("FORMATS.md", f"A cell holds at most {xlsx.CELL:,} characters"),
                ("FORMATS.md", f"At most N pieces, {upcoming.SHOWN} without `--limit` and never more than {upcoming.MOST}. Fewer if the answer would get longer than {upcoming.ROOM:,} characters"),
                ("FORMATS.md", f"has its `text` with at most {upcoming.LONGEST:,} characters"), ("TEAM.md", f"At most {board.MOST} pieces of work")):
            with self.subTest(sentence.strip()):
                self.assertIn(sentence, (ROOT / "docs" / page).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
