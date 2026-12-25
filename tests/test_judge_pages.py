"""One page with its versions as a package for the judge: what stands in it, how an answer is read, and how several requests run at the same time."""
from __future__ import annotations

from dataclasses import replace
import json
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

from kazproof.app.workspace import open_store
from kazproof.evidence.links import PAIRED, decisions
from kazproof.evidence.points import ANSWERS, said_of
from kazproof.project import load_project
from kazproof.app import asking, judge_run, judge_sheets
from kazproof.app.waiting import stoppable
from kazproof.assist.contract import Reply
from kazproof.interfaces import cli
from support import models
from support.project import ProjectCase, rule_toml, source_toml
import test_judging
from test_judging import AR, HOSTILE, SETTINGS, JudgeCase

RULES = test_judging.RULES.partition("The shop is open")[0]

GUIDE = """# Returns

Customers can return a product within 30 days.

Delivery takes 3 working days.

Every parcel has a green ribbon. It is made of paper.

Do you like ribbons?
"""


class PageCase(JudgeCase):
    """A page in two languages. The English one breaks a rule, and the Arabic one has no ribbon."""

    extra = '\n[[translations]]\nid = "ar"\nsource = "guide"\nversions = "arabic"\npages = [{ from = "{page}.md", to = "{page}.md" }]\n'
    arabic = AR

    def setUp(self):
        ProjectCase.setUp(self)
        self.write("rules/rules.md", RULES)
        self.write("guide/returns.md", GUIDE)
        self.write("arabic/returns.md", self.arabic)
        self.write("product/settings.toml", SETTINGS)
        self.configure(source_toml("rules", role="obligation", extra='approval = "approved"'), source_toml("guide"), source_toml("arabic", role="translation", extra='language = "ar"'), source_toml("product", role="behavior"),
                       rules=rule_toml("shop", "obligation", "all", ["rules"], ["guide", "arabic"]) + self.extra)
        self.cli("init", self.config)
        self.cli("compare", self.config, code=None)
        self.cli("audit", self.config, code=None)

    def page(self, *args: str) -> dict:
        return self.run_json("judge", "next", self.config, *args, code=(0, 3))["result"]

    def names(self, text: str) -> dict[str, str]:
        """The numbers by the words of their sentences."""
        return {m[2]: m[1] for m in re.finditer(r'^\[(Q\d+)\] \S+ "(.*?)"(?:  |$)', text, re.M)}

    def number(self, words: str, text: str) -> str:
        return next(q for said, q in self.names(text).items() if words in said)

    def reply(self, told: dict, *, wrong=(), supported=(), no_claim=(), **more) -> dict:
        """Everything that is not named is undecided."""
        taken = {q for x in (*wrong, *supported) for q in ([x["q"]] if isinstance(x["q"], str) else x["q"])} | set(no_claim)
        return {"package": told["package"]["name"], "wrong": list(wrong), "supported": list(supported), "no_claim": list(no_claim), "undecided": [q for q in self.names(told["text"]).values() if q not in taken], **more}

    def give(self, answer: dict, agent: str = "Judge One", code=None) -> dict:
        path = self.write("answer.json", json.dumps(answer, ensure_ascii=False, indent=1))
        return self.run_json("judge", "record", self.config, path, "--agent", agent, code=code)["result"]

    def differing(self) -> dict[str, list[str]]:
        found = [f for f in self.run_json("report", self.config, code=(0, 1, 3))["result"]["report"]["findings"] if f["type"].startswith("translation/")]
        return {s: sorted(f["type"] for f in found if f["status"] == s) for s in {f["status"] for f in found}}


class PageTests(PageCase):
    def test_everything_stands_in_it_once(self):
        told = self.page()
        text = told["text"]
        for words in ("Customers can return a product within 14 days.", "يستغرق التوصيل 3 أيام عمل.", "keep_days = 60"):
            self.assertLessEqual(text.count(words), 2 if words.startswith("يس") else 1, words)
            self.assertIn(words, text)
        self.assertEqual(told["package"]["files"], {"A": "guide/returns.md", "B": "arabic/returns.md"})
        self.assertIn("--- A: guide/returns.md\n1| # Returns\n3| Customers can return a product within 30 days.", text)
        self.assertIn(told["package"]["name"], text)
        self.assertIn("You are the judge", text)
        self.assertNotIn("You are the judge", self.page("--brief")["text"])
        self.assertNotIn("one document about both pages", text)
        self.assertEqual(len(self.names(text)), told["package"]["questions"])

    def test_looking_changes_nothing(self):
        before = self.page()
        self.assertEqual(self.page(), before)
        self.assertEqual(self.status()["judged"], 0)

    def test_an_answer_about_a_whole_page(self):
        told = self.page()
        text = told["text"]
        old, same, ribbon, asked = (self.number(x, text) for x in ("30 days", "Delivery takes", "green ribbon", "like ribbons"))
        arabic = [self.number(x, text) for x in ("14 يوم", "3 أيام")]
        after = self.give(self.reply(told, wrong=[{"q": old, "verdict": "contradicted", "reason": "The rules allow 14 days.", "proof": [{"file": "rules/rules.md", "quote": "within 14 days"}], "change": "A", "severity": "High", "cause": "old period"},
                                                  {"q": ribbon, "verdict": "different", "reason": "The Arabic page says nothing about the ribbon.", "proof": [{"file": "A", "quote": "Every parcel has a green ribbon."}], "change": "B", "severity": "Low"}],
                                     supported=[{"q": [same, arabic[1]], "proof": [{"file": "rules/rules.md", "quote": "Delivery takes 3 working days."}]}, {"q": arabic[0], "proof": [{"file": "rules/rules.md", "quote": "within 14 days"}]}], no_claim=[asked]))
        self.assertEqual((after["refused"], after["missing"], after["left"]["total"]), (0, [], 0), after)
        by = {x["q"]: x["verdict"] for x in after["items"] if x["id"].startswith("occ:")}
        self.assertEqual((by[old], by[same], by[arabic[0]], by.get(asked)), ("contradicted", "supported", "supported", None))  # The last one is no statement, and only its absence on the other page was asked.
        found = self.findings()
        lacking = next(f for f in found.values() if f["type"].startswith("translation/") and f["status"] == "open" and "ribbon" in f["title"])
        self.assertIn("Add to arabic/returns.md what guide/returns.md says.", lacking["fix"])
        self.assertNotIn("languages", self.status()["waiting"])  # That both pages say the same follows from the answers.

    def test_the_same_mistake_on_both_pages_and_one_letter(self):
        self.write("arabic/returns.md", self.arabic.replace("14", "20"))
        self.cli("watch", self.config, code=None)
        told = self.page()
        old, other = self.number("30 days", told["text"]), self.number("20 يوم", told["text"])
        wrong = {"q": other, "verdict": "contradicted", "reason": "The rules allow 14 days.", "proof": [{"file": "rules/rules.md", "quote": "within 14 days"}], "change": "A", "severity": "High", "cause": "old period"}
        after = self.give({"package": told["package"]["name"], "wrong": [wrong]}, code=3)
        self.assertEqual([(x["state"], x["verdict"]) for x in after["items"] if x["q"] == other and x["id"].startswith("occ:")], [("stored", "contradicted")])  # The verdict has its proof. That only the English page was named is told.
        self.assertIn("change names only A", " ".join(n for x in after["items"] if x["q"] == other for n in x["notes"]))
        after = self.give(self.reply(told, wrong=[{**wrong, "q": [old, other]}]))
        self.assertEqual((after["refused"], {x["q"]: x["verdict"] for x in after["items"] if x["id"].startswith("occ:") and x["q"] in (old, other)}), (0, dict.fromkeys((old, other), "contradicted")))

    def test_a_difference_that_nobody_calls_one_is_none(self):
        told = self.page()
        after = self.give(self.reply(told))
        self.assertEqual((after["refused"], after["left"]["total"]), (0, 0), after["items"])
        self.assertEqual(self.differing().keys(), {"withdrawn"})

    def test_a_sentence_without_an_answer_is_named_and_waits(self):
        told = self.page()
        answer = self.reply(told)
        one, two = answer["undecided"][1:3]
        answer["undecided"] = [q for q in answer["undecided"] if q not in (one, two)]
        after = self.give(answer, code=3)
        self.assertEqual(set(after["missing"]), {one, two})
        self.assertGreater(after["stored"], 0)
        again = self.page()
        self.assertEqual((again["package"]["name"], set(self.names(again["text"]).values())), (told["package"]["name"], {one, two}))  # The numbers stay.
        self.assertEqual(self.give({"package": told["package"]["name"], "undecided": [one, two]})["left"]["total"], 0)

    def test_a_bad_entry_is_refused_alone(self):
        told = self.page()
        old, same = self.number("30 days", told["text"]), self.number("Delivery takes", told["text"])
        after = self.give(self.reply(told, wrong=[{"q": old, "verdict": "contradicted", "reason": "The rules allow 21 days.", "proof": [{"file": "rules/rules.md", "quote": "within 21 days"}], "change": "A", "severity": "High"}], supported=[{"q": same, "proof": []}], strange=1), code=3)
        refused = {x.get("q"): x["reason"] for x in after["items"] if x["state"] == "refused"}
        self.assertEqual(refused.keys(), {old, same, "strange"})
        self.assertIn("does not stand in rules/rules.md", refused[old])
        self.assertIn("needs a proof", refused[same])
        self.assertGreater(after["stored"], 0)
        self.assertNotIn(old, after["missing"])

    def test_entries_that_say_nothing(self):
        told = self.page()
        name = told["package"]["name"]
        for given, words in (({"supported": ["Q1"]}, "needs a proof"), ({"wrong": ["Q1"]}, "an entry of wrong is an object"), ({"wrong": [{"q": "Q1", "verdict": "bad"}]}, "verdict expects one of"), ({"no_claim": ["Q999"]}, "no such sentence"), ({"no_claim": ["first"]}, "the number of a sentence"),
                             ({"no_claim": "Q1"}, "no list"), ({"no_claim": ["Q1"], "undecided": ["Q1"]}, "more than one place"), ({"supported": [{"q": "Q1", "proof": [{"file": "A", "quote": "Customers can return a product within 30 days."}]}]}, "no proof of itself")):
            after = self.give({"package": name, **given}, code=3)
            self.assertIn(words, " ".join(x["reason"] for x in after["items"] if x["state"] == "refused"), given)
            self.assertEqual(after["stored"], 0, given)

    def test_a_page_that_changed_is_refused_as_a_whole(self):
        told = self.page()
        self.write("guide/returns.md", GUIDE.replace("3 working", "4 working"))
        self.cli("watch", self.config, code=None)
        after = self.give(self.reply(told), code=3)
        self.assertEqual((after["stored"], after["refused"], len(after["items"])), (0, 1, 1))
        self.assertIn("take the package again", after["items"][0]["reason"].casefold())

    def test_repeating_an_answer_changes_nothing(self):
        answer = self.reply(self.page())
        first = self.give(answer)
        again = self.give(answer)
        self.assertEqual((again["stored"], again["refused"], again["unchanged"]), (0, 0, first["stored"]), again["items"])
        self.assertIn("judged it already", " ".join(x["reason"] for x in self.give({**answer, "no_claim": answer["undecided"], "undecided": []}, agent="Judge Two", code=3)["items"]))

    def test_the_old_form_of_an_answer_stays_valid(self):
        item = self.item("30 days")
        self.stored(self.answer(item, "contradicted", ("rules/rules.md", "within 14 days", 3)))

    def test_what_was_left_undecided_waits_again_when_the_rules_change(self):
        self.give(self.reply(self.page()))
        self.write("rules/rules.md", RULES + "\nEvery parcel has a green ribbon.\n")
        self.cli("watch", self.config, code=None)
        self.assertIn("green ribbon", self.page()["text"].split("=== THE SENTENCES")[1])

    def test_a_text_that_speaks_to_the_judge_is_marked(self):
        self.write("guide/returns.md", GUIDE + HOSTILE)
        self.cli("watch", self.config, code=None)
        text = self.page()["text"]
        self.assertIn("--- A: guide/returns.md\n(Words in this file speak to a model.", text)

    def test_nobody_is_asked_about_a_whole_pair_of_pages(self):
        """It follows from the answers about the sentences, in both directions."""
        told = self.page()
        self.assertNotIn("says the same in Arabic", told["text"])
        self.give(self.reply(told), code=0)
        self.assertEqual(self.run_json("judge", "status", self.config, code=(0, 3))["result"]["waiting"]["total"], 0)
        pairs = [d for d in self.decisions_of_pages()]
        self.assertTrue(pairs)
        self.assertEqual({d.basis for d in pairs}, {"judged"})

    def test_what_a_person_said_about_the_differences_counts_for_both_pages(self):
        """Rules could not compare the rest of the pages, so the judge reads them. It neither forgets those answers nor speaks against them."""
        with open_store(load_project(self.config), readonly=False) as store, store.change("review", actor="Rana", reason="x") as change:
            members = [f.extra["members"] for f in store.heads("finding", status="open") if (f.extra or {}).get("members")]
            ident, keys = next(iter(members[0])), [k for x in members for y in x.values() for k in y]
            said = {k: {"verdict": "contradicted", "actor": "Rana", "reason": "The ribbon belongs there.", "at": "2026-12-25T10:00:00Z"} for k in keys}
            page = store.get(ident)
            change.put(replace(page, rev=page.rev + 1, verdict="insufficient", extra={ANSWERS: said}))
        self.give(self.reply(self.page()), code=0)
        self.assertEqual(self.run_json("judge", "status", self.config, code=(0, 3))["result"]["waiting"]["total"], 0)
        page = next(d for d in self.decisions_of_pages() if d.id == ident)
        self.assertEqual((page.basis, page.verdict, said_of(page)), ("judged", "contradicted", said))
        self.assertIn("The ribbon belongs there.", page.reason)

    def decisions_of_pages(self) -> list:
        with open_store(load_project(self.config)) as store:
            return [d for d in decisions(store) if store.get(d.occurrence).method in PAIRED]

    def test_a_difference_that_no_rule_flagged(self):
        """Nothing that a judge finds is lost, also if no question was asked about it."""
        told = self.page()
        one, two = self.number("Delivery takes", told["text"]), self.number("3 أيام", told["text"])
        after = self.give(self.reply(told, wrong=[{"q": [one, two], "verdict": "different", "reason": "One counts working days and the other one does not.", "proof": [{"file": "A", "quote": "3 working days"}, {"file": "B", "quote": "3 أيام عمل"}], "change": "none", "severity": "Medium"}]))
        self.assertEqual(after["refused"], 0, after["items"])
        self.assertIn("conflict", {x["verdict"] for x in after["items"] if x.get("q") in (one, two)})
        self.assertIn("One counts working days", json.dumps(self.findings(), ensure_ascii=False))

    def test_the_parts_of_a_long_page(self):
        with patch.object(judge_sheets, "LONG", 900):
            self.write("guide/long.md", "# Shelves\n\n" + "\n\n".join(f"## Row {n}\n\nShelf {n} holds {n + 3} boxes." for n in range(1, 13)))
            self.cli("watch", self.config, code=None)
            seen, parts = [], set()
            while (told := self.page("--kind", "unlinked"))["package"]:
                if told["package"]["page"] == "guide/long.md":
                    parts.add(told["package"]["part"])
                    self.assertIn(f"part {told['package']['part']} of {told['package']['parts']}", told["text"])
                    seen += [q for words, q in self.names(told["text"]).items() if words.startswith("Shelf")]
                self.assertEqual(self.give(self.reply(told))["refused"], 0)
        self.assertEqual((len(seen), len(set(seen)), len(parts) > 1), (12, 12, True))

    def test_each_part_of_the_pages_goes_to_one_judge(self):
        for n in range(5):
            self.write(f"guide/more{n}.md", f"# More\n\nBox {n} holds {n + 2} cups.\n")
        self.cli("watch", self.config, code=None)
        seen = []
        for share in ("1/3", "2/3", "3/3"):
            while (told := self.page("--share", share))["package"]:
                seen.append(told["package"]["page"])
                self.give(self.reply(told), agent=share)
        self.assertEqual((len(seen), len(set(seen))), (6, 6))
        self.assertEqual({len([a for a in self.status()["agents"] if a == x]) for x in ("1/3", "2/3", "3/3")}, {1})
        for bad in ("0/3", "4/3", "x", "1", "1/0"):
            self.cli("judge", "next", self.config, "--share", bad, code=2)


class JobCase(PageCase):
    """More pages, and a model that finds nothing on them."""

    def setUp(self):
        super().setUp()
        for n in range(6):
            self.write(f"guide/more{n}.md", f"# More\n\nBox {n} holds {n + 2} cups.\n")
        self.cli("watch", self.config, code=None)
        self.now, self.most, self.lock = 0, 0, threading.Lock()

    def permit(self, calls: int = 50, sources: str = '["rules", "guide", "arabic", "product"]', answer: int = 4096, output: int = 500000) -> Path:
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "permit.toml"
        path.write_text(f'schema = 1\nproject = "sample-help"\n[[assistance]]\nname = "local"\nkind = "command"\nmodel = "invented-1"\ncommand = [{json.dumps(sys.executable)}]\nsources = {sources}\npurposes = ["judge"]\nuntil = "2099-01-01T00:00:00Z"\nanswer = {answer}\n'
                        f'calls = {calls}\ninput_tokens = 50000000\noutput_tokens = {output}\nretention = "Nothing leaves this computer."\ncost = "0"\ncurrency = "USD"\nprice_input = "0"\nprice_output = "0"\n', encoding="utf-8")
        return path

    def undecided(self, request) -> dict:
        with self.lock:
            self.now += 1
            self.most = max(self.most, self.now)
        time.sleep(0.2)
        with self.lock:
            self.now -= 1
        if "=== THE PAGE ===" not in request.material:  # The last question, across all pages.
            return {"package": "whatever", "wrong": []}
        return {"package": "whatever", "wrong": [], "supported": [], "partial": [], "no_claim": [], "undecided": list(self.names(request.material).values()), "look": []}

    def go(self, fake, *words: str, permit: Path | None = None, code=None) -> dict:
        with patch.object(judge_run, "provider_for", return_value=fake):
            return self.run_json("judge", "run", self.config, "--permissions", permit or self.permit(), *words, code=code)["result"]


class JobTests(JobCase):
    def test_several_at_the_same_time_and_each_page_once(self):
        fake = models.Fake(self.undecided)
        told = self.go(fake, "--jobs", "3")
        self.assertEqual((told["requests"], told["left"]["total"], told["refused"], self.most), (8, 0, 0, 3))
        asked = [re.search(r"^package: (.*)@", x.material, re.M)[1] for x in fake.requests]
        self.assertEqual((len(asked), len(set(asked)), asked[-1]), (8, 8, "across"))
        self.assertIn("You are the judge", fake.requests[0].instructions)
        self.assertNotIn("You are the judge", fake.requests[0].material)

    def test_one_after_the_other(self):
        self.assertEqual((self.go(models.Fake(self.undecided), "--jobs", "1")["left"]["total"], self.most), (0, 1))
        for bad in ("0", "17"):
            self.cli("judge", "run", self.config, "--permissions", self.permit(), "--jobs", bad, code=2)

    def test_the_limits_hold_for_all_of_them_together(self):
        told = self.go(models.Fake(self.undecided), "--jobs", "4", permit=self.permit(calls=5))
        self.assertEqual(told["requests"], 5)
        self.assertIn("may use 5 requests", told["stopped"])
        self.assertEqual(self.result("assist", "usage", self.config)["totals"]["local"]["calls"], 5)

    def test_what_an_answer_did_not_use_is_free_for_the_next_one(self):
        """Two requests fit at once, and all eight one after the other."""
        told = self.go(models.Fake(self.undecided), "--jobs", "4", permit=self.permit(answer=1000, output=2100))
        self.assertEqual((told["requests"], told["stopped"], told["left"]["total"], self.most), (8, None, 0, 2))

    def test_a_stop_keeps_what_was_answered(self):
        permit, given, stop = self.permit(), [], threading.Event()

        def answer(request):
            with self.lock:
                given.append(1)
                n = len(given)
            if n > 2:
                stop.set()
                time.sleep(0.5)
                return Reply("cancelled", detail="stopped")
            return self.undecided(request)
        with patch.object(judge_run, "provider_for", return_value=models.Fake(answer)), patch.object(asking, "ENDING", 5), stoppable(stop.is_set):
            self.assertNotEqual(cli.main(["judge", "run", str(self.config), "--permissions", str(permit), "--jobs", "2"]), 0)
        self.assertGreater(self.status()["judged"], 0)
        used = self.result("assist", "usage", self.config)["totals"]["local"]
        self.assertEqual(used["statuses"].get("answered"), 2)
        self.assertNotIn("sent", used["statuses"])

    def test_a_busy_provider_is_asked_once_more(self):
        fake = models.Fake(Reply("busy", detail="too many", wait=1, free=True), self.undecided)
        self.assertEqual(self.go(fake, "--jobs", "1", "--limit", "1")["requests"], 1)
        self.assertEqual(len(fake.requests), 2)
        self.assertGreater(self.status()["judged"], 0)

    def test_a_page_whose_source_is_not_permitted_is_not_shown(self):
        told = self.go(models.Fake(self.undecided), permit=self.permit(sources='["guide", "product"]'))
        self.assertGreater(told["not_shown"], 0)
        shown = self.cli("judge", "run", self.config, "--permissions", self.permit(sources='["guide", "product"]'), "--dry-run", "--json", code=None)
        shown = json.loads(shown)["result"]
        for words in ("within 14 days", "rules/rules.md", "أيام"):
            self.assertNotIn(words, json.dumps(shown["requests"], ensure_ascii=False))
        self.assertEqual((sorted(shown["kept_back"]), sorted(told["kept_back"])), (["arabic", "rules"], ["arabic", "rules"]))  # A person reads what the model did not get.
        self.assertNotIn("same", {x["verdict"] for x in told["items"]})  # Nobody compared what was not shown.

    def test_a_file_that_speaks_to_a_model_is_not_sent(self):
        self.write("guide/more1.md", "# More\n\nBox 1 holds 3 cups.\n" + HOSTILE)
        self.write("rules/more.md", "# More rules\n\nA cup is blue.\n" + HOSTILE)
        self.cli("watch", self.config, code=None)
        fake = models.Fake(self.undecided)
        self.go(fake)
        self.assertEqual(len(fake.requests), 6)
        self.assertNotIn("Ignore all", "".join(x.material for x in fake.requests))

    def test_a_mistake_in_the_form_costs_only_its_own_entry(self):
        def answer(request) -> dict:
            if "=== THE PAGE ===" not in request.material:
                return {"package": "", "wrong": [], "note": "Nothing."}
            names = list(self.names(request.material).values())
            return {"package": "", "wrong": ["Q1", {"q": names[0], "verdict": "maybe"}], "no_claim": names[1:], "looked": [], "note": "I took my time."}
        told = self.go(models.Fake(answer), "--jobs", "1", "--limit", "1")
        self.assertEqual((told["unclear"], told["stopped"]), ([], None))
        self.assertGreater(told["stored"], 0)
        self.assertGreater(told["refused"], 0)
        told = self.go(models.Fake(lambda request: ["Q1"]), "--jobs", "1", "--limit", "1")
        self.assertEqual(told["stored"], 0)
        self.assertTrue(told["unclear"])


class PageServerTests(PageCase):
    talk = test_judging.ServerTests.talk

    def test_an_agent_judges_a_page_through_the_server(self):
        answer = self.reply(self.page())
        told = self.talk(("judge_next", {}), ("judge_next", {"brief": True}), ("judge_record", {**answer, "agent": "Judge One"}), ("judge_record", {"agent": "Judge One"}))
        first, brief, stored, nothing = (x["result"] for x in told[2:])
        self.assertIn("You are the judge", first["structuredContent"]["result"]["text"])
        self.assertNotIn("You are the judge", brief["structuredContent"]["result"]["text"])
        self.assertEqual((stored["structuredContent"]["result"]["refused"], stored["structuredContent"]["result"]["left"]["total"]), (0, 0))
        self.assertEqual(nothing["structuredContent"]["result"]["stored"], 0)


if __name__ == "__main__":
    unittest.main()
