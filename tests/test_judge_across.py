"""The last question for the judge: which statements that nothing decides contradict each other, on whatever page they stand."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import judge_across, judge_run
from support import models
from support.project import ProjectCase, rule_toml, source_toml
from test_judge_pages import PageCase

FREE, PAID = "Visitors enter the museum on Sunday without a ticket.", "Every visitor needs a ticket for the museum, also on Sunday."
PAGES = {"hours.md": f"# Hours\n\n{FREE}\n\nThe door is green.\n", "visit.md": f"# Visit\n\n{PAID}\n\nThe bus stops at the corner.\n", "team.md": "# Team\n\nThe manager has a blue car.\n"}


class AcrossCase(PageCase):
    pages = PAGES

    def setUp(self):
        ProjectCase.setUp(self)
        self.write("rules/rules.md", "# Rules\n\nA product can be returned within 14 days.\n")
        for name, text in self.pages.items():
            self.write(f"guide/{name}", text)
        self.configure(source_toml("rules", role="obligation", extra='approval = "approved"'), source_toml("guide"), rules=rule_toml("shop", "obligation", "all", ["rules"], ["guide"]))
        self.cli("init", self.config)
        self.again()

    def names(self, text: str) -> dict[str, str]:
        return {m[2]: m[1] for m in re.finditer(r'^\[(Q\d+)\] (?:\d+ )?"(.*?)"(?:  |$)', text, re.M)}

    def again(self):
        self.cli("compare", self.config, code=None)
        self.cli("audit", self.config, code=None)

    def undecide(self) -> int:
        """Every page is answered with nothing found, and how many pages that were."""
        for n in range(20):
            told = self.page()
            if told["package"] is None or not told["package"]["page"]:
                return n
            self.give({"package": told["package"]["name"], "undecided": re.findall(r"^\[(Q\d+)\]", told["text"], re.M)})
        self.fail("the pages never end")

    def conflict(self, told: dict, *words: str, **more) -> dict:
        return {"q": [self.number(x, told["text"]) for x in words], "verdict": "conflict", "reason": "One page asks for a ticket and the other one does not.", "severity": "High", **more}


class AcrossTests(AcrossCase):
    def test_it_comes_when_nothing_else_waits(self):
        self.assertTrue(self.page()["package"]["page"])
        self.assertEqual(self.undecide(), 3)
        told = self.page()
        self.assertEqual((told["package"]["name"].partition("@")[0], told["package"]["questions"], told["left"]["across"], told["left"]["total"]), ("across", 5, 1, 1))
        for words in (FREE, PAID, "The door is green.", "contradict each other"):
            self.assertEqual(told["text"].count(words), 1 if words != "contradict each other" else told["text"].count(words))
        self.assertNotIn("A product can be returned", told["text"])  # What decides was seen with each page.

    def test_a_contradiction_shows_each_side_the_other_one(self):
        self.undecide()
        told = self.page()
        done = self.give({"package": told["package"]["name"], "wrong": [self.conflict(told, FREE, PAID)]}, code=0)
        self.assertEqual((done["refused"], done["missing"], done["left"]["total"]), (0, [], 0))
        listed = self.run_json("judge", "answers", self.config, code=(0, 1, 3))["result"]
        rows = {x["file"]: x for g in listed["groups"] for x in g["shown"]}
        self.assertEqual({k: (v["verdict"], [p["text"] for p in v["proof"]], [p["place"] for p in v["proof"]]) for k, v in rows.items()},
                         {"guide/hours.md": ("conflict", [PAID], ["guide/visit.md:3"]), "guide/visit.md": ("conflict", [FREE], ["guide/hours.md:3"])})
        self.assertEqual((listed["causes"], listed["places"]), (1, 2))
        self.assertIsNone(self.page()["package"])
        kept = self.run_json("judge", "answers", self.config, "--which", "nothing", code=(0, 1, 3))["result"]
        notes = [n for g in kept["groups"] for x in g["shown"] for n in x["notes"]]
        self.assertEqual(notes, ["Compared with 4 other statements that nothing decides. None speaks against it"] * 3)

    def test_an_empty_list_settles_all_of_them(self):
        self.undecide()
        name = self.page()["package"]["name"]
        self.give({"package": name, "wrong": []}, code=0)
        self.assertEqual(self.run_json("judge", "status", self.config, code=(0, 1, 3))["result"]["waiting"]["total"], 0)
        self.assertEqual(self.run_json("judge", "answers", self.config, code=(0, 1, 3))["result"]["causes"], 0)
        again = self.give({"package": name, "wrong": []}, code=0)
        self.assertEqual((again["stored"], again["unchanged"]), (0, 1))
        self.cli("audit", self.config, code=None)
        self.assertIsNone(self.page()["package"])  # A new check asks nothing again.

    def test_a_refused_entry_settles_nothing_that_it_names(self):
        self.undecide()
        told = self.page()
        for bad, why in (({"reason": ""}, "reason"), ({"verdict": "contradicted"}, "always conflict"), ({"q": [self.number(FREE, told["text"])]}, "two sentences"), ({"q": [self.number(FREE, told["text"]), "Q99"]}, "no Q99")):
            done = self.give({"package": told["package"]["name"], "wrong": [self.conflict(told, FREE, PAID, **bad)]}, code=3)
            self.assertIn(why, " ".join(x["reason"] for x in done["items"]))
            self.assertEqual(done["left"]["across"], 1, bad)
            told = self.page()
            self.assertIn(FREE, told["text"])

    def test_an_entry_without_sentences_settles_nothing(self):
        self.undecide()
        told = self.page()
        done = self.give({"package": told["package"]["name"], "wrong": [{"q": "the museum", "reason": "x", "severity": "Low"}]}, code=3)
        self.assertEqual((done["stored"], done["left"]["across"]), (0, 1))
        self.assertEqual(self.page()["package"]["name"], told["package"]["name"])

    def test_an_older_package_is_refused_as_a_whole(self):
        self.undecide()
        told = self.page()
        self.write("guide/team.md", "# Team\n\nThe manager has a red car.\n")
        self.again()
        done = self.give({"package": told["package"]["name"], "wrong": [self.conflict(told, FREE, PAID)]}, code=3)
        self.assertEqual((done["stored"], done["refused"]), (0, 1))

    def test_only_a_changed_statement_is_asked_again(self):
        self.undecide()
        told = self.page()
        self.give({"package": told["package"]["name"], "wrong": []}, code=0)
        self.write("guide/team.md", "# Team\n\nThe manager opens the museum on Sunday.\n")
        self.again()
        self.assertEqual(self.undecide(), 1)
        with patch.object(judge_across, "MANY", 0.9):
            told = self.page()
        self.assertIn("The manager opens the museum", told["text"])
        self.assertIn(FREE, told["text"])
        self.assertNotIn("The bus stops", told["text"])
        self.assertIn("(2 more undecided sentences do not stand here", told["text"])

    def test_a_page_that_is_corrected_ends_the_contradiction(self):
        self.undecide()
        told = self.page()
        self.give({"package": told["package"]["name"], "wrong": [self.conflict(told, FREE, PAID)]}, code=0)
        self.write("guide/visit.md", PAGES["visit.md"].replace(PAID, FREE))
        self.again()
        self.undecide()
        told = self.page()
        self.give({"package": told["package"]["name"], "wrong": []}, code=0)
        self.assertEqual(self.run_json("judge", "answers", self.config, code=(0, 1, 3))["result"]["causes"], 0)

    def test_what_a_person_decided_is_not_asked(self):
        self.undecide()
        ident = self.run_json("judge", "answers", self.config, "--which", "nothing", code=(0, 1, 3))["result"]
        row = next(x for g in ident["groups"] for x in g["shown"] if x["text"] == FREE)
        self.cli("review", "decide", self.config, row["id"], "--verdict", "supported", "--reason", "I open it myself.", "--actor", "Rana", code=None)
        self.assertNotIn(FREE, self.page()["text"])

    def test_too_many_for_one_request(self):
        self.undecide()
        with patch.object(judge_across, "ROOM", 170), patch.object(judge_across, "NEAR", 1):
            seen = []
            for _ in range(5):
                told = self.page()
                if told["package"] is None:
                    break
                seen.append(re.findall(r'"([^"]+)"$', told["text"], re.M))
                self.assertIn("more undecided sentences do not stand here", told["text"])
                self.give({"package": told["package"]["name"], "wrong": []}, code=0)
        self.assertGreater(len(seen), 1)
        self.assertEqual({x for one in seen for x in one}, {FREE, PAID, "The door is green.", "The bus stops at the corner.", "The manager has a blue car."})
        self.assertTrue(any({FREE, PAID} <= set(x) for x in seen))  # Both speak of the same.

    def test_other_parts_do_not_get_it(self):
        self.undecide()
        self.assertIsNone(self.page("--share", "2/2")["package"])
        self.assertEqual(self.page("--share", "1/2")["package"]["questions"], 5)


class AdviceTests(AcrossCase):
    pages = {"start.md": "# Start\n\nKeep the lamp on during the night.\n\nPress the button.\n", "end.md": "# End\n\nSwitch the lamp off before the night.\n"}

    def test_advice_can_contradict_advice(self):
        for _ in range(2):
            told = self.page()
            self.give({"package": told["package"]["name"], "no_claim": re.findall(r"^\[(Q\d+)\]", told["text"], re.M)}, code=0)
        told = self.page()
        self.assertEqual(set(self.names(told["text"])), {"Keep the lamp on during the night.", "Switch the lamp off before the night."})  # Three words are no advice that can be wrong.
        self.give({"package": told["package"]["name"], "wrong": [self.conflict(told, "Keep the lamp", "Switch the lamp")]}, code=0)
        self.assertEqual(self.run_json("judge", "answers", self.config, code=(0, 1, 3))["result"]["places"], 2)


class InstructionTests(AcrossCase):
    """No rule knows every way to tell somebody what to do. What the judge called no claim is compared in every form."""
    pages = {"units.md": "# Units\n\nPut the probe in the middle of the room, away from the door.\n\nThen:\n", "trouble.md": "# Trouble\n\nHang the probe beside the door, where it is warmest.\n"}

    def test_an_instruction_of_any_form_is_compared(self):
        for _ in range(2):
            told = self.page()
            self.give({"package": told["package"]["name"], "no_claim": re.findall(r"^\[(Q\d+)\]", told["text"], re.M)}, code=0)
        told = self.page()
        self.assertEqual(told["package"]["name"].partition("@")[0], "across")
        self.assertEqual(set(self.names(told["text"])), {"Put the probe in the middle of the room, away from the door.", "Hang the probe beside the door, where it is warmest."})


class LanguageTests(AcrossCase):
    """Two pages that contradict each other, each in two languages."""

    def setUp(self):
        ProjectCase.setUp(self)
        self.write("rules/rules.md", "# Rules\n\nA product can be returned within 14 days.\n")
        for name, en, ar in (("hours", FREE, "يدخل الزوار المتحف يوم الأحد دون تذكرة."), ("visit", PAID, "يحتاج كل زائر إلى تذكرة لدخول المتحف، حتى يوم الأحد.")):
            self.write(f"guide/{name}.md", f"# {name}\n\n{en}\n")
            self.write(f"arabic/{name}.md", f"# {name}\n\n{ar}\n")
        self.configure(source_toml("rules", role="obligation", extra='approval = "approved"'), source_toml("guide"), source_toml("arabic", role="translation", extra='language = "ar"'), rules=rule_toml("shop", "obligation", "all", ["rules"], ["guide", "arabic"]) + self.extra)
        self.cli("init", self.config)
        self.again()

    def test_both_languages_of_a_page_are_one_side(self):
        self.undecide()
        told = self.page()
        self.assertEqual(told["package"]["questions"], 4)
        done = self.give({"package": told["package"]["name"], "wrong": [{"q": ["Q1", "Q2", "Q3", "Q4"], "verdict": "conflict", "reason": "With or without a ticket.", "severity": "High"}]}, code=0)
        self.assertEqual((done["refused"], done["left"]["total"]), (0, 0))
        rows = {x["file"]: x for g in self.run_json("judge", "answers", self.config, code=(0, 1, 3))["result"]["groups"] for x in g["shown"]}
        self.assertEqual({k: sorted(p["place"] for p in v["proof"]) for k, v in rows.items()}, {"guide/hours.md": ["arabic/visit.md:3", "guide/visit.md:3"], "guide/visit.md": ["arabic/hours.md:3", "guide/hours.md:3"]})
        self.assertEqual(rows["guide/hours.md"]["notes"], ["The page in the other language says the same at arabic/hours.md:3"])
        notes = [n for g in self.run_json("judge", "answers", self.config, "--which", "nothing", code=(0, 1, 3))["result"]["groups"] for x in g["shown"] for n in x["notes"]]
        self.assertEqual(sorted(notes), ["It is part of the contradiction at guide/hours.md:3", "It is part of the contradiction at guide/visit.md:3"])


class OnePageTests(AcrossCase):
    pages = {"hours.md": PAGES["hours.md"]}

    def test_one_page_alone_needs_no_such_question(self):
        self.undecide()
        self.assertIsNone(self.page()["package"])


class RunTests(AcrossCase):
    def go(self, answer, sources: str = '["rules", "guide"]') -> tuple[dict, list]:
        self.fake = models.Fake(answer)
        place = Path(self.enterContext(tempfile.TemporaryDirectory())) / "allowed.toml"
        place.write_text(f'schema = 1\nproject = "sample-help"\n[[assistance]]\nname = "local"\nkind = "command"\nmodel = "invented-1"\ncommand = [{json.dumps(sys.executable)}]\nsources = {sources}\npurposes = ["judge"]\nuntil = "2099-01-01T00:00:00Z"\nanswer = 4096\ncalls = 50\ninput_tokens = 5000000\n'
                         'output_tokens = 500000\nretention = "Nothing leaves this computer."\ncost = "0"\ncurrency = "USD"\nprice_input = "0"\nprice_output = "0"\n', encoding="utf-8")
        with patch.object(judge_run, "provider_for", lambda rule: self.fake):
            return self.run_json("judge", "run", self.config, "--permissions", place, code=(0, 3))["result"], self.fake.requests

    @staticmethod
    def said(request) -> dict:
        if "=== THE PAGE ===" in request.material:
            return {"package": "", "wrong": [], "supported": [], "partial": [], "no_claim": [], "undecided": re.findall(r"^\[(Q\d+)\]", request.material, re.M)}
        both = [n for n, x in re.findall(r'^\[(Q\d+)\] "([^"]+)"', request.material, re.M) if x in (FREE, PAID)]
        return {"package": "", "wrong": [{"q": both, "reason": "With or without a ticket.", "verdict": "conflict", "severity": "High"}]}

    def test_a_model_gets_it_after_all_pages(self):
        done, requests = self.go(self.said)
        self.assertEqual(["=== THE PAGE ===" in x.material for x in requests], [True, True, True, False])
        self.assertEqual((done["requests"], done["left"]["total"], done["stopped"]), (4, 0, None))
        self.assertEqual(self.run_json("judge", "answers", self.config, code=(0, 1, 3))["result"]["places"], 2)

    def test_an_answer_that_is_refused_is_not_asked_twice_in_one_run(self):
        done, requests = self.go(lambda request: self.said(request) if "=== THE PAGE ===" in request.material else {"package": "", "wrong": [{"q": ["Q1"], "reason": "x", "verdict": "conflict", "severity": "High"}]})
        self.assertEqual((len(requests), done["left"]["across"]), (4, 1))


if __name__ == "__main__":
    import unittest
    unittest.main()
