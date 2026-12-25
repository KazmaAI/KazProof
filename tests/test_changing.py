"""A proposed change is data. Real repositories, with changes that try to decide how they are judged."""
from __future__ import annotations

from contextlib import chdir
from dataclasses import replace
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import changing
from kazproof.domain.wire import digest_bytes
from kazproof.report import change as note
from kazproof.storage import leftover
from support.project import GIT, ProjectCase

PROJECT = """schema = 1
project = "sample-help"
languages = ["en", "ar"]
as_of = "2027-07-02T00:00:00Z"

[[sources]]
id = "product"
kind = "files"
root = "product"
role = "behavior"

[[sources]]
id = "guide"
kind = "files"
root = "guide"
role = "publication"

[sources.locales]
en = ["en/**"]
ar = ["ar/**"]

[change]
claims = ["claims.toml"]
extract = []
comment = true
"""
CLAIMS = """schema = 1

[[selectors]]
id = "files"
source = "product"
path = "limits.toml"
key = "files"

[[selectors]]
id = "days"
source = "product"
path = "limits.toml"
key = "days"
"""
LIMITS = "files = 30\ndays = 7\n"
ENGLISH = "# Limits\n\nYou can keep 30 files.\n\nWe delete them after 7 days.\n"
ARABIC = "# الحدود\n\nيمكنك حفظ 30 ملفًا.\n"


def claim(name: str, text: str, value: int, evidence: str, path: str, language: str = "en") -> str:
    return (f'\n[[claims]]\nid = "{name}"\ntext = "{text}"\nlanguage = "{language}"\nsubject = "limits.{evidence}"\noperator = "eq"\nvalue = {value}\nquestion = "behavior"\nevidence = ["{evidence}"]\n'
            f'\n[[claims.occurrences]]\nsource = "guide"\npath = "{path}"\n')


CLAIMS += claim("files", "You can keep 30 files.", 30, "files", "en/limits.md") + claim("files-ar", "يمكنك حفظ 30 ملفًا.", 30, "files", "ar/limits.md", "ar") + claim("days", "We delete them after 7 days.", 7, "days", "en/limits.md")


@unittest.skipUnless(GIT, "needs git")
class ChangeCase(ProjectCase):
    """One repository with a product, its guide in two languages, and claims about them."""

    folder = "repo"

    def setUp(self):
        super().setUp()
        self.repo = self.base / self.folder
        self.save("project.toml", PROJECT)
        self.save("claims.toml", CLAIMS)
        self.save("product/limits.toml", LIMITS)
        self.save("guide/en/limits.md", ENGLISH)
        self.save("guide/ar/limits.md", ARABIC)
        self.first = self.keep("base")
        self.git(self.folder, "checkout", "-q", "-b", "feature")

    def save(self, name: str, content: str | bytes) -> Path:
        return self.write(f"{self.folder}/{name}", content)

    def keep(self, message: str = "change") -> str:
        return self.commit(self.folder, message)

    def edit(self, name: str, old: str, new: str) -> None:
        text = (self.repo / name).read_bytes().decode("utf-8")
        self.assertEqual(text.count(old), 1, f"{name}: {old}")
        self.save(name, text.replace(old, new))

    def check(self, *args, code: int | None = 0, base: str | None = "main", **more) -> dict:
        return self.run_json("change", "check", "project.toml", "--repository", self.repo, *(("--base", base) if base else ()), *args, code=code, **more)

    def refused(self, *args, code: int = 2, base: str | None = "main") -> str:
        self.cli("change", "check", "project.toml", "--repository", self.repo, *(("--base", base) if base else ()), *args, code=code)
        return self.stderr

    def everything(self, folder: Path) -> dict[str, str]:
        return {p.relative_to(folder).as_posix(): digest_bytes(p.read_bytes()) for p in sorted(folder.rglob("*")) if p.is_file()}

    @staticmethod
    def places(rows) -> list[tuple[str, int]]:
        return sorted((p["file"], p["line"]) for x in rows for p in x["places"])


class JudgingTests(ChangeCase):
    def test_a_change_that_makes_sentences_wrong(self):
        self.edit("product/limits.toml", "files = 30", "files = 50")
        head = self.keep()
        before = self.everything(self.repo)
        answer = self.check(code=1)
        self.assertEqual(self.everything(self.repo), before)
        result = answer["result"]
        self.assertEqual((answer["status"], answer["completeness"], answer["revisions"]), ("findings", "complete", {"base": self.first, "head": head}))
        self.assertEqual(self.places(result["new"]), [("guide/ar/limits.md", 3), ("guide/en/limits.md", 3)])
        self.assertEqual({x["since"] for x in result["new"]}, {"new"})
        self.assertEqual((result["settled"], result["questions"], result["existing"], result["policy"]["changed"]), ([], [], {}, []))
        self.assertEqual(result["policy"]["commit"], self.first)
        self.assertEqual([(x["source"], x["before"], x["after"]) for x in result["effects"]["changes"]], [("source:product", "30", "50")])

    def test_a_change_without_effect(self):
        self.edit("guide/en/limits.md", "# Limits\n", "# Limits\n\nThis page names them.\n")
        self.keep()
        answer = self.check()
        self.assertEqual((answer["status"], answer["completeness"]), ("ok", "complete"))
        self.assertEqual([answer["result"][k] for k in changing.PARTS], [[]] * len(changing.PARTS))

    def test_what_was_wrong_before_is_counted_but_not_blamed_on_the_change(self):
        self.git(self.folder, "checkout", "-q", "main")
        self.edit("product/limits.toml", "days = 7", "days = 9")
        self.keep("debt")
        self.git(self.folder, "checkout", "-q", "-b", "later")
        self.edit("guide/en/limits.md", "# Limits", "# All limits")
        self.keep()
        result = self.check()["result"]
        self.assertEqual((result["new"], result["existing"]), ([], {"Medium": 1}))
        self.assertIn("Found before this change: Medium 1", self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main"))
        self.edit("product/limits.toml", "days = 9", "days = 7")
        self.keep("repair")
        result = self.check()["result"]
        self.assertEqual((self.places(result["settled"]), result["new"], result["existing"]), ([("guide/en/limits.md", 5)], [], {}))
        self.assertEqual(result["settled"][0]["since"], "corrected")
        self.edit("product/limits.toml", "days = 7", "days = 11")
        self.keep("still wrong")
        result = self.check(code=1)["result"]
        self.assertEqual((self.places(result["changed"]), result["new"], result["settled"]), ([("guide/en/limits.md", 5)], [], []))
        self.assertIn("observed 11", result["changed"][0]["detail"])

    def test_a_sentence_that_is_rewritten_with_the_product_asks_a_person(self):
        self.edit("product/limits.toml", "days = 7", "days = 9")
        self.edit("guide/en/limits.md", "after 7 days", "after 9 days")
        self.keep()
        result = self.check(code=1)["result"]
        self.assertEqual((result["new"], [x["kind"] for x in result["questions"]]), ([], ["recheck"]))
        self.assertEqual((result["questions"][0]["file"], result["questions"][0]["text"]), ("guide/en/limits.md", "We delete them after 7 days."))

    def test_claims_that_the_base_itself_does_not_fit(self):
        """They were lost earlier. That stays visible, and it stops nobody who changes something else."""
        self.git(self.folder, "checkout", "-q", "main")
        self.edit("guide/en/limits.md", "after 7 days", "after one week")
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep("without its claims")
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        self.edit("guide/en/limits.md", "# Limits", "# All limits")
        self.keep()
        answer = self.check("--output", self.base / "out")
        self.assertEqual(answer["result"]["unplaced"], [{"claims": "claims.toml", "place": "en/limits.md", "status": "missing", "reason": "the quoted text was not found"}])
        self.assertIn("- **Found before this change:** Medium 2 · Statements that were not found again 1\n", (self.base / "out" / "comment.en.md").read_text(encoding="utf-8"))
        self.assertIn("Not checked, because the base itself does not fit its claims: 1\n  claims.toml  en/limits.md  the quoted", self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main"))

    def test_documents_are_read_and_compared_if_the_project_wants_it(self):
        self.git(self.folder, "checkout", "-q", "main")
        self.edit("project.toml", "extract = []", "compare = true")
        self.save("guide/en/faq.md", "# Questions\n\nRecords are kept for 30 days.\n")
        self.keep("base with comparison")
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        self.save("guide/en/plans.md", "# Plans\n\nRecords are kept for 60 days.\n")
        self.keep()
        asked = self.check(code=1)["result"]["questions"]
        self.assertEqual([(x["kind"], x["file"], x["line"], x["reason"]) for x in asked], [("comparison", "guide/en/plans.md", 3, "value: 30 days / 60 days"), ("unlinked", "guide/en/plans.md", 3, "No evidence is linked.")])
        self.edit("guide/en/plans.md", "60 days", "30 days")
        self.keep()
        self.assertEqual([x["kind"] for x in self.check("--output", self.base / "out")["result"]["questions"]], ["unlinked"], "both say the same")
        self.assertIn("adds no problem", (self.base / "out" / "comment.en.md").read_text(encoding="utf-8"))
        head = self.git(self.folder, "rev-parse", "HEAD")
        self.assertEqual(self.result("change", "comment", self.base / "out", "--comments", self.write("none.json", "[]"), "--author", "me", "--head", head)["reason"], "nothing_new")

    def test_generated_tables_that_no_longer_fit(self):
        self.git(self.folder, "checkout", "-q", "main")
        self.save("project.toml", PROJECT + '\n[[references]]\nid = "limits"\nsource = "product"\npath = "limits.toml"\nshow = "values"\n')
        self.save("guide/en/table.md", "# Table\n\n<!-- kazproof:reference limits -->\n<!-- kazproof:end limits -->\n")
        self.save("guide/en/empty.md", "# Table\n\n<!-- kazproof:reference limits -->\n<!-- kazproof:end limits -->\n")
        self.keep("two tables that are empty")
        state = ("--state-dir", self.base / "state")
        self.cli("init", self.repo / "project.toml", *state)
        self.cli("snapshot", self.repo / "project.toml", *state)
        self.cli("reference", self.repo / "project.toml", *state, "--output", self.base / "patch", code=None)
        self.git(self.folder, "apply", "--directory=guide", "--include=guide/en/table.md", str(next((self.base / "patch").rglob("*.patch"))))
        self.keep("one of them is written")
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        self.assertEqual(self.check()["result"]["tables"], [])
        self.edit("product/limits.toml", "days = 7", "days = 7\nsize = 5")
        self.keep()
        self.assertEqual([(x["place"], x["state"]) for x in self.check(code=1)["result"]["tables"]], [("guide/en/table.md", "outdated")], "the other one was empty before")
        self.check("--output", self.base / "out", code=1)
        self.assertIn("- **Generated tables to renew:** `guide/en/table.md:3`", (self.base / "out" / "comment.en.md").read_text(encoding="utf-8"))


class TrustTests(ChangeCase):
    def test_the_change_does_not_decide_how_it_is_judged(self):
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.save("claims.toml", "schema = 1\n")
        self.edit("project.toml", 'root = "guide"', 'root = "empty"')
        self.save("empty/en/a.md", "Nothing.\n")
        self.keep()
        result = self.check(code=1)["result"]
        self.assertEqual(self.places(result["new"]), [("guide/ar/limits.md", 3), ("guide/en/limits.md", 3)])
        self.assertEqual(result["policy"], {"file": "project.toml", "commit": self.first, "changed": ["project.toml", "claims.toml"]})
        self.assertIn("The change also edits project.toml, claims.toml. That did not count", self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main", code=1))
        named = self.check("--policy", "feature", code=3)["result"]  # Its rules leave nothing that could be examined, and that is no clean result.
        self.assertEqual((named["new"], named["policy"]["changed"]), ([], []))
        told = self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main", "--policy", "feature", code=3)
        self.assertIn("which is not the base", told)
        self.assertIn("Incomplete: guide (never_read) no statement of its pages is known", told)
        self.assertNotEqual(named["id"], result["id"])

    def test_a_project_file_that_only_the_change_has(self):
        self.git(self.folder, "checkout", "-q", "main")
        self.git(self.folder, "rm", "-q", "project.toml")
        self.keep("without")
        self.git(self.folder, "checkout", "-q", "-b", "adds")
        self.save("project.toml", PROJECT)
        self.keep()
        self.assertIn("does not exist in main. If the change adds it, name a revision that has it with --policy", self.refused())
        self.check("--policy", "adds")

    def test_a_link_is_no_project_file_and_no_source(self):
        target = self.git_input("claims.toml", "hash-object", "-w", "--stdin")
        self.git(self.folder, "update-index", "--add", "--cacheinfo", f"120000,{target},linked.toml")
        self.git(self.folder, "commit", "-q", "-m", "link")
        self.cli("change", "check", "linked.toml", "--repository", self.repo, "--base", "feature", code=2)
        self.assertIn("linked.toml does not exist in feature", self.stderr)
        self.git(self.folder, "checkout", "-q", "-f", "-b", "linked", "main")
        self.git(self.folder, "rm", "-q", "-r", "--cached", "guide")
        self.git(self.folder, "update-index", "--add", "--cacheinfo", f"120000,{self.git_input('product', 'hash-object', '-w', '--stdin')},guide")
        self.git(self.folder, "commit", "-q", "-m", "the guide is a link")
        answer = self.check("--head", "linked", code=3)
        self.assertEqual([(x["source"], x["reason"]) for x in answer["diagnostics"]], [("guide", "source_unavailable")])
        self.assertIn("is a link, a file or another repository", answer["diagnostics"][0]["detail"])
        self.git(self.folder, "update-index", "--add", "--cacheinfo", f"160000,{self.first},guide")
        self.git(self.folder, "commit", "-q", "-m", "the guide is another repository")
        self.assertIn("is a link, a file or another repository", self.check("--head", "linked", code=3)["diagnostics"][0]["detail"])

    def git_input(self, text: str, *args: str) -> str:
        return subprocess.run([GIT, *args], cwd=self.repo, input=text.encode(), capture_output=True, check=True).stdout.decode().strip()

    def test_folders_that_the_change_could_have_filled(self):
        self.save(".kaz/state/kazproof.db", "planted")
        self.save("Results/old.txt", "planted")
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        self.assertIn("so the change could decide what it holds", self.refused("--state-dir", self.repo / ".kaz" / "state"))
        for name in ("Results", "results", "RESULTS", "Results/old.txt/in", ".kaz"):
            with self.subTest(name):
                self.assertIn("so the change could decide what it holds", self.refused("--output", self.repo / name))
        self.assertIn("overlaps with a source", self.refused("--output", self.repo / "guide" / "xx" / "out"))
        self.assertIn("overlaps with a source", self.refused("--output", self.repo / "GUIDE" / "out"))
        for name in (".git", ".GIT"):
            self.assertIn("where git keeps its own files", self.refused("--output", self.repo / name / "out"))
        self.assertIn("the top of the repository", self.refused("--output", self.repo))
        self.assertFalse((self.repo / "Results" / "change.json").exists())
        self.check("--output", self.repo / "free", code=1)
        self.assertTrue((self.repo / "free" / "change.json").is_file())
        self.check("--output", self.base / "elsewhere", code=1)
        with chdir(self.repo):
            self.check("--output", "free", code=1)

    def test_names_that_a_disk_may_take_for_the_same(self):
        for one, other, same in (("GUIDE/x", "guide", True), ("guide", "Guide/en/x", True), ("cafe\u0301", "caf\xe9/x", True), ("guides", "guide", False), ("", "guide", True)):
            with self.subTest(one=one, other=other):
                self.assertEqual(changing._overlaps(one, other), same)

    def test_another_way_into_the_checkout(self):
        self.save("Results/old.txt", "planted")
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        way = self.base / "way"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(self.repo / "Results"), str(way))
        else:
            way.symlink_to(self.repo / "Results", target_is_directory=True)
        self.assertIn("so the change could decide what it holds", self.refused("--output", way))

    def test_a_state_in_the_checkout_is_not_used_by_itself(self):
        self.save(".kazproof/state/kazproof.db", "planted")
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        result = self.check(code=1)["result"]
        self.assertEqual((len(result["new"]), result["state"]), (2, "built from the base"))

    def test_paths_that_are_none(self):
        for name in ("../project.toml", "/project.toml", "C:/project.toml", ""):
            with self.subTest(name):
                self.cli("change", "check", name, "--repository", self.repo, "--base", "main", code=2)
                self.assertIn("by its path from the top folder", self.stderr)
        self.assertIn("does not exist in main", (self.cli("change", "check", "nothing.toml", "--repository", self.repo, "--base", "main", code=2), self.stderr)[1])
        self.assertIn("cannot start with a dash", self.refused("--head=--output=x"))


class HistoryTests(ChangeCase):
    def test_the_base_moved_on(self):
        self.edit("guide/en/limits.md", "# Limits", "# All limits")
        self.keep()
        self.git(self.folder, "checkout", "-q", "main")
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep("somebody else")
        result = self.check("--head", "feature")["result"]
        self.assertTrue(result["merged"])
        self.assertEqual((result["new"], result["settled"], result["existing"]), ([], [], {"Medium": 2}), "an old product in the branch repairs nothing")
        self.assertIn("with the merge of", self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main", "--head", "feature"))

    def test_conflicts_and_missing_revisions_are_no_result(self):
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        self.git(self.folder, "checkout", "-q", "main")
        self.edit("product/limits.toml", "files = 30", "files = 40")
        self.keep()
        self.assertIn("change the same lines, so there is no result to check until somebody merges them: product/limits.toml", self.refused("--head", "feature", code=3))
        self.assertIn("revision origin/main does not exist in this repository, fetch it first", self.refused(base="origin/main", code=3))
        self.assertIn("does not exist", self.refused("--head", "0" * 40, code=3))
        self.assertIn("name the branch or commit that the change is made for with --base", self.refused(base=None))

    def test_a_clone_without_its_history(self):
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        self.keep("one more")
        self.git(".", "clone", "-q", "--depth", "1", "--no-single-branch", self.repo.as_uri(), "shallow")
        self.repo = self.base / "shallow"
        self.assertIn("the history between base and head is not complete here, fetch all of it first", self.refused(base="origin/main", code=3))
        self.git("shallow", "fetch", "-q", "--unshallow")
        self.assertEqual(len(self.check(base="origin/main", code=1)["result"]["new"]), 2)

    def test_other_ways_to_have_a_repository(self):
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        found = self.check(code=1)["result"]
        self.git(self.folder, "worktree", "add", "-q", "--detach", str(self.base / "tree of work"), "feature")
        self.git(".", "clone", "-q", "--bare", str(self.repo), "bare.git")
        self.git(".", "clone", "-q", "--shared", str(self.repo), "حدود shared")
        for name, base in (("tree of work", "main"), ("bare.git", "main"), ("حدود shared", "origin/main")):
            with self.subTest(name):
                self.repo = self.base / name
                other = self.check("--head", "feature" if name != "tree of work" else "HEAD", base=base, code=1)["result"]
                self.assertEqual((other["new"], other["id"]), (found["new"], found["id"]))
        self.repo = self.base / "bare.git"
        self.assertIn("git keeps its own", self.refused("--output", self.repo / "out", "--head", "feature"))

    def test_an_earlier_revision_as_a_source_stays_as_it_was(self):
        self.git(self.folder, "tag", "v1")
        self.git(self.folder, "checkout", "-q", "main")
        self.save("project.toml", PROJECT + '\n[[sources]]\nid = "product-1"\nkind = "git"\nroot = "product"\nrole = "behavior"\nrevision = "v1"\n')
        self.edit("claims.toml", 'id = "days"\nsource = "product"', 'id = "days"\nsource = "product-1"')
        self.keep()
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        self.edit("product/limits.toml", "days = 7", "days = 9")
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        self.assertEqual(self.places(self.check(code=1)["result"]["new"]), [("guide/ar/limits.md", 3), ("guide/en/limits.md", 3)])

    def test_a_source_that_the_change_removes(self):
        shutil.rmtree(self.repo / "product")
        self.keep()
        answer = self.check(code=3)
        self.assertEqual((answer["completeness"], [(x["source"], x["reason"]) for x in answer["diagnostics"]]), ("partial", [("product", "source_unavailable")]))
        self.assertIn("Incomplete: product", self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main", code=3))

    def test_names_that_move_during_the_check(self):
        self.edit("product/limits.toml", "files = 30", "files = 50")
        head = self.keep()
        view = changing.project_view

        def move(name):
            def later(*args, **more):
                self.git(self.folder, "checkout", "-q", name)
                self.keep("meanwhile")
                return view(*args, **more)
            return later

        for name, reason in (("feature", "stale_head"), ("main", "stale_base")):
            with self.subTest(name), patch.object(changing, "project_view", move(name)):
                answer = self.check("--head", "feature", code=3)
                self.assertEqual([x["reason"] for x in answer["diagnostics"]], [reason])
                self.assertEqual(len(answer["result"]["new"]), 2)
            self.git(self.folder, "checkout", "-q", "feature")
        with patch.object(changing, "project_view", move("feature")):
            self.assertEqual(self.check("--head", head, code=1)["diagnostics"], [], "a commit never moves")

    def test_a_gap_that_was_there_before_is_no_new_question(self):
        self.git(self.folder, "checkout", "-q", "main")
        self.save("guide/en/old.md", b"\xff\xfe\x00broken")
        self.edit("project.toml", 'root = "guide"\n', 'root = "guide"\nmax_file_bytes = 200\n')
        self.save("guide/en/long.md", "Words. " * 100)
        self.keep()
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        self.edit("guide/en/limits.md", "# Limits", "# All limits")
        self.keep()
        answer = self.check(code=3)
        self.assertEqual((answer["completeness"], answer["result"]["questions"]), ("partial", []))
        self.save("guide/en/longer.md", "Words. " * 100)
        self.keep()
        self.assertEqual([(x["kind"], x["file"]) for x in self.check(code=3)["result"]["questions"]], [("gap", "guide/en/longer.md")])


class FolderTests(ChangeCase):
    def test_a_folder_in_use_hides_neither_the_result_nor_the_error(self):
        left, real = [], tempfile.TemporaryDirectory.cleanup

        def held(folder):
            left.append(folder)
            raise PermissionError("in use")
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        with patch.object(tempfile.TemporaryDirectory, "cleanup", held):
            told = self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main", code=1)
            answer = self.check(code=1)
            self.assertIn("gone does not exist", self.refused(base="gone", code=3))
        self.assertIn("New problems: 2", told)
        self.assertIn(f"The temporary folder {left[0].name} is still in use", told)
        self.assertNotIn(left[1].name, json.dumps(answer), "no path of this computer in the result")
        self.assertEqual(len(left), 3)
        for folder in left:
            real(folder)


class StagedTests(ChangeCase):
    def test_what_is_staged_and_nothing_else(self):
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.assertEqual(self.check("--staged", base=None)["result"]["new"], [])
        self.git(self.folder, "add", "product")
        self.edit("product/limits.toml", "days = 7", "days = 9")
        before = self.everything(self.repo)
        answer = self.check("--staged", base=None, code=1)
        self.assertEqual(self.everything(self.repo), before)
        self.assertEqual((self.places(answer["result"]["new"]), answer["result"]["head"]), ([("guide/ar/limits.md", 3), ("guide/en/limits.md", 3)], {"name": None, "commit": None}))
        self.assertIn("with what is staged", self.cli("change", "check", "project.toml", "--repository", self.repo, "--staged", code=1))
        self.refused("--staged", "--head", "main")
        view = changing.project_view

        def move(*args, **more):
            self.git(self.folder, "add", "product")
            return view(*args, **more)
        with patch.object(changing, "project_view", move):
            self.assertEqual([x["reason"] for x in self.check("--staged", base=None, code=3)["diagnostics"]], ["stale_head"])

    def test_git_names_another_list_for_some_files_only(self):
        self.edit("product/limits.toml", "days = 7", "days = 9")
        self.git(self.folder, "add", "product")
        other = self.base / "index-of-git"
        shutil.copyfile(self.repo / ".git" / "index", other)
        self.git(self.folder, "reset", "-q")
        self.assertEqual(self.check("--staged", base=None)["result"]["new"], [])
        with patch.dict(os.environ, GIT_INDEX_FILE=str(other), GIT_DIR=str(self.base / "nowhere")):
            self.assertEqual(len(self.check("--staged", base=None, code=1)["result"]["new"]), 1)

    def test_an_unfinished_merge(self):
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        self.git(self.folder, "checkout", "-q", "main")
        self.edit("product/limits.toml", "files = 30", "files = 40")
        self.keep()
        with self.assertRaisesRegex(AssertionError, "!= 0"):
            self.git(self.folder, "merge", "-q", "feature")
        self.assertIn("product/limits.toml", self.git(self.folder, "ls-files", "--unmerged"))
        self.assertIn("what is staged cannot be read, for example because of an unfinished merge", self.refused("--staged", base=None, code=3))


class StateTests(ChangeCase):
    def test_decisions_of_a_given_state_count_and_it_stays_as_it_is(self):
        self.git(self.folder, "checkout", "-q", "main")
        self.edit("product/limits.toml", "days = 7", "days = 9")
        self.keep("debt")
        for name in ("guide/en/limits.md", "guide/ar/limits.md", "product/limits.toml"):  # as a checkout on Windows writes them
            self.save(name, (self.repo / name).read_bytes().replace(b"\n", b"\r\n"))
        state = self.base / "state"
        config, place = self.repo / "project.toml", ("--state-dir", state)
        self.cli("init", config, *place)
        self.cli("snapshot", config, *place)
        self.cli("claims", config, self.repo / "claims.toml", *place)
        self.cli("audit", config, *place, code=None)
        before = self.everything(state)
        self.git(self.folder, "checkout", "-q", "-f", "-B", "feature")
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        answer = self.check(*place, code=1)
        self.assertEqual(self.everything(state), before)
        result = answer["result"]
        self.assertEqual((self.places(result["new"]), result["questions"], result["existing"], result["state"]), ([("guide/ar/limits.md", 3), ("guide/en/limits.md", 3)], [], {"Medium": 1}, "given"))
        self.assertNotEqual(result["id"], self.check(code=1)["result"]["id"])
        early = self.check(*place, "--as-of", "2026-01-01T00:00:00Z", code=1)["result"]
        self.assertEqual((self.places(early["new"]), early["moment"]), (self.places(result["new"]), "2026-01-01T00:00:00Z"), "the state is younger than the moment")
        self.save("project.toml", PROJECT.replace("sample-help", "other-help"))
        self.keep()
        self.assertIn("belongs to project", self.refused(*place, "--policy", "feature"))

    def test_a_site_that_is_built_elsewhere(self):
        """The repository does not hold it. Its last capture stands for both sides."""
        self.git(self.folder, "checkout", "-q", "main")
        self.save("project.toml", PROJECT + '\n[[sources]]\nid = "site"\nkind = "html"\nroot = "built"\nrole = "publication"\n')
        self.save(".gitignore", "built/\n")
        self.keep()
        self.save("built/index.html", "<!doctype html><title>Limits</title><p>You can keep 30 files.</p>")
        config, place = self.repo / "project.toml", ("--state-dir", self.base / "state")
        for name, *more in (("init",), ("snapshot",), ("claims", self.repo / "claims.toml"), ("audit",)):
            self.cli(name, config, *more, *place, code=None)
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        answer = self.check(*place, code=1)
        self.assertEqual((answer["completeness"], len(answer["result"]["new"])), ("complete", 2))
        self.assertEqual({x["source"] for x in self.check(code=3)["diagnostics"]}, {"site"}, "without a workspace nobody knows it")

    def test_a_site_that_nobody_may_ask_now(self):
        self.git(self.folder, "checkout", "-q", "main")
        self.save("project.toml", PROJECT + '\n[[sources]]\nid = "site"\nkind = "live"\naddress = "https://help.example.test/"\nrole = "publication"\n')
        self.keep()
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        answer = self.check(code=3)
        self.assertEqual({x["source"] for x in answer["diagnostics"]}, {"site"})


class WritingTests(ChangeCase):
    def wrong(self) -> str:
        self.edit("product/limits.toml", "files = 30", "files = 50")
        return self.keep()

    def test_the_same_change_gives_the_same_bytes(self):
        self.wrong()
        one, two = self.base / "one", self.base / "two"
        first = self.check("--output", one, "--format", "sarif", "--format", "json", "--in", "en", "--in", "ar", code=1)
        second = self.check("--output", two, "--format", "sarif", "--format", "json", "--in", "en", "--in", "ar", code=1)
        self.assertEqual(first, second)
        self.assertEqual(self.everything(one), self.everything(two))
        self.assertEqual(sorted(p.name for p in one.iterdir()), ["change.json", "comment.ar.md", "comment.en.md", "manifest.json", "report.json", "report.sarif"])
        before = self.everything(one)
        self.check("--output", one, "--format", "sarif", "--format", "json", "--in", "en", "--in", "ar", code=1)
        self.assertEqual(self.everything(one), before)
        written = json.loads((one / "change.json").read_text(encoding="utf-8"))
        self.assertEqual((written["exit_code"], written["result"], written["artifacts"]), (1, first["result"], first["artifacts"]))
        self.assertNotIn(self.base.name, "".join(p.read_text(encoding="utf-8") for p in one.iterdir()), "no path of this computer")

    def test_a_check_that_is_stopped_leaves_nothing(self):
        self.wrong()
        view = changing.project_view
        leftover.begins("change")  # The file that says that this program is there stays until it ends, so it gets no place in this folder.
        with tempfile.TemporaryDirectory() as temp, patch.object(tempfile, "tempdir", temp):
            for name in ("effects", "project_view", "replace_all"):
                with self.subTest(name), patch.object(changing, name, side_effect=KeyboardInterrupt):
                    self.assertIn("the check was stopped, nothing was written", self.refused("--output", self.base / "out", code=130))
                    self.assertFalse((self.base / "out").exists())
                    self.assertEqual(os.listdir(temp), [])
        self.assertIs(changing.project_view, view)

    def test_a_service_that_cancels_the_job(self):
        self.wrong()
        temp = self.base / "temp"
        temp.mkdir()
        code = ("import sys, time\nfrom kazproof.app import changing\nfrom kazproof.interfaces.cli import main\n"
                "def wait(*a, **k):\n    print('ready', flush=True)\n    for _ in range(600): time.sleep(.1)\nchanging.project_view = wait\nsys.exit(main())")
        flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {}
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "TEMP": str(temp), "TMP": str(temp), "TMPDIR": str(temp), "PYTHONDONTWRITEBYTECODE": "1"}
        run = subprocess.Popen([sys.executable, "-c", code, "change", "check", "project.toml", "--repository", str(self.repo), "--base", "main", "--output", str(self.base / "out")],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True, encoding="utf-8", **flags)
        try:
            self.assertEqual(run.stdout.readline(), "ready\n")
            self.assertEqual(sorted(x.startswith(leftover.ALIVE) for x in os.listdir(temp)), [False, True])
            run.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGTERM)
            _, error = run.communicate(timeout=60)
        finally:
            run.kill()
            run.wait()
        self.assertEqual((run.returncode, os.listdir(temp), (self.base / "out").exists()), (130, [], False), error)
        self.assertIn("nothing was written", error)

    def test_places_for_code_scanning_start_at_the_top_of_the_repository(self):
        self.git(self.folder, "checkout", "-q", "main")
        name = "guide/en/كل الحدود 100%.md"
        (self.repo / "guide/en/limits.md").rename(self.repo / name)
        self.save("claims.toml", CLAIMS.replace("en/limits.md", "en/كل الحدود 100%.md"))
        self.keep()
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        self.wrong()
        self.check("--output", self.base / "out", "--format", "sarif", code=1)
        run = json.loads((self.base / "out" / "report.sarif").read_text(encoding="utf-8"))["runs"][0]
        places = [x["locations"][0]["physicalLocation"]["artifactLocation"] for x in run["results"]]
        self.assertEqual(sorted(unquote(p["uri"]) for p in places), ["guide/ar/limits.md", name])
        self.assertEqual({p["uriBaseId"] for p in places}, {"%SRCROOT%"})
        self.assertTrue(all(p["uri"].isascii() and " " not in p["uri"] for p in places))
        self.assertIn(f"`{name}:3`", (self.base / "out" / "comment.en.md").read_text(encoding="utf-8"))

    def test_a_project_below_the_top(self):
        self.git(self.folder, "checkout", "-q", "main")
        for name in ("project.toml", "claims.toml", "product", "guide"):
            (self.repo / "docs").mkdir(exist_ok=True)
            (self.repo / name).rename(self.repo / "docs" / name)
        self.keep()
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        self.edit("docs/product/limits.toml", "days = 7", "days = 9")
        self.keep()
        with chdir(self.repo / "docs"):
            for name in ("docs/project.toml", *(["docs\\project.toml"] if os.name == "nt" else [])):
                result = self.result("change", "check", name, "--base", "main", code=1)
                self.assertEqual(self.places(result["new"]), [("docs/guide/en/limits.md", 5)])

    def test_the_size_of_the_answer(self):
        self.edit("product/limits.toml", "files = 30\ndays = 7", "files = 50\ndays = 9")
        self.keep()
        result = self.check("--limit", "1", code=1)["result"]
        self.assertEqual((len(result["new"]), result["more"]["new"]), (1, 2))
        self.assertIn("2 more entries with a higher --limit", self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main", "--limit", "1", code=1))
        self.assertIn("New problems: 3", self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main", "--limit", "1", code=1))
        self.check("--limit", "1", "--output", self.base / "out", code=1)
        self.assertEqual(len(json.loads((self.base / "out/change.json").read_text(encoding="utf-8"))["result"]["new"]), 3)
        self.refused("--limit", "0")
        self.assertIn("name the folder for the files with --output", self.refused("--format", "sarif"))


class NoteTests(ChangeCase):
    def notes(self, *args, code: int = 1) -> tuple[str, str]:
        folder = self.base / "out"
        self.check("--output", folder, "--in", "en", "--in", "ar", *args, code=code)
        return tuple((folder / f"comment.{x}.md").read_text(encoding="utf-8") for x in ("en", "ar"))

    def test_what_it_tells(self):
        self.edit("product/limits.toml", "files = 30", "files = 50")
        head = self.keep()
        english, arabic = self.notes()
        for text in (english, arabic):
            self.assertTrue(text.startswith(changing.marker("sample-help") + "\n\n"))
            self.assertIn("`guide/en/limits.md:3`", text)
            self.assertIn(head[:12], text)
            self.assertNotIn("sample-help -->", text)
        self.assertIn("- **New problems:** 2\n", english)
        self.assertIn("A person decides.", english)
        self.assertIn('<div dir="rtl">', arabic)
        self.assertIn("- **مشكلات جديدة:** 2\n", arabic)
        self.assertNotRegex(re.sub(r"`[^`]*`|«[^»]*»|<[^>]*>|KazProof|sample-help", "", arabic), r"[A-Za-z]{3,}")

    def test_the_note_has_the_name_that_people_gave_the_folder(self):
        """The ID says `check` then, and the note stands where people of several projects read. Its hidden mark keeps the ID, or a renamed folder would get a second note."""
        for project, folder, shown in (("check", "أرشيف العملاء", "أرشيف العملاء"), ("2026", "عملاء 2026", "عملاء 2026"), ("billing", "فحصي", "billing"), ("check", "Audit", "check")):
            with self.subTest(folder):
                self.git(self.folder, "checkout", "-q", "main")
                for name in ("project.toml", "claims.toml", "product", "guide"):
                    self.write(f"{self.folder}/{folder}/x", "")
                    (self.repo / name).rename(self.repo / folder / name)
                self.edit(f"{folder}/project.toml", 'project = "sample-help"', f'project = "{project}"')
                self.keep()
                self.git(self.folder, "checkout", "-q", "-B", "feature")
                self.edit(f"{folder}/product/limits.toml", "files = 30", "files = 50")
                self.keep()
                out = self.base / "out"
                self.cli("change", "check", f"{folder}/project.toml", "--repository", self.repo, "--base", "main", "--output", out, "--in", "en", "--in", "ar", "--format", "markdown", code=1)
                texts = {x: (out / x).read_text(encoding="utf-8") for x in ("comment.en.md", "comment.ar.md", "report.en.md")}
                self.assertIn(f"# Check of a change: {shown}\n", texts["comment.en.md"])
                self.assertIn(f"# فحص تغيير مقترح: {shown}\n", texts["comment.ar.md"])
                self.assertIn(f"# Audit report: {shown}\n", texts["report.en.md"])
                self.assertTrue(texts["comment.en.md"].startswith(changing.marker(project)))
                self.git(self.folder, "checkout", "-q", "main")
                self.git(self.folder, "reset", "-q", "--hard", self.first)
                self.git(self.folder, "clean", "-fdq")
                self.git(self.folder, "checkout", "-q", "-B", "feature")

    def test_the_folder_of_the_repository_is_the_name_of_a_project_at_its_top(self):
        self.edit("project.toml", 'project = "sample-help"', 'project = "check"')
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        place = self.base / "دليل المكتبة"
        self.repo.rename(place)
        self.cli("change", "check", "project.toml", "--repository", place, "--base", "main", "--policy", "feature", "--output", self.base / "out", code=1)
        self.assertIn(f"# Check of a change: {place.name}\n", (self.base / "out/comment.en.md").read_text(encoding="utf-8"))

    def test_what_it_tells_about_nothing(self):
        self.edit("guide/en/limits.md", "# Limits", "# All limits")
        self.keep()
        english, arabic = self.notes(code=0)
        self.assertIn("This change adds no problem that these rules can find.", english)
        self.assertIn("لا يضيف هذا التغيير أي مشكلة", arabic)
        self.assertNotIn("| ---", english)

    def test_one_sentence_with_two_questions_and_a_long_path(self):
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.edit("guide/en/limits.md", "after 7 days", "after one week")
        self.keep()
        given, write = [], note.write
        with patch.object(note, "write", lambda *args: given.append(args) or write(*args)):
            text = self.notes()[0]
        report, about = given[0][:2]
        lost = next(o for o in report.open if o.kind == "recheck")
        again = replace(report, open=(lost, replace(lost, question="measurement")))
        self.assertEqual(text.count("7 days"), 1)
        self.assertEqual(write(again, about, "en").count("7 days"), 1, "two questions about one sentence")
        long = write(report, replace(about, changed=("a/" + "very-long-folder/" * 30 + "project.toml",)), "en")
        self.assertRegex(long, r"`a/very-long-folder/[^`]*…[^`]*/project\.toml`")
        self.assertLessEqual(max(len(x) for x in re.findall("`([^`]*)`", long)), note.LONG)

    def test_an_incomplete_check_does_not_sound_like_a_good_one(self):
        shutil.rmtree(self.repo / "product")
        self.save("project.toml", PROJECT + "\n# more\n")
        self.keep()
        english, arabic = self.notes(code=3)
        self.assertIn("This check is incomplete. More may be wrong than it shows.", english)
        self.assertNotIn("adds no problem", english)
        self.assertIn("## Not checked", english)
        self.assertIn("This change also edits `project.toml`. That did not count", english)
        self.assertIn("هذا الفحص غير مكتمل", arabic)
        self.git(self.folder, "checkout", "-q", "-B", "gone", "main")
        self.git(self.folder, "rm", "-q", "-r", "product")
        head = self.keep()
        self.check("--output", self.base / "out", code=3)
        said = self.result("change", "comment", self.base / "out", "--comments", self.write("none.json", "[]"), "--author", "me", "--head", head)
        self.assertEqual((said["action"], said["reason"]), ("create", "first"), "nobody should think that all is well")

    def test_words_of_the_change_do_nothing_in_the_note(self):
        self.git(self.folder, "checkout", "-q", "main")
        evil = "Ask @team about #12, <img src=x> ![a](https://evil.example.test/x) | 30 files <!-- kazproof:change 0 --> `now`."
        self.save("guide/en/evil.md", f"# Page\n\n{evil}\n")
        self.save("claims.toml", CLAIMS + claim("evil", evil, 30, "files", "en/evil.md"))
        self.keep()
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        for text in self.notes():
            self.assertIn("evil.md:3", text)
            self.assertNotRegex(text, r"@team|#12|(?<!\\)<img|(?<!\\)\[a|https://evil|kazproof:change 0 -->")
            self.assertEqual(len(re.findall(r"(?<!\\)<!-- kazproof", text)), 1)

    def test_it_has_a_largest_size(self):
        self.git(self.folder, "checkout", "-q", "main")
        many = [(f"Folder {i} holds {i} files." + " Long words follow here." * 40, i) for i in range(10, 30)]
        self.save("guide/en/many.md", "# Many\n\n" + "\n\n".join(t for t, _ in many) + "\n")
        self.save("claims.toml", CLAIMS + "".join(claim(f"m{i}", t, i, f"m{i}", "en/many.md") for t, i in many)
                  + "".join(f'\n[[selectors]]\nid = "m{i}"\nsource = "product"\npath = "limits.toml"\nkey = "m{i}"\n' for _, i in many))
        self.save("product/limits.toml", LIMITS + "".join(f"m{i} = {i}\n" for _, i in many))
        self.keep()
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        self.save("product/limits.toml", LIMITS + "".join(f"m{i} = {i + 1}\n" for _, i in many))
        self.keep()
        english = self.notes()[0]
        self.assertEqual(english.count("| **"), note.ROWS)
        self.assertIn("- **New problems:** 20\n", english)
        self.assertIn("10 more in the whole result", english)
        self.assertLess(len(english), 5000)
        with patch.object(note, "SIZE", 1500):
            small = self.notes()[0]
        self.assertLessEqual(len(small), 1500 + 100)
        self.assertIn("- **New problems:** 20\n", small)
        self.assertRegex(small, r"1\d more in the whole result")


class AudienceTests(ChangeCase):
    def permit(self, audience: str = "public", sources: str = '["guide"]', show: tuple[str, ...] = ("conclusions",)) -> Path:
        return self.write("permissions.toml", f'schema = 1\nproject = "sample-help"\n[[sharing]]\naudience = "{audience}"\ntitle = "Help center"\nsources = {sources}\nuntil = "2099-12-31"\nshow = {json.dumps(show)}\n')

    def test_what_an_audience_may_not_see_stays_away(self):
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        out = self.base / "out"
        answer = self.check("--for", "public", "--permissions", self.permit(), "--output", out, "--in", "en", "--in", "ar", "--format", "sarif", code=1)
        self.assertEqual(self.places(answer["result"]["new"]), [("guide/ar/limits.md", 3), ("guide/en/limits.md", 3)])
        self.assertNotIn("effects", answer["result"])
        self.assertEqual(answer["result"]["audience"], "public")
        for path in out.iterdir():
            with self.subTest(path.name):
                self.assertNotRegex(path.read_text(encoding="utf-8"), r"limits\.toml|sample-help|observed 50")
        self.assertEqual(json.loads((out / "change.json").read_text(encoding="utf-8"))["exit_code"], 1)
        told = self.check("--for", "public", "--permissions", self.permit(show=()), "--output", out, code=1)
        self.assertEqual((told["status"], told["result"]["new"]), ("findings", []), "what is left out still counts")
        text = (out / "comment.en.md").read_text(encoding="utf-8")
        self.assertIn("Nothing new was found in what this version shows.", text)
        self.assertIn("Left out: answers that rest on other sources", text)
        self.assertNotIn("adds no problem", text)
        self.assertNotEqual(answer["result"]["id"], self.check(code=1)["result"]["id"], "not the same result")
        self.assertIn("belong together", self.refused("--for", "public"))
        self.assertIn("permission file must lie outside", (self.save("p.toml", self.permit().read_bytes()), self.refused("--for", "public", "--permissions", self.repo / "p.toml"))[1])

    def test_what_was_not_checked_and_tables_stay_away(self):
        self.git(self.folder, "checkout", "-q", "main")
        self.save("project.toml", PROJECT + '\n[[references]]\nid = "secret-limits"\nsource = "product"\npath = "limits.toml"\nshow = "values"\n')
        self.save("guide/en/table.md", "# Table\n")
        self.edit("guide/en/limits.md", "after 7 days", "after one week")
        self.keep("a lost claim")
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        self.save("guide/en/table.md", "# Table\n\n<!-- kazproof:reference secret-limits -->\n<!-- kazproof:end secret-limits -->\n")
        self.keep()
        whole = self.check(code=1)["result"]
        self.assertEqual((len(whole["tables"]), len(whole["unplaced"])), (1, 1))
        answer = self.check("--for", "public", "--permissions", self.permit(), "--output", self.base / "out", code=1)
        self.assertEqual((answer["result"]["tables"], answer["result"]["unplaced"]), ([], []))
        self.assertNotIn("secret-limits", json.dumps(answer) + (self.base / "out" / "comment.en.md").read_text(encoding="utf-8"))
        self.git(self.folder, "rm", "-q", "-r", "product")
        self.keep()
        self.assertEqual(len(self.check(code=3)["diagnostics"]), 1)
        partial = self.check("--for", "public", "--permissions", self.permit(), code=3)
        self.assertEqual((partial["diagnostics"], partial["completeness"]), ([], "partial"))

    def test_a_source_for_some_readers_only(self):
        self.git(self.folder, "checkout", "-q", "main")
        self.edit("project.toml", 'root = "guide"\n', 'root = "guide"\nreaders = ["staff"]\n')
        self.keep()
        self.git(self.folder, "checkout", "-q", "-B", "feature")
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        self.assertEqual(self.check("--output", self.base / "out", code=1)["result"]["comment"], {"allowed": True, "limited": ["guide"]})
        said = self.result("change", "comment", self.base / "out", "--comments", self.write("none.json", "[]"), "--author", "me", "--head", self.git(self.folder, "rev-parse", "HEAD"))
        self.assertEqual((said["action"], said["reason"]), ("none", "limited_source"))
        self.assertIn("keeps the source guide for staff", self.refused("--for", "public", "--permissions", self.permit()))
        self.assertEqual(self.check("--for", "staff", "--permissions", self.permit("staff"), code=1)["result"]["comment"]["limited"], [])


class CommentTests(ChangeCase):
    """The decision about a note where people discuss the change."""

    def setUp(self):
        super().setUp()
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.head = self.keep()
        self.out = self.base / "out"
        self.check("--output", self.out, "--in", "en", "--in", "ar", code=1)
        self.text = (self.out / "comment.en.md").read_text(encoding="utf-8")

    def decide(self, rows, *more, head: str | None = None, author: str = "checks[bot]", code: int = 0) -> dict:
        answer = self.cli("change", "comment", self.out, "--comments", self.write("comments.json", json.dumps(rows)), "--author", author, "--head", head or self.head, *more, "--json", code=code)
        return json.loads(answer)["result"] if code == 0 else {}

    @staticmethod
    def row(ident, body, who="checks[bot]", key="user", name="login"):
        return {"id": ident, "body": body, key: {name: who}}

    def test_one_note_whatever_happens(self):
        first = self.decide([self.row(1, "Nice!", "somebody"), self.row(2, "Another job.")])
        self.assertEqual((first["action"], first["reason"], first["file"], first["head"]), ("create", "first", "comment.en.md", self.head))
        same = self.decide([[self.row(1, "Nice!", "somebody")], [self.row(7, self.text.replace("\n", "\r\n") + "  ")]])
        self.assertEqual((same["action"], same["reason"], same["file"]), ("none", "unchanged", None), "a second notification")
        old = self.decide([self.row(7, self.text.replace("2\n", "9\n")), self.row(9, self.text)])
        self.assertEqual((old["action"], old["comment"], old["repeated"]), ("update", 7, [9]))
        self.assertEqual(self.decide([self.row("n7", self.text + "more", key="author", name="username")])["comment"], "n7")
        self.assertEqual(self.decide([self.row(7, self.text)], "--in", "ar")["file"], "comment.ar.md")

    def test_a_copied_mark_of_somebody_else_does_not_count(self):
        spoofed = self.decide([self.row(3, self.text, "somebody"), self.row(4, None), {"id": 5, "body": self.text, "user": None}])
        self.assertEqual((spoofed["action"], spoofed["repeated"]), ("create", []))
        quoted = self.decide([self.row(6, "> " + self.text)])
        self.assertEqual(quoted["action"], "create", "a quotation is no note")

    def test_a_result_about_an_earlier_head(self):
        found = self.decide([self.row(7, "x")], head="a" * 40)
        self.assertEqual((found["action"], found["reason"]), ("none", "stale_head"))
        for short in ("feature", self.head[:12]):
            self.decide([], head=short, code=2)

    def test_only_with_the_word_of_the_base(self):
        self.git(self.folder, "checkout", "-q", "main")
        self.edit("project.toml", "comment = true\n", "")
        self.keep()
        self.git(self.folder, "checkout", "-q", "feature")
        self.save("project.toml", "# allow\n" + PROJECT)
        self.head = self.keep()
        self.check("--output", self.out, code=1)
        found = self.decide([])
        self.assertEqual((found["action"], found["reason"]), ("none", "not_allowed"))

    def test_nothing_to_say(self):
        self.edit("product/limits.toml", "files = 50", "files = 30")
        self.head = self.keep()
        self.check("--output", self.out)
        self.assertEqual(self.decide([])["reason"], "nothing_new")
        corrected = self.decide([self.row(7, self.text)])
        self.assertEqual((corrected["action"], corrected["comment"]), ("update", 7), "the earlier note is no longer right")

    def test_files_that_are_no_result(self):
        (self.out / "comment.en.md").write_text(self.text + "Approved!", encoding="utf-8")
        self.decide([], code=2)
        self.assertIn("was changed after it was written", self.stderr)
        self.out = self.base / "nothing"
        self.decide([], code=2)
        self.out = self.base / "again"
        self.check("--output", self.out, code=1)
        for rows in ({"message": "Not Found"}, [{"body": "x"}], ["x"], [{"id": 1, "body": 5}]):
            with self.subTest(rows):
                self.decide(rows, code=2)
        self.decide([], author=" ", code=2)
        self.git(self.folder, "checkout", "-q", "main")
        self.save("product/limits.toml", "files = 60\ndays = 7\n")
        self.git(self.folder, "add", "-A")
        self.check("--staged", "--output", self.out, base=None, code=1)
        self.decide([], code=2)
        self.assertIn("about staged files", self.stderr)


if __name__ == "__main__":
    unittest.main()
