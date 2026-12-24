"""Offline contributor workflow tests using disposable repositories."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from tools import work

REGISTER = """# Tasks
## S00 · Intake
| ID | Needs | Deliverable | First move | Acceptance evidence |
| --- | --- | --- | --- | --- |
| S00-01 | - | Read | Inspect data | Inputs preserved |
## S01 · Review
| S01-01 | S00-01 | Verify | Compare | Review passed |
| S01-02 | S00-01 | Report | Export | Counts match |
| S01-03 | S01-01 S01-02 | Exit | Reconcile | Both checked |
"""


@unittest.skipUnless(shutil.which("git"), "needs git")
class WorkTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.log = self.root / "work/events"
        self.log.mkdir(parents=True)
        self.file = self.log / "S00-01.jsonl"
        self.plan = self.root / "work/ROADMAP.md"
        self.plan.write_text(REGISTER, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
                   GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid")
        isolate = patch.dict(os.environ, env, clear=True)
        isolate.start()
        self.addCleanup(isolate.stop)
        self.git("init", "-q", "-b", "main")
        self.commit("initial")

    def git(self, *args):
        return work.git(self.root, *args)

    def commit(self, message):
        self.git("add", "--", "work")
        self.git("commit", "-qm", message)

    def cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            work.main(self.root, list(args))
        return out.getvalue()

    def event(self, action, task="S00-01", actor="A", evidence="fixture reviewed"):
        args = [action, task, "--actor", actor, "--summary", "اختبار", "--evidence", evidence]
        if action != "done":
            args.extend(["--next", "Inspect expected output"])
        return self.cli(*args)

    def test_register_and_dependencies(self):
        self.assertIn("S00-01", self.cli("next"))
        self.assertNotIn("S01-01", self.cli("next"))
        with self.assertRaisesRegex(ValueError, "dependencies"):
            self.event("start", "S01-01")
        self.event("start")
        self.event("done")
        self.assertIn("Also ready  S01-02", self.cli("next"))
        self.event("start", "S01-01")
        self.event("done", "S01-01")
        with self.assertRaises(ValueError):
            self.event("start", "S01-03")
        self.assertIn("S01-01=done", self.cli("status"))

    def test_retry_keeps_both_actors_and_failure(self):
        self.event("start")
        self.event("checkpoint")
        self.event("fail", evidence="exit 1 expected 2 rows")
        self.assertIn("exit 1", self.cli("next"))
        self.commit("failed attempt")
        self.event("resume", actor="B")
        self.event("done", actor="B")
        log = [json.loads(s) for s in self.cli("history", "S00-01").splitlines()]
        self.assertEqual([e["state"] for e in log], ["active", "active", "failed", "active", "done"])
        self.assertEqual(log[2]["actor"], "A")
        self.assertEqual(log[4]["actor"], "B")
        self.assertNotEqual(log[0]["commit"], log[-1]["commit"])
        self.assertIn("اختبار", self.cli("show", "S00-01"))
        self.assertIn("5 events", self.cli("check", "--base", "HEAD", "--refs"))

    def test_owner_and_transfer(self):
        self.event("start")
        with self.assertRaisesRegex(ValueError, "another actor"):
            self.event("done", actor="B")
        self.event("handoff", actor="B", evidence="A approved transfer in review")
        self.event("resume", actor="B")
        self.event("pause", actor="B")
        self.assertIn("[paused]", self.cli("next"))
        self.event("resume", actor="C")
        self.event("block", actor="C")
        self.assertIn("[blocked]", self.cli("next"))
        with self.assertRaises(ValueError):
            self.event("done", actor="C")

    def test_cannot_skip_or_repeat_completion(self):
        with self.assertRaises(ValueError):
            self.event("done")
        self.event("start")
        with self.assertRaises(ValueError):
            self.event("start")
        with self.assertRaises(ValueError):
            self.event("done", evidence="not run")
        self.event("done")
        with self.assertRaises(ValueError):
            self.event("resume")

    def test_tamper_and_truncation(self):
        self.event("start")
        self.commit("claim")
        raw = self.file.read_bytes()
        self.file.write_bytes(raw.replace(b"fixture reviewed", b"rewritten"))
        with self.assertRaisesRegex(ValueError, "rewritten"):
            self.cli("check", "--base", "HEAD")
        self.file.write_bytes(raw.rstrip())
        with self.assertRaisesRegex(ValueError, "truncated"):
            self.cli("check")
        self.file.write_bytes(raw + raw)
        with self.assertRaisesRegex(ValueError, "sequence"):
            self.cli("check")

    def test_missing_reference(self):
        self.event("start")
        row = json.loads(self.file.read_bytes())
        row["commit"] = "1" * 40
        self.file.write_text(json.dumps(row) + "\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.cli("check", "--refs")

    def test_invalid_register(self):
        for invalid in (REGISTER.replace("S01-02", "S01-01"),
                        REGISTER.replace("S01-01 | S00-01", "S01-01 | S01-03"),
                        REGISTER.replace("S01-02 | S00-01", "S01-02 | S09-09")):
            self.plan.write_text(invalid, encoding="utf-8")
            with self.assertRaises(ValueError):
                self.cli("check")

    def test_unknown_task_file_and_broken_link(self):
        foreign = self.log / "S99-99.jsonl"
        foreign.write_bytes(b"{}\n")
        with self.assertRaisesRegex(ValueError, "unknown task"):
            self.cli("check")
        foreign.unlink()
        self.plan.write_text(REGISTER + "[missing](missing.md)\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "missing local"):
            self.cli("check")

    def test_parallel_writer_and_interrupted_replace(self):
        self.event("start")
        before = self.file.read_bytes()
        with work.lock(self.root):
            with self.assertRaisesRegex(ValueError, "locked"):
                self.event("pause")
        with patch.object(work.os, "replace", side_effect=OSError("busy")):
            with self.assertRaises(OSError):
                self.event("pause")
        self.assertEqual(before, self.file.read_bytes())
        self.assertEqual([self.file], list(self.log.iterdir()))

    def test_branch_discovery(self):
        self.git("switch", "-qc", "codex/test")
        self.event("start")
        self.event("pause")
        self.commit("partial work")
        self.git("switch", "-q", "main")
        report = self.cli("branches")
        self.assertIn("codex/test", report)
        self.assertIn("S00-01 paused by A", report)
        self.assertIn("Inspect expected output", report)
        self.assertIn("S00-01 [pending]", self.cli("next"))


if __name__ == "__main__":
    unittest.main()
