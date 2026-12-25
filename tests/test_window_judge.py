"""The page of the AI judge: what it says in each state, in both languages."""
from __future__ import annotations

from dataclasses import replace
from functools import partial
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import judge_queue, judge_run
from kazproof.app.auditing import assessor, evaluated
from kazproof.app.workspace import open_store
from kazproof.domain.wire import utc_text
from kazproof.interfaces import cli
from kazproof.interfaces.window import server
from kazproof.interfaces.window.actions import PROJECT
from kazproof.project import load_project
from kazproof.storage.store import system_clock
from support import judged
from support.browser import CHROME, Browser
from support.desk import EN, KEPT, DeskCase
from support.models import Fake
from support.pretending import Pretending
from support.project import source_toml
from support.window import WindowCase

TEXTS = {x: json.loads((server.WEB / "texts" / f"judge.{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar")}
PICTURES = os.environ.get("KAZPROOF_PICTURES")  # a folder for pictures of every state, for whoever wants to look at them


def say(name: str, language: str = "en", **values: object) -> str:
    text = TEXTS[language][f"judge.{name}"]
    for key, value in values.items():
        text = text.replace(f"{{{key}}}", str(value))
    return text


def rule(program: Path) -> str:
    """A permission file for an invented model. `program` is never started."""
    return f"schema = 1\nproject = \"sample-help\"\n\n[[assistance]]\nname = \"helper\"\nkind = \"command\"\nmodel = \"invented\"\nretention = \"Nothing is kept.\"\ncost = \"1.00\"\ncurrency = \"USD\"\nprice_input = \"2\"\nprice_output = \"10\"\ncommand = [{json.dumps(str(program))}]\nsources = [\"help\", \"policy\", \"product\"]\npurposes = [\"judge\"]\nuntil = \"2099-12-31\"\ncalls = 5\ninput_tokens = 1000000\noutput_tokens = 1000000\n"


class JudgedCase(Pretending, WindowCase, DeskCase):
    """The library of `DeskCase`, and an invented agent that knows some answers by heart."""

    def setUp(self):
        super().setUp()
        self.pretend()
        self.home.set(person="Rana")
        self.project = self.known()

    def status(self) -> dict:
        return self.ask("judge.status", project=self.project)

    def item(self, text: str) -> dict:
        """As it stands in its package, wherever it comes in the queue."""
        project = load_project(self.config)
        with open_store(project) as store:
            maker = judge_queue.Maker(store, project, assessor(store, project, evaluated(store)["moment"]))
            found = next((x for w in judge_queue.queue(store) if text in (x := maker.make(w))["statement"]["text"]), None)
        self.assertIsNotNone(found, f"{text} does not wait for the judge")
        return found

    def answer(self, text: str, verdict: str, *, agent: str = "Claude", code: int = 0, **more) -> dict:
        found = self.item(text)
        said = {"id": found["id"], "revision": found["revision"], "verdict": verdict, "reason": f"Looked at it: {verdict}.", **more}
        return self.result("judge", "record", self.config, "--answers", json.dumps([said]), "--agent", agent, code=code)

    def wrong(self, text: str = EN, **more) -> dict:
        return self.answer(text, "contradicted", **{"proof": [{"file": "policy/lending.md", "line": 3, "quote": "A book is returned within 21 days."}], "change": "page", "severity": "High", "cause": "former loan period", **more})

    def outside(self) -> Path:
        """What this person allows lies outside of the project, where no project can write it."""
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        self.window.home = type(self.home)(Path(other.name).resolve())
        self.window.home.remember(self.config)
        self.window.home.set(person="Rana")
        self.window.execute = partial(cli.pressed, self.window.home)
        return self.window.home.permissions_place(self.config)

    def permit(self) -> Path:
        place = self.outside()
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text(rule(place.parent / "helper"), encoding="utf-8")
        return place

    def answers(self, which: str = "wrong") -> list[dict]:
        return [x for g in self.ask("judge.answers", project=self.project, which=which)["groups"] for x in g["shown"]]


class ActionTests(JudgedCase):
    """Every button gives what the command gives."""

    def test_the_numbers_are_those_of_the_console(self):
        told = self.status()
        said = self.result("judge", "status", self.config)
        self.assertEqual((told["on"], told["judged"], told["left"]), (said["on"], said["judged"], said["waiting"]["total"]))
        self.assertGreater(told["left"], 3)
        self.wrong()
        now = self.status()
        self.assertEqual((now["judged"], now["left"], now["agents"][0]["name"], now["agents"][0]["answers"], now["answers"]["wrong"]), (1, told["left"] - 1, "Claude", 1, 1))
        self.assertIsNotNone(now["last"])
        self.assertEqual(self.ask("results.status", project=self.project)["result"]["judge"]["judged"], 1)

    def test_the_text_is_that_of_the_console(self):
        for language in ("en", "ar"):
            text = self.ask("judge.text", project=self.project, language=language)["result"]["text"]
            self.assertEqual(text, "\n".join(cli.pressed(self.home, self.config, ["agent", "prompt", "work", "--task=judge", PROJECT, "--in", language]).lines))
            self.assertIn("judge next", text)
            self.assertIn("judge record", text)
            self.assertNotIn(self.window.key, text)

    def test_an_answer_with_everything_that_a_person_needs(self):
        self.wrong()
        one, = self.answers()
        self.assertEqual((one["text"], one["place"], one["verdict"], one["severity"], one["change"], one["cause"], one["agent"], one["agree"]), (EN, "help/en/loans.md:5", "contradicted", "High", "page", "former loan period", "Claude", "confirm"))
        self.assertEqual([(p["place"], p["text"]) for p in one["proof"]], [("policy/lending.md:3", "A book is returned within 21 days.")])
        self.assertIn("30", "".join(x["text"] for x in one["pieces"] if x["marked"]))
        self.assertIn("21", "".join(x["text"] for x in one["proof"][0]["pieces"] if x["marked"]))
        self.assertEqual("".join(x["text"] for x in one["pieces"]), one["text"])
        self.assertEqual(one["rules"]["says"], "conflict")
        shown = self.ask("review.show", project=self.project, id=one["piece"])["result"]
        self.assertEqual((shown["who"], shown["judged"]["verdict"], shown["judged"]["id"]), ("ai", "contradicted", one["id"]))

    def test_one_cause_is_one_line_with_all_of_its_places(self):
        self.wrong()
        self.wrong(KEPT, proof=[{"file": "product/settings.toml", "line": 2, "quote": "days = 14"}], change="code", severity="Critical")
        told = self.ask("judge.answers", project=self.project, which="wrong")
        self.assertEqual((told["causes"], told["places"], told["groups"][0]["severity"]), (1, 2, "Critical"))
        self.assertEqual([x["severity"] for x in told["groups"][0]["shown"]], ["Critical", "High"])

    def test_who_judged_can_be_chosen_in_the_list(self):
        count = lambda **given: self.ask("review.list", project=self.project, **given)["result"]  # noqa: E731
        before = count()
        self.assertEqual({x["who"] for x in before["items"]}, {"rules"})
        self.assertEqual(before["counts"]["judged"], {"waiting": before["found"]})
        self.wrong()
        self.answer("Our shelves", "insufficient", looked=["product/notes.md"])
        told = count()
        self.assertEqual({k: told["counts"]["judged"].get(k) for k in ("ai", "nothing")}, {"ai": count(judged=["ai"])["found"], "nothing": 1})
        self.assertEqual({x["who"] for x in count(judged=["ai"])["items"]}, {"ai"})
        self.assertEqual({x["who"] for x in count(judged=["waiting"])["items"]}, {"rules"})
        self.assertEqual(count(judged=["person"])["found"], 0)

    def test_a_person_agrees(self):
        self.wrong()
        one, = self.answers()
        self.job("judge.agree", project=self.project, id=one["piece"], how=one["agree"])
        after, = self.answers()
        self.assertEqual((after["person"]["by"], after["agree"]), ("Rana", ""))
        self.assertEqual(self.ask("review.show", project=self.project, id=one["piece"])["result"]["status"], "triaged")

    def test_a_person_agrees_with_every_kind_of_answer(self):
        """Also where nothing has to change, and nobody has to think of a verdict."""
        for text, verdict, which, more in ((EN, "supported", "true", {"proof": [{"file": "policy/lending.md", "line": 3, "quote": "A book is returned within 21 days."}]}), ("Our shelves", "no_claim", "noclaim", {}), (KEPT, "insufficient", "nothing", {"looked": ["product/notes.md"]}),
                                           ("The title of", "partial", "partial", {"proof": [{"file": "policy/lending.md", "line": 5, "quote": "at most 80 characters"}], "parts": [{"subject": "title", "verdict": "supported", "reason": "Both"}]})):
            with self.subTest(verdict):
                self.answer(text, verdict, **more)
                one = next(x for x in self.answers(which) if text in x["text"])
                self.assertEqual(one["agree"], verdict)
                self.job("judge.agree", project=self.project, id=one["decision"], how=one["agree"], seen=one["seen"])
                after = next(x for x in self.answers(which) if text in x["text"])
                self.assertEqual((after["person"]["by"], after["person"]["verdict"]), ("Rana", verdict))

    def test_what_changed_since_the_page_was_shown_is_not_decided(self):
        self.wrong()
        one, = self.answers()
        self.answer(KEPT, "no_claim")
        self.job("judge.overrule", project=self.project, id=one["decision"], how="supported", reason="First", seen=one["seen"])
        self.job("judge.overrule", project=self.project, id=one["decision"], how="insufficient", reason="Second", seen=one["seen"], state="failed")
        self.assertEqual(self.answers("overruled")[0]["person"]["reason"], "First")

    def test_a_person_overrules_and_wins(self):
        self.wrong()
        one, = self.answers()
        self.assertIn("say why", self.job("judge.overrule", project=self.project, id=one["decision"], how="supported", reason=" ", state="failed")["error"])
        self.job("judge.overrule", project=self.project, id=one["decision"], how="supported", reason="The rule is about new books")
        self.assertEqual(self.answers(), [])
        after, = self.answers("overruled")
        self.assertEqual((after["person"]["by"], after["person"]["reason"], after["verdict"]), ("Rana", "The rule is about new books", "contradicted"))
        self.assertEqual(self.status()["answers"]["overruled"], 1)
        found = self.ask("review.show", project=self.project, id=one["piece"])["result"]
        self.assertEqual((found["status"], found["note"]), ("withdrawn", "A person overruled the AI. The rule is about new books"))  # Nothing was corrected, so nobody has to verify anything.
        self.assertRaises(AssertionError, self.item, EN)  # The judge does not get it again.

    def test_nobody_decides_without_a_name(self):
        self.wrong()
        one, = self.answers()
        self.home.set(person="")
        for name, more in (("judge.agree", {}), ("judge.overrule", {"reason": "No"})):
            self.assertIn("who you are", self.job(name, project=self.project, id=one["decision"], how="supported", state="failed", **more)["error"])

    def test_the_switch(self):
        self.wrong()
        self.job("judge.switch", project=self.project, on=False)
        told = self.status()
        self.assertEqual((told["on"], told["left"], told["answers"]["wrong"]), (False, 0, 0))
        self.assertIn("enabled = false", self.config.read_text(encoding="utf-8"))
        self.assertEqual({x["who"] for x in self.ask("review.list", project=self.project)["result"]["items"]}, {None})  # As it was without an AI.
        self.assertFalse(self.ask("judge.text", ok=False, project=self.project, language="en")["ok"])
        self.job("judge.switch", project=self.project, on=True)
        self.assertEqual(self.status()["answers"]["wrong"], 1)

    def test_a_refused_answer_is_told_and_the_place_still_waits(self):
        left = self.status()["left"]
        self.wrong(proof=[{"file": "policy/lending.md", "line": 3, "quote": "A book is returned within 12 days."}], code=3)
        told = self.status()
        self.assertEqual((told["left"], told["refused"]["count"], told["judged"]), (left, 1, 0))
        self.assertIn("does not stand", told["refused"]["reasons"][0])

    def test_a_document_that_changed_waits_again(self):
        self.wrong()
        self.write("policy/lending.md", "# Lending\n\nA book is returned within 28 days.\n")
        self.assertFalse(self.status()["outdated"])  # Nobody has read the document again yet.
        self.cli("watch", self.config, code=None)
        told = self.status()
        self.assertEqual((told["changed"], told["answers"]["wrong"]), (1, 0))

    def test_no_model_is_asked_before_a_person_agreed(self):
        self.assertEqual(self.ask("judge.models", project=self.project)["models"], [])
        place = self.permit()
        one, = self.ask("judge.models", project=self.project)["models"]
        self.assertEqual((one["name"], one["agreed"], one["calls"], one["cost"]), ("helper", "", 5, "1.00"))
        self.assertIn("nobody agreed", self.job("judge.run", project=self.project, model="helper", state="failed")["error"])
        self.assertIn("changed since", self.job("judge.agreed", project=self.project, model="helper", terms="other", state="failed")["error"])
        self.job("judge.agreed", project=self.project, model="helper", terms=one["terms"])
        self.assertTrue(self.ask("judge.models", project=self.project)["models"][0]["agreed"])
        place.write_text(rule(place.parent / "helper").replace('"1.00"', '"9.00"'), encoding="utf-8")  # It may cost more now, so the person is asked again.
        self.assertEqual(self.ask("judge.models", project=self.project)["models"][0]["agreed"], "")
        self.assertIn("nobody agreed", self.job("judge.run", project=self.project, model="helper", state="failed")["error"])

    def test_a_program_judges_after_one_yes(self):
        place, chosen = self.outside(), {"program": "claude", "model": "claude-haiku-5-5", "effort": "low", "requests": 50}
        told = self.ask("judge.programs", project=self.project)
        self.assertEqual((told["chosen"], told["former"], told["sources"]), ("claude", None, ["policy", "help", "product"]))
        self.assertNotIn(str(self.programs), json.dumps(told))
        first = self.ask("judge.first", project=self.project, **chosen)["text"]
        self.assertIn("You are the judge", first)
        self.assertFalse(place.exists())  # Whoever only looks allows nothing.
        self.assertIn("nobody agreed", self.job("judge.run", project=self.project, model="claude", state="failed")["error"])
        self.job("judge.allow", project=self.project, **chosen)
        self.assertEqual(self.starts("claude"), [])
        one, = self.status()["models"]
        self.assertEqual((one["program"], one["receiver"], one["model"], one["effort"], one["calls"], bool(one["agreed"])), ("claude", "Anthropic", "claude-haiku-5-5", "low", 50, True))
        self.assertEqual(self.ask("judge.programs", project=self.project)["former"]["model"], "claude-haiku-5-5")
        self.job("judge.run", project=self.project, model="claude")
        self.assertGreater(len(self.starts("claude")), 0)
        self.assertGreater(self.status()["answers"]["noclaim"], 0)
        place.write_text(place.read_text(encoding="utf-8").replace('"claude-haiku-5-5"', '"claude-opus-5-6"'), encoding="utf-8")
        self.assertIn("nobody agreed", self.job("judge.run", project=self.project, model="claude", state="failed")["error"])
        self.job("judge.forbid", project=self.project, program="claude")
        self.assertEqual(self.status()["models"], [])

    def test_a_reached_limit_is_told_with_arabic_words(self):
        self.outside()
        self.behave("claude", "limit")
        self.job("judge.allow", project=self.project, program="claude", model="claude-opus-5-6", effort="medium", requests=50)
        done = self.job("judge.run", project=self.project, model="claude")
        stopped = done["outcome"]["result"]["stopped"]
        self.assertIn("the limit of your plan for Claude Code is reached", stopped)
        self.assertRegex(done["words"]["said"][stopped][1], "[\u0600-\u06ff]")


@unittest.skipUnless(CHROME, "no Chromium browser")
class PageTests(JudgedCase):
    """The way of a person, with the real commands behind every button."""

    def setUp(self):
        super().setUp()
        self.page = Browser(width=1280).__enter__()
        self.addCleanup(self.page.__exit__)

    def show(self, rest: str = "/judge", language: str = "en", name: str = "") -> str:
        self.window.home.set(language=language)
        self.page.open(self.address(f"/project/{self.project}{rest}"))
        return self.settled(f"{name}.{language}" if name else "")

    def settled(self, name: str = "") -> str:
        self.page.wait("document.body.dataset.ready && !document.querySelector('#page[aria-busy=true], [aria-busy=true], .results-looking .muted')")
        if PICTURES and name:
            self.page.picture(Path(PICTURES, f"real-{name}.png"))
        return self.page.text("#page")

    def test_after_a_check_the_judge_is_next(self):
        for language in TEXTS:
            said = self.show("", language, "overview")
            for part in ("next", "maybe.conflict"):
                self.assertIn(say(part, language), said)
            self.assertIn(say("found", language, count=self.status()["left"]), said)
            self.assertNotIn("\nContradiction\n", said)
            self.page.click("#page .foot button.primary", say("next.go", language))
            self.page.wait("location.hash.endsWith('/judge')")
            self.assertIn(say("now.ready", language), self.settled())
            text = self.ask("judge.text", project=self.project, language=language)["result"]["text"]
            self.assertEqual(self.page.js("document.querySelector('.judge-text').value"), text)  # What the button copies is what the page shows.
            self.assertIn(say("own.copy", language), self.page.text("#page"))
        self.assertEqual(self.page.errors, [])

    def test_the_page_counts_by_itself_while_an_agent_works(self):
        left = self.status()["left"]
        self.show()
        self.wrong()
        self.page.wait(f"document.querySelector('.judge-head').innerText.includes({json.dumps(say('progress', done=1, whole=left))})")
        self.page.wait("document.querySelectorAll('.judge-cause').length === 1")
        said = self.page.text("#page")
        for part in (say("now.working"), "Claude 1", "former loan period", EN, "A book is returned within 21 days."):
            self.assertIn(part, said)
        self.assertEqual(self.page.js("[...document.querySelectorAll('.judge-cause mark')].map(x => x.textContent)"), ["30", "21"])

    def test_agree_with_one_click(self):
        self.wrong()
        self.show()
        self.page.click(".judge-cause button", say("agree"))
        self.page.wait(f"document.querySelector('.judge-cause .tag')?.textContent === {json.dumps(say('by.person'))}")
        self.assertEqual(self.answers()[0]["person"]["by"], "Rana")

    def test_agree_with_all_places_of_a_cause(self):
        """Two places with one cause are one click. What is settled then stands behind what still waits."""
        self.wrong()
        self.wrong(KEPT, proof=[{"file": "product/settings.toml", "line": 2, "quote": "days = 14"}], severity="Medium")
        self.wrong("Our shelves", severity="Low", cause="another cause")
        self.assertEqual([(x["places"], x["settled"]) for x in self.ask("judge.answers", project=self.project, which="wrong")["groups"]], [(2, 0), (1, 0)])
        self.show()
        self.page.click(".judge-cause button", say("agree.all", count=2))
        self.page.wait(f"document.querySelector('#page').innerText.includes({json.dumps(say('settled', done=1, whole=2))})")
        found = self.ask("judge.answers", project=self.project, which="wrong")
        self.assertEqual([(x["cause"], x["places"], x["settled"]) for x in found["groups"]], [("another cause", 1, 0), ("former loan period", 2, 2)])
        self.assertEqual((found["causes"], found["settled"]), (2, 1))
        self.assertEqual({x["person"]["by"] for x in found["groups"][1]["shown"]}, {"Rana"})
        self.assertEqual(self.page.js("[...document.querySelectorAll('.judge-cause h3')].map(x => x.textContent)"), ["another cause", "former loan period"])
        self.assertEqual(self.page.errors, [])

    def test_agree_with_one_of_two(self):
        self.wrong()
        self.wrong(KEPT, proof=[{"file": "product/settings.toml", "line": 2, "quote": "days = 14"}], severity="Medium")
        self.show()
        self.page.click(".judge-cause button", say("agree.one"))
        self.page.wait("document.querySelectorAll('.judge-cause .judge-decide button').length === 2")
        self.assertEqual([(x["places"], x["settled"], x["shown"][0]["text"]) for x in self.ask("judge.answers", project=self.project, which="wrong")["groups"]], [(2, 1, KEPT)])

    def test_after_a_new_check_nobody_is_said_to_judge(self):
        self.wrong()
        self.assertIn(say("now.working"), self.show())
        self.write("help/en/new.md", "# New\n\nA card costs 5 euros.\n")
        time.sleep(1.1)  # The times are told in whole seconds.
        self.cli("watch", self.config, code=None)
        for language in TEXTS:
            said = self.show(language=language)
            self.assertIn(say("now.more", language), said)
            self.assertNotIn(say("now.working", language), said)

    def test_one_sentence_is_enough_for_an_agent(self):
        for language, words in TEXTS.items():
            agents = json.loads((server.WEB / "texts" / f"agents.{language}.json").read_text(encoding="utf-8"))
            sentence = agents["agents.skill.judge"].replace("{name}", self.window.home.projects()[0]["name"])
            self.show(language=language)
            if language == "en":
                self.page.wait("!!document.querySelector('.taught button.primary')")
                self.assertNotIn(sentence, self.page.text("#page"))
                self.assertFalse((self.base / "account").exists())
                self.page.click(".taught button", agents["agents.skill.add"])
            self.page.wait(f"document.querySelector('.taught code')?.innerText === {json.dumps(sentence)}")
            self.assertIn(say("own.copy", language), self.page.text("#page"))  # The whole text is still there for an agent without skills.
        self.assertTrue((self.base / "account/.claude/skills/kazproof/SKILL.md").is_file())
        self.assertEqual(self.page.errors, [])

    def test_the_agents_were_changed_by_somebody(self):
        self.write("account/.claude/skills/kazproof/SKILL.md", "Mine")
        self.show()
        self.page.wait("!!document.querySelector('.taught button.primary')")
        self.page.click(".taught button.primary")
        self.page.wait("document.querySelector('.taught').innerText.includes('Nothing was written')")
        self.assertEqual((self.base / "account/.claude/skills/kazproof/SKILL.md").read_text(encoding="utf-8"), "Mine")

    def test_overrule_with_a_reason(self):
        for language in TEXTS:
            with self.subTest(language=language):
                self.wrong(EN if language == "en" else KEPT, **({} if language == "en" else {"proof": [{"file": "product/settings.toml", "line": 2, "quote": "days = 14"}]}))
                self.show(language=language)
                self.page.click(".judge-cause button", say("overrule", language))
                self.page.click("dialog button.primary")
                self.page.wait("!!document.querySelector('dialog [aria-invalid=true]')")  # Without a reason nothing happens.
                self.page.fill("dialog textarea", "The rule is about new books")
                self.page.click("dialog button.primary")
                self.page.wait(f"!document.querySelector('.judge-cause') && document.querySelector('.judge-calm')?.innerText.includes({json.dumps(say('which.overruled', language))})")
        self.assertEqual(self.status()["answers"]["overruled"], 2)
        self.assertIn("The rule is about new books", self.show("/judge/answers/overruled", name="overruled"))

    def test_the_answer_stands_in_the_other_pages(self):
        self.wrong()
        self.answer("Our shelves", "no_claim")
        self.wrong(KEPT, proof=[{"file": "product/settings.toml", "line": 2, "quote": "days = 14"}], severity="Medium", cause="old period")
        one = next(x for x in self.answers() if x["text"] == EN)
        for language in TEXTS:
            with self.subTest(language=language):
                said = self.show("/review", language, "review")
                for who in ("ai", "rules"):
                    self.assertIn(say(f"by.{who}", language), said)
                self.assertIn(say("maybe.all", language), said)
                said = self.show(f"/review/list/judged=ai", language, "review-ai")
                self.assertNotIn(say("by.rules", language), said)
                said = self.show(f"/review/finding/{one['piece']}", language, "piece")
                for part in ("Claude", "former loan period", say("by.ai", language), say("agree", language), say("overrule", language), say("change.page", language)):
                    self.assertIn(part, said)
                self.assertNotIn(say("maybe.why", language), said)
                rules = next(x["id"] for x in self.ask("review.list", project=self.project, judged=["waiting"])["result"]["items"] if x["kind"] == "comparison")
                self.assertIn(say("maybe.why", language), self.show(f"/review/comparison/{rules}", language, "unjudged"))
                said = self.show("", language, "overview-judged")
                self.assertIn(say("counts.ai", language, count=3), said)
                self.assertIn(say("next.on", language), said)
                self.assertIn(say("counts.ai", language, count=2), self.show("/reports", language, "reports"))
                for rest, name in (("/documents/statements/", "statements"), ("/correct", "correct"), ("/settings", "settings")):
                    said = self.show(rest, language, name)
                    if name in ("statements", "correct"):
                        self.assertIn(say("by.ai", language), said)
                self.show("/judge", language, "judge")
                self.page.size(400)
                for rest in ("/judge", "/review", f"/review/finding/{one['piece']}", ""):
                    self.show(rest, language)
                    self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), 400, rest)
                self.page.size(1280)
        self.assertEqual(self.page.errors, [])

    def test_the_switch_in_the_settings_and_the_way_back(self):
        self.show("/settings")
        self.page.click("#page .card input[type=checkbox]")
        self.page.click("dialog button", say("off"))
        self.page.wait(f"document.querySelector('#page').innerText.includes({json.dumps(say('set.off'))})")
        self.assertFalse(self.status()["on"])
        self.assertIn(say("now.off"), self.show(name="off"))
        self.assertNotIn(say("by.rules"), self.show("/review"))  # Then everything is as it was without an AI.
        self.show()
        self.page.click("#page button", say("on"))
        self.page.wait(f"document.querySelector('.judge-head').innerText.includes({json.dumps(say('now.ready'))})")
        self.assertTrue(self.status()["on"])

    def test_a_program_judges_with_a_tick_and_a_button(self):
        self.outside()
        for language in ("ar", "en"):
            limit = language == "ar"  # The first run ends at a limit, and the page says why in the language of this person.
            with self.subTest(language=language):
                self.behave("claude", "limit" if limit else "")
                self.show(language=language, name="installed")
                self.page.wait("!!document.querySelector('.judge-installed button.primary')")
                said, before = self.page.text(".judge-installed"), len(self.starts("claude"))
                for part in ("Anthropic", "help", "policy", "product", say("installed.plan", language, program="Claude Code"), say("send.what.is", language), say("send.not.is", language)):
                    self.assertIn(part, said)
                self.page.click(".judge-installed details.more summary")
                self.page.wait("document.querySelector('.judge-installed .judge-text')?.value.includes('You are the judge')")
                go = say("installed.go", language, program="Claude Code")
                self.page.click(".judge-installed button.primary", go)
                self.page.wait(f"document.querySelector('.judge-installed').innerText.includes({json.dumps(say('send.yes.needed', language))})")
                self.assertEqual((len(self.starts("claude")), self.status()["models"]), (before, []))
                self.page.click(".judge-installed .tick input")
                self.page.click(".judge-installed button.primary", go)
                self.page.wait(f"document.querySelector('#said').innerText.includes({json.dumps(say('model.unfinished' if limit else 'model.ended', language, count='')[:18])})")
                self.assertGreater(len(self.starts("claude")), before)
                if limit:
                    self.assertIn("بلغ", self.page.text("#said"))
                    self.page.wait(f"document.querySelector('.judge-installed')?.innerText.includes({json.dumps(say('installed.change', language))})")
                    self.settled("allowed")
                    self.page.click(".judge-installed button.link", say("installed.forbid", language))
                    self.page.wait("!!document.querySelector('.judge-installed .tick')")
                    self.assertEqual(self.status()["models"], [])
        self.assertGreater(self.status()["answers"]["noclaim"], 0)
        self.assertEqual(self.page.errors, [])

    def test_a_model_judges_after_a_clear_yes(self):
        self.permit()
        fake = Fake(lambda request: {"package": "", "wrong": [], "supported": [], "partial": [], "no_claim": re.findall(r"^\[(Q\d+)\]", request.material, re.M), "undecided": [], "look": []})
        with patch.object(judge_run, "provider_for", lambda rule: fake):
            self.show()
            self.page.click(".judge-ways button", say("model.look"))
            self.page.wait("location.hash.endsWith('/model')")
            said = self.settled("model")
            for part in ("helper", "invented", "Nothing is kept.", "1.00 USD", say("send.what.is")):
                self.assertIn(part, said)
            self.page.click("#page details.more summary")
            self.page.wait("document.querySelector('.judge-text')?.value.includes('You are the judge')")
            self.assertIn("Records are kept for 30 days.", self.page.js("document.querySelector('.judge-text').value"))
            self.page.click("#page .foot button.primary")
            self.page.wait(f"document.querySelector('#page').innerText.includes({json.dumps(say('send.yes.needed'))})")
            self.assertEqual(fake.requests, [])  # No box was ticked, so nothing left this computer.
            self.page.click("#page .tick input")
            self.page.click("#page .foot button.primary")
            self.page.wait(f"document.querySelector('#said').innerText.includes({json.dumps(say('model.ended', count='')[:20])}) && location.hash.endsWith('/judge')")
            self.assertGreater(len(fake.requests), 0)
            self.assertGreater(self.status()["answers"]["noclaim"], 0)


@unittest.skipUnless(CHROME, "no Chromium browser")
class StateTests(WindowCase):
    """Each state of the work has its own words and its own next step."""

    def setUp(self):
        super().setUp()
        self.write("help/a.md", "# A\n\nReturn a book within 30 days.\n")
        self.configure(source_toml("help"))
        self.home.set(person="Rana")
        self.project = self.known()
        self.page = Browser(width=1280).__enter__()
        self.addCleanup(self.page.__exit__)

    def show(self, state: str, language: str = "en", rest: str = "", **more: object) -> str:
        self.home.set(language=language)
        self.told = judged.stand_in(self.window, state, **more)
        self.page.open(self.address(f"/project/{self.project}/judge{rest}"))
        self.page.wait("document.body.dataset.ready && !document.querySelector('#page[aria-busy=true]')")
        if PICTURES:
            self.page.picture(Path(PICTURES, f"{state}{rest.replace('/', '-')}{len(more)}.{language}.png"))
        return self.page.text("#page")

    def test_every_state_in_both_languages(self):
        for language in TEXTS:
            for state in judged.STATES:
                with self.subTest(state, language=language):
                    key = {"two": "working", "refused": "working", "changed": "more"}.get(state, state)
                    said = self.show(state, language)
                    self.assertIn(say(f"now.{key}", language), said)
                    self.assertIn(say(f"now.{key}.about", language), said)
                    self.assertEqual(say("own.copy", language) in said, self.told["on"] and self.told["left"] > 0)
                    self.page.size(400)
                    self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), 400)
                    self.page.size(1280)
        self.assertEqual(self.page.errors, [])

    def test_answers_stand_first_while_an_agent_works(self):
        first = "(document.querySelector('.judge-ways').compareDocumentPosition(document.querySelector('.judge-cause')) & Node.DOCUMENT_POSITION_PRECEDING ? 'answers' : 'ways')"
        for state, wanted in (("working", "answers"), ("halted", "ways"), ("changed", "ways")):
            self.show(state)
            self.assertEqual(self.page.js(first), wanted, state)
        self.told.update(judged.status("working"), judged=400)  # Now an agent goes on, and the page notices it by itself.
        self.page.wait(f"{first} === 'answers'")
        self.assertEqual(self.page.errors, [])

    def test_answers_that_are_still_loading_are_announced(self):
        """The head says that there are answers. In a large project they come seconds later, and the page looked as if there were none."""
        self.told, held = judged.stand_in(self.window, "done"), threading.Event()
        self.addCleanup(held.set)
        real = self.window.actions["judge.answers"]
        self.window.actions["judge.answers"] = replace(real, call=lambda context, given: held.wait(20) and real.call(context, given))
        self.page.open(self.address(f"/project/{self.project}/judge"))
        self.page.wait(f"document.querySelector('#page .busy')?.innerText.includes({json.dumps(json.loads((server.WEB / 'texts/app.en.json').read_text(encoding='utf-8'))['app.working'])})")
        self.assertIn(say("answers"), self.page.text("#page"))
        held.set()
        self.page.wait("document.querySelector('.judge-cause') && !document.querySelector('#page .busy')")
        self.assertEqual(self.page.errors, [])

    def test_a_run_that_has_ended_does_not_work_any_more(self):
        self.show("ready", models=[judged.ALLOWED])
        self.told.update(judged.status("working", models=[judged.ALLOWED], at=utc_text(system_clock()), last=utc_text(system_clock()), since=None))
        self.page.click(".judge-installed button.primary", say("installed.go", program="Claude Code"))
        self.page.wait(f"document.querySelector('.judge-head')?.innerText.includes({json.dumps(say('now.halted'))})")
        self.told.update(at="2099-01-01T10:00:00Z", last="2099-01-01T09:59:30Z")  # Another agent goes on after that.
        self.page.wait(f"document.querySelector('.judge-head')?.innerText.includes({json.dumps(say('now.working'))})")
        self.assertEqual(self.page.errors, [])

    def test_the_programs_of_this_computer(self):
        for language in TEXTS:
            for name, more, words in (("found", {}, say("installed.untried", language, names="Codex")), ("none", {"programs": judged.NO_PROGRAMS}, say("installed.look", language)), ("allowed", {"models": [judged.ALLOWED]}, say("installed.left", language))):
                with self.subTest(name, language=language):
                    self.show("ready", language, **more)
                    self.page.wait(f"document.querySelector('.judge-installed').innerText.includes({json.dumps(words)})")
                    for width in (1280, 400):
                        self.page.size(width)
                        self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), width)
                        if PICTURES:
                            self.page.picture(Path(PICTURES, f"programs-{name}-{width}.{language}.png"))
                    self.page.size(1280)
        self.show("ready")
        self.page.wait("document.querySelectorAll('.judge-installed select').length === 4")
        self.page.click(".judge-installed .tick input")
        self.page.js("(() => { const x = document.querySelector('.judge-installed select'); x.value = 'grok'; x.dispatchEvent(new Event('change')); })()")
        self.assertIn("xAI", self.page.text(".judge-installed"))  # Another program, another receiver, so the box is empty again.
        self.assertFalse(self.page.js("document.querySelector('.judge-installed .tick input').checked"))
        self.assertEqual(self.page.errors, [])

    def test_the_other_pages_of_the_judge(self):
        for language in TEXTS:
            for rest, more in (("/answers/wrong", {}), ("/answers/overruled", {}), ("/answers/nothing", {}), ("/model", {}), ("/model", {"models": [judged.MODEL]})):
                with self.subTest(rest, language=language, **more):
                    said = self.show("done", language, rest, **more)
                    self.assertIn(say(f"which.{rest.split('/')[-1]}" if "answers" in rest else "send.title" if more else "permit.title", language), said)
                    self.page.size(400)
                    self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), 400)
                    self.page.size(1280)
        self.assertEqual(self.page.errors, [])


if __name__ == "__main__":
    unittest.main()
