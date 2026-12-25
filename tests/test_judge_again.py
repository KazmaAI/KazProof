"""Small slips of a judge cost no verdict that has a proof, and a permitted model is asked once more for what could not be stored."""
from __future__ import annotations

from pathlib import Path
import re
import sys
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import judge_fields, judge_run, judge_texts
from kazproof.app.waiting import stoppable
from kazproof.assist.contract import Reply
from kazproof.interfaces import cli
from kazproof.report import arabic
from support import models
import test_judge_across
from test_judge_across import AcrossCase, FREE, PAID
from test_judge_pages import JobCase, PageCase

A, B = ("guide", "docs/setup.md"), ("arabic", "docs/setup.ar.md")
TWO = {"A": A, "B": B}
THREE = {**TWO, "C": ("guide", "other/faq.md")}
BOTH = ("A, B", "A and B", "A/B", "A+B", "AB", "both", "Both pages", "all", ["A", "B"], '["A", "B"]', "A (and B)", "A & B", "a, b", "B and A", "pages A and B", "guide/docs/setup.md, arabic/docs/setup.ar.md", "setup.md and setup.ar.md", "docs\\setup.md + B")


class FieldTests(unittest.TestCase):
    def test_every_way_to_name_both_pages(self):
        for said in BOTH:
            self.assertEqual(judge_fields.pages(said, TWO), ({A, B}, "", True), said)

    def test_one_page_is_one_page(self):
        for said, file in (("A", A), ("B", B), ("b", B), ("page A", A), ("A, not B", A), ("B (not A)", B), ("A: the period is old", A), ("setup.ar.md", B), ("guide/docs/setup.md", A), (["B"], B), ("A.", A)):
            self.assertEqual(judge_fields.pages(said, TWO), ({file}, "", True), said)
        self.assertEqual(judge_fields.pages("A, C", THREE)[0], {A, THREE["C"]})

    def test_the_heading_of_a_page_names_it(self):
        for said in ("A", "a", "guide/docs/setup.md", "A: guide/docs/setup.md", "a: guide/docs/setup.md", "--- A: guide/docs/setup.md", "[A] guide/docs/setup.md", "Page A: guide/docs/setup.md", "A (guide/docs/setup.md)", "A guide/docs/setup.md", "A: guide\\docs\\setup.md", "A - docs/setup.md"):
            self.assertEqual(judge_fields.page(said, TWO), A, said)
        for said in ("B: guide/docs/setup.md", "A: arabic/docs/setup.ar.md", "C: guide/docs/setup.md", "A: rules/rules.md", "A: setup", "A:", "docs/setup.md", "", "Aguide/docs/setup.md"):
            self.assertIsNone(judge_fields.page(said, TWO), said)

    def test_words_and_what_nobody_understands(self):
        for said, word, clear in (("rule", "rule", True), ("Code", "code", True), ("the setting in the code", "code", True), ("A rule", "rule", True), ("none", "none", True), ("", "none", True), (None, "none", True), ("page", "page", True), ("other", "other", True),
                                  ("xyz", "none", False), (7, "none", False), ({"x": 1}, "none", False), (["A setting"], "code", True), ("Z", "none", False), ([[["A"]]], "none", False)):
            self.assertEqual(judge_fields.pages(said, TWO), (frozenset(), word, clear), said)

    def test_the_other_small_fields(self):
        for said, grade, noted in (("High", "High", False), ("high", "High", False), ("Medium/High", "High", False), ("very bad", "Medium", True), (None, "Medium", True), (3, "Medium", True), ("Highly odd", "Medium", True)):
            found = judge_fields.severity(said)
            self.assertEqual((found[0], bool(found[1])), (grade, noted), said)
        self.assertIn("'very bad'", judge_fields.severity("very bad")[1])
        for said, line, noted in ((12, 12, False), ("12", 12, False), ("12-14", 12, False), ("line 12", 12, False), (None, None, False), (0, None, False), (-3, None, True), ("top", None, True), (True, None, True), ([4], None, True)):
            found = judge_fields.line(said)
            self.assertEqual((found[0], bool(found[1])), (line, noted), said)
        self.assertEqual((judge_fields.cause(["a", "b"]), judge_fields.cause(None), judge_fields.cause({})[0]), (("a, b", ""), ("", ""), ""))
        self.assertEqual(len(judge_fields.cause("x" * 400)[0]), judge_fields.CAUSE)


class ChangeCase(PageCase):
    def wrong(self, **more) -> tuple[dict, str, str]:
        """The same mistake on both pages, in one entry."""
        self.write("arabic/returns.md", self.arabic.replace("14", "20"))
        self.cli("watch", self.config, code=None)
        self.told = self.page()
        one, two = self.number("30 days", self.told["text"]), self.number("20 يوم", self.told["text"])
        return {"q": [one, two], "verdict": "contradicted", "reason": "The rules allow 14 days.", "proof": [{"file": "rules/rules.md", "quote": "within 14 days"}], "severity": "High", "cause": "old period", **more}, one, two

    def fixes(self) -> dict[str, tuple[str, str]]:
        found = self.run_json("judge", "answers", self.config, code=(0, 1, 3))["result"]
        return {x["file"]: (x["verdict"], x["change"]) for g in found["groups"] for x in reversed(g["shown"])}  # Of each page the first one counts, which is the sentence itself.


class ChangeTests(ChangeCase):
    def test_both_pages_named_in_any_way(self):
        for n, said in enumerate(("A, B", "A and B", "A/B", "A+B", "AB", "both", ["A", "B"], "guide/returns.md, arabic/returns.md", "A (and B)")):
            with self.subTest(said):
                self.setUp() if n else None
                entry, _, _ = self.wrong(change=said)
                after = self.give(self.reply(self.told, wrong=[entry]), code=0)
                self.assertEqual((after["refused"], after["missing"]), (0, []), after["items"])
                self.assertEqual(self.fixes(), dict.fromkeys(("guide/returns.md", "arabic/returns.md"), ("contradicted", "page")))
                self.assertEqual([x["notes"] for x in after["items"] if x["verdict"] == "contradicted" and x["notes"]], [])

    def test_what_cannot_be_understood_costs_nothing_and_is_told(self):
        entry, one, two = self.wrong(change="the thing over there", severity="terrible", cause=7)
        after = self.give(self.reply(self.told, wrong=[entry]), code=0)
        notes = " ".join(n for x in after["items"] if x["q"] in (one, two) for n in x["notes"])
        for words in ("'the thing over there'", "'terrible'", "'7'"):
            self.assertIn(words, notes)
        self.assertEqual(self.fixes(), dict.fromkeys(("guide/returns.md", "arabic/returns.md"), ("contradicted", "none")))

    def test_a_page_that_is_not_named_is_the_other_one(self):
        entry, _, two = self.wrong(change="A")
        after = self.give({"package": self.told["package"]["name"], "wrong": [{**entry, "q": two}]}, code=3)
        self.assertEqual((after["refused"], self.fixes()), (0, {"arabic/returns.md": ("contradicted", "other")}))
        self.assertIn("change names only A", " ".join(n for x in after["items"] for n in x["notes"]))

    def test_the_line_of_a_quotation_is_a_help_and_no_condition(self):
        for n, line in enumerate(("3-4", "near the top", 999, -1)):
            with self.subTest(line):
                self.setUp() if n else None
                entry, _, _ = self.wrong(change="A, B")
                entry["proof"][0]["line"] = line
                self.assertEqual(self.give(self.reply(self.told, wrong=[entry]), code=0)["refused"], 0)

    def test_verdict_proof_and_numbers_stay_strict(self):
        entry, _, _ = self.wrong(change="A, B")
        for bad, why in (({"verdict": "wrongish"}, "not 'wrongish'"), ({"proof": [{"file": "rules/rules.md", "quote": "within 15 days"}]}, "within 15 days"), ({"proof": []}, ""), ({"q": ["Q99"]}, "no such sentence"), ({"reason": ""}, "reason")):
            after = self.give({"package": self.told["package"]["name"], "wrong": [{**entry, **bad}]}, code=3)
            self.assertEqual(after["stored"], 0, bad)
            self.assertIn(why, " ".join(x["reason"] for x in after["items"] if x["state"] == "refused"))

    def test_the_judge_is_told_that_several_letters_are_allowed(self):
        self.assertIn('"A, B"', self.page()["text"])


class BothSidesTests(ChangeCase):
    """A rule called two sentences different, and the judge found one mistake in both."""

    def differing(self, *entries: dict) -> tuple[list[str], dict]:
        """The titles of the open differences that a rule had found, and what was told."""
        after = self.give(self.reply(self.told, wrong=entries), code=0)
        found = self.run_json("report", self.config, code=(0, 1, 3))["result"]["report"]["findings"]
        return [f["title"] for f in found if f["type"] == "translation/value" and f["status"] == "open"], after

    def test_one_entry_for_both_sides_says_that_they_agree(self):
        for n, verdict in enumerate(("contradicted", "conflict")):
            with self.subTest(verdict):
                self.setUp() if n else None
                entry, one, two = self.wrong(verdict=verdict, change="A, B" if verdict == "contradicted" else "rule")
                if verdict == "conflict":
                    entry["proof"].append({"file": "product/settings.toml", "quote": "keep_days = 60"})
                self.assertTrue(self.before())
                found, after = self.differing(entry)
                self.assertEqual(found, [])
                self.assertEqual({x["q"] for x in after["items"] if x["verdict"] == verdict}, {one, two})  # Both sentences stay wrong.
                self.assertFalse([x for x in after["items"] if x["verdict"] == "different"])

    def before(self) -> list:
        return [f for f in self.run_json("report", self.config, code=(0, 1, 3))["result"]["report"]["findings"] if f["type"] == "translation/value" and f["status"] == "open" and "20" in f["title"]]

    def test_a_quotation_of_the_other_side_says_that_they_differ(self):
        for n, place in enumerate(("A", "guide/returns.md", "A: guide/returns.md")):
            with self.subTest(place):
                self.setUp() if n else None
                entry, _, _ = self.wrong(verdict="conflict", change="A, B")
                entry["proof"] += [{"file": place, "quote": "within 30 days"}, {"file": "B", "quote": "20 يومًا"}]
                self.assertEqual(len(self.differing(entry)[0]), 1)

    def test_one_side_alone_or_two_entries_say_that_they_differ(self):
        entry, one, _ = self.wrong(change="A")
        self.assertEqual(len(self.differing({**entry, "q": one})[0]), 1)
        self.setUp()
        entry, one, two = self.wrong(change="page")
        self.assertEqual(len(self.differing({**entry, "q": one}, {**entry, "q": two, "reason": "20 days are too long."})[0]), 1)

    def test_an_entry_that_calls_them_different_counts(self):
        entry, one, two = self.wrong(change="A, B")
        other = {"q": [one, two], "verdict": "different", "reason": "30 days and 20 days.", "proof": [{"file": "A", "quote": "within 30 days"}, {"file": "B", "quote": "20 يومًا"}], "change": "A, B", "severity": "High"}
        self.assertEqual(len(self.differing(entry, other)[0]), 1)


class HeadingTests(ChangeCase):
    def test_a_file_can_be_named_like_the_heading_of_its_page(self):
        entry, one, two = self.wrong()
        said = {**entry, "verdict": "different", "proof": [{"file": "A: guide/returns.md", "quote": "within 30 days"}, {"file": "B: arabic/returns.md", "quote": "20 يومًا"}], "change": "A: guide/returns.md"}
        after = self.give(self.reply(self.told, wrong=[said], looked=["A: guide/returns.md"]), code=0)
        self.assertEqual((after["refused"], [n for x in after["items"] for n in x["notes"] if "looked" in n]), (0, []), after["items"])
        self.assertIn("different", {x["verdict"] for x in after["items"]})

    def test_a_letter_of_another_page_is_refused(self):
        entry, _, _ = self.wrong(verdict="different", change="A")
        entry["proof"] = [{"file": "B: guide/returns.md", "quote": "within 30 days"}, {"file": "B", "quote": "20 يومًا"}]
        after = self.give(self.reply(self.told, wrong=[entry]), code=3)
        self.assertIn("B: guide/returns.md is no captured file", " ".join(x["reason"] for x in after["items"]))


class ArabicTests(unittest.TestCase):
    def test_every_remark_has_words(self):
        notes = [judge_fields.severity("bad")[1], judge_fields.severity(None)[1], judge_fields.cause("x" * 400)[1], judge_fields.cause(7)[1], judge_fields.line("top")[1], judge_texts.REASONS["both"], "change names only A, and this sentence of B is called wrong as well",
                 "change 'the thing' names no page, rule or code, so none is stored", "verdict expects one of contradicted, different, conflict, not 'odd'", "“14 days” stands 2 times in rules/rules.md. Line 3 is stored", "“14 days” stands 2 times in rules/rules.md. The first place is stored"]
        for said in notes:
            self.assertRegex(arabic.sentence(said) or "", "[\u0621-\u064a]{3}", said)


class AgainTests(JobCase):
    """Only the page in two languages is of interest. The others are answered with nothing found."""

    def one(self, request) -> dict:
        names = self.names(request.material)
        old = next(q for said, q in names.items() if "30 days" in said)
        return {"q": old, "verdict": "contradicted", "reason": "The rules allow 14 days.", "proof": [{"file": "rules/rules.md", "quote": "within 14 days"}], "change": "A", "severity": "High", "cause": "old period"}

    def slips(self, request, first: dict, then: dict | None = None):
        """The first answer about the page is changed by `first`, and the second one by `then`."""
        if "30 days" not in "".join(self.names(request.material)):
            return self.undecided(request)
        entry = {**self.one(request), **((then or {}) if "not taken:" in request.material else first)}
        return {**self.undecided(request), "wrong": [entry], "undecided": [q for q in self.names(request.material).values() if q != self.one(request)["q"]]}

    def second(self, fake) -> list[str]:
        return [x.material for x in fake.requests if "not taken:" in x.material]

    BAD = {"proof": [{"file": "rules/rules.md", "quote": "within 15 days"}]}

    def test_what_was_refused_is_asked_once_more_with_the_reason(self):
        fake = models.Fake(lambda request: self.slips(request, self.BAD))
        told = self.go(fake, "--jobs", "1", code=0)
        self.assertEqual((told["requests"], told["refused"], told["missing"], told["left"]["total"], told["asked_again"], told["stored_then"]), (9, 0, [], 0, 2, 2), told["items"])  # The sentence and the one beside it, because whether they differ was open as well.
        [again] = self.second(fake)
        self.assertEqual(len(self.names(again)), 2)
        self.assertEqual(again.count("has no answer yet"), 1)
        line = next(x for x in again.splitlines() if "not taken:" in x)
        self.assertIn("30 days", line)
        self.assertIn("within 15 days", line)
        self.assertIn("within 14 days", again)  # What decides stands there again.
        self.assertEqual(self.result("assist", "usage", self.config)["totals"]["local"]["calls"], 9)

    def test_only_once(self):
        fake = models.Fake(lambda request: self.slips(request, self.BAD, self.BAD))
        told = self.go(fake, "--jobs", "1", code=3)
        self.assertEqual((len(self.second(fake)), told["refused"], told["stored_then"], told["left"]["total"] > 0), (1, 1, 0, True))

    def test_what_was_left_out_is_asked_as_well(self):
        def answer(request):
            said = self.undecided(request)
            if "=== THE PAGE ===" in request.material and "not taken:" not in request.material and "30 days" in request.material:
                said["undecided"] = said["undecided"][1:]
            return said
        fake = models.Fake(answer)
        told = self.go(fake, "--jobs", "1", code=0)
        self.assertEqual((told["missing"], told["left"]["total"]), ([], 0))
        self.assertIn("did not name this sentence", self.second(fake)[0])

    def test_nothing_is_asked_twice_if_all_was_stored(self):
        fake = models.Fake(self.undecided)
        self.assertEqual((self.go(fake, "--jobs", "1")["requests"], self.second(fake)), (8, []))

    def test_the_permission_counts_it(self):
        fake = models.Fake(lambda request: self.slips(request, self.BAD))
        told = self.go(fake, "--jobs", "1", permit=self.permit(calls=1), code=3)
        self.assertEqual((told["requests"], len(fake.requests), told["refused"]), (1, 1, 1))
        self.assertIn("may use 1 request", told["stopped"])

    def test_a_limit_of_one_page_still_has_its_second_request(self):
        fake = models.Fake(lambda request: self.slips(request, self.BAD))
        self.assertEqual((self.go(fake, "--jobs", "1", "--limit", "1")["requests"], len(self.second(fake))), (2, 1))

    def test_after_a_stop_nothing_is_asked_once_more(self):
        permit, stop = self.permit(), threading.Event()

        def answer(request):
            stop.set()
            time.sleep(0.5)  # The answer comes while the run ends.
            return self.slips(request, self.BAD)
        fake = models.Fake(answer)
        with patch.object(judge_run, "provider_for", return_value=fake), stoppable(stop.is_set):
            self.assertNotEqual(cli.main(["judge", "run", str(self.config), "--permissions", str(permit), "--jobs", "1"]), 0)
        self.assertEqual((len(fake.requests), self.second(fake)), (1, []))
        self.assertGreater(self.status()["judged"], 0)  # The rest of that answer is kept.

    def test_no_answer_brings_no_second_request(self):
        fake = models.Fake(lambda request: Reply("answered", text="no idea") if "30 days" in request.material else self.undecided(request))
        self.go(fake, "--jobs", "1", "--limit", "1")
        self.assertEqual(self.second(fake), [])

    def test_a_failed_second_request_keeps_the_first_reason(self):
        fake = models.Fake(lambda request: Reply("failed", detail="broke off") if "not taken:" in request.material else self.slips(request, self.BAD))
        told = self.go(fake, "--jobs", "1", "--limit", "1", code=3)
        self.assertEqual(told["refused"], 1)
        self.assertIn("within 15 days", " ".join(x["reason"] for x in told["items"]))

    def test_the_reason_names_no_source_that_the_model_may_not_see(self):
        bad = {"proof": [{"file": "product/settings.toml", "quote": "keep_days = 61"}]}
        told = self.page()
        old = self.number("30 days", told["text"])
        after = self.give({"package": told["package"]["name"], "wrong": [{"q": old, "verdict": "contradicted", "reason": "Another number.", "change": "A", "severity": "High", **bad}]}, code=3)
        self.assertIn("keep_days = 60", " ".join(x["reason"] for x in after["items"]))  # An agent that may see every file is told what stands there.
        fake = models.Fake(lambda request: self.slips(request, bad))
        self.go(fake, "--jobs", "1", permit=self.permit(sources='["rules", "guide", "arabic"]'))
        [again] = self.second(fake)
        self.assertNotIn("keep_days = 60", again)
        self.assertIn("not taken: ", again)

    def test_the_question_across_the_pages_comes_although_one_stays_refused(self):
        fake = models.Fake(lambda request: self.slips(request, self.BAD, self.BAD))
        told = self.go(fake, "--jobs", "1", code=3)
        self.assertGreater(told["left"]["total"], 0)
        self.assertEqual([x.material.startswith("package: across@") for x in fake.requests].count(True), 1)
        self.assertTrue(fake.requests[-1].material.startswith("package: across@"))

    def test_it_does_not_come_before_every_page_was_asked(self):
        fake = models.Fake(lambda request: self.slips(request, self.BAD, self.BAD))
        self.go(fake, "--jobs", "1", "--limit", "3")
        self.go(fake, "--jobs", "1", "--kind", "across", code=(0, 3))
        self.assertFalse(any(x.material.startswith("package: across@") for x in fake.requests))


class AcrossAgainTests(AcrossCase):
    go = test_judge_across.RunTests.go

    def test_a_contradiction_across_pages_is_found_beside_a_refused_one(self):
        def answer(request):
            said = test_judge_across.RunTests.said(request)
            if "=== THE PAGE ===" in request.material and "The bus stops" in request.material:
                lost = next(q for q, x in re.findall(r'^\[(Q\d+)\] \S+ "([^"]+)"', request.material, re.M) if "The bus stops" in x)
                said["undecided"].remove(lost)
            return said
        done, requests = self.go(answer)
        self.assertEqual((done["left"]["total"], len(requests)), (1, 5))
        self.assertIn(FREE, requests[-1].material)
        self.assertIn(PAID, requests[-1].material)
        self.assertEqual(self.run_json("judge", "answers", self.config, code=(0, 1, 3))["result"]["places"], 2)

    def test_an_unknown_severity_costs_no_contradiction(self):
        self.undecide()
        told = self.page()
        done = self.give({"package": told["package"]["name"], "wrong": [self.conflict(told, FREE, PAID, severity="Awful")]}, code=0)
        self.assertIn("'Awful'", " ".join(n for x in done["items"] for n in x["notes"]))


if __name__ == "__main__":
    unittest.main()
