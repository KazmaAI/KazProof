"""Exercise the portable CLI without running a shell or touching real datasets."""
from __future__ import annotations

from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "retention"
EN = "guide.md#2e5bb8321b5fc23e"
AR = "guide.ar.md#f0630f55d9ef377b"
sys.path.insert(0, str(ROOT / "src"))

from kazproof.interfaces import cli


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        self.data = self.cwd / "test workspace"

    def run_cli(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "kazproof", *map(str, args)],
            cwd=self.cwd, capture_output=True, text=True, encoding="utf-8",
            env=dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1"),
            timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if code == 2:
            self.assertFalse(result.stdout)
            self.assertTrue(result.stderr)
        return result

    def test_doctor_outside_project(self):
        self.data.mkdir()
        config = self.data / "project.toml"
        shutil.copyfile(ROOT / "examples/project.toml", config)
        result = json.loads(self.run_cli("doctor", config, "--json").stdout)
        self.assertEqual(result["languages"], ["en", "ar"])
        self.assertFalse(any(result["access"].values()))
        self.assertEqual(result["rules"][0]["authority"], ["policy"])
        self.assertNotIn(str(self.cwd), str(result))
        self.assertEqual(list(self.data.iterdir()), [config])
        config.write_text("schema = 1\nsecret = 'hidden'", encoding="utf8")
        error = self.run_cli("doctor", config, code=2).stderr
        self.assertIn("secret", error)
        self.assertNotIn("hidden", error)

    def test_entry_points(self):
        self.assertIn("impact", self.run_cli("--help").stdout)
        self.assertRegex(self.run_cli("--version").stdout, r"^kazproof \d+\.\d+\.\d+")
        self.run_cli("unknown-action", code=2)
        self.run_cli(code=2)
        self.assertFalse(list(self.cwd.iterdir()))

    def test_verify_gate_find_focus_are_read_only(self):
        shutil.copytree(DEMO, self.data)

        def snapshot():
            return {p: p.read_bytes() for p in self.cwd.rglob("*") if p.is_file()}

        before = snapshot()
        summary = json.loads(self.run_cli("verify", self.data, "--json").stdout)
        self.assertEqual(summary["claims"], 5)
        self.assertEqual(summary["withdrawn"], 1)
        self.assertEqual(summary["open_findings"], 2)
        self.assertEqual(summary["checked"], 2)
        self.assertEqual(summary["partial"], 1)
        self.assertEqual(summary["manifest"], "matched")
        self.assertEqual(len(summary["groups"]), 1)
        self.assertIn("PROVISIONAL", self.run_cli("gate", self.data, code=1).stdout)
        self.assertIn(AR, self.run_cli("find", self.data, "الاحتفاظ").stdout)
        self.assertIn(EN, self.run_cli("find", self.data, " RETENTION  IS ").stdout)
        packet = json.loads(self.run_cli("focus", self.data, "--json").stdout)
        self.assertEqual(packet["page"]["doc"], "archive.md")
        self.assertEqual(len(packet["claims"]), 1)
        self.assertIn(AR, self.run_cli("focus", self.data, "guide.ar.md").stdout)
        self.run_cli("focus", self.data, "absent", code=2)
        self.assertEqual(snapshot(), before)

    def test_impact_orders_evidence_before_related(self):
        args = ("impact", DEMO, "--lines", "settings.toml:2,1", "--related-limit", "0")
        report = json.loads(self.run_cli(*args, "--json").stdout)
        self.assertEqual(report["citation"], [EN])
        self.assertEqual(report["direct"], [AR])
        self.assertEqual(len(report["related"]), 3)
        brief = self.run_cli(*args).stdout
        self.assertIn(EN, brief)
        self.assertIn(AR, brief)
        self.assertNotIn("archive.md#", brief)
        self.run_cli("impact", DEMO, "--lines", "file:-1,2", code=2)
        self.run_cli("impact", DEMO, code=2)
        self.assertIn("new.txt", self.run_cli("impact", DEMO, "--change", "new.txt").stdout)

    def test_tamper_and_malformed_data_fail_closed(self):
        shutil.copytree(DEMO, self.data)
        ledger = self.data / "claims.jsonl"
        raw = ledger.read_bytes()
        ledger.write_bytes(raw + b"\n")
        self.assertIn("digest", self.run_cli("verify", self.data, code=2).stderr)
        (self.data / "manifest.json").unlink()
        ledger.write_bytes(raw + raw)
        self.assertIn("duplicate", self.run_cli("verify", self.data, code=2).stderr)
        ledger.write_text("[]\n", encoding="utf-8")
        self.run_cli("impact", self.data, "--change", "settings.toml", code=2)
        ledger.write_bytes(b"\xff")
        self.run_cli("verify", self.data, code=2)

    def test_names_can_stand_after_an_option(self):
        """Python 3.11 returns them as unknown arguments, and newer versions do not."""
        root = cli.parser()

        def names(*argv):
            return cli.parse(root, list(argv))
        self.assertEqual(names("assist", "run", "p.toml", "--purpose", "judge", "a", "b").id, ["a", "b"])
        self.assertEqual(names("compare", "a.md", "--json", "b.md").right, Path("b.md"))
        self.assertEqual(names("baseline", "verify", "p.toml", "--json", "approved").id, "approved")
        self.assertEqual(names("reference", "p.toml", "--edited").names, [])
        for wrong in (("baseline", "verify", "p.toml", "--json", "one", "two"), ("verify", "folder", "--json", "other"), ("assist", "run", "p.toml", "--json", "a", "--unknown"), ("assist", "run", "p.toml", "a", "--json", "b"),
                      ("trial", "lock", "c.toml", "--output", "x", "--labels", "y", "z")):
            with self.subTest(wrong), redirect_stderr(io.StringIO()) as told, self.assertRaises(SystemExit) as caught:
                names(*wrong)
            self.assertEqual(caught.exception.code, 2)
            self.assertIn("unrecognized arguments", told.getvalue())
        self.assertEqual(names("history", "p.toml", "--json", "3").number, 3)
        with redirect_stderr(io.StringIO()) as told, self.assertRaises(SystemExit) as caught:
            names("history", "p.toml", "--json", "3.5")
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("invalid int value: '3.5'", told.getvalue())

    def test_page_comparison_is_advisory(self):
        result = self.run_cli("compare", DEMO / "guide.md", DEMO / "guide.ar.md", "--json")
        report = json.loads(result.stdout)
        self.assertEqual(report["left_only"], {})
        self.assertEqual(report["right_only"], {})
        self.assertTrue(report["edits"])
        self.assertNotIn("verdict", report)


if __name__ == "__main__":
    unittest.main()
