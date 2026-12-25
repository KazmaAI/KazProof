"""A new version of kazproof keeps what the judge and a person said, as long as the documents say the same."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import auditing, baselines, extracting, searching, verifying, viewing
from kazproof.app.workspace import open_store
from kazproof.evidence import assess, held
from kazproof.extract import statements
from kazproof.project import load_project
from kazproof.evidence.points import said_of
from support.project import ProjectCase, source_toml
from test_judge_pages import GUIDE, RULES, PageCase

LATER = "assess-9.another.version"
EARLIER = "assess-3.an.earlier.version"
OLD_REASON = "the scope, rules or effective dates changed"


@contextmanager
def version(name: str, *, own_key: bool = True):
    """Works like another version of kazproof. An earlier one had one key for every answer, with its version in it."""
    targets = [patch.object(m, "ENGINE", name) for m in (assess, auditing, baselines, searching, verifying, viewing) if hasattr(m, "ENGINE")]
    if not own_key:
        targets.append(patch.object(held.Seen, "read", lambda seen: seen.ruled(name)))
    for target in targets:
        target.start()
    try:
        yield
    finally:
        for target in reversed(targets):
            target.stop()


class UpdatedCase(PageCase):
    """The judge read the page in both languages, and a person answered one question."""

    before = {"name": assess.ENGINE, "own_key": True}

    def setUp(self):
        with version(**self.before):
            super().setUp()
            told = self.page()
            text = told["text"]
            self.old, same, ribbon, asked = (self.number(x, text) for x in ("30 days", "Delivery takes", "green ribbon", "like ribbons"))
            right, arabic = (self.number(x, text) for x in ("14 يوم", "3 أيام"))
            after = self.give(self.reply(told, wrong=[{"q": self.old, "verdict": "contradicted", "reason": "The rules allow 14 days.", "proof": [{"file": "rules/rules.md", "quote": "within 14 days"}], "change": "A", "severity": "High", "cause": "old period"},
                                                      {"q": ribbon, "verdict": "different", "reason": "The Arabic page says nothing about the ribbon.", "proof": [{"file": "A", "quote": "Every parcel has a green ribbon."}], "change": "B", "severity": "Low"}],
                                         supported=[{"q": [same, arabic], "proof": [{"file": "rules/rules.md", "quote": "Delivery takes 3 working days."}]}, {"q": right, "proof": [{"file": "rules/rules.md", "quote": "within 14 days"}]}], no_claim=[asked]))
            self.assertEqual((after["refused"], after["missing"]), (0, []))
            person = next(d for d in self.decided().values() if "ribbon" in self.words(d))
            self.person = person.occurrence.rpartition("@")[0] or person.occurrence
            self.cli("review", "decide", self.config, self.person, "--verdict", "supported", "--reason", "I made the ribbon", "--actor", "kim")
            self.cli("audit", self.config, code=None)
        self.said = self.state()

    def store(self):
        return open_store(load_project(self.config))

    def decided(self) -> dict:
        with self.store() as store:
            return {d.id: d for d in store.heads("decision") if d.basis in ("judged", "reviewed")}

    def words(self, decision) -> str:
        with self.store() as store:
            return store.get(store.get(decision.occurrence.split("@")[0]).claim.split("@")[0]).text

    def state(self) -> dict[str, tuple]:
        """What stands of everything that somebody said, and why."""
        with self.store() as store:
            asked = {i.split("@")[0] for p in store.heads("packet") if p.status in ("open", "claimed") for i in p.items}
            found = {d.id: ("waits" if d.id in asked else "holds", d.verdict, d.basis, d.actor, d.reason) for d in store.heads("decision") if d.basis in ("judged", "reviewed")}
            found |= {c.id: (c.status, c.reason) for c in store.heads("comparison")}
            found |= {f.id: (f.status, f.severity) for f in store.heads("finding")}
            return found

    def packets(self) -> list[str]:
        with self.store() as store:
            return [p.reason for p in store.heads("packet") if p.status == "open"]

    def stale(self) -> set[str]:
        state = self.state()
        return {self.words(d) for d in self.decided().values() if state[d.id][0] == "waits"}


class VersionTests(UpdatedCase):
    def test_nothing_that_somebody_said_is_lost(self):
        self.assertGreater(sum(x[0] == "holds" for x in self.said.values()), 4)
        with version(LATER):
            for command in (("compare",), ("audit",), ("audit",), ("watch",)):
                self.cli(*command, self.config, code=None)
                self.assertEqual((self.state(), self.packets()), (self.said, []), command)
            self.assertEqual(self.status()["waiting"]["total"], 0)

    def test_a_decision_by_rules_belongs_to_a_version(self):
        def ruled():
            with self.store() as store:
                return {d.id: d.dependency_key for d in store.heads("decision") if d.basis == "verified"}
        before = ruled()
        with version(LATER):
            self.cli("audit", self.config, code=None)
            after = ruled()
        self.assertTrue(all(after[k] != before[k] for k in before if k in after))

    def test_a_changed_rule_asks_again(self):
        self.write("rules/rules.md", RULES.replace("within 14 days", "within 21 days"))
        with version(LATER):
            self.cli("audit", self.config, code=None)
            self.assertIn("30 days", self.page()["text"])
            stale = self.stale()
        self.assertTrue(any("30 days" in x for x in stale), stale)
        self.assertFalse(any("Delivery" in x for x in stale), stale)
        self.assertTrue(self.packets())
        self.assertFalse([x for x in self.packets() if OLD_REASON in x or "updated" in x], self.packets())

    def test_a_changed_page_asks_only_about_what_changed(self):
        self.write("guide/returns.md", GUIDE.replace("3 working days", "4 working days"))
        with version(LATER):
            self.cli("audit", self.config, code=None)
            text = self.page()["text"]
        self.assertIn('"Delivery takes 4 working days."', text)
        self.assertNotIn('"Customers can return a product within 30 days."', text)
        self.assertEqual({k: v for k, v in self.state().items() if v[-1] == "I made the ribbon"}, {k: v for k, v in self.said.items() if v[-1] == "I made the ribbon"})

    def test_a_changed_heading_is_told_as_one(self):
        self.write("guide/returns.md", GUIDE.replace("# Returns", "# Returns of gifts"))
        with version(LATER):
            self.cli("audit", self.config, code=None)
        self.assertFalse([x for x in self.packets() if OLD_REASON in x], self.packets())


class EarlierTests(UpdatedCase):
    """The answers carry the key of an earlier version, which wrote itself into it."""

    before = {"name": EARLIER, "own_key": False}

    def test_they_are_recognized_and_kept(self):
        for command in (("compare",), ("audit",), ("watch",)):
            self.cli(*command, self.config, code=None)
            self.assertEqual((self.state(), self.packets()), (self.said, []), command)

    def test_what_cannot_be_recognized_is_asked_with_the_true_reason(self):
        with patch.object(held.Seen, "ruled", lambda seen, engine: "sha256:" + "0" * 64 if engine == EARLIER else original(seen, engine)):
            self.cli("audit", self.config, code=None)
        told = self.packets()
        self.assertTrue(told)
        self.assertTrue(all(held.UPDATED in x for x in told), told)

    def test_a_changed_rule_asks_again(self):
        self.write("rules/rules.md", RULES.replace("within 14 days", "within 21 days"))
        self.cli("audit", self.config, code=None)
        told = self.packets()
        self.assertTrue(told)
        self.assertFalse([x for x in told if OLD_REASON in x or held.UPDATED in x], told)


original = held.Seen.ruled


class ScopeTests(PageCase):
    """An earlier version did not see that a sentence names its own days. The judge read the words and not the scope."""

    DATED = "Delivery is free of charge from 1 March 2026 until 1 March 2028."
    PROOF = "Delivery is free of charge from 1 March 2026 until 1 March 2028 for everybody."

    def setUp(self):
        with patch.object(statements, "window", lambda text, tag: (None, None)), version(EARLIER.replace("3", "4")), patch.object(extracting, "VERSION", "an earlier one"):
            super().setUp()
            self.write("guide/returns.md", GUIDE + f"\n{self.DATED}\n")
            self.write("rules/rules.md", RULES + f"\n{self.PROOF}\n")
            self.cli("watch", self.config, code=None)
            told = self.page()
            self.give(self.reply(told, supported=[{"q": self.number("free of charge", told["text"]), "proof": [{"file": "rules/rules.md", "quote": self.PROOF}]}]))
        self.said = self.scopes()

    def scopes(self) -> dict[str, tuple]:
        with open_store(load_project(self.config)) as store:
            waits = {i.partition("@")[0] for p in store.heads("packet", status="open") for i in p.items}
            found = [(store.get(store.get(d.occurrence.partition("@")[0]).claim), d) for d in store.heads("decision", basis="judged")]
            return {c.text: (d.verdict, d.id in waits, c.scope.effective_from) for c, d in found}

    def test_what_only_another_version_takes_for_the_scope(self):
        self.assertEqual(self.said[self.DATED], ("supported", False, None))
        for command in ("compare", "audit", "watch"):
            self.cli(command, self.config, code=None)
        verdict, waits, since = self.scopes()[self.DATED]
        self.assertIsNotNone(since)  # Now it is read, so this test sees something.
        self.assertEqual((verdict, waits), ("supported", False))
        self.assertNotIn(self.DATED, self.page()["text"] if self.page()["package"] else "")

    def test_other_days_on_the_page_are_another_scope(self):
        self.write("guide/returns.md", GUIDE + f"\n{self.DATED.replace('2028', '2029')}\n")
        self.cli("watch", self.config, code=None)
        self.assertIn("2029", self.page()["text"])


class SingleTests(ProjectCase):
    """A person spoke of one of two differences between two pages. A rule still finds the other one, so its decision about the pages holds what the person said."""

    before = {"name": EARLIER, "own_key": False}

    def setUp(self):
        super().setUp()
        self.write("docs/en/p.md", "# Returns\n\nReturns are possible within 14 days.\n\nWe answer within 3 hours.\n")
        self.write("docs/ar/p.md", "# الإرجاع\n\nيمكن الإرجاع خلال 30 يومًا.\n\nنجيب خلال 5 ساعات.\n")
        self.configure(source_toml("docs", extra='locales = { ar = ["ar/**"] }'), rules='\n[[translations]]\nid = "help"\nsource = "docs"\npages = [{ from = "en/{page}.md", to = "ar/{page}.md" }]\n')

    def state(self) -> tuple:
        with open_store(load_project(self.config)) as store:
            return ({d.id: (d.rev, d.method, d.verdict, said_of(d)) for d in store.heads("decision")}, {f.id: (f.rev, f.status) for f in store.heads("finding")}, [p.reason for p in store.heads("packet") if p.status == "open"])

    def spoken(self, *verdicts: str) -> None:
        self.cli("init", self.config)
        self.cli("audit", self.config, code=None)
        with open_store(load_project(self.config)) as store:
            found = [f.id for f in store.heads("finding")]
        self.assertEqual(len(found), 2)
        for ident, verdict in zip(found, verdicts):
            self.cli("review", "decide", self.config, ident, "--verdict", verdict, "--reason", "We know", "--actor", "kim", code=None)

    def test_the_same_version_decides_nothing_again(self):
        for verdicts in (("supported",), ("contradicted",), ("supported", "supported")):
            with self.subTest(verdicts):
                self.spoken(*verdicts)
                before = self.state()
                self.assertTrue(any(x[3] for x in before[0].values()))
                self.cli("audit", self.config, code=None)
                self.assertEqual(self.state(), before)

    def test_a_word_about_the_whole_pages_afterwards_holds(self):
        self.spoken("supported")
        with open_store(load_project(self.config)) as store:
            place = store.get(next(d.occurrence for d in store.heads("decision"))).id
        for verdict in ("contradicted", "supported"):
            with self.subTest(verdict):
                self.cli("review", "decide", self.config, place, "--verdict", verdict, "--reason", "I read both", "--actor", "kim", code=None)
                before = self.state()
                self.cli("audit", self.config, code=None)
                self.assertEqual(self.state(), before)

    def test_another_version_keeps_every_word(self):
        for verdicts in (("supported",), ("contradicted",), ("supported", "supported"), ("supported", "contradicted")):
            with self.subTest(verdicts):
                with version(**self.before):
                    self.spoken(*verdicts)
                    before = self.state()
                self.cli("audit", self.config, code=None)
                after = self.state()
                told = lambda state: ({k: (verdict, said) for k, (_, _, verdict, said) in state[0].items()}, {k: status for k, (_, status) in state[1].items()}, state[2])  # noqa: E731
                self.assertEqual(told(after), told(before))
                self.assertEqual(after[2], [])


class WaitingTests(UpdatedCase):
    """What the judge has to judge again is counted for the judge and not for a person. With the judge off it waits for nobody, because the rules decide again."""

    def setUp(self):
        super().setUp()
        self.write("rules/rules.md", RULES.replace("within 14 days", "within 21 days"))
        self.cli("audit", self.config, code=None)

    def counts(self) -> dict[str, object]:
        standing = self.run_json("status", self.config, code=None)["result"]["standing"]
        report = self.run_json("report", self.config, code=None)["result"]["report"]["open"]
        return {"person": standing["review"], "judge": standing["again"], "list": len([x for x in self.run_json("review", "list", self.config)["result"]["items"] if x["kind"] == "recheck"]),
                "next": len(self.run_json("next", self.config, "--kind", "recheck", code=None)["result"]["items"]), "search": len(self.run_json("review", "search", self.config, "--kind", "recheck", code=None)["result"]["items"]),
                "report": sum(x["kind"] == "recheck" for x in report), "report judge": sum(x["kind"] == "rejudge" for x in report)}

    def test_on_and_off(self):
        on = self.counts()
        number = on["judge"]
        self.assertGreater(number, 1)
        self.assertEqual(on, {"person": 1, "judge": number, "list": 1, "next": 1, "search": 1, "report": 1, "report judge": number})  # The answer of the person rests on the same file.
        status = self.cli("status", self.config, code=None)
        checked = self.cli("audit", self.config, code=None)
        self.assertRegex(checked, rf"the judge has to look again +{number}\n")
        self.assertRegex(checked, r"statements waiting for a person +1\n")
        self.assertIn(f"{number} that the judge has to look at again", self.cli("watch", self.config, code=None))
        self.assertRegex(status, r"waiting for a person .*\b1 recheck\b")
        found = self.run_json("review", "search", self.config, "--state", "all", "--judged", "waiting", code=None)["result"]["items"]
        self.assertGreaterEqual(sum(bool(x.get("again")) for x in found), 1)
        self.assertEqual(self.run_json("status", self.config, code=None)["completeness"], "partial")
        self.cli("judge", "off", self.config)
        off = self.counts()
        self.assertEqual((off["judge"], off["report judge"]), (0, 0))
        self.assertEqual({off[k] for k in ("person", "list", "next", "search", "report")}, {1})  # The rules decide again about what the judge had said. Only the answer of the person is one to confirm.
        self.assertFalse([d for d in self.decided().values() if d.basis == "judged"])

    def test_what_was_judged_again_waits_for_nobody(self):
        told = self.page()
        entry = {"q": self.number("30 days", told["text"]), "verdict": "contradicted", "reason": "The rules allow 21 days.", "proof": [{"file": "rules/rules.md", "quote": "within 21 days"}], "change": "A"}
        self.assertEqual(self.give(self.reply(told, wrong=[entry]))["refused"], 0)
        after = self.counts()
        self.assertEqual((after["judge"], after["report judge"], after["person"]), (0, 0, 1))


if __name__ == "__main__":
    unittest.main()
