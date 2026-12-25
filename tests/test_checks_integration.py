"""The examples for services and hooks do what their comments say. The commands run in a shell, not on a service."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import changing
from support import reference
from support.project import GIT, ProjectCase

FOLDER = reference.ROOT.parent / "change-checks" / "integrations"
WORKFLOW = (FOLDER / "github-workflow.yml").read_text(encoding="utf-8")


def shell() -> str | None:
    """The shell that runs hooks. On Windows git brings its own, and another program can have the same name."""
    if os.name != "nt":
        return shutil.which("sh")
    folders = Path(GIT).resolve().parents if GIT else ()
    return next((str(p / "bin" / "sh.exe") for p in folders if (p / "bin" / "sh.exe").is_file()), None)


class TextTests(unittest.TestCase):
    def test_the_workflow_asks_for_no_more_than_it_needs(self):
        code = "\n".join(x for x in WORKFLOW.splitlines() if not x.lstrip().startswith("#"))
        self.assertIn("\non:\n  pull_request:\npermissions:\n  contents: read\n", code)
        self.assertNotRegex(code, r"pull_request_target|workflow_run|secrets\.|: write|continue-on-error|GITHUB_TOKEN|github\.token|python -m kazproof|curl|gh api")
        self.assertIn("persist-credentials: false", code)
        self.assertIn("fetch-depth: 0", code)
        self.assertLess(code.index("pip install"), code.index("actions/checkout"), "nothing of the change is there while programs are installed")

    def test_no_words_of_a_change_reach_the_shell(self):
        scripts = re.findall(r"(?m)^ +run: (?:\|\n((?: {10}.*\n)+)|(.*)$)", WORKFLOW)
        self.assertEqual(len(scripts), 2)
        for block, line in scripts:
            self.assertNotIn("${{", block + line)
        self.assertNotRegex(WORKFLOW, r"head\.ref|\.title|\.body|github\.head_ref")

    def test_this_repository_does_not_use_it(self):
        folder = ROOT / ".github" / "workflows"
        self.assertEqual([p.name for p in folder.glob("*")] if folder.exists() else [], [])


@unittest.skipUnless(GIT and shell(), "needs git and its shell")
class JobCase(ProjectCase):
    """A repository with a branch, and the job of the workflow."""

    def setUp(self):
        super().setUp()
        self.repo = reference.copy(self.base / "repo", "change-checks")
        self.git("repo", "init", "-q", "-b", "main")
        self.commit("repo", "base")
        self.git("repo", "remote", "add", "origin", str(self.repo))
        self.git("repo", "update-ref", "refs/remotes/origin/main", "main")
        self.git("repo", "checkout", "-q", "-b", "feature")
        programs = self.base / "programs"
        programs.mkdir()
        # The console program as an installation would provide it
        start = programs / "kazproof"
        start.write_text(f'#!/bin/sh\nPYTHONPATH="{(ROOT / "src").as_posix()}" exec "{Path(sys.executable).as_posix()}" -B -m kazproof "$@"\n', encoding="utf-8", newline="\n")
        start.chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {
            "PATH": f"{programs}{os.pathsep}{os.environ['PATH']}", "PYTHONUTF8": "1", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_AUTHOR_NAME": "Fictional", "GIT_AUTHOR_EMAIL": "writer@example.invalid", "GIT_COMMITTER_NAME": "Fictional", "GIT_COMMITTER_EMAIL": "writer@example.invalid"}

    def edit(self, name: str, old: str, new: str) -> None:
        path = self.repo / name
        text = path.read_text(encoding="utf-8")
        self.assertEqual(text.count(old), 1)
        path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")

    def job(self, base: str = "origin/main") -> tuple[int, str]:
        """The last step of the workflow, with what the service sets."""
        script = textwrap.dedent(re.search(r"(?m)^ +run: \|\n((?: {10}.*\n)+)", WORKFLOW)[1])
        summary = self.base / "summary.md"
        summary.write_text("", encoding="utf-8")
        env = {**self.env, "BASE": base, "HEAD": self.git("repo", "rev-parse", "HEAD"), "FOLDER": (self.base / "result").as_posix(), "GITHUB_STEP_SUMMARY": summary.as_posix()}
        done = subprocess.run([shell(), "-e", "-c", script], cwd=self.repo, env=env, capture_output=True, text=True, encoding="utf-8")
        self.said = done.stdout + done.stderr
        return done.returncode, summary.read_text(encoding="utf-8")


class RunningTests(JobCase):
    def test_the_job(self):
        self.edit("product/limits.toml", "# Limits of", "# All limits of")
        self.commit("repo")
        code, summary = self.job()
        self.assertEqual(code, 0, self.said)
        self.assertIn("adds no problem", summary)
        self.edit("product/limits.toml", "kept = 30", "kept = 50")
        self.commit("repo")
        code, summary = self.job()
        self.assertEqual(code, 0, self.said)
        self.assertTrue(summary.startswith(changing.marker("change-checks")))
        self.assertIn("**New problems:** 2", summary)

    def limits(self, table: str) -> None:
        """They count as soon as they stand on the branch that the change is made for."""
        with (self.repo / "project.toml").open("a", encoding="utf-8", newline="\n") as file:
            file.write(f"\n[gate]\n{table}\n")
        self.git("repo", "commit", "-q", "-a", "--no-verify", "-m", "limits")
        self.git("repo", "update-ref", "refs/remotes/origin/main", "HEAD")

    def test_the_job_with_limits(self):
        for table, expected, words in (("new = { Medium = 1 }", 1, "Above the limits: Medium 2 (at most 1)"), ("enabled = false\nnew = { Medium = 1 }", 0, "Switched off"), ("new = { Medium = 2 }", 0, "Within the limits")):
            with self.subTest(table):
                self.git("repo", "checkout", "-q", "-B", "feature", "main")
                self.limits(table)
                self.edit("product/limits.toml", "kept = 30", "kept = 50")
                self.commit("repo")
                code, summary = self.job()
                self.assertEqual(code, expected, self.said)
                self.assertIn(words, summary)
                self.assertIn("**New problems:** 2", summary)

    def test_a_check_that_did_not_work_is_no_success(self):
        code, summary = self.job("origin/gone")
        self.assertEqual((code, summary), (3, ""), self.said)
        shutil.rmtree(self.repo / "product")
        self.commit("repo")
        code, summary = self.job()
        self.assertEqual(code, 3, self.said)
        self.assertIn("This check is incomplete", summary)
        (self.base / "programs" / "kazproof").write_text("#!/bin/sh\nexit 4\n", encoding="utf-8", newline="\n")
        self.assertEqual(self.job()[0], 4)

    def test_programs_that_the_change_brings_do_not_run(self):
        for name in ("kazproof/__init__.py", "kazproof/__main__.py", "json.py", "git.bat", "git"):
            path = self.repo / name
            path.parent.mkdir(exist_ok=True)
            path.write_text("raise SystemExit('of the change')\n", encoding="utf-8")
        self.commit("repo")
        # An installed console program starts from its own folder and not from the present one. Another KazProof can be installed on this computer, so this tree comes first.
        start = self.base / "programs" / "start.py"
        start.write_text(f"import sys\nsys.path.insert(1, {str(ROOT / 'src')!r})\nfrom kazproof.interfaces.cli import main\nsys.exit(main())\n", encoding="utf-8")
        (self.base / "programs" / "kazproof").write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" -B "{start.as_posix()}" "$@"\n', encoding="utf-8", newline="\n")
        code, summary = self.job()
        self.assertEqual(code, 0, self.said)
        self.assertIn("adds no problem", summary)

    def test_the_hook(self):
        hooks = self.repo / ".git" / "hooks"
        hooks.mkdir(exist_ok=True)
        shutil.copyfile(FOLDER / "pre-commit", hooks / "pre-commit")
        (hooks / "pre-commit").chmod(0o755)

        def commit(*args: str) -> tuple[int, str]:
            done = subprocess.run([GIT, "-c", "core.autocrlf=false", "commit", "-m", "change", *args], cwd=self.repo, env=self.env, capture_output=True, text=True, encoding="utf-8")
            return done.returncode, done.stdout + done.stderr

        self.edit("product/limits.toml", "kept = 30", "kept = 50")
        self.edit("guide/en/limits.md", "# Limits of", "# All limits of")
        code, said = commit("guide/en/limits.md")  # only this file, although the other one is changed as well
        self.assertEqual(code, 0, said)
        self.assertIn("New problems: 0", said)
        code, said = commit("-a")  # Nothing was staged before.
        self.assertEqual(code, 0, said)
        self.assertIn("New problems: 2", said)
        self.assertEqual(self.git("repo", "status", "--porcelain"), "")
        self.limits("new = { Medium = 1 }")
        self.edit("product/limits.toml", "days = 7", "days = 9")
        code, said = commit("-a")
        self.assertNotEqual(code, 0, said)
        self.assertIn("Gate: failed\n  Medium 2 (at most 1, too many)", said)
        self.git("repo", "reset", "-q", "--hard")
        shutil.rmtree(self.repo / "product")
        code, said = commit("-a")
        self.assertNotEqual(code, 0, said)
        self.assertIn("Incomplete: product", said)
        self.assertEqual(commit("-a", "--no-verify")[0], 0)


if __name__ == "__main__":
    unittest.main()
