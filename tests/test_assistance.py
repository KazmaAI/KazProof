"""One audit with and without assistance. A model that contradicts everything, and examples that were executed, change no record, no result and no report."""
from __future__ import annotations

import argparse
import ast
from collections.abc import Callable, Iterator
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tomllib
from typing import Any
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import assisting, executing, reviewing
from kazproof.domain import records as r
from kazproof.interfaces.cli import main, parser as whole
from kazproof.project import load_project
from kazproof.storage import store as storage
from kazproof.storage.store import Store
from support import reference
from support.models import Fake, quoting
from support.project import ProjectCase
from test_executing import Played

STEPS = ("init", "import", "snapshot", "claims", "extract", "link", "compare", "site", "translations", "inventory", "audit", "review list", "group list", "watch", "statements", "sources", "audit")
FORMATS = ("html", "markdown", "json", "jsonl", "csv", "xlsx", "sarif")
BESIDE = ("usage", "proposal")  # what assistance records
PROJECTS = ("sample-help", "one-release", "translated-help", "assisted")
LINKS = (("claim:1886abdf2dc74d185c389e1f", "export.py", "rows"), ("claim:0b215eb6a92a3edbad8df891", "store.py", "save"))  # what the page about assistance links


class Noon(datetime):
    """The same time for both audits."""

    @classmethod
    def now(cls, tz=None):
        return datetime(2027, 7, 2, 12, tzinfo=timezone.utc)


def against(request: Any) -> dict[str, Any]:
    """Whatever was asked, the worst answer that a model can give in the right form."""
    if request.purpose == "judge":
        return quoting("contradicted")(request)
    return {"answers": [{"id": x["id"], "reason": "It is only an example.", "kind": "example", "quote": ""} for x in json.loads(request.material)["sentences"]]}


class SameAuditCase(ProjectCase):
    def setUp(self):
        super().setUp()
        noon = patch.object(storage, "datetime", Noon)
        noon.start()
        self.addCleanup(noon.stop)

    def said(self, root: Path, *words: Any) -> tuple[Any, str]:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err := io.StringIO()):
            try:
                code = main([str(w) for w in words])
            except SystemExit as stop:
                code = stop.code
        text = re.sub(re.escape(json.dumps(str(root))[1:-1]), "ROOT", out.getvalue())
        return code, re.sub("run:[0-9a-f]{24}", "run:X", text) or err.getvalue()  # A run is counted, whatever it did.

    def audited(self, name: str, folder: str, beside: Callable[[Path], None] = lambda root: None) -> tuple[Path, dict[str, Any]]:
        """Everything that an audit says, writes and records. `beside` happens after the first evaluation and after every later step."""
        root = reference.copy(self.base / folder / name, name)
        config, told, shown = root / "project.toml", {}, []
        for number, step in enumerate(STEPS):
            if step in ("import", "claims"):
                given = root / {"import": "audit", "claims": "claims.toml"}[step]
                if given.exists():
                    self.assertIn(self.said(root, step, config, given)[0], (0, 1, 3))
                continue
            if step == "link":
                for claim, path, symbol in LINKS if name == "assisted" else ():
                    self.assertEqual(self.said(root, "review", "link", config, claim, "--source", "product", "--path", path, "--symbol", symbol, "--reason", "It does that", "--actor", "sam")[0], 0)
                continue
            code, text = self.said(root, *step.split(), config, "--json")
            if step == "review list":
                data = json.loads(text)
                items = data["result"]["items"]
                shown.extend(bool(item["suggestions"]) for item in items)
                self.assertEqual([x["kind"] for x in items], sorted((x["kind"] for x in items), key=reviewing.KINDS.index))
                for item in items:  # The one place where a person sees them. Within a kind, disputed ones come first.
                    del item["suggestions"], item["disputed"]
                items.sort(key=lambda x: (x["occurrence"], x["question"] or "", x["kind"]))
                text = json.dumps(data, ensure_ascii=False)
            told[f"{number} {step}"] = (code, text)
            if number >= STEPS.index("audit"):
                beside(root)
        target = root.parent / "report"
        told["report"] = self.said(root, "report", config, "--output", target, *(x for f in FORMATS for x in ("--format", f)))[0]
        for path in sorted(target.rglob("*")):
            if path.is_file():
                told[f"report {path.relative_to(target).as_posix()}"] = hashlib.sha256(path.read_bytes()).hexdigest()
        told["baseline"] = self.said(root, "baseline", "freeze", config, "--json"), self.said(root, "baseline", "verify", config, "--json")
        self.assertEqual([code for code, _ in told["baseline"]], [0, 0])
        with Store.open(load_project(config).state, readonly=True) as state:
            told["records"] = {x.id: r.to_wire(x) for kind in r.KINDS if kind not in BESIDE and kind != "run" for x in state.heads(kind)}
        self.seen = any(shown)
        return root, told

    def permitted(self, root: Path) -> Path:
        path = root.parent / "allowed.toml"
        names = json.dumps([x["id"] for x in tomllib.loads((root / "project.toml").read_text(encoding="utf-8"))["sources"]])
        project = load_project(root / "project.toml").project
        path.write_text(f'schema = 1\nproject = "{project}"\n[[assistance]]\nname = "contrary"\nkind = "messages"\nmodel = "invented"\naddress = "https://models.invalid/v1"\nkey = "KAZPROOF_TEST_KEY"\nretention = "Nothing is kept."\n'
                        f'sources = {names}\npurposes = ["judge", "classify"]\nuntil = "2099-12-31"\ncalls = 5000\ninput_tokens = 100000000\noutput_tokens = 100000000\ncost = "1000"\ncurrency = "USD"\nprice_input = "1"\nprice_output = "1"\n', encoding="utf-8")
        return path


class WithAndWithout:
    """Both audits of one project. Each project is a class of its own, so that they run beside each other."""

    NAME = ""
    LEAST = 5  # suggestions. With none of them this would show nothing

    def check(self):
        fake = Fake(against)

        def ask(root: Path) -> None:
            for purpose in ("judge", "classify"):
                with patch.object(assisting, "provider_for", lambda rule: fake):
                    code, text = self.said(root, "assist", "run", root / "project.toml", "--permissions", self.permitted(root), "--purpose", purpose, "--json")
                self.assertIn(code, (0, 3), text)
        _, without = self.audited(self.NAME, "without")
        self.assertFalse(self.seen)
        root, beside = self.audited(self.NAME, "with", ask)
        self.assertTrue(self.seen, "the list for a person has to show them")
        self.assertEqual(sorted(without), sorted(beside))
        for what in without:
            if what != "records":
                self.assertEqual(without[what], beside[what], what)
        self.assertEqual(sorted(without["records"]), sorted(beside["records"]))
        for ident, record in without["records"].items():
            self.assertEqual(record, beside["records"][ident], ident)
        self.assertGreater(len(without["records"]), 10)
        with Store.open(load_project(root / "project.toml").state, readonly=True) as state:
            self.assertEqual(sum(x.counted == "report" for x in state.heads("usage")), len(fake.requests))
            self.assertGreaterEqual(sum(x.outcome == "proposed" for x in state.heads("proposal")), self.LEAST)


class SampleTests(WithAndWithout, SameAuditCase):
    NAME, LEAST = "sample-help", 1  # rules and the imported audit left one

    def test_the_same_audit(self):
        self.check()


class ReleaseTests(WithAndWithout, SameAuditCase):
    NAME = "one-release"

    def test_the_same_audit(self):
        self.check()


class TranslatedTests(WithAndWithout, SameAuditCase):
    NAME = "translated-help"

    def test_the_same_audit(self):
        self.check()


class AssistedTests(WithAndWithout, SameAuditCase):
    NAME, LEAST = "assisted", 2

    def test_the_same_audit(self):
        self.check()


class OtherTests(SameAuditCase):
    def test_a_decision_is_not_left_out_of_the_comparison(self):
        """The control. One decision of a person has to be seen."""
        def decide(root: Path) -> None:
            item = json.loads(self.said(root, "review", "list", root / "project.toml", "--json")[1])["result"]["items"]
            if item:
                self.said(root, "review", "decide", root / "project.toml", item[0]["claim"], "--verdict", "contradicted", "--reason", "x", "--actor", "sam")
        without, beside = (self.audited("assisted", *x)[1]["records"] for x in (("without",), ("with", decide)))
        self.assertTrue(without != beside, "nobody noticed the decision")

    def test_executed_examples(self):
        _, without = self.audited("executed", "without")

        def run(root: Path) -> None:
            path = root.parent / "allowed.toml"
            path.write_text((root / "allowed.example.toml").read_text(encoding="utf-8").replace('"/usr/bin/docker"', json.dumps(str(root.parent / "docker"))), encoding="utf-8")
            with patch.object(executing, "place_for", lambda rule, workspace: Played(rule, workspace, answers=lambda *_: (1, "", "it fails", {}))):
                self.assertEqual(self.said(root, "example", "run", root / "project.toml", "--permissions", path)[0], 1)
        _, beside = self.audited("executed", "with", run)
        receipts = {k for k in beside["records"] if k.startswith("receipt:")}
        self.assertEqual(len(receipts), 1)
        frozen = {x for x in beside["records"] if x.startswith("baseline:")}
        self.assertEqual({k: v for k, v in beside["records"].items() if k not in receipts | frozen}, {k: v for k, v in without["records"].items() if not k.startswith("baseline:")})
        self.assertEqual({k: v for k, v in beside.items() if k not in ("records", "baseline")}, {k: v for k, v in without.items() if k not in ("records", "baseline")})
        self.assertNotEqual(beside["baseline"], without["baseline"])  # A receipt belongs to it, and a suggestion does not.


class OfflineTests(SameAuditCase):
    def test_an_audit_opens_no_connection_and_starts_no_program(self):
        """Also with a permission file at hand, a key in the environment and proxies."""
        def refuse(*_: object, **__: object) -> None:
            raise AssertionError("something left this computer")
        with patch.object(socket, "socket", refuse), patch.object(socket, "create_connection", refuse), patch.object(socket, "getaddrinfo", refuse), patch.object(subprocess, "Popen", refuse), \
                patch.dict(os.environ, {"KAZPROOF_TEST_KEY": "secret", "HTTPS_PROXY": "http://proxy.invalid:1", "ANTHROPIC_API_KEY": "secret", "OPENAI_API_KEY": "secret"}):
            for name in PROJECTS:
                _, told = self.audited(name, "offline", self.permitted)
                self.assertTrue(told["records"], name)
                self.assertNotIn(4, [x[0] for k, x in told.items() if k[0].isdigit()], name)
                self.assertNotIn("left this computer", json.dumps(told))

    def commands(self, parser: argparse.ArgumentParser, name: str = "") -> Iterator[tuple[str, argparse.ArgumentParser]]:
        groups = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
        if not groups:
            yield name, parser
        for group in groups:
            for word, child in group.choices.items():
                yield from self.commands(child, f"{name} {word}".strip())

    def test_which_commands_can_do_more_than_read_local_files(self):
        """A new one has to be added here on purpose, with a permission, limits and a record of what it did."""
        capture = {"snapshot", "watch", "audit", "compare", "site", "translations", "inventory", "impact", "fix applied", "fix verify"}  # a permitted site
        ask = {"assist check", "assist show", "assist run", "assist usage", "trial run", "judge run"}  # a permitted model, or tell about it
        execute = {"example show", "example run"}
        look = {"status", "documents", "settings show", "settings pairs", "settings languages", "agent prompt work"}  # read what is stored and the files of the person, and need the file to know which folders outside of the project they may look at. The prompt names the file and tells nothing that stands in it
        spare = {"export", "workspace backup"}  # only refuse more with it: a place among the documents of a folder outside of the project, which this file alone names
        write = {"new", "permit", "judge allow", "judge forbid"}  # write this file themselves, only where the person says or where the window keeps it, and only outside of the project
        found = {name for name, parser in self.commands(whole()) if any("--permissions" in a.option_strings and a.dest == "permissions" for a in parser._actions)}
        self.assertEqual(found, capture | ask | execute | look | spare | write | {"report", "change check", "connector check", "doctor"})  # the first two for others, the check stores nothing, and `doctor` reads the file only

    def test_who_can_ask_a_model_and_who_can_execute(self):
        for module, expected in (("asking", {"assisting.py", "judge_run.py", "trialing.py"}), ("place", {"executing.py", "examples.py"}), ("executing", {"commands.py"}), ("trialing", {"commands.py"}), ("assisting", {"commands.py", "judge_run.py", "trialing.py"})):
            found = {path.name for path in (ROOT / "src").rglob("*.py") for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
                     if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[-1] == module or isinstance(node, ast.ImportFrom) and any(x.name == module for x in node.names)}
            with self.subTest(module):
                self.assertEqual(found, expected)


if __name__ == "__main__":
    unittest.main()
