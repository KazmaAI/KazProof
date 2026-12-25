"""Overview, checks, documents and statements in the window: what is told, that the console says the same, and the pages in a real browser."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import re
import shutil
import sys
import threading
import time
from typing import get_args, get_type_hints
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import comparing, listing, overview, reader, reviewing, surface
from kazproof.domain import records as r
from kazproof.domain.errors import InvalidInput
from kazproof.interfaces.window.actions import results
from kazproof.project import doctor
from kazproof.report.places import split
from kazproof.sources.feed import INCOMPLETE, WITHHELD
from kazproof.sources.files import plain_file
from kazproof.sources.transcripts import UNRECOGNIZED
from kazproof.storage import database, store as stores
from kazproof.storage.store import Store
from support.browser import CHROME, Browser
from support.project import GIT
from support.window import WindowCase, judging

EXAMPLE = ROOT / "examples" / "journey"
HOSTILE = "<img src=x onerror=window.hurt=1>"
LONG = "Donaudampfschifffahrt" * 40
ELSEWHERE = """schema = 1
project = "sample"
as_of = "2027-07-01T00:00:00Z"
languages = ["en"]
[[sources]]
id = "docs"
kind = "files"
elsewhere = true
role = "publication"
[[sources]]
id = "rules"
kind = "files"
elsewhere = true
role = "obligation"
[[rules]]
id = "limits"
question = "obligation"
within = "keep"
authority = ["rules"]
targets = ["docs"]
require_approval = false
"""
STAMPS = {"seen_at"}  # when somebody looked
PACKAGE = ROOT / "src/kazproof"
WEB = PACKAGE / "interfaces/window/web"
PAGE = ".content:not(.coming)"  # the page that is shown. The next one is built beside it for a moment
# What a keyboard can reach without having a name.
NAMELESS = "[...document.querySelectorAll('main :is(a, button, input, select, summary)')].filter(x => !(x.innerText?.trim() || x.getAttribute('aria-label') || x.labels?.length)).map(x => x.outerHTML)"
# English words that stand in the Arabic page outside of what a document or the program said itself.
# What stands between the signs of an isolated piece is a name or a quotation in an Arabic sentence of the program.
FOREIGN = """(() => {
  const found = [], walk = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { const x = walk.currentNode; if (/[A-Za-z]{2}/.test(x.data.replaceAll(/[\\u2066\\u2068][^\\u2069]*\\u2069/g, '').replaceAll('KazProof', '').replaceAll('Git', '')) && !x.parentElement.closest('bdi, blockquote, time, code, [dir=auto], [lang=en]')) found.push(x.data); }
  return found;
})()"""


class ResultCase(WindowCase):
    """The library of the examples, with documents that cannot be read if asked."""

    def setUp(self):
        super().setUp()
        for name in ("policy", "product", "help", "project.toml"):
            source = EXAMPLE / name
            shutil.copytree(source, self.base / name) if source.is_dir() else shutil.copy(source, self.base / name)
        judging(self.base / "project.toml")
        self.id = self.known()

    def spoil(self) -> None:
        self.write("help/en/scan.pdf", b"%PDF-1.4\n%broken\n")
        self.write("help/en/half.md", "# Half\n\nCaf\u00e9 rules.\n".encode("latin-1"))
        self.write("help/en/notes.zzz", b"\x01\x02\x03")

    def ask_(self, action: str, **given):
        return self.ask(f"results.{action}", project=self.id, **given)

    def check(self, action: str = "check", **given):
        return self.job(f"results.{action}", project=self.id, **given)

    def status(self, **given) -> dict:
        return self.ask_("status", **given)["result"]

    def stop_at(self, step: int, action: str = "check") -> dict:
        """Stop the work as the button does, after so many stored steps."""
        jobs = self.window.jobs

        def stopping(reason: str) -> None:
            if jobs.current is not None and jobs.current.steps + 1 >= step:
                jobs.current.stop.set()
        stores.LISTENERS.append(stopping)  # Heard before the window counts the step.
        try:
            return self.job(f"results.{action}", state="stopped", project=self.id)
        finally:
            stores.LISTENERS.remove(stopping)

    def console(self, *words) -> dict:
        return json.loads(self.cli(words[0], self.config, *words[1:], "--json", code=None))

    def same(self, told: dict, console: dict) -> None:
        def bare(found):
            return {**found, "result": {k: v for k, v in found["result"].items() if k not in STAMPS}} if isinstance(found["result"], dict) else found
        self.assertEqual(bare(told), bare(console))


class OverviewTests(ResultCase):
    def test_a_project_without_a_check_says_so(self):
        told = self.status(now=True)
        self.assertEqual((told["check"], told["workspace"], told["next"], told["waiting"]["total"], told["complete"]), (None, False, "check", 0, False))
        self.assertEqual(told["now"]["files"], {"new": 6})
        self.assertEqual({x["source"]: x["files"] for x in told["sources"]}, {"policy": {"waiting": 1}, "product": {"waiting": 1}, "help": {"waiting": 4}})
        self.assertFalse((self.base / ".kazproof").exists(), "looking stores nothing")
        self.assertEqual(self.ask_("status")["completeness"], "unknown")

    def test_a_project_without_a_document(self):
        for folder in ("policy", "product", "help"):
            shutil.rmtree(self.base / folder)
            (self.base / folder).mkdir()
        self.assertEqual(self.status(now=True)["next"], "add")
        self.assertEqual(self.status()["next"], "check")  # Nobody looked, so nobody knows.
        shutil.rmtree(self.base / "help")
        told = self.status(now=True)
        self.assertEqual(told["next"], "check")
        self.assertEqual([g["reason"] for x in told["sources"] for g in x["gaps"]], ["source_unavailable"])

    def test_a_document_that_decides_and_cannot_be_read_is_always_named(self):
        """Nobody sees in the results that a rule is missing, so it does not hide behind the first ten of the others."""
        for n in range(12):
            self.write(f"help/en/{n:02}.pdf", b"%PDF-1.4\n%broken\n")
        self.write("policy/zz.pdf", b"%PDF-1.4\n%broken\n")
        first = self.job("projects.first", project=self.id)["result"]
        self.assertEqual([(x["path"], x["decides"]) for x in first["files"]][:2], [("zz.pdf", True), ("en/00.pdf", False)])
        listed = self.status()["listed"]
        self.assertEqual((listed[0]["path"], [x["decides"] for x in listed].count(True), len(listed)), ("zz.pdf", True, 10))
        self.write("policy/part.html", "<!doctype html><html lang=en><title>Hours</title><body><h1>Hours</h1>\n<p>The hall opens at 9:00.</p>\n<iframe src='x.html'></iframe></body></html>")  # Read in part, which is less grave than not at all.
        self.check()
        self.assertEqual([x["path"] for x in self.status()["listed"]][:3], ["zz.pdf", "part.html", "en/00.pdf"])
        for n in range(11):
            self.write(f"policy/{n:02}.pdf", b"%PDF-1.4\n%broken\n")
        (self.base / "policy/zz.pdf").unlink()
        self.check()
        listed = self.status()["listed"]
        self.assertEqual([(x["path"], x["state"]) for x in listed], [*((f"{n:02}.pdf", "refused") for n in range(11)), ("part.html", "partly")])
        self.assertTrue(all(x["decides"] for x in listed), "every one of them, also behind the tenth, and before the refused ones of the others")

    def test_what_is_new_between_two_languages_is_never_the_statement_that_they_agree(self):
        self.check()
        self.write("help/en/new.md", "# Cards\n\nA lost card costs $5.\n")
        self.write("help/ar/new.md", "# البطاقات\n\nالبطاقة المفقودة تكلف 9 دولارات.\n")
        self.check()
        new = [x for x in self.status()["since"]["listed_points"] if x["kind"] == "finding" and x["path"] == "ar/new.md"]
        self.assertEqual([(x["text"], "$9" in x["told"] or "9 USD" in x["told"]) for x in new], [("البطاقة المفقودة تكلف 9 دولارات.", True)])

    def test_statements_that_can_be_wrong_stand_first(self):
        self.write("help/en/more.md", "# More\n\nOur cat sleeps on the counter.\n\nThe reading room has 12 seats.\n\nDogs are not welcome in the garden.\n\nThe roof is green.\n")
        self.write("help/ar/more.md", "# المزيد\n\nالسقف أخضر.\n\nيجب إغلاق النوافذ مساءً.\n")
        self.check()
        found = self.console("statements", "--lacking", "evidence")["result"]
        marks = [x["stated"] for x in found["statements"]]
        self.assertEqual((marks, marks.count(True)), (sorted(marks, reverse=True), found["stated"]))
        said = {x["text"]: x["stated"] for x in found["statements"]}
        for text, first in (("The reading room has 12 seats.", True), ("Dogs are not welcome in the garden.", True), ("يجب إغلاق النوافذ مساءً.", True), ("Our cat sleeps on the counter.", False), ("السقف أخضر.", False)):
            if text in said:
                self.assertEqual(said[text], first, text)
        self.assertGreaterEqual(len(said), 3)
        told = self.status()
        self.assertEqual((told["standing"]["stated"], told["standing"]["unlinked"]), (found["stated"], found["total"]))
        self.assertNotIn("stated", self.console("statements")["result"])

    def test_a_folder_stands_for_every_document_in_it(self):
        self.check()
        listed = lambda *words: [x["path"] for x in self.console("documents", *words)["result"]["documents"]]  # noqa: E731
        self.assertEqual(listed("--source", "help", "--path", "en"), ["en/account.md", "en/loans.md"])
        self.assertEqual(listed("--source", "help", "--path", "ar/"), ["ar/account.md", "ar/loans.md"])
        self.assertEqual((listed("--path", "en/loans.md"), listed("--path", "e")), (["en/loans.md"], []))
        self.assertEqual({x["path"] for x in self.console("statements", "--path", "ar")["result"]["statements"]}, {"ar/account.md", "ar/loans.md"})

    def test_the_first_check_and_what_it_found(self):
        self.assertEqual(self.check()["outcome"]["command"], "audit")
        told = self.status(now=True)
        self.assertEqual((told["next"], told["interrupted"], told["outdated"], told["unread"], told["now"]["files"]), ("judge", None, [], 0, {}))  # Nobody but the rules has looked.
        self.assertTrue(told["waiting"]["relations"]["conflict"])
        self.assertTrue(told["waiting"]["findings"])
        # The numbers are those of the commands that hand out the work.
        inbox = self.console("inbox")
        self.assertEqual(told["waiting"]["kinds"], dict(Counter(x["kind"] for x in inbox["result"]["items"])))
        self.assertEqual(told["waiting"]["total"], len(inbox["result"]["items"]))
        audit = self.console("audit", "--no-snapshot")["result"]["state"]
        self.assertEqual((told["waiting"]["severity"], told["waiting"]["relations"]), (audit["severity"], audit["comparisons"]))

    def test_a_statement_that_agrees_and_that_nobody_confirmed(self):
        """It is not without evidence, because a document that decides says the same. What is missing is a person who says that both mean the same thing."""
        for name in ("product/settings.toml", "help/en/account.md", "help/ar/account.md", "help/ar/loans.md"):
            (self.base / name).unlink()
        self.write("policy/lending.md", "# Lending\n\nA member can borrow at most 5 books at a time.\n")
        self.write("help/en/loans.md", "# Loans\n\nYou can borrow at most 5 books at a time.\n")
        self.check()
        self.assertEqual(self.check("compare")["result"]["numbers"]["agrees"], 1)
        standing = self.status()["standing"]
        self.assertEqual((standing["unlinked"], standing["agreeing"], standing["differing"], self.status()["complete"]), (0, 1, 0, False))
        for language in ("en", "ar"):
            texts = json.loads((WEB / f"texts/results.{language}.json").read_text(encoding="utf-8"))
            for name in ("results.incomplete.unlinked", "results.incomplete.agreeing", "results.waits.scope"):
                self.assertNotRegex(texts[name], "could be compared|ما تُقارن به")

    def test_languages_that_nobody_paired_are_told(self):
        """Until somebody says which documents belong together, or that none do."""
        text = self.config.read_text(encoding="utf-8")
        self.write("help/ar/more.md", "# المزيد\n\nافتح القائمة.\n")
        self.write("project.toml", text.partition("[[translations]]")[0])
        self.assertIsNone(self.status()["languages"], "nothing was read yet")
        self.check()
        self.assertIn("The pages in ar are not compared", self.cli("audit", self.config, code=None))
        told = self.status()["languages"]
        self.assertEqual((told["declared"], told["apart"], [(x["language"], x["originals"], x["paired"], x["alone"]) for x in told["pairs"]]), (False, False, [("ar", 2, 0, 3)]))
        self.assertIn("kazproof settings pairs", self.cli("status", self.config, code=None))
        self.write("project.toml", "translations = []\n" + text.partition("[[translations]]")[0])
        self.assertTrue(self.status()["languages"]["apart"])
        self.assertNotIn("not compared", self.cli("audit", self.config, code=None))
        self.write("project.toml", text)
        self.assertEqual([(x["paired"], x["alone"]) for x in self.status()["languages"]["pairs"]], [(2, 1)])

    def test_what_was_not_read_is_named_with_its_reason(self):
        self.spoil()
        self.check()
        told = self.status()
        self.assertEqual({x["path"]: (x["state"], x["why"][0]["reason"] if x["why"] else None) for x in told["listed"]},
                         {"en/scan.pdf": ("refused", "unreadable"), "en/half.md": ("refused", "unreadable"), "en/notes.zzz": ("unknown", None)})
        self.assertEqual((told["unread"], told["complete"], self.ask_("status")["completeness"]), (3, False, "partial"))
        self.assertEqual(told["files"], {"refused": 2, "unknown": 1, "read": 5, "other": 1})

    def test_what_a_rule_left_out_is_counted(self):
        self.write("project.toml", self.config.read_text(encoding="utf-8").replace('root = "help"', 'root = "help"\nexclude = ["en/account.md"]'))
        self.check()
        self.assertEqual(self.status()["files"]["left-out"], 1)
        told = self.ask_("documents", states=["left-out"])["result"]["documents"]
        self.assertEqual([(x["path"], x["why"]) for x in told], [("en/account.md", [{"at": "", "reason": "left_out", "detail": "en/account.md"}])])

    def test_what_changed_since_the_check_before(self):
        self.check()
        self.assertIsNone(self.status()["since"])
        self.write("help/en/loans.md", "# Borrow a book\n\nYou can borrow at most 9 books at a time.\n\nReturn a book within 21 days.\n")
        self.write("help/en/fines.md", "# Fines\n\nA fine is 2 euros a day.\n")
        (self.base / "help/ar/account.md").unlink()
        told = self.status(now=True)
        self.assertEqual((told["now"]["files"], told["next"]), ({"new": 1, "changed": 1, "gone": 1}, "check"))
        self.assertEqual(self.ask_("status")["result"]["now"], None)
        self.check()
        since = self.status(now=True)["since"]
        self.assertEqual(since["files"], {"new": 1, "changed": 1, "gone": 1})
        self.assertTrue(since["points"]["new"])
        self.assertTrue(since["points"]["over"])
        self.assertIn("at most 9 books", " ".join(x["text"] for x in since["listed_points"] if x["change"] == "new"))
        self.assertIn("says 9, the Arabic version says 5", " ".join(x["told"] for x in since["listed_points"] if x["kind"] == "finding"))
        self.assertEqual(self.status(now=True)["now"]["files"], {})
        self.check()  # Nothing happened in between.
        self.assertEqual((self.status()["since"]["files"], self.status()["since"]["points"]), ({}, {}))

    def more(self) -> str:
        """The project gets one source more. Returns the project file as it was."""
        before = self.config.read_text(encoding="utf-8")
        self.write("extra/cards.md", "# Cards\n\nA card costs 5 euros.\n")
        self.write("project.toml", before + '\n[[sources]]\nid = "extra"\nkind = "files"\nroot = "extra"\nrole = "publication"\n')
        return before

    def test_a_source_that_came_later_is_read_by_the_next_check(self):
        self.check()
        self.more()
        self.assertEqual(self.status(now=True)["next"], "check")
        self.check()
        told = self.status(now=True)
        self.assertEqual((told["never_read"], told["files"].get("waiting")), ([], None))
        self.assertEqual({x["source"]: x["files"] for x in told["sources"]}["extra"], {"read": 1})

    def test_files_of_a_source_that_left_the_project_are_gone(self):
        self.check()
        before = self.more()
        self.check()
        self.assertEqual(self.status()["since"]["files"], {"new": 1})
        self.write("project.toml", before)
        self.check()
        since = self.status()["since"]
        self.assertEqual((since["files"], since["listed_files"]), ({"gone": 1}, [{"source": "extra", "path": "cards.md", "change": "gone", "before": None}]))

    def test_other_limits_for_a_source_are_seen_at_once(self):
        """What this process already read, and a revision that is still the same, say nothing about a rule that changed."""
        self.write("help/en/long.md", "# Long\n\n" + "A card costs 7 euros. " * 200)
        before = self.config.read_text(encoding="utf-8")
        for kind in ("files", *(["git"] if GIT else [])):
            with self.subTest(kind=kind):
                now = before.replace('kind = "files"\nroot = "help"', f'kind = "{kind}"\nroot = "help"')
                self.write("project.toml", now)
                if kind == "git":
                    self.commit("help")
                self.check()
                self.assertEqual(self.status(now=True)["now"]["files"], {})
                self.write("project.toml", now.replace('root = "help"', 'root = "help"\nmax_file_bytes = 3000'))
                told = self.status(now=True)
                self.assertEqual([(x["path"], x["change"]) for x in told["now"]["listed"]], [("en/long.md", "unsure")])
                self.assertEqual(told["next"], "check")

    def test_a_project_file_that_changed_asks_for_a_check(self):
        self.check()
        self.config.write_text(self.config.read_text(encoding="utf-8").replace("2027-07-01", "2027-07-05").replace("require_approval = true", "require_approval = false"), encoding="utf-8")
        told = self.status()
        self.assertEqual((bool(told["outdated"]), told["next"]), (True, "check"))

    def test_nothing_waits_and_all_was_read(self):
        shutil.rmtree(self.base / "help")
        self.write("help/en/loans.md", "# Borrow a book\n\nA book is returned within 21 days.\n")
        self.write("project.toml", self.config.read_text(encoding="utf-8").partition("[[translations]]")[0] + "\n[judge]\nenabled = false\n")  # Statements without evidence wait for the judge, if there is one.
        self.check()
        told = self.status(now=True)
        self.assertEqual((told["waiting"]["total"], told["unread"], told["next"]), (0, 0, "report"))

    def test_the_day_that_counts(self):
        self.assertEqual(self.check()["outcome"]["result"]["moment"], "2027-07-01T00:00:00Z")
        self.assertEqual(self.status()["check"]["moment"], "2027-07-01T00:00:00Z")
        self.assertNotEqual(self.check(today=True)["outcome"]["result"]["moment"], "2027-07-01T00:00:00Z")
        self.assertEqual(self.status()["outdated"], [])

    def test_a_damaged_state_is_told_and_never_a_pass(self):
        self.check()
        path = self.base / ".kazproof" / database.FILE
        path.write_bytes(b"damaged" * 500)
        for action in ("status", "documents", "statements"):
            told = self.ask(f"results.{action}", ok=False, project=self.id)
            self.assertNotIn("internal", told["error"])
            self.assertIn(told["code"], (2, 3, 4))
        self.assertNotEqual(self.job("results.check", state="failed", project=self.id)["code"], 0)


class ElsewhereTests(WindowCase):
    """Documents that stay where they are. The window knows the permission file, and without it nobody claims to have looked."""

    def setUp(self):
        super().setUp()
        self.write("docs/keep.md", "# Keep\n\nRecords are kept for 30 days.\n")
        self.write("rules/keep.md", "# Rules\n\nRecords are kept for 60 days.\n")
        self.config = self.write("check/project.toml", ELSEWHERE)
        self.id = self.known(self.config)
        self.allowed = self.home.permissions_place(self.config)

    def allow(self) -> None:
        self.allowed.parent.mkdir(parents=True, exist_ok=True)
        folders = "".join(f'[[folder]]\nsource = "{x}"\npath = "{(self.base / x).as_posix()}"\n' for x in ("docs", "rules"))
        self.allowed.write_text(f'schema = 1\nproject = "sample"\n{folders}', encoding="utf-8")

    def test_with_and_without_the_permission(self):
        self.allow()
        self.job("results.check", project=self.id)
        self.write("docs/keep.md", "# Keep\n\nRecords are kept for 31 days.\n")  # of the same size, so only its time tells that it is another one
        told = self.ask("results.status", project=self.id, now=True)["result"]
        self.assertEqual((told["now"]["files"], told["now"]["not_asked"], told["next"]), ({"changed": 1}, [], "check"))
        self.assertEqual(self.ask("results.documents", project=self.id, now=True, states=["changed"])["result"]["total"], 1)
        console = json.loads(self.cli("status", self.config, "--now", "--permissions", self.allowed, "--json", code=None))["result"]
        self.assertEqual({k: v for k, v in told.items() if k not in STAMPS}, {k: v for k, v in console.items() if k not in STAMPS})
        self.write("docs/keep.md", "# Keep\n\nRecords are kept for 30 days.\n")
        self.assertEqual(self.ask("results.status", project=self.id, now=True)["result"]["now"]["files"], {})
        self.allowed.unlink()
        told = self.ask("results.status", project=self.id, now=True)["result"]
        self.assertEqual((told["now"]["files"], sorted(told["now"]["not_asked"])), ({}, ["docs", "rules"]))
        self.assertTrue(told["waiting"]["total"], "what is stored is still shown")


    def test_a_decision_asks_for_a_check(self):
        """Only the next check tells what follows from it, and until then nobody hears that nothing is left."""
        self.config.write_text(self.config.read_text(encoding="utf-8") + "\n[judge]\nenabled = false\n", encoding="utf-8")  # With an AI, what it can judge comes first.
        self.allow()
        self.job("results.check", project=self.id)
        self.assertEqual(self.ask("results.status", project=self.id)["result"]["next"], "review")
        self.cli("review", "accept", self.config, "--relation", "conflict", "--reason", "The same records", "--actor", "rana", code=None)
        told = self.ask("results.status", project=self.id)["result"]
        self.assertEqual((told["waiting"]["total"], told["outdated"], told["next"]), (0, ["statements"], "check"))
        self.job("results.check", project=self.id)
        told = self.ask("results.status", project=self.id)["result"]
        self.assertEqual((told["outdated"], told["next"], told["waiting"]["findings"]), ([], "review", 1))

    def test_what_waits_for_a_decision_is_the_number_of_the_list(self):
        """A finding that somebody confirmed waits in the corrections. Whoever is sent to the list for it finds nothing there."""
        self.allow()
        self.job("results.check", project=self.id)
        listed = lambda: self.ask("core.waiting", project=self.id)["waiting"]
        status = lambda: self.ask("results.status", project=self.id)["result"]
        split = lambda told: (told["waiting"]["decide"], told["waiting"]["correct"])
        self.assertGreater(listed(), 0)
        self.assertEqual(split(status()), (listed(), 0))
        self.cli("review", "accept", self.config, "--relation", "conflict", "--reason", "The same records", "--actor", "rana", code=None)
        self.job("results.check", project=self.id)
        self.assertEqual((split(status()), listed(), status()["next"]), ((1, 0), 1, "judge"))
        finding = next(x for x in self.ask("review.list", project=self.id, limit=200)["result"]["items"] if x["kind"] == "finding")
        self.cli("review", "triage", self.config, finding["id"], "--status", "triaged", "--reason", "Seen", "--actor", "rana")
        self.assertEqual((split(status()), listed(), status()["next"]), ((0, 1), 0, "correct"))


class StopTests(ResultCase):
    def test_a_stopped_check_is_continued(self):
        for step in range(1, 40):  # The evaluation begins after the documents were read.
            self.stop_at(step)
            if (told := self.status())["interrupted"]:
                break
        self.assertEqual((told["next"], told["interrupted"]["under_way"], told["check"]), ("continue", False, None))
        self.assertEqual(self.ask_("status")["completeness"], "unknown")
        self.check("continue")
        told = self.status()
        self.assertEqual((told["interrupted"], told["next"]), (None, "judge"))
        self.assertTrue(told["check"])

    def test_a_check_that_was_stopped_while_it_read(self):
        """Whatever the step, the page never says that nothing happened, and one more click ends it."""
        for step in (1, 2, 3, 5, 9):
            with self.subTest(step):
                shutil.rmtree(self.base / ".kazproof", ignore_errors=True)
                self.stop_at(step)
                told = self.status()
                self.assertIsNone(told["check"])
                self.assertIn(told["next"], ("check", "continue"))
                self.check("continue" if told["next"] == "continue" else "check")
                self.assertEqual(self.status()["next"], "judge")

    def test_a_later_check_makes_a_stopped_one_history(self):
        self.check()
        self.write("help/en/loans.md", "# Borrow a book\n\nReturn a book within 40 days.\n")
        for step in range(3, 30):
            self.stop_at(step)
            if (told := self.status())["interrupted"]:
                break
        self.assertEqual((told["next"], bool(told["check"])), ("continue", True))
        self.check()
        self.assertIsNone(self.status()["interrupted"])

    def test_work_of_another_program_is_under_way(self):
        self.check()
        with Store.open(self.base / ".kazproof", readonly=False) as store:
            self.assertFalse(store.under_way("audit"))
            other = database.hold(store.root / "running" / "audit.lock", 0)
            self.assertTrue(store.under_way("audit"))
            other.close()
            self.assertFalse(store.under_way("audit"))


class DocumentTests(ResultCase):
    def test_every_state(self):
        self.spoil()
        self.write("help/en/office.docx", b"PK broken")
        self.check()
        self.write("help/en/later.md", "# Later\n\nA card costs 5 euros.\n")
        told = self.ask_("documents", now=True)["result"]
        self.assertEqual({x["path"]: x["state"] for x in told["documents"]},
                         {"lending.md": "read", "ar/account.md": "read", "ar/loans.md": "read", "en/account.md": "read", "en/loans.md": "read", "en/later.md": "waiting", "en/half.md": "refused", "en/notes.zzz": "unknown", "en/scan.pdf": "refused", "en/office.docx": "refused"})
        self.assertEqual([x["path"] for x in self.ask_("documents", states=["changed"], now=True)["result"]["documents"]], ["en/later.md"])
        self.assertEqual(self.ask_("documents", states=["other"])["result"]["documents"][0]["path"], "settings.toml")
        self.assertEqual({x["path"] for x in self.ask_("documents", states=["refused", "unknown"])["result"]["documents"]}, {"en/half.md", "en/notes.zzz", "en/scan.pdf", "en/office.docx"})
        for row in self.ask_("documents", states=["refused"])["result"]["documents"]:
            self.assertTrue(row["why"][0]["detail"], row)

    def test_a_document_that_changed_since_it_was_read_is_not_complete(self):
        self.check()
        self.assertEqual(self.ask_("documents", find="loans", now=True)["completeness"], "complete")
        self.write("help/en/loans.md", "# Borrow a book\n\nYou can borrow at most 9 books at a time.\n")
        self.assertEqual(self.ask_("documents", find="loans", now=True)["completeness"], "partial")

    def test_a_file_that_was_never_opened_has_its_reason(self):
        self.write("project.toml", self.config.read_text(encoding="utf-8").replace('root = "help"', 'root = "help"\nmax_file_bytes = 3000'))
        self.write("help/en/long.md", "# Long\n\n" + "A card costs 7 euros. " * 200)
        self.check()
        told = self.ask_("documents", states=["refused"])["result"]["documents"]
        self.assertEqual([(x["path"], x["why"]) for x in told], [("en/long.md", [{"at": "", "reason": "too_large", "detail": "limit 3000 bytes"}])])
        self.assertIn("long.md", [x["path"].rpartition("/")[2] for x in self.status()["listed"]])

    def test_one_page_after_the_other(self):
        for n in range(23):
            self.write(f"help/en/page-{n:02}.md", f"# Page {n}\n\nA card costs {n + 1} euros.\n")
        self.check()
        whole = self.ask_("documents", limit=500)["result"]
        seen, skip = [], 0
        while True:
            page = self.ask_("documents", limit=7, skip=skip)["result"]
            self.assertEqual((page["total"], page["left"]), (28, 28 - skip - len(page["documents"])))
            seen += page["documents"]
            skip += 7
            if not page["left"]:
                break
        self.assertEqual(seen, whole["documents"])
        self.assertEqual(self.ask_("documents", skip=5000)["result"]["documents"], [])
        for given in ({"limit": 0}, {"limit": 501}, {"skip": -1}):
            for action in ("documents", "statements"):
                self.assertEqual(self.ask(f"results.{action}", ok=False, project=self.id, **given)["code"], 2)
        for command in ("documents", "statements"):
            for wrong in (("--limit", "0"), ("--limit", "501"), ("--limit", "some")):
                self.cli(command, self.config, *wrong, code=2)
                self.assertIn("expected a number from 1 to 500", self.stderr)
            self.cli(command, self.config, "--skip", "-1", code=2)  # The console knows no smallest number here, so the command itself refuses.
            self.assertIn("--skip one from 0", self.stderr)
        with self.assertRaises(InvalidInput):
            listing.statements(self.config, limit=0)
        said = self.ask_("statements", limit=500)["result"]
        self.assertEqual(self.ask_("statements", limit=10)["result"]["statements"] + self.ask_("statements", limit=490, skip=10)["result"]["statements"], said["statements"])

    def test_search_in_both_languages(self):
        self.write("help/ar/\u062d\u0633\u0627\u0628\u064a.md", "# \u062d\u0633\u0627\u0628\u064a\n\n\u0623\u064e\u0639\u0650\u062f\u0652 \u0627\u0644\u0643\u062a\u0627\u0628\u064e \u062e\u0644\u0627\u0644 30 \u064a\u0648\u0645\u064b\u0627.\n")
        self.check()
        find = lambda action, text: [x["path"] for x in self.ask_(action, find=text)["result"][action]]  # noqa: E731
        self.assertEqual(find("documents", "LOANS"), ["ar/loans.md", "en/loans.md"])
        self.assertEqual(find("documents", "\u062d\u0633\u0627\u0628\u0649"), ["ar/\u062d\u0633\u0627\u0628\u064a.md"])
        self.assertEqual(set(find("statements", "\u0627\u0639\u062f \u0627\u0644\u0643\u062a\u0627\u0628")), {"ar/loans.md", "ar/\u062d\u0633\u0627\u0628\u064a.md"})
        self.assertEqual(find("statements", "within  30 DAYS"), ["en/loans.md"])
        for text in ("%", "_", "'", "--json", "-x", "nothing like it"):
            self.assertEqual(find("statements", text), [], text)
        self.assertEqual(find("documents", "."), find("documents", ""))

    def test_one_document_with_its_statements_and_what_waits_there(self):
        self.check()
        row = self.ask_("documents", source="help", path="en/loans.md")["result"]["documents"][0]
        self.assertEqual((row["statements"], row["open"], len(row["points"])), (3, 1, 1))
        told = self.ask_("statements", source="help", path="en/loans.md")["result"]["statements"]
        self.assertEqual([(x["line"], x["text"]) for x in told], [(3, "You can borrow at most 5 books at a time."), (5, "Return a book within 30 days."), (7, "A reminder is sent 3 days before the end.")])
        wrong = [x for x in told if x["open"]]
        self.assertEqual([(x["text"], x["open"][0]["kind"], x["open"][0]["grade"]) for x in wrong], [("Return a book within 30 days.", "comparison", "conflict")])
        self.assertEqual(wrong[0]["open"], row["points"])
        read = self.ask_("read", source="help", path="en/loans.md", limit=2, skip=1)["result"]
        self.assertEqual(([x["text"] for x in read["parts"]], read["total"]), (["You can borrow at most 5 books at a time.", "Return a book within 30 days."], 4))
        self.assertEqual(self.ask("results.read", ok=False, project=self.id, source="help", path="en/nothing.md")["code"], 2)
        self.assertEqual(self.ask("results.read", ok=False, project=self.id, source="--json", path="x")["code"], 2)

    def test_a_finding_is_linked_from_its_statement(self):
        self.check()
        point = next(x for x in self.console("compare", "--no-snapshot")["result"]["comparisons"] if x["relation"] == "conflict" and x["other"]["path"] == "en/loans.md")
        self.cli("review", "accept", self.config, point["comparison"], "--actor", "Rana", "--reason", "Both are about returning a book.", code=None)
        self.check()
        told = self.ask_("statements", source="help", path="en/loans.md")["result"]["statements"][1]
        self.assertEqual([(x["kind"], x["id"].partition(":")[0]) for x in told["open"]], [("finding", "finding")])
        self.assertEqual([x["verdict"] for x in told["answers"]], ["contradicted"])
        self.assertIn(told["open"][0]["id"], [x["id"] for x in self.status()["since"]["listed_points"]])

    def test_hostile_names_and_texts_stay_what_they_are(self):
        self.write("help/en/evil.md", f"# {HOSTILE}\n\nReturn a <b>book</b> within 45 days.\n\nThe {LONG} is \u202egnol\u202c for 3 days.\n")
        self.write("help/en/a b&c#d %41.md", "# Odd\n\nA card costs 7 euros.\n")
        self.check()
        for path in ("en/evil.md", "en/a b&c#d %41.md"):
            self.assertEqual(self.ask_("documents", source="help", path=path)["result"]["total"], 1)
            self.assertTrue(self.ask_("statements", source="help", path=path)["result"]["total"])
        self.assertEqual(self.ask_("status")["result"]["check"]["operation"], "audit")


class SameTests(ResultCase):
    """The window and the console say the same."""

    def test_what_only_looks(self):
        self.spoil()
        self.same(self.ask_("status", now=True), self.console("status", "--now"))
        self.same(self.ask_("documents", now=True), self.console("documents", "--now"))
        self.check()
        self.same(self.ask_("status"), self.console("status"))
        self.same(self.ask_("documents", states=["refused", "open"], source="help", limit=2, skip=1, find="en"), self.console("documents", "--state", "refused", "--state", "open", "--source", "help", "--limit", "2", "--skip", "1", "--find", "en"))
        self.same(self.ask_("statements"), self.console("statements", "--limit", "50"))
        self.same(self.ask_("statements", path="en/loans.md", disposition="checkable", find="book"), self.console("statements", "--limit", "50", "--path", "en/loans.md", "--disposition", "checkable", "--find", "book"))
        read, whole = self.ask_("read", source="help", path="en/loans.md"), self.console("read", "help", "en/loans.md")
        self.assertEqual(read["result"].pop("total"), len(whole["result"]["parts"]))
        self.same(read, whole)
        self.assertEqual(self.ask_("doctor"), json.loads(json.dumps(doctor(self.config))))
        self.assertEqual(self.ask_("doctor"), json.loads(self.cli("doctor", self.config, "--json")))

    def test_what_checks(self):
        shutil.copytree(self.base, self.base.parent / f"{self.base.name}-twin")
        twin = self.base.parent / f"{self.base.name}-twin" / "project.toml"
        self.addCleanup(shutil.rmtree, twin.parent)

        def console(*words) -> dict:
            return json.loads(self.cli(words[0], twin, *words[1:], "--json", code=None))
        console("init"), console("compare")
        audit = console("audit", "--no-snapshot")
        told = self.check()["outcome"]
        self.assertEqual((told["result"], told["status"], told["completeness"], told["revisions"]), (audit["result"], audit["status"], audit["completeness"], audit["revisions"]))
        for path in (self.base, twin.parent):
            (path / "help/en/loans.md").write_text("# Borrow a book\n\nYou can borrow at most 9 books at a time.\n", encoding="utf-8")
        shapes = {"impact": (("--keep-nothing", "--limit", "20"), results._changed), "watch": ((), results._changed), "compare": ((), results._compared), "translations": ((), results._totals), "inventory": ((), results._totals)}
        for name, (more, shape) in shapes.items():
            with self.subTest(name):
                there, here = console(name, *more), self.check(name)["result"]
                self.assertEqual({k: here[k] for k in ("command", "completeness", "open", "gaps")}, {"command": name, "completeness": there["completeness"], "open": there["status"] == "findings", "gaps": len(there["diagnostics"])})
                self.assertEqual({k: v for k, v in here.items() if k not in ("command", "completeness", "open", "gaps")}, shape(type("Told", (), there)))
        self.assertTrue(here["numbers"] is not None)
        self.assertEqual(self.job("results.site", state="failed", project=self.id)["code"], 2)

    def test_what_would_change_keeps_nothing(self):
        self.check()
        self.write("help/en/loans.md", "# Borrow a book\n\nYou can borrow at most 9 books at a time.\n")
        def events() -> tuple:
            with Store.open(self.base / ".kazproof", readonly=True) as store:
                return store.last_event()
        before = events()
        self.assertTrue(self.check("impact")["result"]["numbers"]["changes"])
        self.assertEqual(events(), before)
        self.check("watch")
        self.assertNotEqual(events(), before)

    def test_only_checks_that_fit(self):
        self.assertEqual(self.status()["checks"], ["compare", "translations", "inventory"])
        self.write("project.toml", 'schema = 1\nproject = "x"\nlanguages = ["en"]\nas_of = "2027-07-02T00:00:00Z"\n[[sources]]\nid = "policy"\nkind = "files"\nroot = "policy"\nrole = "obligation"\n')
        self.assertEqual(self.status()["checks"], [])
        self.assertEqual(self.check()["outcome"]["command"], "audit")


class DefectTests(ResultCase):
    """Two failures that were in the program before the window met them."""

    def test_a_page_without_a_title_does_not_end_the_audit(self):
        self.write("help/en/evil.md", f"# {HOSTILE}\n\nReturn a book within 45 days.\n")
        self.cli("init", self.config)
        self.cli("audit", self.config, code=None)
        self.cli("audit", self.config, code=None)
        self.assertIn("There is no Arabic version of en/evil.md", self.cli("translations", self.config, code=None))

    def test_a_look_while_a_check_begins(self):
        """Another window can begin one between two questions to the store."""
        self.check()
        real = Store.ended

        def ended(store, *words, **given):
            found = real(store, *words, **given)
            if not started:
                with Store.open(self.config.parent / ".kazproof") as other:
                    started.append(other.start_run("audit", "f" * 64, owner="kim").id)
            return found
        started: list[str] = []
        Store.ended = ended
        self.addCleanup(setattr, Store, "ended", real)
        self.assertIsNotNone(self.status()["check"])
        self.assertTrue(started)
        self.assertEqual(self.status()["interrupted"]["operation"], "audit")

    def test_a_folder_in_place_of_a_file_is_refused(self):
        self.assertRaises(InvalidInput, plain_file, self.base / "help", 100)
        self.assertRaises(InvalidInput, plain_file, self.base / "help/en/loans.md", 10)
        self.assertTrue(plain_file(self.base / "help/en/loans.md", 1000))


class SpeedTests(ResultCase):
    def test_a_long_history_is_counted_once(self):
        self.check()
        calls, real = [], overview.standing
        overview.standing = lambda store: calls.append(1) or real(store)
        self.addCleanup(setattr, overview, "standing", real)
        listing._HELD.clear()
        first = self.status()
        self.assertEqual({k: v for k, v in self.status().items() if k not in STAMPS}, {k: v for k, v in first.items() if k not in STAMPS})
        self.assertEqual(len(calls), 1)
        self.write("help/en/loans.md", "# Borrow a book\n\nReturn a book within 40 days.\n")
        self.check()
        self.assertNotEqual(self.status()["check"], first["check"])
        self.assertEqual(len(calls), 2)


    def test_after_a_decision_only_what_is_new_is_read_again(self):
        """With tens of thousands of differences the overview took as long after every decision as the first time."""
        for n in range(20):
            self.write(f"help/en/more-{n}.md", f"# Borrow a book\n\nReturn a book within {40 + n} days.\n")
        self.check()
        read, real = [], stores.Store._checked
        self.addCleanup(setattr, stores.Store, "_checked", staticmethod(real))
        stores.Store._checked = staticmethod(lambda body, checksum, ref: read.append(ref) or real(body, checksum, ref))
        listing._HELD.clear()
        reader.Reader._known.clear()
        first = self.status()["waiting"]
        before = len(read)
        self.assertLess(before, 2 * len(set(read)))  # A record was read up to five times.
        item = next(x for x in self.ask("review.list", project=self.id, limit=200)["result"]["items"] if x["kind"] == "comparison")
        self.cli("review", "dismiss", self.config, item["id"], "--reason", "Both are right", "--actor", "rana")
        read.clear()
        again = self.status()["waiting"]
        self.assertLess(len(read), before / 3)
        self.assertEqual((again["decide"], again["kinds"]["comparison"]), (first["decide"] - 1, first["kinds"]["comparison"] - 1))


class TextTests(unittest.TestCase):
    """Whatever a command can say has its words in both languages."""

    def test_every_value_of_the_commands_has_a_text(self):
        numbers = {*comparing.WORK, "agrees", "unmatched", "uncovered", "repeated", "changes", "direct", "comparisons", "ended", "translated", "different", "not proven", "as written", *surface.STATES}
        wanted = {
            "state": listing.STATES, "filter": {listing.CHANGED, listing.OPEN}, "severity": r.SEVERITIES, "relation": (*comparing.WORK, "same", "agrees"), "role": r.QUESTIONS, "question": r.QUESTIONS, "verdict": get_args(r.Verdict),
            "sort": get_args(get_type_hints(r.Claim)["disposition"]), "change": listing.CHANGES, "run": listing.CHECKS, "number": {x.replace(" ", "_") for x in numbers}, "kind": {"finding", *reviewing.KINDS},
        }
        for language in ("en", "ar"):
            texts = json.loads((WEB / f"texts/results.{language}.json").read_text(encoding="utf-8"))
            missing = [f"{group}.{x}" for group, values in wanted.items() for x in values if f"results.{group}.{x}" not in texts]
            self.assertEqual(missing, [], language)

    def test_every_reason_for_a_gap_has_a_sentence(self):
        reasons = {x for folder in ("sources", "app/capture.py", "app/extracting.py") for p in ([PACKAGE / folder] if folder.endswith(".py") else (PACKAGE / folder).glob("*.py")) for x in re.findall(r'Gap\([^\n]*reason="(\w+)"', p.read_text(encoding="utf-8"))}
        self.assertLessEqual({"too_many_files", "language"}, reasons)
        reasons |= {INCOMPLETE, WITHHELD, UNRECOGNIZED, *get_args(get_type_hints(r.Artifact)["status"])} - {"captured", "binary"}
        reasons |= set(get_args(get_type_hints(r.Region)["status"])) - {"parsed"}
        known = re.findall(r'"([\w-]+)"', re.search(r"\bWHY = \[(.*?)\]", (WEB / "pages/results.js").read_text(encoding="utf-8"))[1])
        self.assertEqual(reasons - set(known), set())

    def test_styles_touch_no_page_of_another_area(self):
        """All styles are loaded together."""
        source = re.sub(r"/\*.*?\*/", "", (WEB / "looks/results.css").read_text(encoding="utf-8"), flags=re.DOTALL)
        rules = [x.strip() for x in re.findall(r"([^{}]+)\{(?!\s*\.)", source)]
        self.assertGreater(len(rules), 20)
        self.assertEqual([x for x in rules if not all(".results-" in part for part in re.split(r",(?![^(]*\))", x))], [])

    def test_the_page_names_only_texts_that_exist(self):
        source = (WEB / "pages/results.js").read_text(encoding="utf-8")
        texts, others = (json.loads((WEB / f"texts/results.{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
        self.assertEqual(list(texts), list(others))
        named = set(re.findall(r'"(results\.[\w.-]+)"', source))
        starts = {x for x in re.findall(r"`(results\.[\w.]+\.)\$", source)}
        asked = set(re.findall(r'\bask\("(results\.\w+)"', source))
        self.assertEqual({x for x in named - asked if x not in texts}, set())
        self.assertEqual({x for x in texts if x not in named and not x.startswith(tuple(starts)) and not re.sub(r"\.(about|kept|do)$", "", x) in named}, set(), "nobody shows these")
        for group in ("WHY", "REASONS", "CHECKS"):
            values = re.search(rf"\b{group} = \[(.*?)\]", source)[1]
            start = {"WHY": "why", "REASONS": "incomplete", "CHECKS": "more"}[group]
            self.assertEqual([x for x in re.findall(r'"([\w-]+)"', values) if f"results.{start}.{x}" not in texts], [])


@unittest.skipUnless(CHROME, "no browser on this computer")
class PageTests(ResultCase):
    """What a person sees and does, in a real browser."""

    def setUp(self):
        super().setUp()
        self.addCleanup(self.answered)
        self.page = Browser()
        self.addCleanup(self.page.__exit__, None, None, None)
        self.addCleanup(self.fine)

    def answered(self) -> None:
        """The browser is gone. What it asked last may still read the project, whose folder is removed next."""
        for thread in threading.enumerate():
            if "process_request_thread" in thread.name:
                thread.join(30)

    def fine(self) -> None:
        self.assertEqual(self.page.errors, [])
        self.assertEqual([x for x in self.page.asked if not x.startswith((f"http://127.0.0.1:{self.port}/", "about:", "data:", "blob:"))], [])

    def visit(self, rest: str = "", *, anew: bool = False) -> None:
        at, turn = f"/project/{self.id}{rest}", self.page.js("document.body.dataset.ready")
        if anew or not turn:
            self.page.open("about:blank")
            self.page.open(self.address(at))
            turn = None
        else:
            self.page.js(f"location.hash = {json.dumps('#' + at)}")
        until = time.monotonic() + 30
        while self.page.js("document.body?.dataset.ready ?? null") in (None, turn):
            self.assertEqual(self.page.errors, [])  # A script with a mistake never gets ready.
            self.assertLess(time.monotonic(), until, self.page.text())
            time.sleep(0.03)

    def standing(self, text: str, seconds: float = 20) -> None:
        """Until the page that is shown says this. The next one is built beside it for a moment."""
        self.page.wait(f"document.querySelector('.content:not(.coming) .results-standing')?.innerText.includes({json.dumps(text)})", seconds)

    def primaries(self) -> list[str]:
        return self.page.js("[...document.querySelectorAll('.content:not(.coming) button.primary')].map(x => x.innerText)")

    def slowly(self, seconds: float = 0.1) -> None:
        def wait(reason: str) -> None:
            time.sleep(seconds)
        stores.LISTENERS.insert(0, wait)
        self.addCleanup(stores.LISTENERS.remove, wait)

    def test_what_was_not_read_has_one_number(self):
        """The overview said 5 above and 7 beside it, because a linked file that is not there and a picture were only in the list."""
        self.spoil()
        self.write("help/en/two.html", "<p>Return a book within 44 days.</p><iframe src='a.html'></iframe><a href='gone.pdf'>All rules</a><img src='c.png'>")
        self.check()
        count = self.status()["unread"]
        self.assertGreater(count, 4)
        for language in ("en", "ar"):
            with self.subTest(language):
                self.home.set(language=language)
                self.visit(anew=True)
                own = json.loads((WEB / f"texts/results.{language}.json").read_text(encoding="utf-8"))
                self.assertEqual(own["results.incomplete.unread"], own["results.missed.count"])
                self.assertEqual(self.page.text(PAGE).count(own["results.missed.count"].format(count=count)), 2)
        self.fine()

    def test_languages_that_nobody_paired_lead_to_the_form(self):
        self.write("project.toml", self.config.read_text(encoding="utf-8").partition("[[translations]]")[0])
        self.check()
        for language in ("en", "ar"):
            texts = json.loads((WEB / f"texts/results.{language}.json").read_text(encoding="utf-8"))
            self.home.set(language=language)
            with Browser() as page:
                page.open(self.address(f"/project/{self.id}"))
                page.wait("!!document.querySelector('.results-pairs button')")
                self.assertIn(texts["results.pairs.none.about"], page.text(".results-pairs"))
                page.click(".results-pairs button")
                page.wait(f"location.hash === '#/project/{self.id}/settings/pairs'")
                page.wait("!!document.querySelector('main table')")
                self.assertEqual(page.errors, [])

    def test_what_is_better_than_before(self):
        """Somebody corrected a page. The overview names what no longer waits, and it does not count the corrected finding like one that is still wrong."""
        page, before = self.page, (self.base / "help/en/loans.md").read_text(encoding="utf-8")
        self.write("help/en/loans.md", "# Borrow a book\n\nYou can borrow at most 9 books at a time.\n\nReturn a book within 21 days.\n")
        self.check()
        left = self.status()["waiting"]
        self.assertEqual(left["corrected"], 0)
        self.write("help/en/loans.md", before)
        self.check()
        told = self.status()
        self.assertGreater(told["waiting"]["corrected"], 0)
        over = [x for x in told["since"]["listed_points"] if x["change"] == "over"]
        self.assertEqual(len(over), told["since"]["points"]["over"])
        self.assertEqual((told["waiting"]["decide"], told["waiting"]["correct"]), tuple(self.ask("review.list", project=self.id, limit=0)["result"]["counts"]["state"].get(x, 0) for x in ("waiting", "confirmed")))  # One number means one thing on both pages.
        for language, corrected in (("en", "Not wrong now, not verified: "), ("ar", "ليست خطأ الآن ولم يُتحقق منها: ")):
            self.home.set(language=language)
            self.visit(anew=True)
            self.assertIn(f"{corrected}{told['waiting']['corrected']}", page.text(PAGE))
            page.js("document.querySelectorAll('.results-over').forEach((x) => { x.open = true; })")
            self.assertEqual(page.js("document.querySelectorAll('.results-over li').length"), len(over))
            for x in over:
                self.assertIn(" ".join((x["text"] or x["path"]).split()), " ".join(page.text(".results-over").split()))

    def test_from_a_new_project_to_the_first_result(self):
        page = self.page
        self.visit()
        self.assertIn("Nothing was checked yet", page.text(".results-standing"))
        self.assertEqual(self.primaries(), ["Check now"])
        self.assertNotIn("No finding is open", page.text(PAGE))
        self.visit("/documents")
        self.assertIn("Waits for the next check", page.text("main"))
        self.visit("/documents/statements/")
        self.assertIn("Nothing was checked yet", page.text(".empty"))
        self.assertEqual(self.primaries(), ["Go to the overview"])
        page.click("button.primary")
        self.standing("Nothing was checked yet")
        page.click("button.primary", "Check now")
        self.standing("last check is incomplete", 60)
        self.assertIn("The check has ended", page.text("main"))
        self.assertEqual(self.primaries(), ["Let the AI judge"])
        told = self.status()
        self.assertIn(f"Findings: {told['waiting']['findings']}", page.text("main"))
        self.assertIn(f"Waiting for a decision: {told['waiting']['decide']}", page.text("main"))
        page.click(".foot a", "Look at the places by yourself")
        page.wait(f"location.hash === '#/project/{self.id}/review'")
        page.js("history.back()")
        self.standing("last check is incomplete")
        page.click("button.primary")
        page.wait(f"location.hash === '#/project/{self.id}/judge'")

    def test_stop_in_the_middle_and_continue(self):
        page = self.page
        begun, asked = threading.Event(), threading.Event()

        def hold(reason: str) -> None:
            """The first step after which something is unfinished takes until the button was heard. Otherwise the click can come just between the comparing and the auditing, and then nothing was interrupted."""
            if not begun.is_set() and self.begun():
                begun.set()
                asked.wait(60)
        stores.LISTENERS.insert(0, hold)
        self.addCleanup(stores.LISTENERS.remove, hold)
        self.visit()
        page.click("button.primary", "Check now")
        self.standing("is running")
        self.assertEqual(self.primaries(), ["Look again"])  # No second check beside the first.
        self.assertIn("This is the first check.", page.text(PAGE))
        self.assertTrue(begun.wait(60))
        page.click("#work button", "Stop")
        until = time.monotonic() + 60
        while not self.window.jobs.current.stop.is_set():
            self.assertLess(time.monotonic(), until)
            time.sleep(0.02)
        asked.set()
        self.standing("stopped before its end", 60)
        self.assertIn("You stopped the check", page.text("main"))
        self.assertIn("No document was changed", page.text("main"))
        self.assertEqual(self.primaries(), ["Continue"])
        page.click("button.primary", "Continue")
        self.standing("last check is incomplete", 90)
        self.assertIsNone(self.status()["interrupted"])

    def begun(self) -> bool:
        try:
            return bool(self.status()["interrupted"])
        except AssertionError:
            return False

    def test_work_that_ends_while_somebody_looks_at_another_page(self):
        self.slowly(0.02)
        self.visit()
        self.page.click("button.primary", "Check now")
        self.visit("/documents")
        self.page.wait("document.querySelector('#said')?.innerText.includes('The check has ended')", 60)
        self.assertIn("/documents", self.page.js("location.hash"))

    def test_every_page_in_both_languages_looks_and_widths(self):
        self.spoil()
        self.hurt()
        self.check()
        self.write("help/en/loans.md", "# Borrow a book\n\nReturn a book within 40 days.\n")
        self.check()
        pages = ("", "/documents", "/documents/list/state=refused+partly+unknown", "/documents/list/find=nowhere", "/documents/statements/", "/documents/statements/find=nowhere",
                 "/documents/file/help/en%2Floans.md/", "/documents/file/help/en%2Fscan.pdf/", "/documents/file/help/en%2Fevil.md/", "/documents/file/help/gone.md/")
        for language, dark, width in (("en", True, 1280), ("en", False, 400), ("ar", False, 1280), ("ar", True, 400)):
            self.ask("person.set", language=language, look="dark" if dark else "light")
            self.page.size(width)
            for number, rest in enumerate(pages):
                with self.subTest(rest, language=language, width=width):
                    self.visit(rest, anew=not number)
                    if not rest:
                        self.page.js("document.querySelector('details.more').open = true")
                    self.assertEqual(self.page.js("document.documentElement.dir"), "rtl" if language == "ar" else "ltr")
                    text = self.page.text("main")
                    self.assertNotRegex(text, r"results\.|undefined|\bnull\b|NaN|\[object|\{\w+\}")
                    self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), width)
                    self.assertEqual(self.page.js(NAMELESS), [])
                    self.assertEqual(self.page.js("document.querySelectorAll('.content:not(.coming) h1').length"), 1)
                    self.assertLessEqual(len(self.primaries()), 1)
                    # Whoever does not name the language of the page reads no word of the other one, except from documents and messages of the program.
                    if language == "ar":
                        self.assertEqual(self.page.js(FOREIGN), [])
                    if not rest:  # The cards of a column follow each other without a hole, and no empty row stands above them.
                        gaps = f"(() => {{ const by = {{}}; for (const x of document.querySelectorAll('{PAGE} .results-pair > .card')) {{ const r = x.getBoundingClientRect(); (by[Math.round(r.left)] ??= []).push(r); }} return Object.values(by).flatMap((all) => all.slice(1).map((r, n) => r.top - all[n].bottom)); }})()"
                        self.assertEqual([x for x in self.page.js(gaps) if not 0 <= x < 20], [])
                        self.assertTrue(self.page.js(f"(() => {{ const x = document.querySelector('{PAGE} .results-looking'); return x.innerText !== '' || x.offsetHeight === 0 || x.classList.contains('results-kept'); }})()"))
                    if rest == "/documents":  # Side by side if there is room, and one below the other if not.
                        self.assertEqual(self.page.js(f"getComputedStyle(document.querySelector('{PAGE} .results-files > li')).gridTemplateColumns.split(' ').length"), 1 if width == 400 else 3)

    def test_what_other_parts_of_the_program_tell_is_shown_if_it_is_there(self):
        """Documents that say themselves that they are replaced, and the closest sentence of a document that decides. Nothing stands there without them."""
        self.write("help/en/more.md", "# More\n\nThe reading room has 12 seats.\n\nOur cat sleeps on the counter.\n")
        self.check()
        near = {"source": "policy", "path": "lending.md", "line": 5, "at": "page 3 box 72 60 118 72", "language": "en", "text": "The hall offers room for 15 readers.", "score": "0.41"}
        aside = [{"source": "policy", "path": "lending-2019.md", "state": "archived", "told": "Replaced by the edition of March 2026.", "governs": True}, {"source": "help", "path": "en/loans.md", "state": "draft", "told": "", "governs": False}]
        whole, listed = overview.status, listing.statements

        def status(*given, **more):
            told = whole(*given, **more)
            return replace(told, result={**told.result, "aside": aside})

        def statements(*given, **more):
            told = listed(*given, **more)
            return replace(told, result={**told.result, "statements": [{**x, "closest": near} if "12 seats" in x["text"] else {k: v for k, v in x.items() if k != "closest"} for x in told.result["statements"]]})
        for language in ("en", "ar"):
            texts = {k: v for area in ("results", "review") for k, v in json.loads((WEB / f"texts/{area}.{language}.json").read_text(encoding="utf-8")).items()}
            self.ask("person.set", language=language)
            self.visit("", anew=True)
            self.assertNotIn(texts["results.aside.about"], self.page.text("main"))
            stated = self.status()["standing"]["stated"]
            self.assertGreaterEqual(stated, 1)
            self.assertIn(texts["results.incomplete.stated"].replace("{count}", str(stated)), self.page.text("main").replace("\u2068", "").replace("\u2069", ""))
            self.visit("/review/evidence/evidence")
            rows = self.page.js("[...document.querySelectorAll('.review-open')].map(x => x.innerText)")
            self.assertLess(next(n for n, x in enumerate(rows) if "12 seats" in x), next(n for n, x in enumerate(rows) if "cat sleeps" in x), "what can be wrong stands first")
            with patch.object(overview, "status", status), patch.object(listing, "statements", statements):
                self.visit("", anew=True)
                self.assertIn(texts["results.aside.about"], self.page.text("main"))
                self.assertIn("policy/lending-2019.md", self.page.text("main"))
                rows = self.page.js(f"[...document.querySelectorAll('.card')].find((x) => x.innerText.includes({json.dumps(texts['results.aside.about'])})).innerText")
                for part in (texts["results.aside.archived"], "Replaced by the edition of March 2026.", texts["results.aside.draft"]):
                    self.assertIn(part, rows)
                self.assertEqual(rows.count(texts["results.decides.not"]), 1, "only one of them would decide")
                self.visit("/review/evidence/evidence")
                for part in (texts["review.lack.closest"], near["text"], texts["review.lack.closest.about"], "policy/lending.md", split(near["at"], language)[1]):
                    self.assertIn(part, self.page.text("main"))
                self.assertEqual(self.page.js("document.querySelectorAll('.review-near').length"), 1)

    def test_with_what_to_begin_and_the_rule_beside_an_advice(self):
        """The overview says it with the number, the list has a heading for each kind of work, and `Correct this page` never stands without the words of the document that decides."""
        self.check()
        self.visit("", anew=True)
        self.assertEqual(self.page.js("document.querySelectorAll('.results-begin').length"), 0, "as long as something waits for the judge, that comes first")
        self.config.write_text(self.config.read_text(encoding="utf-8") + "\n[judge]\nenabled = false\n", encoding="utf-8")
        self.check()
        rule = "Only librarians can delete a member account."
        items = [x for x in self.ask("review.list", project=self.id, limit=200, state=["waiting"])["result"]["items"]]
        known = next(x for x in items if x["stage"] == "translation")
        cause = next(x["id"] for x in self.console("next", "--limit", "10")["result"]["items"] if any(p["finding"] == known["id"] for p in x.get("places", ())))
        for language in ("en", "ar"):
            texts = {k: v for area in ("results", "review", "correct") for k, v in json.loads((WEB / f"texts/{area}.{language}.json").read_text(encoding="utf-8")).items()}
            self.ask("person.set", language=language)
            self.visit("", anew=True)
            begin = self.status()["begin"]
            self.assertEqual(self.page.text(".results-begin p"), texts[f"results.begin.{begin['stage']}"].replace("{count}", str(begin["count"])))
            self.visit("/review")
            self.assertEqual(self.page.js("[...document.querySelectorAll('h3.review-stage')].map(x => x.innerText)"), [texts[f"review.stage_.{x}"] for x in dict.fromkeys(x["stage"] for x in items[:20])])
            self.visit(f"/review/finding/{known['id']}")
            self.assertIn(rule, self.page.text(".review-right"))
            self.visit(f"/correct/cause/{cause}")
            self.assertIn(texts["correct.rule"], self.page.text("main"))
            self.assertIn(rule, self.page.text("main"))

    def program_words(self) -> list[str]:
        """Latin sentences of the page that no document of the project holds and that nobody marked as English. A name in a sentence stands between signs of its own."""
        texts = self.page.js("""(() => {
          for (let n = 0; n < 4; n++) document.querySelectorAll('main details').forEach((x) => { x.open = true; });
          const found = [], walk = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT);
          while (walk.nextNode()) { const x = walk.currentNode; if (!x.parentElement.closest('[lang=en], code, kbd, option, time')) found.push(x.data); }
          return found; })()""")
        squash = lambda x: " ".join(re.sub(r"<[^>]*>|[#*`\[\]…]", " ", x).split())  # noqa: E731
        written = squash(" ".join(p.read_text(encoding="utf-8", errors="replace") for p in self.base.rglob("*") if p.suffix in (".md", ".toml", ".html") and ".kazproof" not in p.parts))
        return [x for x in texts if re.search(r"[A-Za-z]{2,}(?:[ ,]+[A-Za-z]{2,}){2}|\b(?:line|page|paragraph) \d", bare := re.sub(r"[\u2066\u2068][^\u2069]*\u2069", " ", x)) and squash(bare) not in written]

    def test_no_sentence_of_the_program_is_english_in_the_arabic_window(self):
        """On every page and piece. Only what is marked as the exact words of the program can be English."""
        self.write("help/ar/loans.md", (self.base / "help/ar/loans.md").read_text(encoding="utf-8").replace("21", "14"))
        self.check()
        self.write("help/en/new.md", "# Cards\n\nA lost card costs $5. Members can keep a book for 60 days.\n\nThe reading room breathes.\n")
        self.write("help/ar/new.md", "# البطاقات\n\nالبطاقة المفقودة تكلف 9 دولارات. يمكن للأعضاء الاحتفاظ بالكتاب لمدة 60 يومًا.\n")
        self.write("policy/lending.md", (self.base / "policy/lending.md").read_text(encoding="utf-8") + "\nMembers can keep a book for 30 days.\n")
        self.write("help/en/frame.html", "<!doctype html><html lang=en><title>Hours</title><body><h1>Hours</h1>\n<p>The hall opens at 9:00.</p>\n<iframe src='x.html'></iframe></body></html>")
        self.spoil()
        self.check()
        self.ask("person.set", language="ar", look="light", person="Rana")
        self.visit("", anew=True)
        new = [x for x in self.status()["since"]["listed_points"] if x["change"] == "new" and x["kind"] == "finding" and x["path"] == "ar/new.md"]
        self.assertTrue(new, "a difference between two languages is new")
        for x in new:
            self.assertNotIn("same", x["text"])
            self.assertIn(x["text"], (self.base / "help/ar/new.md").read_text(encoding="utf-8").replace("#", ""))
        self.assertNotIn("تقول", self.page.text(".results-points blockquote"))
        self.assertIn("9", self.page.text(".results-points"))
        found = self.ask("review.list", project=self.id, limit=200, state=["all"])["result"]["items"]
        pieces = [f"/review/{'again' if x['kind'] == 'recheck' else x['id'].split(':')[0].replace('occ', 'statement').replace('claim', 'statement')}/{x['id']}" for x in found]
        self.assertGreater(len(pieces), 5)
        self.assertEqual(self.program_words(), [])
        for rest in ("/documents", "/documents/statements", "/documents/file/help/en%2Fnew.md/", "/review", *(f"/review/evidence/{x}" for x in ("evidence", "agrees", "proof")), *pieces, "/correct", "/approve", "/care", "/reports", "/earlier",
                     *(f"/settings/{x}" for x in ("", "pairs", "languages", "words", "sources", "rules", "limits", "permissions"))):
            with self.subTest(rest):
                self.visit(rest)
                self.assertEqual(self.program_words(), [])

    def test_a_page_that_a_damaged_project_file_prevents_says_so_in_arabic(self):
        """The whole page is refused then, with the words of the program in the language of the window and the English ones below."""
        self.check()
        self.config.write_text(self.config.read_text(encoding="utf-8") + '\n[[internal]]\nid = "x"\nnames = ["y"]\n', encoding="utf-8", newline="\n")
        self.ask("person.set", language="ar", look="light")
        self.visit("/review", anew=True)
        self.assertIn("تعذّرت قراءة ملف المشروع", self.page.text("main .state, main .k-state, main [class*=state]"))
        self.assertRegex(self.page.text("main .k-program"), "ينقص الإعداد .*internal\\[0\\]\\.reason")
        self.assertEqual(self.page.text("main [lang=en]"), "missing internal[0].reason")
        self.assertEqual(self.page.js(FOREIGN), [])
        self.ask("person.set", language="en", look="light")
        self.visit("/review", anew=True)
        self.assertEqual(self.page.text("main").count("missing internal[0].reason"), 1)

    def test_a_statement_with_many_points_stays_short(self):
        """The sentence that decides stands against every page that says something else."""
        for n in range(9):
            self.write(f"help/en/more-{n}.md", f"# Borrow a book\n\nReturn a book within {40 + n} days.\n")
        self.check()
        source, path = "policy", "lending.md"
        open_ = max(len(x["open"]) for x in self.ask("results.statements", project=self.id, source=source, path=path)["result"]["statements"])
        self.assertGreater(open_, 6)
        self.visit(f"/documents/file/{source}/{path}/")
        self.assertEqual(self.page.js(f"Math.max(...[...document.querySelectorAll('{PAGE} .results-points > li')].map((x) => x.querySelectorAll('a[aria-label]').length))"), 5)
        self.assertIn(f"More: {open_ - 5}\n", self.page.text(PAGE))

    def test_a_confirmed_finding_leads_to_the_corrections(self):
        """The number of the overview, the number beside the list and the way that is offered say the same."""
        self.check()
        items = lambda: self.ask("review.list", project=self.id, limit=200)["result"]["items"]
        found = [x["id"] for x in items() if x["kind"] == "finding"]
        beside = "Number(document.querySelector('#side .count > span')?.innerText ?? 0)"
        for ident in ("", *found):
            if ident:
                self.cli("review", "triage", self.config, ident, "--status", "triaged", "--reason", "Seen", "--actor", "rana")
            self.visit(anew=True)
            self.page.wait(f"{beside} === {len(items())}")
            self.assertIn(f"Waiting for a decision: {len(items())}\n", self.page.text("main"))
        self.assertIn(f"Confirmed, now in the corrections: {len(found)}\n", self.page.text("main"))
        for item in items():
            self.cli("review", "dismiss", self.config, item["id"], "--reason", "Both are right", "--actor", "rana", code=None)
        self.visit(anew=True)
        self.assertNotIn("Waiting for a decision", self.page.text("main"))
        where = self.ask("results.documents", project=self.id, states=["open"])["result"]["documents"][0]
        self.visit(f"/documents/file/{where['source']}/{where['path'].replace('/', '%2F')}/")
        self.assertIn("Go to the corrections", self.page.text(PAGE))
        self.assertNotIn("Show what waits", self.page.text(PAGE))

    def test_the_first_result_counts_as_review_and_the_overview_do(self):
        """The page said 14 differences and four parts that were not read, Review had other numbers, and the four parts were two files."""
        self.spoil()
        self.write("help/en/two.html", "<p>Return a book within 44 days.</p><iframe src='a.html'></iframe><iframe src='b.html'></iframe><img src='c.png'>")
        for n in range(4):
            self.write(f"help/en/more-{n}.md", f"# Borrow a book\n\nReturn a book within {40 + n} days.\n")
        found, told = self.job("projects.first", project=self.id)["result"], self.status()
        counts = self.ask("review.list", project=self.id, limit=0)["result"]["counts"]
        self.assertEqual((found["findings"], found["differences"]), (counts["kind"]["finding"], counts["kind"]["comparison"]))
        self.assertEqual(found["findings"] + found["differences"] + found["questions"], counts["state"]["waiting"])
        self.assertEqual((found["points"], found["unread"]), (told["waiting"]["relations"], told["unread"]))
        files = [(x["source"], x["path"]) for x in found["files"]]
        self.assertEqual((len(files), len(set(files))), (told["unread"],) * 2)
        self.assertEqual(found["gaps"], [])
        for item in self.ask("review.list", project=self.id, limit=200)["result"]["items"]:
            if item["kind"] == "finding":
                self.cli("review", "triage", self.config, item["id"], "--status", "triaged", "--reason", "Seen", "--actor", "rana")
        again, counts = self.job("projects.first", project=self.id)["result"], self.ask("review.list", project=self.id, limit=0)["result"]["counts"]  # “Check again” on the same page, after some decisions.
        self.assertEqual((again["decide"], again["questions"], again["findings"]), (counts["state"]["waiting"], found["questions"], found["findings"]))
        for x in found["files"]:
            self.assertEqual([y for n, y in enumerate(x["why"]) if y in x["why"][:n]], [], x["path"])  # Two frames of one line are one reason.

    def test_findings_that_wait_are_named_apart_from_the_corrections(self):
        for n in range(3):
            self.write(f"help/en/more-{n}.md", f"# Borrow a book\n\nReturn a book within {40 + n} days.\n")
        self.check()
        items = self.ask("review.list", project=self.id, limit=200)["result"]["items"]
        found = [x["id"] for x in items if x["kind"] == "finding"]
        self.assertGreater(len(found), 1)
        self.cli("review", "triage", self.config, found[0], "--status", "triaged", "--reason", "Seen", "--actor", "rana")
        waits = self.status()["waiting"]
        open_, differences = waits["findings"] - waits["correct"] - waits["corrected"], waits["kinds"]["comparison"]
        self.assertGreater(min(open_, differences, waits["correct"]), 0)
        others = waits["decide"] - open_ - differences
        for language, part, above in (("en", "Findings waiting for a decision: {}", "Of these, findings: {}, differences: {}, other questions: {}"), ("ar", "الملاحظات التي تنتظر قرارًا: {}", "منها الملاحظات: {}، والاختلافات: {}، والأسئلة الأخرى: {}")):
            self.home.set(language=language)
            self.visit(anew=True)
            self.assertIn(part.format(open_), self.page.text(PAGE).splitlines())
            self.assertIn(above.format(open_, differences, others), self.page.text(PAGE).splitlines())

    def test_a_complete_check_does_not_hide_its_findings(self):
        """Every question can have an answer while a finding still waits for somebody."""
        for name in ("policy", "product", "help"):
            shutil.rmtree(self.base / name)
        self.write("policy/loans.md", "# Loans\n\nReturn a book within 21 days.\n")
        self.write("help/en/loans.md", "# Loans\n\nReturn a book within 30 days.\n")
        shutil.copytree(EXAMPLE / "product", self.base / "product")
        self.check()
        for item in self.ask("review.list", project=self.id, limit=200)["result"]["items"]:
            if item["kind"] == "comparison":
                self.cli("review", "accept", self.config, item["id"], "--reason", "The rule counts", "--actor", "rana")
        self.check()
        told = self.status()
        self.assertEqual((told["complete"], told["waiting"]["findings"], told["files"].get("waiting", 0)), (True, 2, 0))
        words = lambda: self.page.text(PAGE)
        for language, wrong, right, plain in (("en", "no question is open", "The findings below wait for a person.", "The last check is complete"), ("ar", "ولا يوجد سؤال مفتوح", "تنتظر الملاحظات أدناه المتابعة.", "آخر فحص مكتمل")):
            self.home.set(language=language)
            self.visit(anew=True)
            self.assertIn(plain, words())
            self.assertIn(right, words())
            self.assertNotIn(wrong, words())
        for item in self.ask("review.list", project=self.id, limit=200)["result"]["items"]:
            self.cli("review", "triage", self.config, item["id"], "--status", "deferred", "--until", "2099-01-01T00:00:00Z", "--reason", "Both are right", "--actor", "rana")
        self.visit(anew=True)
        self.assertNotIn("تنتظر الملاحظات أدناه المتابعة.", words())

    def test_documents_that_wait_for_the_next_check_were_not_read(self):
        """`kazproof audit` alone reads no statement out of them, so neither the overview nor a report may call that complete."""
        for name in ("policy", "product", "help"):
            shutil.rmtree(self.base / name)
        shutil.copytree(ROOT / "examples/journey", self.base, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".kazproof"))
        self.id = self.known()
        self.cli("init", self.config)
        self.cli("audit", self.config, code=None)
        told = self.status()
        self.assertEqual((told["complete"], told["files"]["waiting"], told["reach"], told["standing"]["waiting_pages"]), (True, 5, "waiting", 3))
        for language in ("en", "ar"):
            self.home.set(language=language)
            self.visit(anew=True)
            said, own = self.page.text(PAGE), json.loads((WEB / f"texts/results.{language}.json").read_text(encoding="utf-8"))
            for key in ("now.complete", "now.complete.about", "now.complete.findings", "now.incomplete.about", "missed.none"):
                self.assertNotIn(own[f"results.{key}"], said)
            self.assertIn(own["results.now.incomplete"], said)
            self.assertEqual(said.count(own["results.incomplete.waiting"].format(count=5)), 2)  # Also under "What was not read", which said that every document was.
            self.assertIn(own["results.now.incomplete.waiting"], said)
            reports = json.loads((WEB / f"texts/reports.{language}.json").read_text(encoding="utf-8"))
            self.page.js(f"location.hash = '/project/{self.id}/reports'")
            self.page.wait(f"document.querySelector('#page').innerText.includes({json.dumps(reports['reports.waiting'])})")
            self.assertNotIn(reports["reports.complete"], self.page.text(PAGE))

    def hurt(self) -> None:
        self.write("help/en/evil.md", f"# {HOSTILE}\n\nReturn a <b>book</b> within 45 days.\n\nThe {LONG} is \u202egnol\u202c for 3 days.\n")
        self.write("help/en/\u202efdp.md", "# Turned\n\nReturn a book within 46 days.\n")

    def test_texts_and_names_of_documents_stay_texts(self):
        self.hurt()
        self.check()
        for rest in ("", "/documents", "/documents/statements/", "/documents/file/help/en%2Fevil.md/"):
            with self.subTest(rest):
                self.visit(rest)
                self.assertEqual(self.page.js("[typeof window.hurt, document.querySelectorAll('.content:not(.coming) img, main b, main script').length]"), ["undefined", 0])
        self.page.js("document.querySelector('details.more').open = true")
        self.page.wait("!!document.querySelector('details.more li')")
        self.assertIn("Return a book within 45 days.", self.page.text("details.more"))
        self.visit("/documents")
        self.assertIn("en/\u2039202E\u203afdp.md", self.page.text("main"))  # A sign that turns the name is visible.
        self.page.click(".content:not(.coming) a", "help/en/\u2039202E\u203afdp.md")
        self.page.wait("document.querySelector('.content:not(.coming) blockquote')?.innerText.includes('46 days')")

    def test_search_pages_and_the_way_back(self):
        page = self.page
        for number in range(120):
            self.write(f"help/en/many/page-{number:03}.md", f"# Page {number}\n\nA card costs {number} euros.\n")
        self.check()
        self.visit("/documents")
        names = "[...document.querySelectorAll('.content:not(.coming) .results-files > li a')].map(x => x.innerText)"
        first = page.js(names)
        self.assertEqual(len(first), 50)
        page.click(".content:not(.coming) nav button", "Next")
        page.wait("document.querySelector('.content:not(.coming) nav p')?.innerText.startsWith('51 to 100')")
        self.assertFalse(set(first) & set(page.js(names)))
        page.fill(".content:not(.coming) input[type=search]", "PAGE-11")
        page.press("Enter")
        page.wait("document.querySelectorAll('.content:not(.coming) .results-files > li').length === 10")
        self.assertEqual(page.js("document.querySelector('.content:not(.coming) input[type=search]').value"), "PAGE-11")
        page.click(".content:not(.coming) a", "help/en/many/page-117.md")
        page.wait("document.querySelector('.content:not(.coming) blockquote')?.innerText.includes('117 euros')")
        page.js("history.back()")
        page.wait("document.querySelectorAll('.content:not(.coming) .results-files > li').length === 10")
        page.fill(".content:not(.coming) select", "refused")
        page.wait("!!document.querySelector('.content:not(.coming) .empty')")
        self.assertIn("No document fits", page.text(".empty"))
        page.click(".empty button", "Show all")
        page.wait("document.querySelectorAll('.content:not(.coming) .results-files > li').length === 50")
        self.visit("/documents/statements/find=117")
        self.assertEqual(page.js("[...document.querySelectorAll('.content:not(.coming) blockquote')].map(x => x.innerText)"), ["A card costs 117 euros."])

    def test_what_is_stored_is_shown_before_the_files_were_looked_at(self):
        self.check()
        self.write("help/en/loans.md", "# Borrow a book\n\nReturn a book within 40 days.\n")
        real, ready = listing.look, threading.Event()
        listing.look = lambda *given: ready.wait(60) and real(*given)
        self.addCleanup(ready.set)
        self.addCleanup(setattr, listing, "look", real)
        for rest, news in (("", "Something changed since the last check"), ("/documents", "Changed since the last check: 1"), ("/documents/file/help/en%2Floans.md/", "Changed The answers below")):
            with self.subTest(rest):
                ready.clear()
                self.visit(rest)
                self.assertIn("Looking whether a file changed", self.page.text(".results-looking"))
                self.assertNotIn(news, self.page.text(PAGE))
                self.page.js(f"document.querySelector('{PAGE} .results-looking + div :is(a, button)').focus()")
                ready.set()
                self.page.wait(f"document.querySelector('{PAGE} .results-looking').innerText.includes('Something changed')")
                self.assertTrue(self.page.js(f"!!document.activeElement.closest('{PAGE} .results-looking + div')"))
                self.page.click(f"{PAGE} .results-looking button")
                self.page.wait(f"document.querySelector('{PAGE}').innerText.includes({json.dumps(news)})")
                self.assertEqual(self.page.text(".results-looking"), "")

    def test_a_statement_leads_to_its_problem(self):
        self.write("help/en/fast.md", "# Fast\n\nReturn a book within 45 days.\n")
        self.check()
        self.visit("/documents/file/help/en%2Ffast.md/")
        row = self.ask_("statements", source="help", path="en/fast.md")["result"]["statements"][0]
        self.assertEqual(self.page.js("[...document.querySelectorAll('.content:not(.coming) .results-points a')].map(x => x.getAttribute('href'))"), [f"#/project/{self.id}/review/{x['kind']}/{x['id']}" for x in row["open"]])
        self.assertTrue(row["open"])

    def test_a_damaged_state_says_what_is_kept_and_what_to_do(self):
        self.check()
        (self.base / ".kazproof" / database.FILE).write_bytes(b"damaged" * 500)
        for rest in ("", "/documents", "/documents/statements/", "/documents/file/help/en%2Floans.md/"):
            with self.subTest(rest):
                self.visit(rest)
                text = self.page.text("main")
                self.assertIn("The stored data of this project cannot be read", text)
                self.assertIn("Your documents were not changed.", text)
                self.assertIn("Look at the stored data", text)
                self.assertNotIn("Supported", text)
                self.assertEqual(self.page.js(f"[...document.querySelectorAll('{PAGE} [lang=en]')].map(x => [x.dir, x.innerText.includes('database')])"), [["ltr", True]])

    def test_a_damaged_project_file_is_no_damage_of_the_stored_data(self):
        """Two pages offered an empty state for it, and a third one said that nothing was checked. Only the text of the file has to be put right."""
        self.check()
        whole = self.config.read_text(encoding="utf-8")
        places = ("", "/documents", "/documents/statements/", "/documents/file/help/en%2Floans.md/", "/review", "/correct", "/reports", "/earlier", "/approve", "/settings")
        for language, words in (("en", ("The project file cannot be read. No check is possible until it is corrected.", "The history and your documents are not affected", "Open the text")), ("ar", None)):
            self.home.set(language=language)
            told = words or [json.loads((ROOT / "src/kazproof/interfaces/window/web/texts/reports.ar.json").read_text(encoding="utf-8"))[f"reports.set.damaged{x}"] for x in ("", ".next", ".go")]
            for rest in places:
                with self.subTest(rest, language=language):
                    self.write("project.toml", whole + "\n[[nonsense\n")
                    self.visit(rest, anew=True)
                    text = self.page.text(PAGE)
                    for part in told:
                        self.assertIn(part, text)
                    for wrong in ("stored data", "empty state", "Nothing was checked", "البيانات المحفوظة", "بحالة فارغة"):
                        self.assertNotIn(wrong, text)
                    self.assertEqual(self.primaries(), [told[2]])
                    self.write("project.toml", whole)
                    self.visit(rest, anew=True)
                    self.assertNotIn(told[0], self.page.text(PAGE))
        self.write("project.toml", whole + "\n[[nonsense\n")
        self.visit("/reports", anew=True)
        self.page.click(f"{PAGE} button.primary", told[2])
        self.page.wait(f"location.hash.endsWith('/settings/text') && !!document.querySelector('{PAGE} textarea')")

    def test_checks_of_their_own(self):
        self.check()
        self.write("help/en/loans.md", "# Borrow a book\n\nReturn a book within 40 days.\n")
        self.visit()
        self.page.js("document.querySelector('details.more').open = true")
        self.assertEqual(self.page.js("[...document.querySelectorAll('.content:not(.coming) .results-checks button')].map(x => x.innerText)"),
                         ["Check what changed", "Show what would change", "Compare the documents", "Compare the translations", "Find unexplained names", "Look at the project file"])
        self.page.click(".content:not(.coming) .results-checks button", "Show what would change")
        self.page.wait("document.querySelector('.content:not(.coming) .results-checks')?.innerText.includes('Nothing was stored')", 60)
        self.assertEqual(self.status(now=True)["now"]["files"], {"changed": 1})
        self.page.click(".content:not(.coming) .results-checks button", "Check what changed")
        self.page.wait("document.querySelector('.content:not(.coming) .results-checks')?.innerText.includes('The result is stored')", 60)
        self.assertEqual(self.status(now=True)["now"]["files"], {})
        self.page.click(".content:not(.coming) .results-checks button", "Look at the project file")
        self.page.wait("document.querySelector('.content:not(.coming) .results-checks')?.innerText.includes('Sources: 3')")

    def test_with_the_keyboard_alone(self):
        self.visit()
        for _ in range(40):
            self.page.press("Tab")
            if self.page.js("document.activeElement.matches('.content:not(.coming) button.primary')"):
                break
        self.assertTrue(self.page.js("document.activeElement.matches('.content:not(.coming) button.primary') && getComputedStyle(document.activeElement).outlineStyle !== 'none'"))
        self.page.press("Enter")
        self.standing("last check is incomplete", 60)


if __name__ == "__main__":
    unittest.main()
