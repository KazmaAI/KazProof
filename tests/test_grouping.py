"""Findings with one cause, and what people decide about them."""
from __future__ import annotations

from dataclasses import asdict, replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain import records as r
from kazproof.domain.scope import Scope
from kazproof.evidence.points import Point, key
from kazproof.project import load_project
from kazproof.review import causes
from kazproof.storage.store import Store
from support import archive
from support.causes import DAYS, LIMIT, PAGES, TRIAL, CauseCase, claim_toml, selector_toml
from support.project import source_toml
from test_import import ImportCase, ident
from test_release import SCENARIOS, ReleaseCase


def places(items: list[dict]) -> list[tuple[str, int, int]]:
    return sorted((x["title"], len(x["findings"]), len(x["places"])) for x in items)


class ProposalTests(CauseCase):
    pages = PAGES

    def test_thirty_pages_with_one_sentence_are_one_cause(self):
        self.evaluate()
        found = self.listed()["proposals"]
        self.assertEqual(places(found), sorted([(LIMIT, 1, 1), (TRIAL, 1, 1), (DAYS, PAGES, PAGES)]))
        days = self.proposal(DAYS)
        self.assertEqual(days["places"], [f"help/{n}:3" for n in self.names])
        self.assertEqual((days["owner"], days["remedy"]), ("docs", "State 14 days in every place, or show why the statement is right."))
        self.assertIn("32 open findings. 0 in 0 causes, 32 in 3 proposals", self.cli("group", "list", self.config))
        with self.store() as store:
            before = store.last_event()
        self.listed()
        with self.store() as store:
            self.assertEqual((store.last_event(), store.count("cause")), (before, 0), "reading records nothing")

    def test_a_mistake_that_is_gone_still_says_what_was_wrong(self):
        """The newest answer agrees. Its reason says nothing about how the mistake came about."""
        self.evaluate()
        before = self.proposal(DAYS)
        self.assertIn("observed 14 days", before["mechanism"])
        self.correct(*self.names)
        self.evaluate(code=None)
        after = self.proposal(DAYS)
        self.assertEqual(after["statuses"], {"awaiting_verification": PAGES})
        self.assertEqual(after["mechanism"], before["mechanism"])


class DistinctTests(CauseCase):
    def separate(self, *more: str, titles: int = 1, selectors: tuple[str, ...] = ()) -> None:
        """What is added has the same words or the same subject, and still another cause."""
        self.claims += more
        self.selectors += selectors
        self.evaluate(code=None)
        days = [p for p in self.listed()["proposals"] if p["title"] in (DAYS, "Records are kept for 60 days.")]
        self.assertEqual(sorted(len(p["findings"]) for p in days), [1, 3])
        self.totals()

    def test_same_words_for_another_product(self):
        self.write("project.toml", (self.base / "project.toml").read_text("utf-8") + source_toml("other", role="behavior"))
        self.write("other/settings.toml", self.SETTINGS)
        self.write("help/other.md", f"# Other\n\n{DAYS}\n")
        self.separate(claim_toml("other", DAYS, "other", [("help", "other.md")]), selectors=(selector_toml("other", "retention.days", "other"),))

    def test_same_words_for_another_case(self):
        self.write("help/other.md", f"# Other\n\n{DAYS}\n")
        scope = 'scope = { platform = "android" }\n'
        self.separate(claim_toml("other", DAYS, "other", [("help", "other.md")], scope), selectors=(selector_toml("other", "retention.days", extra=scope),))

    def test_another_wrong_value(self):
        self.write("help/other.md", "# Other\n\nRecords are kept for 60 days.\n")
        self.separate(claim_toml("other", "Records are kept for 60 days.", "days", [("help", "other.md")], value=60))

    def test_same_words_with_another_meaning(self):
        for extra in ('modality = "will"\n', 'conditions = ["after an export"]\n', 'exceptions = ["on the free plan"]\n'):
            with self.subTest(extra=extra):
                self.write("help/other.md", f"# Other\n\n{DAYS}\n")
                del self.claims[2:]
                self.separate(claim_toml("other", DAYS, "days", [("help", "other.md")], extra))

    def test_other_words_with_the_same_value_are_the_same_cause(self):
        """The control. A paraphrase and a translation need the same correction."""
        self.write("help/z-other.md", "# Other\n\nWe keep every record for 30 days.\n")
        self.write("help/z-ar.md", "# السجلات\n\nتُحفظ السجلات لمدة 30 يومًا.\n")
        self.claims += [claim_toml("other", "We keep every record for 30 days.", "days", [("help", "z-other.md")]),
                        claim_toml("arabic", "تُحفظ السجلات لمدة 30 يومًا.", "days", [("help", "z-ar.md")], 'language = "ar"\n')]
        self.evaluate()
        self.assertEqual(places(self.listed()["proposals"]), sorted([(LIMIT, 1, 1), (TRIAL, 1, 1), (DAYS, 5, 5)]))


class MechanismTests(unittest.TestCase):
    """What a rule makes of records that no small example has."""

    def setUp(self):
        self.records: dict[str, r.Record] = {}
        self.get = lambda ref: self.records[r.split_ref(ref)[0]]  # what the rules ask a store for

    def add(self, kind: type, ident: str, **fields) -> r.Record:
        record = self.records[ident] = kind(id=ident, rev=1, project="sample", **fields)
        return record

    def page(self, name: str, *, method: str = "translation", group: str = "help", path: str = "en/a.md", text: str = "Keep it.", note: str = "the original changed later") -> causes.Mechanism:
        point = Point("value", "High", text, "It differs", note=note)
        self.add(r.Claim, f"claim:{name}", text="The page is shown as written.", language="en")
        self.add(r.Occurrence, f"occ:{name}", claim=f"claim:{name}@1", source="source:guide", path=path, language="en", method=method, state="current", locator=r.Locator(path=path))
        self.add(r.Selector, f"selector:{name}", source="source:site", form="counterpart", path=path, key=f"{method}:{group}:page", context=("ar/a.md",))
        self.add(r.Evidence, f"evidence:{name}", selector=f"selector:{name}", snapshot="snapshot:one", status="resolved", locator=r.Locator(path=path), content_digest="a" * 64, observed={"points": [asdict(point)]})
        self.add(r.Decision, f"decision:{name}", occurrence=f"occ:{name}@1", question="publication" if method == "site" else method, verdict="contradicted", reason="It differs", method="structured", actor="kazproof", decided_at="2027-07-01T00:00:00Z", evidence=(f"evidence:{name}@1",))
        found = self.add(r.Finding, f"finding:{name}", decisions=(f"decision:{name}",), type=f"{method}/value", severity="High", title=name, impact="Wrong", extra={method: group, "members": {f"decision:{name}": [key(point)[:16]]}})
        return causes.mechanism(self, found)

    def test_versions_that_did_not_follow(self):
        first = self.page("one").key
        self.assertEqual(self.page("two").key, first)
        for changed in (dict(path="en/b.md"), dict(text="Delete it."), dict(group="manual"), dict(note="")):
            self.assertNotEqual(self.page("three", **changed).key, first, changed)

    def test_sites_that_were_not_published(self):
        first = self.page("one", method="site").key
        self.assertEqual(self.page("two", method="site", path="en/b.md", text="Delete it.").key, first)
        self.assertNotEqual(self.page("three", method="site", group="manual").key, first)
        self.assertNotEqual(self.page("three", method="site", note="").key, first)

    def statement(self, name: str, days: int, *cited: str) -> r.Decision:
        self.add(r.Claim, f"claim:{name}", text=f"{days} days", language="en")
        self.add(r.Occurrence, f"occ:{name}", claim=f"claim:{name}@1", source="source:guide", path=f"{name}.md", language="en", method="import", state="current", locator=r.Locator(start_line=1, end_line=1))
        return self.add(r.Decision, f"decision:{name}", occurrence=f"occ:{name}@1", question="behavior", verdict="contradicted", reason="Checked", method="import", actor="archive", decided_at="2027-07-01T00:00:00Z", basis="imported", citations=cited)

    def finding(self, *names: str, fix: str = "Say 14") -> str:
        return causes.mechanism(self, self.add(r.Finding, f"finding:{'-'.join(names)}", decisions=tuple(f"decision:{n}" for n in names), type="imported", severity="High", title="Retention", impact="Wrong", suggested_fix=fix)).key

    def test_a_denial_is_another_statement(self):
        self.add(r.Selector, "selector:days", source="source:product", form="key", path="a.toml", key="days")
        self.add(r.Evidence, "evidence:days", selector="selector:days", snapshot="snapshot:one", status="resolved", locator=r.Locator(path="a.toml"), content_digest="a" * 64, observed=14)
        keys = []
        for name, polarity in (("one", "positive"), ("two", "negative"), ("three", "positive")):
            decision = self.statement(name, 30)
            self.records[f"claim:{name}"] = replace(self.records[f"claim:{name}"], text="Kept for 30 days", polarity=polarity)
            self.records[decision.id] = replace(decision, method="structured", basis="verified", evidence=("evidence:days@1",))
            keys.append(self.finding(name))
        self.assertEqual((keys[0] == keys[2], keys[0] == keys[1]), (True, False))

    def test_the_hint_names_a_value_and_no_structure(self):
        self.add(r.Selector, "selector:days", source="source:product", form="interface", path="cli.py", key="tool --days")
        decision = replace(self.statement("one", 30), method="structured", basis="verified", evidence=("evidence:days@1",))
        self.records[decision.id] = decision
        found = self.add(r.Finding, "finding:one", decisions=("decision:one",), type="contradicted", severity="High", title="Retention", impact="Wrong", owner="docs")
        for observed, hint in ((14, "State 14 days in every place, or show why the statement is right."), ({"value": 14, "unit": "day"}, "State 14 days in every place, or show why the statement is right."),
                               ({"command": "tool", "required": False}, "Correct the statement in every place, or show why it is right."), ({"among": [{"command": "tool"}]}, "Correct the statement in every place, or show why it is right.")):
            with self.subTest(observed):
                self.add(r.Evidence, "evidence:days", selector="selector:days", snapshot="snapshot:one", status="resolved", locator=r.Locator(path="cli.py"), content_digest="a" * 64, observed=observed)
                self.assertEqual(causes.mechanism(self, found).remedy.replace("State 14 in", "State 14 days in"), hint)

    def test_imported_findings(self):
        for name, days, cited in (("one", 30, "a.toml:1"), ("two", 60, "a.toml:1"), ("three", 30, "b.toml:1")):
            self.statement(name, days, cited)
        self.assertEqual(self.finding("one"), self.finding("two"), "the same lines and the same correction")
        self.assertEqual(self.finding("one"), self.finding("one", "two"), "one finding with two places")
        self.assertNotEqual(self.finding("one"), self.finding("two", fix="Say 60"))
        self.assertNotEqual(self.finding("one"), self.finding("three"))
        self.assertNotEqual(self.finding("one", fix=""), self.finding("two", fix=""), "nobody said what is wrong")
        self.assertNotEqual(self.finding("one"), self.finding("one", "three"), "its places have different reasons")


class ReleaseTests(ReleaseCase):
    def proposed(self, scenario: str) -> list[tuple]:
        self.prepare(name=f"r{len(list(self.base.iterdir()))}")
        self.step(SCENARIOS[scenario])
        return [(p["owner"], len(p["findings"]), p["remedy"]) for p in self.result("group", "list", self.config)["proposals"]]

    def test_statements_with_different_conditions(self):
        right, back = "State 14 days in every place, or show why the statement is right.", "Change the product back, or withdraw the promise where it was made."
        self.assertEqual(sorted(self.proposed("the Regulated plan gets 14 days as well")), [("docs", 6, right), ("product", 1, back), ("product", 6, back)])

    def test_pages_of_a_site_and_of_a_translation(self):
        self.assertEqual(self.proposed("the warning is hidden on small screens"), [("publication", 1, "Correct the site so that readers get what was written, publish it and capture it.")])
        found = self.proposed("the Arabic version is corrected and the site is not built again")
        self.assertEqual(sorted(found), [("publication", 1, "Publish the site again and capture it."), ("translation", 1, "Correct the page that is wrong, or confirm that both say the same.")])

    def test_one_change_that_no_translation_follows(self):
        """Two versions lack the same change. Each has its own finding, the event is one."""
        self.prepare()
        page = self.root / "guide/en/keep.md"
        page.write_bytes(page.read_bytes().replace(b"Records are kept for 30 days.", b"Records are kept for 14 days."))
        self.cli("watch", self.config, code=None)
        (found,) = [p for p in self.result("group", "list", self.config)["proposals"] if p["owner"] == "translation"]
        self.assertEqual((found["title"], len(found["findings"])), ("en/keep.md changed and a version did not follow", 2))
        self.assertEqual(sorted(p.partition(":")[0] for p in found["places"]), ["guide/ar/keep.md", "guide/fr/keep.md"])


class GroupTests(CauseCase):
    def setUp(self):
        super().setUp()
        self.evaluate()
        self.days, self.rows, self.trial = (self.proposal(t) for t in (DAYS, LIMIT, TRIAL))

    def test_a_person_confirms_a_proposal(self):
        (cause,) = self.group("confirm", self.days["id"], "--mechanism", "The default was lowered in version 2")
        self.assertEqual((cause["id"], cause["status"], cause["mechanism"], cause["findings"]), (self.days["id"], "confirmed", "The default was lowered in version 2", self.days["findings"]))
        self.assertEqual({self.finding(f).status for f in cause["findings"]}, {"triaged"})
        self.assertEqual(self.finding(self.rows["findings"][0]).cause, None)
        self.group("confirm", self.days["id"], reason="Read again")
        self.assertEqual(self.head(self.days["id"]).mechanism, "The default was lowered in version 2", "a second look keeps what was said")

    def test_a_proposal_that_changed_is_refused(self):
        self.correct("new.md", days=30)
        self.evaluate()
        self.group("confirm", self.days["id"], code=2)
        self.assertIn("no longer proposed", self.stderr)

    def test_a_new_copy_joins(self):
        self.group("confirm", self.days["id"])
        self.correct("new.md", days=30)
        self.evaluate()
        new = self.proposal(DAYS)
        self.assertEqual((new["places"], new["joins"]), (["help/new.md:3"], self.days["id"]))
        self.assertIn(f"The same as in {self.days['id']}", self.cli("group", "list", self.config))
        (cause,) = self.group("join", self.days["id"], new["id"])
        self.assertEqual(len(cause["findings"]), 4)
        self.group("join", self.days["id"], new["findings"][0], code=2)
        self.assertIn("belongs to", self.stderr)

    def test_a_cause_that_a_person_sees(self):
        both = [*self.trial["findings"], *self.rows["findings"]]
        self.group("confirm", *both, code=2)
        self.assertIn("--title, --mechanism and --remedy", self.stderr)
        (cause,) = self.group("confirm", *both, "--title", "Written before release 2", "--mechanism", "The page was never updated", "--remedy", "Write the page again", "--owner", "product")
        self.assertEqual((sorted(cause["findings"]), cause["owner"]), (sorted(both), "product"))
        self.assertEqual({self.finding(f).owner for f in both}, {"product"})
        self.assertEqual(self.head(cause["id"]).scope, Scope(), "two cases have none in common")
        (cause,) = self.group("withdraw", cause["id"])
        (cause,) = self.group("confirm", *self.trial["findings"], "--title", "The trial plan", "--mechanism", "It changed", "--remedy", "Write it again")
        self.assertEqual(self.head(cause["id"]).scope, Scope({"plan": ("trial",)}))

    def test_merge_keeps_every_earlier_id(self):
        old = [self.group("confirm", x["id"])[0] for x in (self.days, self.trial)]
        new, *rest = self.group("merge", *(c["id"] for c in old), "--title", "One default for all plans", "--owner", "docs")
        self.assertEqual((new["title"], new["findings"]), ("One default for all plans", [*old[0]["findings"], *old[1]["findings"]]))
        self.assertEqual([(c["id"], c["status"], c["findings"]) for c in rest], [(c["id"], "merged", c["findings"]) for c in old])
        self.assertEqual(new["lineage"], [f"{c['id']}@1" for c in old])
        self.group("join", old[0]["id"], *self.rows["findings"], code=2)
        self.assertIn(f"is merged and cannot change any more. Merged into {new['id']}", self.stderr)
        self.assertNotIn("merged", self.cli("group", "list", self.config))
        self.assertIn("merged", self.cli("group", "list", self.config, "--all"))
        for words in ((new["id"],), (new["id"], new["id"])):
            self.group("merge", *words, code=2)
            self.assertIn("at least two causes", self.stderr)

    def test_split_keeps_the_earlier_id(self):
        (old,) = self.group("confirm", self.days["id"])
        first, rest = old["findings"][0], old["findings"][1:]
        for wrong, said in (([], "expected"), (old["findings"], "leave at least one"), (self.rows["findings"], "does not belong")):
            self.group("split", old["id"], *wrong, code=2)
        one, two, past = self.group("split", old["id"], first, "--remedy", "Delete the page", "--owner", "publication")
        self.assertEqual([(c["findings"], c["remedy"], c["owner"], c["lineage"]) for c in (one, two)],
                         [([first], "Delete the page", "publication", [f"{old['id']}@1"]), (rest, old["remedy"], "docs", [f"{old['id']}@1"])])
        self.assertEqual((past["status"], past["findings"]), ("split", old["findings"]))
        self.assertEqual([self.finding(f).owner for f in old["findings"]], ["publication", "docs", "docs"])
        self.correct("new.md", days=30)
        self.evaluate()
        self.assertEqual(self.proposal(DAYS)["joins"], None, "two causes have such findings, so a person has to choose")
        back, *_ = self.group("merge", one["id"], two["id"])
        self.assertEqual(sorted(back["findings"]), sorted(old["findings"]))
        self.assertEqual(back["owner"], "unassigned", "they did not agree")

    def test_withdrawing_a_cause_leaves_its_findings_open(self):
        (cause,) = self.group("confirm", self.days["id"])
        (gone,) = self.group("withdraw", cause["id"])
        self.assertEqual((gone["status"], gone["findings"]), ("withdrawn", cause["findings"]))
        self.assertEqual({(self.finding(f).status, self.finding(f).cause) for f in cause["findings"]}, {("triaged", None)})
        again = self.proposal(DAYS)
        self.assertEqual(again["findings"], cause["findings"])
        (cause,) = self.group("confirm", again["id"])
        self.assertEqual((cause["status"], self.head(cause["id"]).rev), ("confirmed", 3), "the same group again continues its history")

    def test_a_dispute_keeps_every_position(self):
        (cause,) = self.group("confirm", self.days["id"])
        self.group("dispute", cause["id"], "--owner", "docs", code=2)
        self.group("dispute", cause["id"], "--owner", "product", actor="dana", reason="30 days were promised")
        (now,) = self.group("dispute", cause["id"], "--owner", "policy", actor="lee", reason="Nobody wrote the promise down")
        self.assertEqual((now["status"], now["owner"]), ("disputed", "docs"))
        self.assertEqual([(p["actor"], p["owner"], p["reason"]) for p in now["positions"]], [("dana", "product", "30 days were promised"), ("lee", "policy", "Nobody wrote the promise down")])
        self.assertIn("dana says product: 30 days were promised", self.cli("group", "list", self.config))
        for words in (("assign", cause["id"], "--owner", "product"), ("withdraw", cause["id"])):
            for name in ("Dana", "da\u200bna "):
                self.group(*words, actor=name, code=2)
                self.assertIn("took part in the dispute", self.stderr)
        self.group("confirm", self.rows["id"])
        for words in (("confirm", cause["id"]), ("split", cause["id"], cause["findings"][0]), ("merge", cause["id"], self.rows["id"])):
            self.group(*words, actor="kim", code=2)
            self.assertIn("is disputed", self.stderr)
        (now,) = self.group("assign", cause["id"], "--owner", "product", actor="kim")
        self.assertEqual((now["status"], now["owner"], len(now["positions"])), ("confirmed", "product", 2))
        self.assertEqual({self.finding(f).owner for f in now["findings"]}, {"product"})
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 7"))
        self.evaluate()
        self.assertEqual({(self.finding(f).owner, self.finding(f).status, self.finding(f).cause) for f in now["findings"]}, {("product", "triaged", cause["id"])}, "new evidence does not change what a person decided")
        self.assertIn("observed 7 days", self.finding(now["findings"][0]).actual)

    def test_nothing_moves_while_somebody_corrects_it(self):
        (cause,), (other,) = self.group("confirm", self.days["id"]), self.group("confirm", self.rows["id"])
        self.fixing(cause["id"], "approved")
        for words in (("merge", cause["id"], other["id"]), ("split", cause["id"], cause["findings"][0]), ("withdraw", cause["id"])):
            self.group(*words, code=2)
            self.assertIn("is approved for", self.stderr)
        self.fixing(cause["id"], "rejected")
        self.group("merge", cause["id"], other["id"])

    def test_names_that_do_not_fit(self):
        for words, said in ((("confirm", "cause:nothing"), "no longer proposed"), (("merge", self.days["findings"][0], self.rows["findings"][0]), "name a cause"), (("withdraw", "cause:nothing"), "cause:nothing")):
            self.group(*words, code=2)
            self.assertIn(said, self.stderr)
        self.group("confirm", self.days["id"], reason="  ", code=2)
        self.assertIn("needs a reason", self.stderr)


class TriageTests(CauseCase):
    def setUp(self):
        super().setUp()
        self.claims.append(claim_toml("grave", "Exports are kept for 30 days.", "days", [("help", "grave.md")], 'severity = "High"\n'))
        self.write("help/grave.md", "# Exports\n\nExports are kept for 30 days.\n")
        self.evaluate()
        found = [f for f in self.proposal("Exports are kept for 30 days.")["findings"]]
        self.grave = next(f for f in found if self.finding(f).severity == "High")
        words = ("--title", DAYS, "--mechanism", "The default changed", "--remedy", "Say 14 days")
        self.cause = self.group("confirm", *(f for f in found if f != self.grave), *words)[0]
        self.first = self.cause["findings"][0]

    def triage(self, *args: str, code: int = 0, action: str = "triage", actor: str = "sam", reason: str = "Decided in the review") -> None:
        self.cli("review", action, self.config, *args, "--reason", reason, "--actor", actor, code=code)
        said = self.stderr
        self.totals()
        self.stderr = said

    def states(self) -> list[tuple]:
        return [(f.status, f.severity, f.owner) for f in map(self.finding, self.cause["findings"])]

    def test_decided_values_survive_new_evidence(self):
        self.triage(self.first, "--severity", "High", "--impact", "Customers lose records", "--owner", "product")
        self.triage(self.cause["id"], "--status", "deferred")
        self.assertEqual(self.states(), [("deferred", "High", "product"), *[("deferred", "Medium", "docs")] * 2])
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 7"))
        self.evaluate()
        self.assertEqual(self.states(), [("deferred", "High", "product"), *[("deferred", "Medium", "docs")] * 2])
        self.assertEqual(self.finding(self.first).impact, "Customers lose records")
        self.correct(self.names[0], days=7)
        self.evaluate()
        self.assertEqual(self.states()[0], ("awaiting_verification", "High", "product"))
        self.correct(self.names[0], days=30)
        self.evaluate()
        self.assertEqual(self.states()[0], ("open", "High", "product"), "the same mistake again")

    def test_a_lower_severity_survives_a_regression(self):
        self.triage(self.grave, "--severity", "Medium", "--impact", "Only a few people export")
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 30"))
        self.evaluate(code=None)
        self.assertEqual(self.finding(self.grave).status, "awaiting_verification")
        self.write("product/settings.toml", self.SETTINGS)
        self.evaluate()
        found = self.finding(self.grave)
        self.assertEqual((found.status, found.severity, found.impact), ("open", "Medium", "Only a few people export"))

    def test_a_chosen_owner_has_no_remark_of_the_policy(self):
        self.write("project.toml", (self.base / "project.toml").read_text("utf-8") + source_toml("policy", role="obligation", extra='approval = "approved"'))
        self.write("policy/rules.md", f"# Rules\n\n{DAYS}\n")
        self.selectors.append('\n[[selectors]]\nid = "duty"\nsource = "policy"\npath = "rules.md"\nquote = "Records are kept for 30 days."\n')
        self.claims.append(claim_toml("promise", DAYS, "days", [("help", "promise.md")]).replace('question = "behavior"\nevidence = ["days"]', 'questions = ["behavior", "obligation"]\nevidence = ["days", "duty"]'))
        self.write("help/promise.md", f"# Promise\n\n{DAYS}\n")
        self.evaluate(code=None)
        (found,) = [f for f in self.listed()["proposals"] if f["owner"] == "product"]
        self.assertEqual((len(found["findings"]), found["remedy"]), (1, "Change the product back, or withdraw the promise where it was made."), "the same words on other pages need another correction")
        ident = found["findings"][0]
        self.assertIn("The policy asks for", self.finding(ident).actual)
        self.triage(ident, "--owner", "docs")
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 7"))
        self.evaluate(code=None)
        self.assertEqual((self.finding(ident).owner, "The policy asks for" in self.finding(ident).actual), ("docs", False))
        self.assertIn(ident, self.proposal("Exports are kept for 30 days.")["findings"], "now they need the same")

    def test_whoever_corrects_it_cannot_make_it_smaller(self):
        self.fixing(self.cause["id"], "proposed", editor="Lee")
        for words in (("--severity", "Low"), ("--status", "deferred"), ("--status", "accepted", "--until", "2099-01-01T00:00:00Z")):
            self.triage(self.first, *words, actor="lee", code=2)
            self.assertIn("edited a correction", self.stderr)
        self.decide("supported", "sam")
        self.triage(self.first, action="withdraw", actor="\uff4cee ", code=2)
        self.assertIn("edited a correction", self.stderr)
        self.triage(self.first, action="withdraw", actor="lee", code=2)
        self.assertIn("edited a correction", self.stderr)
        self.triage(self.first, "--severity", "High", actor="lee")  # Nobody minds that.
        self.triage(self.first, action="withdraw", actor="dana")

    def test_grouping_keeps_what_was_decided_about_a_finding(self):
        self.triage(self.grave, "--status", "deferred", "--until", "2099-01-01T00:00:00Z")
        self.decide("supported", "sam")
        self.triage(self.first, action="withdraw", actor="dana")
        self.group("join", self.cause["id"], self.grave)
        self.group("assign", self.cause["id"], "--owner", "policy")
        self.assertEqual((self.finding(self.grave).status, self.finding(self.grave).owner), ("deferred", "policy"))
        self.assertEqual((self.finding(self.first).status, self.finding(self.first).owner), ("withdrawn", "docs"), "a closed finding stays as it was")
        self.group("withdraw", self.cause["id"])
        self.group("join", self.group("confirm", self.grave, "--title", "Exports", "--mechanism", "The default changed", "--remedy", "Say 14 days")[0]["id"], self.first, code=2)
        self.assertIn("is withdrawn", self.stderr)

    def test_a_delay_ends(self):
        self.triage(self.first, "--status", "accepted", "--until", "2098-01-01T00:00:00Z")
        self.triage(self.first, "--status", "deferred")
        self.assertNotIn("until", self.finding(self.first).extra, "the end belonged to the exception")
        self.triage(self.first, "--status", "deferred", "--until", "2099-01-01T00:00:00Z")
        self.evaluate("--as-of", "2099-01-01T00:00:00Z", code=None)
        self.assertEqual((self.states()[0][0], "until" in self.finding(self.first).extra), ("open", False))

    def test_an_exception_ends(self):
        for words in (("--status", "accepted"), ("--status", "accepted", "--until", "2026-01-01T00:00:00Z"), ("--status", "accepted", "--until", "soon"), ("--status", "triaged", "--until", "2099-01-01T00:00:00Z"), ()):
            self.triage(self.first, *words, code=2)
        self.triage(self.first, "--status", "accepted", "--until", "2099-01-01T00:00:00Z", reason="The page is replaced in January")
        self.assertEqual(self.states()[0][0], "accepted")
        self.evaluate("--as-of", "2098-12-31T23:59:59Z", code=None)
        self.assertEqual((self.states()[0][0], self.finding(self.first).extra["until"]), ("accepted", "2099-01-01T00:00:00Z"))
        self.evaluate("--as-of", "2099-01-01T00:00:00Z", code=None)
        found = self.finding(self.first)
        self.assertEqual((found.status, found.reason, "until" in found.extra), ("open", "It was accepted until 2099-01-01. The page is replaced in January", False))

    def test_watching_also_ends_an_exception(self):
        self.triage(self.first, "--status", "accepted", "--until", "2099-01-01T00:00:00Z")
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.states()[0][0], "accepted")
        self.assertNotIn("Over:", self.cli("watch", self.config, "--as-of", "2098-12-31T00:00:00Z"))
        self.assertIn("Over: 1 exception or delay\n  open again  Medium  for docs  ", said := self.cli("watch", self.config, "--as-of", "2099-01-01T00:00:00Z", code=1))
        self.assertIn("    It was accepted until 2099-01-01. Decided in the review", said)
        self.assertEqual(self.states()[0][0], "open")
        self.assertIn("No change", self.cli("watch", self.config, "--as-of", "2099-01-02T00:00:00Z"), "it is told once")

    def test_a_run_that_was_ended_still_tells_what_is_over(self):
        self.triage(self.first, "--status", "deferred", "--until", "2099-01-01T00:00:00Z")
        with patch("kazproof.app.auditing.dropped", side_effect=KeyboardInterrupt):
            self.cli("watch", self.config, "--as-of", "2099-01-01T00:00:00Z", code=130)
        self.assertEqual(self.states()[0][0], "open")
        ended = self.run_json("watch", self.config, "--as-of", "2099-01-01T00:00:00Z", code=1)["result"]["ended"]
        self.assertEqual([(x["id"], x["status"], x["owner"], x["reason"]) for x in ended], [(self.first, "open", "docs", "It was deferred until 2099-01-01. Decided in the review")])

    def test_an_end_before_the_last_evaluation_is_refused(self):
        self.cli("watch", self.config, "--as-of", "2098-01-01T00:00:00Z")
        self.triage(self.first, "--status", "accepted", "--until", "2098-01-01T00:00:00Z", code=2)
        self.assertIn("is over for the last evaluation, which was made for 2098-01-01", self.stderr)
        self.triage(self.first, "--status", "accepted", "--until", "2098-01-01T00:00:01Z")

    def test_an_exception_for_something_that_was_corrected(self):
        self.triage(self.first, "--status", "accepted", "--until", "2099-01-01T00:00:00Z")
        self.correct(self.names[0])
        self.evaluate()
        self.assertEqual(self.states()[0][0], "accepted")
        self.cli("watch", self.config, "--as-of", "2099-01-01T00:00:00Z", code=None)
        self.assertEqual((self.states()[0][0], "until" in self.finding(self.first).extra), ("awaiting_verification", False), "nobody has checked it yet")

    def test_an_end_that_leaves_nothing_wrong_is_told_and_is_no_alarm(self):
        self.triage(self.first, "--status", "accepted", "--until", "2099-01-01T00:00:00Z")
        self.correct(*self.names)
        self.evaluate(code=None)
        self.assertIn("Over: 1 exception or delay\n  to verify  Medium", self.cli("watch", self.config, "--as-of", "2099-01-01T00:00:00Z"))

    def test_a_cause_that_nobody_confirmed_has_findings_too(self):
        (offered,) = [p for p in self.listed()["proposals"] if self.grave in p["findings"]]
        self.assertEqual(offered["findings"], [self.grave])
        self.cli("fix", "propose", self.config, offered["id"], "--actor", "sam", code=2)
        self.assertIn(f"nobody has confirmed {offered['id']} yet. Use kazproof group confirm first", self.stderr)
        self.triage(offered["id"], "--status", "accepted", "--until", "2099-01-01T00:00:00Z")
        self.assertEqual((self.finding(self.grave).status, self.finding(self.grave).cause), ("accepted", None))
        self.triage("cause:0123456789abcdef01234567", "--status", "deferred", code=2)
        self.assertIn("does not exist", self.stderr)

    def test_an_exception_does_not_cover_new_evidence(self):
        self.triage(self.first, "--status", "accepted", "--until", "2099-01-01T00:00:00Z")
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 7"))
        self.evaluate()
        self.assertEqual((self.states()[0][0], "until" in self.finding(self.first).extra), ("open", False))

    def test_a_corrected_finding_is_not_triaged_away(self):
        self.correct(self.names[0])
        self.evaluate()
        for status in ("open", "triaged", "deferred"):
            self.triage(self.first, "--status", status, code=2)
            self.assertIn("waits for its verification", self.stderr)

    def decide(self, verdict: str, actor: str) -> None:
        occurrence = self.head(self.finding(self.first).decisions[0]).occurrence.partition("@")[0]
        self.cli("review", "decide", self.config, occurrence, "--verdict", verdict, "--reason", "Read the page", "--actor", actor)

    def test_what_cannot_be_withdrawn(self):
        for verdict in ("contradicted", "insufficient"):
            self.decide(verdict, "sam")
            self.triage(self.first, action="withdraw", actor="dana", code=2)
            self.assertIn("nobody has looked at the evidence", self.stderr)
        self.correct(self.names[1])
        self.evaluate(code=None)
        second = self.cause["findings"][1]
        self.assertEqual((self.finding(second).status, self.head(self.finding(second).decisions[0]).verdict), ("awaiting_verification", "supported"))
        self.triage(second, action="withdraw", actor="dana", code=2)  # It was right, and it was corrected. That is no false alarm.
        self.assertIn("nobody has looked at the evidence", self.stderr)

    def test_a_withdrawal_needs_two_people(self):
        self.triage(self.first, action="withdraw", code=2)
        self.assertIn("nobody has looked at the evidence", self.stderr)
        with self.store() as store:
            decision = store.get(self.finding(self.first).decisions[0])
        self.cli("review", "decide", self.config, decision.occurrence.partition("@")[0], "--verdict", "supported", "--reason", "The page describes an older version", "--actor", "sam")
        self.assertEqual(self.states()[0][0], "awaiting_verification")
        for name in ("sam ", "s\u00adam"):
            self.triage(self.first, action="withdraw", actor=name, code=2)
            self.assertIn("somebody else", self.stderr)
        self.triage(self.first, action="withdraw", actor="Sam", code=2)
        self.assertIn("somebody else", self.stderr)
        self.triage(self.first, action="withdraw", actor="dana", reason="Agreed")
        self.assertEqual((self.states()[0][0], self.finding(self.first).cause), ("withdrawn", self.cause["id"]))
        self.assertEqual(self.head(self.cause["id"]).status, "confirmed", "two findings are left")
        self.triage(self.first, "--status", "open", code=2)
        self.evaluate()
        self.assertEqual(self.states()[0][0], "withdrawn")
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 7"))
        self.evaluate()
        self.assertEqual(self.states()[0][0], "awaiting_verification" if self.head(decision.id).verdict != "contradicted" else "open", "the answer rested on the earlier evidence")

    def test_the_last_finding_resolves_its_cause_and_brings_it_back(self):
        for name in self.cause["findings"]:
            occurrence = self.head(self.finding(name).decisions[0]).occurrence.partition("@")[0]
            self.cli("review", "decide", self.config, occurrence, "--verdict", "supported", "--reason", "The pages describe version 1", "--actor", "sam")
        self.triage(self.cause["id"], action="withdraw", actor="dana")
        cause = self.head(self.cause["id"])
        self.assertEqual((cause.status, cause.reason), ("resolved", "All findings are settled: 3 withdrawn."))
        self.assertNotIn(self.cause["id"], self.cli("group", "list", self.config))
        self.cli("review", "decide", self.config, occurrence, "--verdict", "contradicted", "--reason", "They describe version 2", "--actor", "kim")
        cause = self.head(self.cause["id"])
        self.assertEqual((cause.status, cause.reason), ("confirmed", f"{name} is wrong again."))
        self.totals()


class ImportedCauseTests(ImportCase):
    def groups(self, *passes: list[dict], notes: int = 0) -> dict[str, tuple[str, list[str]]]:
        """Imported causes after passes that list these groups."""
        files = {k: v for k, v in archive.build().items() if k != "archive.json"}
        data = archive.manifest(files)
        for number, rows in enumerate(passes):
            name = f"pass-{number + 1}/groups.jsonl"
            if rows:
                files[name] = archive.jsonl([dict(title=x["id"], owner="docs", **x) for x in rows])
                data["passes"][number]["members"]["groups"] = name
            else:
                files.pop(name, None)
                data["passes"][number]["members"].pop("groups", None)
            data["passes"][number]["declared"].pop("groups", None)
        content = archive.build(files, passes=data["passes"])
        report = self.result("import", self.config, archive.write_folder(self.base / f"audit-{len(list(self.base.iterdir()))}", content))
        self.assertEqual(sum("is kept in" in n for n in report["notes"]), notes, report["notes"])
        self.assertEqual(self.result("workspace", "check", self.config)["problems"], [])
        with Store.open(load_project(self.config).state, readonly=True) as store:
            names = {ident("finding", f"F-{n}"): f"F-{n}" for n in range(1, 7)}
            return {c.origin.id: (c.status, [names[m] for m in c.members]) for c in store.heads("cause")}

    def test_a_pass_without_groups_keeps_the_earlier_ones(self):
        self.assertEqual(self.groups([dict(id="G-1", members=["F-1", "F-2"])], []), {"G-1": ("candidate", ["F-1", "F-2"])})

    def test_a_finding_moves_to_another_group(self):
        self.assertEqual(self.groups([dict(id="G-1", members=["F-1", "F-2"]), dict(id="G-2", members=["F-5"])], [dict(id="G-3", members=["F-2", "F-5"])]),
                         {"G-1": ("candidate", ["F-1"]), "G-2": ("merged", ["F-5"]), "G-3": ("candidate", ["F-2", "F-5"])})

    def test_a_group_that_lost_a_finding(self):
        self.assertEqual(self.groups([dict(id="G-1", members=["F-1", "F-2"])], [dict(id="G-1", members=["F-2"])]), {"G-1": ("candidate", ["F-2"])})

    def test_a_finding_in_two_groups(self):
        self.assertEqual(self.groups([], [dict(id="G-1", members=["F-2", "F-5"]), dict(id="G-2", members=["F-5", "F-6"]), dict(id="G-3", members=["F-2"])], notes=2),
                         {"G-1": ("candidate", ["F-2", "F-5"]), "G-2": ("candidate", ["F-6"]), "G-3": ("merged", ["F-2"])})

    def test_imported_findings_with_the_same_correction(self):
        """An earlier audit without groups named lines and a correction. The same words with another correction stay apart."""
        files = {k: v for k, v in archive.build().items() if k != "archive.json"}
        data = archive.manifest(files)
        files["pass-1/findings.jsonl"] = files["pass-1/findings.jsonl"].replace(b'"topic": "Browser"', b'"suggested_fix": "Delete it", "topic": "Browser"')
        data["passes"] = data["passes"][:1]
        content = archive.build({k: v for k, v in files.items() if k.startswith("pass-1/")}, passes=data["passes"])
        self.cli("import", self.config, archive.write_folder(self.base / "first", content))
        found = self.result("group", "list", self.config)["proposals"]
        self.assertEqual(sorted((p["remedy"], len(p["findings"]), len(p["places"])) for p in found), [("Delete it", 1, 1), ("Say 14", 2, 3)])

    def test_an_imported_cause_can_be_confirmed(self):
        self.cli("import", self.config, self.folder)
        name = ident("cause", "G-1")
        (row,) = [c for c in self.result("group", "list", self.config)["causes"] if c["id"] == name]
        self.assertEqual(row["status"], "candidate")
        self.cli("group", "confirm", self.config, name, "--remedy", "Say 14 days", "--reason", "Read both", "--actor", "sam")
        cause = self.store().get(name)
        self.assertEqual((cause.status, cause.remedy, cause.origin.id), ("confirmed", "Say 14 days", "G-1"))


class ConsistencyTests(CauseCase):
    def test_a_damaged_membership_is_reported(self):
        self.evaluate()
        (cause,) = self.group("confirm", self.proposal(DAYS)["id"])
        project = load_project(self.config)
        with Store.open(project.state) as store:
            with store.change("test", actor="test") as change:
                change.save(replace(store.get(cause["findings"][0]), cause=None))
                change.save(replace(store.get(cause["id"]), members=tuple(cause["findings"][:2])))
            self.assertEqual(len(causes.problems(store)), 2)
        self.assertEqual(len(self.result("workspace", "check", self.config, code=1)["problems"]), 2)

    def test_every_side_can_be_named(self):
        self.assertEqual((*r.SIDES, "unassigned"), r.OWNERS)


if __name__ == "__main__":
    unittest.main()
