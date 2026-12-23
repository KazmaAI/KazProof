"""What becomes of suggestions: what speaks against them, who takes them over, and what stays when the model is gone."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import assisting
from kazproof.app.workspace import open_store
from kazproof.assist.contract import Reply
from kazproof.domain.records import to_wire
from kazproof.project import load_project
from kazproof.storage.store import Store
from support.models import AssistCase, Fake, quoting, verdict
from support.project import rule_toml, source_toml

RIGHT = quoting("contradicted")


def sorting(kind: str, quote: str = ""):
    def answer(request):
        return {"answers": [{"id": x["id"], "reason": "It looks like that.", "kind": kind, "quote": quote} for x in json.loads(request.material)["sentences"]]}
    return answer


class AnswerCase(AssistCase):
    def setUp(self):
        super().setUp()
        self.permit()

    def suggestions(self, *more) -> list[dict]:
        return self.result("assist", "list", self.config, *more)["proposals"]

    def take(self, *idents, actor: str = "sam", code: int | None = 0):
        args = ("assist", "accept", self.config, *idents, "--reason", "I looked at the code", "--actor", actor)
        if code:
            self.cli(*args, code=code)
            return self.stderr
        return self.result(*args)["proposals"]

    def decision(self, word: str) -> dict:
        """What is recorded about the statement now, word by word."""
        with Store.open(load_project(self.config).state) as store:
            rows = [d for d in store.heads("decision") if d.occurrence.startswith(self.places[word] + "@")]
            self.assertEqual(len(rows), 1)
            return to_wire(rows[0])


class UnsupportedTests(AnswerCase):
    def test_an_invented_quotation_is_no_suggestion(self):
        self.assist(fake=Fake(verdict("supported", ("E1", "the order is always kept"), reason="It says so.")))
        for row in self.suggestions():
            self.assertEqual((row["outcome"], row["answer"], row["citations"][0]["status"]), ("unresolved", None, "altered"))
            self.assertEqual(row["reason"], "The answer cites words that are not in E1: “the order is always kept”. It said supported.")
        self.assertIn("has no answer", self.take(self.suggestions()[0]["id"], code=2))
        self.assertEqual(len([x for x in self.waiting() if x["kind"] == "undecided"]), 2)

    def test_a_passage_that_was_not_shown(self):
        self.assist(fake=Fake(verdict("contradicted", ("E7", "return"))))
        self.assertIn("cites E7, which it was not shown", self.suggestions()[0]["reason"])

    def test_a_kind_without_words_that_could_be_checked(self):
        self.assist("--purpose", "classify", fake=Fake(sorting("checkable", "it saves money")))
        self.assertEqual({(x["outcome"], x["reason"]) for x in self.suggestions()}, {("unresolved", "The answer calls it checkable and names words that are not in the sentence: “it saves money”.")})
        self.assist("--purpose", "classify", "--again", fake=Fake(sorting("checkable", "machine of tomorrow")))
        self.assertEqual(sorted((x["outcome"], x["answer"] or "") for x in self.suggestions()), [("proposed", "checkable"), ("unresolved", "")])


class DisputeTests(AnswerCase):
    def test_two_models_that_do_not_agree(self):
        place = self.places["Reports"]
        self.assist(place, fake=Fake(quoting("supported")))
        self.assertEqual(self.waiting()[0]["disputed"], False)
        self.second()
        self.assist(place, "--provider", "other", fake=Fake(RIGHT))
        first = self.waiting()[0]
        self.assertEqual((first["occurrence"], first["disputed"], sorted(x["answer"] for x in first["suggestions"])), (place, True, ["contradicted", "supported"]))
        text = self.cli("review", "list", self.config)
        self.assertIn("1 suggestion of a model is disputed, look there first", text)
        self.assertIn("The models do not agree.", text)
        one, two = self.suggestions()
        self.assertTrue(one["disputed"] and two["disputed"])
        self.assertIn("is disputed. ", self.take(one["id"], code=2))
        self.assertNotIn("suggested", self.decision("Reports").get("extra") or {})

    def second(self) -> None:
        """Another model in the same permission file."""
        path = self.elsewhere / "allowed.toml"
        text = path.read_text(encoding="utf-8")
        path.write_text(text + "\n" + text[text.index("[[assistance]]"):].replace('name = "helper"', 'name = "other"'), encoding="utf-8")

    def assist(self, *args, **more):
        if "--provider" not in args and '"other"' in (self.elsewhere / "allowed.toml").read_text(encoding="utf-8"):
            args = (*args, "--provider", "helper")
        return super().assist(*args, **more)

    def test_a_model_that_agrees_with_another_one(self):
        place = self.places["The"]
        self.assist(place, fake=Fake(RIGHT))
        self.second()
        self.assist(place, "--provider", "other", fake=Fake(RIGHT))
        rows = self.suggestions()
        self.assertEqual([x["disputed"] for x in rows], [False, False])
        taken = self.take(*(x["id"] for x in rows))
        self.assertEqual(sorted(x["status"] for x in taken), ["accepted", "outdated"])  # One decision, by one person, about one statement.
        self.assertEqual(self.decision("The")["rev"], 2)

    def test_a_model_without_an_answer_disputes_nothing(self):
        place = self.places["The"]
        self.assist(place, fake=Fake(RIGHT))
        self.second()
        self.assist(place, "--provider", "other", fake=Fake(verdict("supported", ("E1", "nobody wrote this"))))
        self.assertEqual(sorted((x["outcome"], x["disputed"]) for x in self.suggestions()), [("proposed", False), ("unresolved", False)])
        row = next(x for x in self.waiting() if x["occurrence"] == place)
        self.assertEqual((len(row["suggestions"]), row["disputed"]), (2, False))
        self.take(next(x["id"] for x in self.suggestions() if x["answer"]))

    def test_a_number_that_no_cited_passage_has(self):
        self.write("docs/guide.md", "# Export\n\nThe first 500 rows and the last 20 rows keep their order.\n")
        self.cli("watch", self.config, code=None)
        self.cli("extract", self.config, "--source", "docs")
        place = next(x["occurrence"] for x in self.result("statements", self.config, code=None)["statements"] if "500" in x["text"])  # Two numbers are no single value that a rule could compare.
        self.places["The"] = place
        self.link("The", "product/export.py", "rows")
        self.cli("audit", self.config, code=None)
        self.assist(place, fake=Fake(quoting("supported")))
        row = self.suggestions()[0]
        self.assertEqual((row["answer"], row["disputed"], row["against"]), ("supported", True, ["The statement says 500 rows, 20 rows, and no cited passage does."]))
        self.assertIn("no cited passage does. Look at the evidence", self.take(row["id"], code=2))
        self.assertIn("Against it: The statement says 500 rows", self.cli("review", "list", self.config))

    def test_a_promise_is_no_decoration(self):
        with open_store(load_project(self.config), readonly=False) as store, store.change("import", actor="sam", reason="as an import leaves it") as change:
            place = store.get(self.places["Quiet"])
            claim = change.save(replace(store.get(place.claim), modality="must"))
            change.save(replace(place, claim=claim.ref))
        self.cli("audit", self.config, code=None)
        self.assist("--purpose", "classify", fake=Fake(sorting("narrative")))
        first, second = self.suggestions()
        self.assertEqual((first["text"].split()[0], first["disputed"], first["against"]), ("Quiet", True, ["The sentence says what must be."]))
        self.assertEqual((second["disputed"], second["against"]), (False, []))
        self.assertIn("use kazproof review classify", self.take(first["id"], code=2))

    def test_a_person_said_something_else_before(self):
        self.cli("review", "decide", self.config, self.places["The"], "--verdict", "supported", "--reason", "fine", "--actor", "kim")
        self.write("product/export.py", "def rows(items):\n    return sorted(items)\n")
        self.cli("watch", self.config, code=None)
        self.assist(self.places["The"], fake=Fake(RIGHT))
        row = self.suggestions()[0]
        self.assertEqual((row["answer"], row["against"]), ("contradicted", ["kim decided supported on the former evidence."]))
        first = self.waiting()[0]
        self.assertEqual((first["kind"], first["disputed"]), ("recheck", True))


    def test_an_imported_decision_is_no_person_who_objects(self):
        """An audit of another time can hold thousands of them, and all would come first in the list."""
        self.cli("review", "decide", self.config, self.places["The"], "--verdict", "supported", "--reason", "fine", "--actor", "kim")
        with open_store(load_project(self.config), readonly=False) as store, store.change("import", actor="sam", reason="as an import leaves it") as change:
            found = next(d for d in store.heads("decision") if d.actor == "kim")
            change.save(replace(found, method="carried", basis="imported"))
        self.write("product/export.py", "def rows(items):\n    return sorted(items)\n")
        self.cli("watch", self.config, code=None)
        self.assertEqual([x["kind"] for x in self.waiting() if x["occurrence"] == self.places["The"]], ["recheck"])
        self.assist(self.places["The"], fake=Fake(RIGHT))
        self.assertEqual([(x["answer"], x["against"]) for x in self.suggestions()], [("contradicted", [])])


class ComparedTests(AnswerCase):
    """A policy and a page that rules find different, without being able to decide."""

    ASKED = ("Admins can export reports for 30 days.", "Admins can export reports for 30 days if they ask support.")

    def setUp(self):
        super().setUp()
        self.configure(source_toml("docs"), source_toml("product", role="behavior"), source_toml("policy", role="obligation", extra='approval = "approved"'), rules=rule_toml("policy", "obligation", "all", ["policy"], ["docs"], True))
        self.permit(sources='["docs", "product", "policy"]')

    def pair(self, text: str, later: str) -> None:
        """Page and policy say the same, a person accepts that, and then the policy changes."""
        for path in ("policy/rules.md", "docs/guide.md"):
            self.write(path, f"# Export\n\n{text}\n")
        self.cli("snapshot", self.config)
        self.cli("extract", self.config)
        found = self.result("compare", self.config, "--relation", "same", code=None)["comparisons"][0]
        self.places[text.split()[0]] = found["other"]["occurrence"]
        self.cli("review", "accept", self.config, found["comparison"], "--reason", "same subject", "--actor", "rana")
        self.write("policy/rules.md", f"# Export\n\n{later}\n")
        self.cli("watch", self.config, code=None)

    def test_a_rule_that_found_a_difference(self):
        self.pair(*self.ASKED)
        self.assist(self.places["Admins"], fake=Fake(quoting("supported")))
        row = self.suggestions()[0]
        self.assertEqual((row["disputed"], row["against"]), (True, ["By rule there is a difference: “Admins can export reports for 30 days if they ask support” differs in condition: not stated instead of if they ask support"]))
        self.assertIn("is disputed. By rule there is a difference", self.take(row["id"], code=2))

    def test_what_a_rule_said_is_kept(self):
        self.pair(*self.ASKED)
        self.assist(self.places["Admins"], fake=Fake(quoting("contradicted")))
        row = self.suggestions()[0]
        self.take(row["id"])
        self.assertEqual(self.decision("Admins")["extra"], {"rule": "insufficient", "suggested": f"{row['id']}@1", "model": "helper: invented", "simulated": False})


    def test_only_the_question_that_was_asked(self):
        self.pair("The export keeps the order of the rows.", "The export keeps the order of the rows if they are sorted.")
        self.link("The", "product/export.py", "rows")
        self.cli("audit", self.config, code=None)
        self.assist(self.places["The"], fake=Fake(RIGHT))
        rows = {x["question"]: x["id"] for x in self.suggestions()}
        self.assertEqual(set(rows), {"behavior", "obligation"})
        self.take(rows["behavior"])
        self.assertEqual([(x["question"], len(x["suggestions"])) for x in self.waiting() if x["occurrence"] == self.places["The"]], [("obligation", 1)])


class TakingOverTests(AnswerCase):
    def test_a_person_takes_a_verdict_over(self):
        self.assist(fake=Fake(RIGHT))
        row = next(x for x in self.suggestions() if x["text"].startswith("The"))
        self.assertEqual(self.take(row["id"])[0]["status"], "accepted")
        decision = self.decision("The")
        self.assertEqual((decision["verdict"], decision["method"], decision["basis"], decision["actor"], decision["reason"]), ("contradicted", "review", "reviewed", "sam", "I looked at the code"))
        self.assertEqual((decision["extra"]["suggested"], decision["extra"]["model"]), (f"{row['id']}@1", "helper: invented"))
        self.assertIn("sam took over what a model suggested, helper: invented", self.cli("explain", self.config, self.places["The"], code=None))
        self.assertEqual([x["text"].split()[0] for x in self.waiting() if x["kind"] == "undecided"], ["Reports"])
        self.assertEqual([(x["text"].split()[0], x["status"], x["actor"]) for x in self.suggestions("--all")], [("Reports", "open", None), ("The", "accepted", "sam")])
        self.assertIn("is accepted", self.take(row["id"], code=2))

    def test_it_is_the_same_decision_as_without_a_model(self):
        """Except for the note where it came from."""
        self.assist(fake=Fake(RIGHT))
        self.cli("review", "decide", self.config, self.places["Reports"], "--verdict", "contradicted", "--reason", "I looked at the code", "--actor", "sam")
        self.take(next(x["id"] for x in self.suggestions() if x["text"].startswith("The")))
        own, taken = self.decision("Reports"), self.decision("The")
        for name in ("verdict", "method", "basis", "actor", "reason", "completeness", "decision_owner"):
            self.assertEqual(own.get(name), taken.get(name), name)
        with Store.open(load_project(self.config).state) as store:
            self.assertEqual([(f.status, f.severity) for f in store.heads("finding")], [("open", "Medium")] * 2)

    def test_a_person_takes_a_kind_over(self):
        self.assist("--purpose", "classify", fake=Fake(sorting("narrative")))
        rows = self.suggestions()
        self.take(*(x["id"] for x in rows))
        self.assertEqual([x for x in self.waiting() if x["kind"] == "unclassified"], [])
        self.assertEqual({(x["status"], x["actor"]) for x in self.suggestions("--all")}, {("accepted", "sam")})
        with Store.open(load_project(self.config).state) as store:
            claims = [store.get(store.get(x["occurrence"].split("@")[0]).claim) for x in rows]
            self.assertEqual({(c.disposition, c.extra["classified_by"], c.extra["suggested"].split("@")[1]) for c in claims}, {("narrative", "sam", "1")})

    def test_who_and_why(self):
        self.assist(fake=Fake(RIGHT))
        ident = self.suggestions()[0]["id"]
        for actor in ("helper", "Invented"):
            self.assertIn("a model cannot agree with itself", self.take(ident, actor=actor, code=2))
        self.cli("assist", "accept", self.config, ident, "--reason", " ", "--actor", "sam", code=2)
        self.assertIn("a decision needs a reason", self.stderr)
        self.cli("assist", "accept", self.config, ident, "--actor", "sam", code=2)
        self.cli("assist", "accept", self.config, self.places["The"], "--reason", "x", "--actor", "sam", code=2)
        self.assertIn("name a suggestion", self.stderr)
        self.assertEqual(len([x for x in self.waiting() if x["kind"] == "undecided"]), 2)

    def test_one_that_cannot_be_taken_over_stops_all(self):
        self.assist(fake=Fake(RIGHT, verdict("partial", ("E1", "return put(encrypt(report, key))"))))
        rows = self.suggestions()
        self.assertIn("says partial. Decide with kazproof review decide", self.take(*(x["id"] for x in rows), code=2))
        self.assertEqual({x["status"] for x in self.suggestions()}, {"open"})
        self.assertEqual(len([x for x in self.waiting() if x["kind"] == "undecided"]), 2)

    def test_what_changed_meanwhile_is_not_taken_over(self):
        self.assist(fake=Fake(RIGHT))
        row = next(x for x in self.suggestions() if x["text"].startswith("The"))
        self.write("product/export.py", "def rows(items):\n    return list(items)\n")
        self.cli("snapshot", self.config)
        self.assertIn("run kazproof watch first", self.take(row["id"], code=2))
        self.cli("watch", self.config, code=None)
        self.assertIn("is about a former state", self.take(row["id"], code=2))
        self.assertEqual([x["text"].split()[0] for x in self.suggestions()], ["Reports"])
        self.assertEqual([len(x["suggestions"]) for x in self.waiting() if x["kind"] == "undecided"], [0, 1])
        self.assertIn("out of date", self.cli("assist", "list", self.config, "--all"))
        self.assist(fake=Fake(quoting("supported")))
        self.assertEqual(sorted((x["text"].split()[0], x["answer"]) for x in self.suggestions()), [("Reports", "contradicted"), ("The", "supported")])

    def test_one_that_is_dismissed(self):
        self.assist(fake=Fake(RIGHT))
        ident = next(x["id"] for x in self.suggestions() if x["text"].startswith("The"))
        self.cli("assist", "dismiss", self.config, ident, "--reason", " ", "--actor", "sam", code=2)
        self.cli("assist", "dismiss", self.config, ident, "--reason", "it misread the code", "--actor", "sam")
        self.assertEqual([len(x["suggestions"]) for x in self.waiting() if x["kind"] == "undecided"], [0, 1])
        fake = Fake(RIGHT)
        self.assertEqual((self.assist(fake=fake)["skipped"]["asked_before"], len(fake.requests)), (2, 0))
        self.assertIn("is dismissed. it misread the code", self.take(ident, code=2))

    def test_a_decision_of_a_person_ends_the_suggestion(self):
        self.assist(fake=Fake(RIGHT))
        self.cli("review", "decide", self.config, self.places["The"], "--verdict", "supported", "--reason", "both orders are fine", "--actor", "sam")
        row = next(x for x in self.suggestions("--all") if x["text"].startswith("The"))
        self.assertEqual((row["status"], row["remark"], row["actor"]), ("outdated", "sam decided supported.", None))
        self.assertNotIn("extra", {k for k, v in self.decision("The").items() if v})

    def test_a_suggestion_that_was_put_aside_meanwhile(self):
        """The next run puts it aside, also if it is about something else. If the evidence comes back, the model is asked again."""
        self.assist(fake=Fake(RIGHT))
        old = (self.base / "product/export.py").read_text(encoding="utf-8")
        self.write("product/export.py", "def rows(items):\n    return items\n")
        self.cli("watch", self.config, code=None)
        self.assist(self.places["Reports"], fake=Fake(RIGHT))
        rows = {x["text"].split()[0]: x for x in self.suggestions("--all")}
        self.assertEqual([(rows[k]["status"], rows[k]["remark"]) for k in ("Reports", "The")], [("open", ""), ("outdated", "The statement, its evidence or the question changed.")])
        self.write("product/export.py", old)
        self.cli("watch", self.config, code=None)
        fake = Fake(RIGHT)
        self.assertEqual((self.assist(fake=fake)["skipped"]["asked_before"], len(fake.requests)), (1, 1))
        self.assertEqual({x["status"] for x in self.suggestions("--all")}, {"open"})

    def test_evidence_that_comes_back_is_asked_about_again(self):
        self.assist(fake=Fake(RIGHT))
        old = (self.base / "product/export.py").read_text(encoding="utf-8")
        for code in ("def rows(items):\n    return items\n", old):
            self.write("product/export.py", code)
            self.cli("watch", self.config, code=None)
            self.assist(fake=Fake(RIGHT))
        row = next(x for x in self.suggestions() if x["text"].startswith("The"))
        self.assertEqual((row["status"], row["current"]), ("open", True))


class LossTests(AnswerCase):
    def deterministic(self) -> dict:
        with Store.open(load_project(self.config).state) as store:
            return {k: store.digests(k) for k in store.kinds() if k not in ("usage", "proposal", "run", "event")}

    def test_a_model_that_is_gone_takes_nothing_with_it(self):
        before = self.deterministic()
        self.assist(fake=Fake(RIGHT, Reply("failed", detail="the service is closed", final=True)), code=3)
        self.assertEqual(self.deterministic(), before)
        (self.elsewhere / "allowed.toml").unlink()
        with patch.object(assisting, "provider_for", side_effect=AssertionError("asked")):
            self.assertEqual([[y["answer"] for y in x["suggestions"]] for x in self.waiting() if x["kind"] == "undecided"], [["contradicted"], [None]])
            self.cli("audit", self.config, code=None)
            self.assertEqual(self.deterministic(), before)
            self.take(next(x["id"] for x in self.suggestions() if x["answer"]))
            self.cli("review", "decide", self.config, self.places["Reports"], "--verdict", "supported", "--reason", "it does", "--actor", "sam")
        self.assertEqual([x for x in self.waiting() if x["kind"] == "undecided"], [])


if __name__ == "__main__":
    unittest.main()
