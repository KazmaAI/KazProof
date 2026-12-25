"""The page of the AI judge: what it says in each state, in both languages."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.interfaces.window import server
from support import judged
from support.browser import CHROME, Browser
from support.desk import AR, EN, KEPT, DeskCase
from support.project import source_toml
from support.window import WindowCase, execute

TEXTS = {x: json.loads((server.WEB / "texts" / f"judge.{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar")}
PICTURES = os.environ.get("KAZPROOF_PICTURES")  # a folder for pictures of every state, for whoever wants to look at them


def say(name: str, language: str = "en", **values: object) -> str:
    text = TEXTS[language][f"judge.{name}"]
    for key, value in values.items():
        text = text.replace(f"{{{key}}}", str(value))
    return text


class JudgedCase(WindowCase, DeskCase):
    """The library of `DeskCase`, and an invented agent that knows some answers by heart."""

    def setUp(self):
        super().setUp()
        self.home.set(person="Rana")
        self.project = self.known()

    def status(self) -> dict:
        return self.ask("judge.status", project=self.project)

    def package(self) -> dict[str, dict]:
        """What waits for the judge, by the first words of its statement."""
        return {x["statement"]["text"]: x for x in self.result("judge", "next", self.config, "--limit", "50", code=None)["items"]} | {x["statement"]["text"]: x for x in self.result("judge", "next", self.config, "--limit", "50", "--kind", "open", code=None)["items"]}

    def item(self, text: str) -> dict:
        for kind in ("contradiction", "pair", "open", "unlinked", "agreement"):
            for x in self.result("judge", "next", self.config, "--limit", "50", "--kind", kind, code=None)["items"]:
                if text in x["statement"]["text"]:
                    return x
        self.fail(f"{text} does not wait for the judge")

    def answer(self, text: str, verdict: str, *, agent: str = "Claude", code: int = 0, **more) -> dict:
        found = self.item(text)
        said = {"id": found["id"], "revision": found["revision"], "verdict": verdict, "reason": f"Looked at it: {verdict}.", **more}
        return self.result("judge", "record", self.config, "--answers", json.dumps([said]), "--agent", agent, code=code)

    def wrong(self, text: str = EN, **more) -> dict:
        return self.answer(text, "contradicted", **{"proof": [{"file": "policy/lending.md", "line": 3, "quote": "A book is returned within 21 days."}], "change": "page", "severity": "High", "cause": "former loan period", **more})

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
            self.assertEqual(text, "\n".join(execute(self.config, ["agent", "prompt", "judge", str(self.config), "--in", language]).lines))
            self.assertIn("judge next", text)
            self.assertIn("judge record", text)
            self.assertIn(say("title", language), text)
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

    def test_a_person_overrules_and_wins(self):
        self.wrong()
        one, = self.answers()
        self.assertIn("say why", self.job("judge.overrule", project=self.project, id=one["decision"], how="supported", reason=" ", state="failed")["error"])
        self.job("judge.overrule", project=self.project, id=one["decision"], how="supported", reason="The rule is about new books")
        self.assertEqual(self.answers(), [])
        after, = self.answers("overruled")
        self.assertEqual((after["person"]["by"], after["person"]["reason"], after["verdict"]), ("Rana", "The rule is about new books", "contradicted"))
        self.assertEqual(self.status()["answers"]["overruled"], 1)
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
        other = tempfile.TemporaryDirectory()  # No permission may lie beside the project.
        self.addCleanup(other.cleanup)
        self.window.home = type(self.home)(Path(other.name).resolve())
        self.window.home.remember(self.config)
        self.window.home.set(person="Rana")
        place = self.window.home.permissions_place(self.config)
        place.parent.mkdir(parents=True, exist_ok=True)
        rule = f"schema = 1\nproject = \"sample-help\"\n\n[[assistance]]\nname = \"helper\"\nkind = \"command\"\nmodel = \"invented\"\nretention = \"Nothing is kept.\"\ncost = \"1.00\"\ncurrency = \"USD\"\nprice_input = \"2\"\nprice_output = \"10\"\ncommand = [{json.dumps(str(self.base / 'helper'))}]\nsources = [\"help\", \"policy\", \"product\"]\npurposes = [\"judge\"]\nuntil = \"2099-12-31\"\ncalls = 5\ninput_tokens = 1000000\noutput_tokens = 1000000\n"
        place.write_text(rule, encoding="utf-8")
        one, = self.ask("judge.models", project=self.project)["models"]
        self.assertEqual((one["name"], one["agreed"], one["calls"], one["cost"]), ("helper", "", 5, "1.00"))
        self.assertIn("nobody agreed", self.job("judge.run", project=self.project, model="helper", state="failed")["error"])
        self.assertFalse(self.ask("judge.agreed", ok=False, project=self.project, model="helper", terms="other")["ok"])
        self.ask("judge.agreed", project=self.project, model="helper", terms=one["terms"])
        self.assertTrue(self.ask("judge.models", project=self.project)["models"][0]["agreed"])
        place.write_text(rule.replace('"1.00"', '"9.00"'), encoding="utf-8")  # It may cost more now, so the person is asked again.
        self.assertEqual(self.ask("judge.models", project=self.project)["models"][0]["agreed"], "")
        self.assertIn("nobody agreed", self.job("judge.run", project=self.project, model="helper", state="failed")["error"])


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
                    key = {"two": "working", "refused": "working", "changed": "halted"}.get(state, state)
                    said = self.show(state, language)
                    self.assertIn(say(f"now.{key}", language), said)
                    self.assertIn(say(f"now.{key}.about", language), said)
                    self.assertEqual(say("own.copy", language) in said, self.told["on"] and self.told["left"] > 0)
                    self.page.size(400)
                    self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), 400)
                    self.page.size(1280)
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
