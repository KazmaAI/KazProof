"""What agents met that judged whole projects: words that were refused without a reason to see, questions that nobody can answer, the same mistake told twice, and packages that are longer than what a program shows."""
from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import judge_queue, judge_seen, judging, prompting
from kazproof.app.reader import quick
from kazproof.app.workspace import open_store
from kazproof.assist import checks
from kazproof.project import load_project
from support.project import ProjectCase, rule_toml, source_toml
from test_checks import claim
from test_judge_across import FREE, PAGES, PAID, AcrossCase
from test_judge_pages import GUIDE, RULES, PageCase
from test_judging import AR, SETTINGS

TABLE = "\n| Length | Price |\n|---|---|\n| Length | Price |\n| 30 cm | $20 |\n"


class MetCase(PageCase):
    guide, rules = GUIDE, RULES

    def setUp(self):
        ProjectCase.setUp(self)
        self.write("rules/rules.md", self.rules)
        self.write("rules/old/rules 2019.md", "# Rules of 2019\n\nCustomers can return a product within 30 days.\n")
        self.write("guide/returns.md", self.guide)
        self.write("arabic/returns.md", self.arabic)
        self.write("product/settings.toml", SETTINGS)
        self.configure(source_toml("rules", role="obligation", extra='approval = "approved"\nexclude = ["old/*"]'), source_toml("guide"), source_toml("arabic", role="translation", extra='language = "ar"'), source_toml("product", role="behavior"),
                       rules=rule_toml("shop", "obligation", "all", ["rules"], ["guide", "arabic"]) + self.extra)
        self.cli("init", self.config)
        self.cli("compare", self.config, code=None)
        self.cli("audit", self.config, code=None)

    def wrong(self, told: dict, words: str, quote: str, change: str = "A", **more) -> dict:
        return {"q": self.number(words, told["text"]), "verdict": "contradicted", "reason": "The rules say something else.", "proof": [{"file": "rules/rules.md", "quote": quote}], "change": change, "severity": "High", **more}

    def refusals(self, after: dict) -> str:
        return " ".join(x["reason"] for x in after["items"] if x["state"] == "refused")


class AnswerTests(MetCase):
    def test_a_part_can_be_undecided(self):
        told = self.page()
        ribbon = self.number("green ribbon", told["text"])
        proof = [{"file": "rules/rules.md", "quote": "Delivery takes 3 working days."}]
        for said in ({"subject": "green", "verdict": "strange", "reason": "x"}, {"verdict": "undecided", "reason": "x"}):
            after = self.give({"package": told["package"]["name"], "partial": [{"q": ribbon, "reason": "x", "proof": proof, "parts": [said]}]}, code=3)
            self.assertIn("one of supported, contradicted, undecided and no_claim", self.refusals(after))
        parts = [{"subject": "green", "verdict": "undecided", "reason": "Nobody says it."}, {"subject": "ribbon", "reason": "Nobody says it."}, "parcel"]
        after = self.give({"package": told["package"]["name"], "partial": [{"q": ribbon, "reason": "Only a part is shown.", "proof": proof, "parts": parts}]}, code=3)
        self.assertEqual([(x["state"], x["verdict"]) for x in after["items"] if x.get("q") == ribbon], [("stored", "partial")])
        with open_store(load_project(self.config)) as store:
            [said] = [d.breakdown for d in store.heads("decision", basis="judged")]
        self.assertEqual([(x.subject, x.verdict) for x in said], [("green", "insufficient"), ("ribbon", "insufficient"), ("parcel", "insufficient")])
        self.assertIn('"undecided" | "supported" | "contradicted" | "no_claim"', told["text"])

    def test_a_file_that_the_project_leaves_out_proves_nothing(self):
        told = self.page()
        self.assertIn("The project leaves these out, so they prove nothing: rules/old/rules 2019.md", told["text"])
        for name in ("rules/old/rules 2019.md", "old/rules 2019.md"):
            entry = self.wrong(told, "30 days", "within 30 days")
            entry["proof"][0]["file"] = name
            with self.subTest(name):
                self.assertIn("is left out by the project (old/*), so it proves nothing here", self.refusals(self.give({"package": told["package"]["name"], "wrong": [entry]}, code=3)))
        entry["proof"][0]["file"] = "rules/nowhere.md"
        self.assertIn("is no captured file", self.refusals(self.give({"package": told["package"]["name"], "wrong": [entry]}, code=3)))

    def test_what_is_told_as_a_difference_does_not_come_back(self):
        told = self.page()
        ribbon = self.number("green ribbon", told["text"])
        lacks = {"q": ribbon, "verdict": "different", "reason": "The Arabic page says nothing about it.", "proof": [{"file": "A", "quote": "Every parcel has a green ribbon."}], "change": "B", "severity": "Low"}
        self.give(self.reply(told, wrong=[lacks]))
        with open_store(load_project(self.config)) as store:
            marked = {store.get(store.get(d.occurrence).claim).text for d in store.heads("decision", basis="judged") if (d.extra or {}).get(judge_queue.BESIDE)}
        self.assertIn("Every parcel has a green ribbon.", marked)
        self.assertFalse([x for x in marked if "paper" in x])  # Nobody said anything about that sentence, so the other pages are still asked.

    def test_a_sentence_that_is_wrong_is_not_added_to_the_other_page(self):
        told = self.page()
        wrong = [self.wrong(told, x, "Delivery takes 3 working days.") for x in ("green ribbon", "of paper")]
        self.give(self.reply(told, wrong=wrong))
        [found] = [f for f in self.findings().values() if f["type"] == "translation/missing" and f["status"] == "open"]
        self.assertEqual((found["owner"], "Add to" in found["fix"]), ("docs", False), found)  # The same side has to act as for the sentence itself.
        self.assertIn('"Does it have to?" asks', told["text"])


class OneSideTests(MetCase):
    """The rules decide, and only one of the two pages is wrong."""

    arabic = AR.replace("14", "20")
    guide = GUIDE.replace("30 days", "14 days")

    def test_one_mistake_is_one_piece_of_work(self):
        told = self.page()
        arabic = next(q for said, q in self.names(told["text"]).items() if "20" in said)
        same = self.number("14 days", told["text"])
        proof = [{"file": "rules/rules.md", "quote": "within 14 days"}]
        self.give(self.reply(told, wrong=[{"q": arabic, "verdict": "contradicted", "reason": "The rules allow 14 days.", "proof": proof, "change": "B", "severity": "High", "cause": "wrong period"}], supported=[{"q": same, "proof": proof}]))
        found = [f for f in self.run_json("report", self.config, code=(0, 1, 3))["result"]["report"]["findings"] if f["status"] == "open" and "20" in f["title"] + f.get("actual", "")]
        self.assertTrue(found)
        self.assertEqual({f["owner"] for f in found}, {"translation"})
        self.assertIn("translation", {f["type"].partition("/")[0] for f in found})  # The English page is right, and still both do not say the same.


class NothingToAskTests(MetCase):
    guide = GUIDE + TABLE

    def test_a_cell_that_names_itself_is_no_question(self):
        text = self.page()["text"]
        asked = text.partition("=== THE SENTENCES TO JUDGE ===")[2]
        self.assertNotRegex(asked, r'"(Length|Price): \1"')
        self.assertIn("30 cm", asked)

    def test_a_page_that_nobody_can_read(self):
        self.write("guide/broken.docx", "This is no archive.")
        self.write("arabic/broken.docx", "This is none either.")
        self.cli("compare", self.config, code=None)
        self.cli("audit", self.config, code=None)
        while (told := self.page())["package"] is not None:
            self.assertNotIn("broken.docx", told["package"]["page"] or "")
            self.assertNotIn('- ""', told["text"])
            self.give({"package": told["package"]["name"], "wrong": []} if told["package"]["page"] is None else self.reply(told), code=(0, 3))
        self.assertEqual(sorted(x["file"] for x in told["unreadable"]), ["arabic/broken.docx", "guide/broken.docx"])
        said = self.cli("judge", "status", self.config, code=(0, 3))
        self.assertIn("2 documents could not be read, so nobody is asked about them", said)

    def test_numbers_that_are_missing_are_explained(self):
        told = self.page()
        self.assertNotIn("Numbers that are missing", told["text"])
        self.give({"package": told["package"]["name"], "undecided": [list(self.names(told["text"]).values())[1]]}, code=3)
        self.assertIn("Numbers that are missing here belong to sentences that need no answer now", self.page()["text"])


class ReadingTests(MetCase):
    def test_the_documents_that_decide_come_once(self):
        first = self.page("--brief")
        mark = first["package"]["seen"]
        self.assertIn(f"--seen {mark}", first["text"])
        again = self.page("--brief", "--seen", mark)
        self.assertIn(f"THE DOCUMENTS THAT DECIDE: as before ({mark})", again["text"])
        self.assertNotIn("| Customers can return a product within 14 days.", again["text"])
        self.assertLess(len(again["text"]), len(first["text"]))
        self.assertEqual(self.names(again["text"]), self.names(first["text"]))
        self.write("rules/rules.md", RULES.replace("14 days", "15 days"))
        self.cli("watch", self.config, code=None)
        other = self.page("--brief", "--seen", mark)
        self.assertNotEqual(other["package"]["seen"], mark)
        self.assertIn("15 days", other["text"])
        self.assertNotIn("as before", other["text"])

    def test_a_package_as_a_file(self):
        file = self.config.parent / "package.txt"
        said = self.cli("judge", "next", self.config, "--output", file, code=(0, 3))
        self.assertLess(len(said), 400)
        whole = file.read_text("utf-8")
        self.assertTrue(whole.startswith(judging.HEAD))
        self.assertIn(self.page()["text"], whole)
        self.cli("judge", "next", self.config, "--output", file, "--brief", code=(0, 3))  # An earlier package is replaced.
        self.assertNotEqual(file.read_text("utf-8"), whole)
        for path, words in ((self.write("notes.txt", "My notes.\n"), "holds something else than a package"), (self.config.parent / "guide/package.txt", "overlaps with the source guide"), (self.config, "holds something else")):
            before = path.read_bytes() if path.exists() else None
            with self.subTest(path.name):
                self.cli("judge", "next", self.config, "--output", path, code=2)
                self.assertIn(words, self.stderr)
                self.assertEqual(path.read_bytes() if path.exists() else None, before)

    def test_the_prompt_tells_how_to_begin_a_command(self):
        for language, words in (("en", "in place of that word"), ("ar", "`kazproof`")):
            text = prompting.work(project=self.config, task="judge", language=language).result["text"]
            self.assertIn(words, text)
            for part in ("--seen MARK", "--output", "judge-package.txt", "--kind finding"):
                self.assertIn(part, text)
            self.assertNotIn("--state all", text)


class ToldTests(MetCase):
    def test_one_number_everywhere_and_the_way_to_the_rest(self):
        told = self.page()
        self.give(self.reply(told, wrong=[self.wrong(told, "30 days", "within 14 days")]))
        status = self.status()
        answers = self.run_json("judge", "answers", self.config, "--which", "disagree", code=(0, 1, 3))["result"]
        search = self.run_json("review", "search", self.config, "--judged", "disagree", code=(0, 1, 3))["result"]
        self.assertGreater(answers["places"], 0)
        self.assertEqual({len(status["disagree"]), answers["places"], answers["counts"]["disagree"], search["found"]}, {answers["places"]})
        said = self.cli("judge", "status", self.config, code=(0, 3))
        self.assertEqual("more, all with kazproof judge answers" in said, answers["places"] > 5)

    def test_what_was_counted_before_is_not_told_for_another_state(self):
        """The list remembers which answers say the opposite. A person who speaks about one takes it out."""
        def marked(what: str) -> dict[str, str]:
            with open_store(load_project(self.config)) as store:
                known = {x["piece"]: x["id"] for x in judge_seen.opposites(quick(store), short=True)}
                self.assertEqual(known, {x["piece"]: x["id"] for x in judge_seen.opposites(store)}, what)
            return known
        self.assertEqual(marked("before anybody judged"), {})
        told = self.page()
        q = self.number("Delivery takes 3 working days.", told["text"])
        self.give({"package": told["package"]["name"], "wrong": [{"q": q, "verdict": "contradicted", "reason": "x", "proof": [{"file": "rules/rules.md", "quote": "within 14 days"}], "change": "A", "severity": "High"}]}, code=(0, 1, 3))
        opposite = marked("after the judge")
        with open_store(load_project(self.config)) as store:
            wrong = [i for i in opposite.values() if i.startswith("decision:") and store.get(i).verdict == "contradicted"]
        self.assertEqual(len(wrong), 1)
        self.cli("review", "decide", self.config, wrong[0], "--verdict", "insufficient", "--reason", "I looked", "--actor", "rana", code=None)
        self.assertEqual(set(marked("after a person").values()), set(opposite.values()) - {wrong[0]})

    def test_a_judged_difference_is_shown_as_judged(self):
        told = self.page()
        ribbon = self.number("green ribbon", told["text"])
        self.give(self.reply(told, wrong=[{"q": ribbon, "verdict": "different", "reason": "The Arabic page says nothing about it.", "proof": [{"file": "A", "quote": "Every parcel has a green ribbon."}], "change": "B", "severity": "Low"}]))
        found = next(f for f in self.findings().values() if f["type"].startswith("translation/") and f["status"] == "open" and "ribbon." in f["title"])
        said = self.cli("explain", self.config, found["id"], code=(0, 1, 3))
        self.assertIn("judged by AI, Judge One", said)
        self.assertNotIn("found by rules, not judged yet", said)

    def test_a_withdrawn_finding_has_no_severity(self):
        self.give(self.reply(self.page()))
        found = self.run_json("review", "search", self.config, "--kind", "finding", "--state", "closed", code=(0, 1, 3))["result"]["items"]
        gone = [x for x in found if x["status"] == "withdrawn"]
        self.assertTrue(gone)
        self.assertEqual({x["severity"] for x in gone}, {None})
        shown = self.run_json("review", "search", self.config, "--kind", "finding", "--state", "all", code=(0, 1, 3))["result"]["items"]
        self.assertTrue(all(x["severity"] for x in shown if x["status"] != "withdrawn"))


class ItselfTests(AcrossCase):
    pages = {**PAGES, "advice.md": "# Advice\n\nMost people like the quiet mornings here.\n\nKeep the lamp on during the night.\n\nYes.\n"}

    def test_a_sentence_is_no_proof_against_itself(self):
        self.undecide()
        told = self.page()
        self.give({"package": told["package"]["name"], "wrong": [self.conflict(told, FREE, PAID)]}, code=0)
        found = [f for f in self.findings().values() if f["status"] == "open"]
        self.assertEqual(len(found), 2)
        report = self.run_json("report", self.config, code=(0, 1, 3))["result"]["report"]
        texts = {x["id"]: x["excerpt"] for x in report["proofs"]}
        self.assertEqual(sorted(texts[e] for a in report["answers"] if a["verdict"] == "conflict" for e in a["evidence"]), sorted([FREE, PAID]))
        for f in found:
            own, other = (FREE, PAID) if FREE in f["title"] else (PAID, FREE)
            said = self.cli("explain", self.config, f["id"], code=(0, 1, 3)).partition("finding for ")[2]
            self.assertIn(other, said)
            self.assertNotIn(own, said)

    def test_a_word_or_two_are_not_compared(self):
        """Everything longer is, also what looks like a remark: no rule knows every form of an instruction."""
        for _ in range(9):
            told = self.page()
            if not told["package"]["page"]:
                break
            text = told["text"]
            self.give({"package": told["package"]["name"], **{"no_claim" if "advice.md" in told["package"]["page"] else "undecided": re.findall(r"^\[(Q\d+)\]", text, re.M)}})
        self.assertIn("Keep the lamp on", told["text"])
        self.assertIn(FREE, told["text"])
        self.assertIn("quiet mornings", told["text"])
        self.assertNotIn('"Yes."', told["text"])


class NoteTests(unittest.TestCase):
    """A remark that is often wrong is read by nobody."""

    def told(self, text: str, language: str, *quotes: str) -> str:
        return checks.differing(claim(text, language=language), quotes, ("en", "ar"))

    def test_the_same_value_in_another_language(self):
        for text, language, quote in (("العرض ساري من ١ يناير ٢٠٢٦", "ar", "Valid from 1 January 2026"), ("Fast for 6 hours.", "en", "صم لمدة ست ساعات"), ("Valid from 1 January.", "en", "1 January 2026"), ("Pay within 30 days.", "en", "within 14 to 30 days")):
            with self.subTest(text):
                self.assertEqual(self.told(text, language, quote), "")

    def test_what_nobody_can_be_sure_of(self):
        for text, quote in (("It works since v1.", "New in v2"), ("We are open until midnight.", "closed at 23:00"), ("It keeps 1800 rows.", "It keeps 20 entries"), ("A year costs $168.", "| Team | $24 | $240 |"), ("Pay within 30 days.", "Pay in time.")):
            with self.subTest(text):
                self.assertEqual(self.told(text, "en", quote), "")

    def test_another_value_in_its_place(self):
        for text, language, quote, value in (("العرض ساري من ٢ يناير ٢٠٢٦", "ar", "Valid from 1 January 2026", "٢ يناير ٢٠٢٦"), ("Fast for 6 hours.", "en", "صم لمدة 8 ساعات", "6 hours"), ("It costs $20.", "en", "The price is $25", "$20")):
            with self.subTest(text):
                self.assertEqual(self.told(text, language, quote), f"The statement says {value}, and no cited passage does.")


if __name__ == "__main__":
    unittest.main()
