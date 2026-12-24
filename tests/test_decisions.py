"""Questions, authority, approval, effective dates and the treatment of missing proof."""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import auditing
from kazproof.compare import values
from kazproof.compare.values import judge, key_unit
from kazproof.domain.records import Predicate
from kazproof.project import load_project
from kazproof.storage.store import Store
from support.project import ProjectCase, rule_toml, source_toml
from unittest.mock import patch


def say(value, unit=None, operator="eq", subject="retention.days") -> Predicate:
    return Predicate(subject=subject, operator=operator, value=value, unit=unit)


class ValueTests(unittest.TestCase):
    def check(self, wanted: str, predicate: Predicate, observed, form: str = "key", **extra) -> None:
        found = judge(predicate, observed, form=form, **extra)
        self.assertEqual(found.state, wanted, (predicate, observed, found.reason))

    def test_numbers_and_units(self):
        self.check("agrees", say(30, "day"), 30, name="retention.days")
        self.check("disagrees", say(30, "day"), 14, name="retention.days")
        self.check("agrees", say(14, "day"), 336, name="retention_hours")
        self.check("agrees", say(14, "day"), "14 days")
        self.check("agrees", say(2, "week"), "14d")
        self.check("unknown", say(1, "month"), "30 days")
        self.check("unknown", say(30, "day"), 1, name="retention_months")
        self.check("agrees", say(Decimal("0.5"), "gigabyte"), "500 MB")
        self.check("agrees", say(30, "day", "le"), 14, name="days")
        self.check("disagrees", say(30, "day", "ge"), 14, name="days")
        self.check("unknown", say(30), {"days": 30})

    def test_times_of_day(self):
        self.check("agrees", say("09:00", "clock"), "09:00")
        self.check("unknown", say("09:00", "clock"), "9:00")  # in the morning or in the evening
        self.check("agrees", say("21:00", "clock"), "9 pm")
        self.check("disagrees", say("21:00", "clock"), "9 am")
        self.check("agrees", say("09:00", "clock"), "The office opens at 9 am.", "quote")
        self.check("unknown", say("09:00", "clock"), "soon")

    def test_words_that_name_another_amount_than_the_value(self):
        for text, tag, value, unit, told in (("Records are kept for 90 days.", "en", 60, "day", "the statement says 90 days, but the value that was given for it is 60 days"),
                                             ("تُحفظ السجلات لمدة 90 يومًا.", "ar", 60, "day", "but the value that was given for it is 60 days"),
                                             ("A file has at most 20 MB.", "en", 25, "megabyte", "the statement says 20 megabytes"),
                                             ("Records are kept for 90 days.", "en", 90, "day", None), ("Records are kept for 2 weeks.", "en", 14, "day", None),
                                             ("Records are kept for 90 days.", "en", 90, None, None), ("Records are kept for 30 to 60 days.", "en", 60, "day", None),
                                             ("Records are kept for 90 days and copied to 2 places.", "en", 2, None, None),
                                             ("Records are kept for one month.", "en", 30, "day", None), ("Records are kept for a while.", "en", 60, "day", None)):
            with self.subTest(text, value=value):
                found = values.denied_by_words(say(value, unit, "le" if unit == "megabyte" else "eq"), text, tag)
                self.assertIn(told, found) if told else self.assertIsNone(found)
        self.assertIsNone(values.denied_by_words(say("sqlite"), "It keeps 90 days in sqlite.", "en"))
        self.assertIsNone(values.denied_by_words(None, "Records are kept for 90 days.", "en"))

    def test_a_setting_that_states_a_limit(self):
        self.check("agrees", say(5000, None, "le"), 5000, name="export.max_rows")
        self.check("disagrees", say(5000, None, "le"), 4000, name="export.max_rows")
        self.check("agrees", say(5000, None, "le"), 4000, name="export.rows")  # the control, a plain value within the bound
        self.check("disagrees", say(12, None, "ge"), 14, name="passwordMinLength")
        self.check("agrees", say(5, "megabyte", "le"), 5, name="limits.upload_mb")
        self.check("unknown", say(5, None, "ge"), 10, name="max_retries")  # A maximum says nothing about a minimum.
        self.check("agrees", say(5000), 5000, name="max_rows")
        self.check("agrees", say(30, "minute", "le"), 20, name="timeout_min")

    def test_units_in_names(self):
        self.assertEqual([key_unit(n) for n in ("retention.days", "maxSizeMb", "timeoutSeconds", "plan", "x.id")],
                         ["day", "megabyte", "second", None, None])

    def test_prices_and_percentages(self):
        self.check("agrees", say(5, "USD"), "The price is $5 per month.", "quote")
        self.check("disagrees", say(5, "USD"), "The price is €5 per month.", "quote")
        self.check("disagrees", say(5, "USD"), "$6", "cell")
        self.check("unknown", say(5, "USD"), "Prices are on request.", "quote")

    def test_prose_does_not_contradict_by_silence(self):
        self.check("agrees", say(30, "day"), "Records are kept for 30 days.", "quote")
        self.check("disagrees", say(30, "day"), "Records are kept for 14 days.", "quote")
        self.check("unknown", say(30, "day"), "Records are kept for 30 days, logs for 14 days.", "quote")
        self.check("unknown", say(30, "day"), "Records are kept for at least 30 days.", "quote")
        self.check("agrees", say(30, "day", "ge"), "Records are kept for at least 30 days.", "quote")
        self.check("unknown", say(30, "day"), "Records are kept.", "quote")
        self.check("unknown", say("basic"), "Only the pro plan.", "quote")
        self.check("agrees", say(30, "day"), "تحفظ السجلات ٣٠ يومًا.", "quote", language="ar")

    def test_text_booleans_lists_and_presence(self):
        self.check("agrees", say("basic"), "basic")
        self.check("unknown", say("basic"), "Basic")
        self.check("disagrees", say("basic"), "pro")
        self.check("agrees", say(True), "enabled")
        self.check("disagrees", say(True), False)
        self.check("unknown", say(True), "maybe")
        self.check("agrees", say(["a", "b"], operator="in"), "a")
        self.check("disagrees", say("c", operator="contains"), ["a", "b"])
        self.check("agrees", say("--days", operator="exists"), ["--days"], "inventory")
        self.check("disagrees", say("--days", operator="exists"), [], "inventory")
        self.check("agrees", say(None, operator="absent"), True, "absence")
        self.check("disagrees", say(None, operator="absent"), False, "absence")
        self.check("agrees", say("2027-07-01", "date"), "Since 1 July 2027.", "quote")
        self.check("unknown", say("2027-07-01", "date"), "Since 01/07/2027.", "quote")
        self.check("unknown", say(14), {"expression": "load()"}, "symbol")

    def test_receipts_need_outcome_date_and_revision(self):
        run = {"name": "speed", "outcome": "measured", "performed_at": "2027-06-01T00:00:00Z", "revision": "2", "value": 12, "unit": "percent",
               "population": "100 exports"}
        self.check("agrees", say(12, "percent"), run, "receipt")
        self.check("disagrees", say(15, "percent"), run, "receipt")
        for lost in ("revision", "performed_at", "population", "value"):
            self.check("unknown", say(12, "percent"), {k: v for k, v in run.items() if k != lost}, "receipt")
        for outcome, wanted in (("passed", "agrees"), ("failed", "disagrees"), ("skipped", "unknown"), ("error", "unknown"), ("measured", "unknown")):
            self.check(wanted, say(None, operator="exists"), {**run, "outcome": outcome}, "receipt")
            self.assertEqual(values.judge_run(None, {**run, "outcome": outcome}).state, wanted)
        for outcome, wanted in (("passed", "unknown"), ("failed", "disagrees")):  # It ran, but does not say which value it checked.
            self.check(wanted, say(12, "percent"), {**{k: v for k, v in run.items() if k != "value"}, "outcome": outcome}, "receipt")


CLAIMS = """schema = 1
[[selectors]]
id = "default"
source = "product"
path = "settings.toml"
key = "retention.days"
[[selectors]]
id = "policy"
source = "policy"
path = "policy.md"
quote = "%s"
[[selectors]]
id = "draft"
source = "draft"
path = "policy.md"
quote = "Records are kept for 90 days."
[[claims]]
id = "retention"
text = "Retention is 30 days."
subject = "retention.days"
operator = "eq"
value = 30
unit = "day"
questions = ["behavior", "obligation"]
evidence = ["default", "policy", "draft"]
severity = "High"
[[claims.occurrences]]
source = "help"
path = "guide.md"
"""
KEPT = "Records are kept for 30 days."


DUTY = """schema = 1
[[selectors]]
id = "now"
source = "product"
path = "settings.toml"
key = "retention.days"
[[selectors]]
id = "before"
source = "product-1"
path = "settings.toml"
key = "retention.days"
[[claims]]
id = "duty"
text = "Records are kept for 30 days."
subject = "retention.days"
operator = "eq"
value = 30
unit = "day"
SCOPE
question = "behavior"
evidence = [EVIDENCE]
[[claims.occurrences]]
source = "policy"
path = "policy.md"
"""


class DutyVersionTests(ProjectCase):
    """A policy speaks about every version unless it says otherwise. One that breaks it is enough, one that meets it is not."""

    sources, more, old, question = (), "", True, "behavior"

    def decide(self, now: int, before: int | None = None, scope: str = "", linked: str = '"now", "before"', role: str = "obligation", other: str = 'version = "1"') -> tuple[str, str, list[str]]:
        self.write("policy/policy.md", KEPT + "\n")
        for name, days in (("product", now), ("product-1", before)):
            self.write(f"{name}/settings.toml", "" if days is None else f"[retention]\ndays = {days}\n")
        text = DUTY if self.old else DUTY.replace('[[selectors]]\nid = "before"\nsource = "product-1"\npath = "settings.toml"\nkey = "retention.days"\n', "")
        self.write("claims.toml", text.replace("SCOPE", scope and f"scope = {{ {scope} }}").replace("EVIDENCE", linked).replace("[[claims]]", self.more + "[[claims]]").replace('question = "behavior"', f'question = "{self.question}"'))
        self.configure(source_toml("policy", role=role, extra='approval = "approved"'), source_toml("product", role="behavior", extra='scope = { version = "2" }'),
                       *([source_toml("product-1", role="behavior", extra=f"scope = {{ {other} }}")] if self.old else []), *self.sources)
        self.cli("init", self.config, code=None)
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.cli("audit", self.config, code=None)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            decision, = store.heads("decision")
            return decision.verdict, decision.reason, [f.owner for f in store.heads("finding") if f.status == "open"]

    def test_one_version_that_breaks_it_is_enough(self):
        for scope in ("", 'version = "*"', 'version = ["1", "2"]'):
            with self.subTest(scope):
                verdict, reason, owners = self.decide(14, 30, scope)
                self.assertEqual((verdict, owners), ("contradicted", ["product"]), reason)
                self.assertIn("now: stated 30 days, observed 14 days", reason)

    def test_every_known_version_has_to_meet_it(self):
        for scope in ("", 'version = "*"', 'version = ["1", "2"]'):
            with self.subTest(scope):
                self.assertEqual(self.decide(30, 30, scope)[0], "supported")
                verdict, reason, owners = self.decide(30, 14, scope, linked='"now"')
                self.assertEqual((verdict, "version 1" in reason, owners), ("partial", True, []), reason)

    def test_versions_that_it_does_not_speak_about(self):
        self.assertEqual(self.decide(30, 14, 'version = "2"')[0], "supported")
        self.assertEqual(self.decide(30, 14, 'version = "2"', linked='"now"')[0], "supported")
        self.assertEqual(self.decide(30, 14, linked='"now"', other='version = "1", product = "another"')[0], "supported", "evidence about another named product could not answer for it either")
        self.assertEqual(self.decide(30, 14, 'product = "sample"', linked='"now"', other='version = "1", product = "another"')[0], "insufficient", "the evidence does not name its product")

    def test_a_guide_does_not_speak_about_every_version(self):
        self.assertEqual(self.decide(14, 14, role="publication")[0], "insufficient")
        self.assertEqual(self.decide(14, 14, 'version = "2"', role="publication")[0], "contradicted")

    def test_which_versions_are_known(self):
        self.assertEqual(self.decide(30, 14, linked='"now"', other='version = "*"')[0], "supported", "a part that all versions share is no version")
        self.assertEqual(self.decide(30, 14, linked='"now"', other='plan = "basic"')[0], "supported")
        self.sources = (source_toml("help", extra='scope = { version = "3" }'),)
        self.write("help/a.md", "# A\n")
        self.assertEqual(self.decide(30, 30)[0], "supported", "a guide for a version is no product")

    def test_a_policy_that_is_compared_with_another_one(self):
        """Then no version of the product is asked."""
        self.write("law/law.md", KEPT + "\n")
        self.sources = (source_toml("law", role="obligation", extra='approval = "approved"'),)
        self.more = f'[[selectors]]\nid = "law"\nsource = "law"\npath = "law.md"\nquote = "{KEPT}"\n'
        self.question = "obligation"
        self.assertEqual(self.decide(14, 14, linked='"law"')[0], "supported")
        self.sources = (source_toml("law", role="obligation", extra='approval = "approved"\nscope = { version = "2" }'),)
        self.assertEqual(self.decide(14, 14, linked='"law"')[0], "insufficient", "a law for one version says nothing about the others")

    def test_a_version_that_is_captured_later(self):
        self.old = False
        self.assertEqual(self.decide(30, 14, linked='"now"')[0], "supported")
        self.old = True
        self.assertEqual(self.decide(30, 14, linked='"now"')[0], "partial")

    def test_two_answers_about_one_version_stay_a_conflict(self):
        """Another version cannot settle it."""
        self.write("more/settings.toml", "[retention]\ndays = 7\n")
        self.sources = (source_toml("more", role="behavior", extra='scope = { version = "2" }'),)
        self.more = '[[selectors]]\nid = "more"\nsource = "more"\npath = "settings.toml"\nkey = "retention.days"\n'
        self.assertEqual(self.decide(30, 30, linked='"now", "before", "more"')[0], "conflict")

    def test_other_limits_stay_open_questions(self):
        """A rule for all plans can have an exception for one of them in another sentence."""
        self.write("claims.toml", "")
        verdict, reason, _ = self.decide(14, 14, other='version = "1", plan = "basic"', linked='"before"')
        self.assertEqual((verdict, "plan" in reason), ("insufficient", True), reason)


class RetentionCase(ProjectCase):
    """One sentence of a guide, a setting, a policy and a draft."""

    def setUp(self):
        super().setUp()
        self.setup_folder()

    def setup_folder(self) -> None:
        self.config = self.base / "project.toml"
        self.write("help/guide.md", "# Guide\n\nRetention is 30 days.\n")
        self.write("policy/policy.md", KEPT + "\n")
        self.write("draft/policy.md", "Records are kept for 90 days.\n")
        self.write("product/settings.toml", "[retention]\ndays = 14\n")
        self.claims = self.write("claims.toml", CLAIMS % KEPT)
        self.sources = {"help": source_toml("help"), "policy": source_toml("policy", role="obligation", extra='approval = "approved"'),
                        "draft": source_toml("draft", role="obligation", extra='approval = "draft"'),
                        "product": source_toml("product", role="behavior")}
        self.setup_project()

    def setup_project(self, rules: str = "", **changes: str) -> None:
        self.configure(*{**self.sources, **changes}.values(), rules=rules)

    def decide(self, *args, code: int = 1) -> dict:
        if not (self.base / ".kazproof").exists():
            self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.claims)
        self.report = self.run_json("audit", self.config, *args, code=code)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.decisions = {d.question: d for d in store.heads("decision")}
            self.findings = {f.decisions[0]: f for f in store.heads("finding")}
            self.assertFalse(store.problems())
        return {q: d.verdict for q, d in self.decisions.items()}

    def open_owners(self) -> dict[str, str]:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertFalse(store.problems())
            return {store.get(f.decisions[0]).question: f.owner for f in store.heads("finding") if f.status == "open"}

    def person(self, question: str, verdict: str, place: str = "occ:retention.1") -> None:
        self.cli("review", "decide", self.config, place, "--question", question, "--verdict", verdict, "--reason", "Checked", "--actor", "sam")


class DecisionTests(RetentionCase):
    def test_questions_are_judged_apart(self):
        self.assertEqual(self.decide(), {"behavior": "contradicted", "obligation": "supported"})
        self.assertIn("stated 30 days, observed 14 days", self.decisions["behavior"].reason)
        finding = self.findings[self.decisions["behavior"].id]
        self.assertEqual((finding.owner, finding.severity, finding.status), ("product", "High", "open"), "the policy asks for what the guide says")
        self.assertEqual(len(self.findings), 1)

    def test_who_has_to_look_at_a_contradiction(self):
        """The product, as long as an approved policy asks for what the statement says. Otherwise the documentation."""
        def owners() -> tuple[str, list[str]]:
            verdicts = self.decide(code=None)
            return verdicts["obligation"], [f.owner for f in self.findings.values() if f.status == "open" and f.decisions[0] == self.decisions["behavior"].id]
        self.assertEqual(owners(), ("supported", ["product"]))
        self.assertIn("The policy asks for what the statement says", self.findings[self.decisions["behavior"].id].actual)
        self.setup_project(policy=source_toml("policy", role="obligation", extra='approval = "draft"'))
        self.assertEqual(owners(), ("insufficient", ["product"]), "nobody said that the promise was withdrawn")
        self.assertIn("Nobody has confirmed", self.findings[self.decisions["behavior"].id].actual)
        self.setup_project()
        self.assertEqual(owners(), ("supported", ["product"]))
        self.assertNotIn("Nobody has confirmed", self.findings[self.decisions["behavior"].id].actual)
        self.write("policy/policy.md", "Records are kept for 7 days.\n")
        self.write("claims.toml", CLAIMS % "Records are kept for 7 days.")
        self.assertEqual(owners(), ("contradicted", ["docs"]), "the statement is wrong either way")
        self.write("claims.toml", (CLAIMS % KEPT).replace('questions = ["behavior", "obligation"]', 'question = "behavior"'))
        self.write("policy/policy.md", KEPT + "\n")
        self.cli("claims", self.config, self.claims, code=None)
        self.cli("audit", self.config, code=None)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertEqual([f.owner for f in store.heads("finding") if f.status == "open"], ["docs"], "nobody linked the policy")

    def test_the_report_names_the_owner_at_once(self):
        """Both answers are new in the same run, so the owner cannot come from what is recorded."""
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.claims)
        self.assertEqual([(x["question"], x["after"], x["owner"]) for x in self.result("impact", self.config, code=None)["direct"]], [("behavior", "contradicted", "product")])
        text = self.cli("watch", self.config, code=None)
        self.assertIn("for product  Retention is 30 days.", text)
        self.assertEqual(self.open_owners(), {"behavior": "product"})

    def test_a_person_decides_about_the_policy(self):
        """The owner of the finding follows at once. Nothing has to be decided again."""
        self.decide()
        self.person("behavior", "contradicted")
        for verdict, owners in (("insufficient", {"behavior": "product"}), ("contradicted", {"behavior": "docs", "obligation": "docs"}), ("insufficient", {"behavior": "docs", "obligation": "docs"}),
                                ("supported", {"behavior": "product"}), ("conflict", {"behavior": "product", "obligation": "policy"})):
            with self.subTest(verdict):
                self.person("obligation", verdict)
                self.assertEqual(self.open_owners(), owners)
                self.assertTrue(self.result("watch", self.config, code=None)["quiet"])
                self.assertEqual([x for x in self.result("review", "list", self.config)["items"] if x["kind"] == "recheck"], [])

    def test_what_a_person_settled_stays_settled(self):
        """An accepted finding does not come back while nothing is new. The words of a person about a finding are kept."""
        self.decide()
        ident = self.findings[self.decisions["behavior"].id].id

        def change(**fields) -> None:
            with Store.open(load_project(self.config).state) as store, store.change("test", actor="sam") as change:
                change.save(replace(store.get(ident), **fields))

        def now() -> tuple[str, str, str]:
            with Store.open(load_project(self.config).state, readonly=True) as store:
                found = store.get(ident)
                return found.status, found.owner, found.reason
        change(status="accepted", reason="Until version 3")
        for verdict in ("contradicted", "supported"):
            self.person("obligation", verdict)
            self.assertEqual(now(), ("accepted", "product", "Until version 3"))
        self.person("behavior", "contradicted")
        self.assertEqual(now(), ("accepted", "product", "Until version 3"))
        change(status="deferred", reason="After the holidays")
        self.person("obligation", "contradicted")
        self.assertEqual(now(), ("deferred", "docs", "After the holidays"))
        self.person("obligation", "supported")
        self.write("help/guide.md", "# Guide\n\nRetention is 14 days.\n")
        self.cli("watch", self.config, code=None)
        self.assertEqual(now(), ("deferred", "product", "After the holidays"), "only the guide was edited")
        change(status="open", reason="Look at it")
        self.write("help/guide.md", "# Guide\n\nRetention is 30 days.\n")
        self.cli("watch", self.config, code=None)
        self.assertEqual(now()[:2], ("open", "product"))

    def test_everything_but_the_product_is_edited_at_once(self):
        """The guide and the policy agree with the product now. Nobody has said that the promise was lifted."""
        self.decide()
        self.write("policy/policy.md", "Records are kept for 14 days.\n")
        self.write("help/guide.md", "# Guide\n\nRetention is 14 days.\n")
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.open_owners(), {"behavior": "product"})

    def test_the_product_breaks_a_promise_again_that_nobody_can_find(self):
        self.decide()
        self.write("policy/policy.md", "Nothing.\n")
        for days, owners in ((30, {}), (14, {"behavior": "product"})):
            self.write("product/settings.toml", f"[retention]\ndays = {days}\n")
            self.cli("watch", self.config, code=None)
            self.assertEqual(self.open_owners(), owners)

    def test_the_claims_file_no_longer_names_the_policy(self):
        """That is a decision of whoever keeps the file."""
        self.decide()
        self.write("claims.toml", (CLAIMS % KEPT).replace('questions = ["behavior", "obligation"]', 'question = "behavior"'))
        self.cli("claims", self.config, self.claims, code=None)
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.open_owners(), {"behavior": "docs"})

    def test_the_reason_goes_with_what_it_describes(self):
        self.decide()
        ident = self.findings[self.decisions["behavior"].id].id
        self.write("help/guide.md", "# Guide\n\nRetention is long.\n")
        self.cli("watch", self.config, code=None)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertIn("The statement was removed, the product is the same", store.get(ident).reason)
        self.write("help/guide.md", "# Guide\n\nRetention is 30 days.\n")
        self.write("product/settings.toml", "[retention]\ndays = 7\n")
        self.cli("watch", self.config, code=None)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            found = store.get(ident)
            self.assertEqual((found.status, found.owner, found.reason, "observed 7 days" in found.actual), ("open", "product", "", True))

    def test_a_person_finds_a_corrected_statement_wrong_again(self):
        self.decide()
        for verdict, status in (("supported", "awaiting_verification"), ("contradicted", "open"), ("supported", "awaiting_verification"), ("contradicted", "open")):
            self.person("behavior", verdict)
            with Store.open(load_project(self.config).state, readonly=True) as store:
                found, = [f for f in store.heads("finding") if store.get(f.decisions[0]).question == "behavior"]
            self.assertEqual(found.status, status)
        self.person("behavior", "supported")
        with Store.open(load_project(self.config).state) as store, store.change("test", actor="lee") as change:
            change.save(replace(store.get(found.id), status="closed", reason="Verified."))
        self.person("behavior", "contradicted")
        self.assertEqual(self.open_owners(), {"behavior": "product"})

    def test_a_correction_is_not_undone_by_the_policy(self):
        """Only open findings change their owner."""
        self.decide()
        self.write("product/settings.toml", "[retention]\ndays = 30\n")
        self.decide(code=1)
        self.person("obligation", "contradicted")
        self.assertEqual(self.open_owners(), {"obligation": "docs"})

    def test_a_draft_asks_for_nothing(self):
        self.setup_project(policy=source_toml("policy", role="obligation", extra='approval = "draft"'))
        self.assertEqual(self.decide(code=None), {"behavior": "contradicted", "obligation": "insufficient"})
        self.assertEqual([f.owner for f in self.findings.values()], ["docs"])

    def test_a_draft_never_outweighs_an_approved_policy(self):
        self.setup_project(rule_toml("keep", "obligation", "retention", ["policy", "draft"], ["help"], True))
        self.assertEqual(self.decide()["obligation"], "supported")
        self.setup_project(rule_toml("keep", "obligation", "retention", ["policy", "draft"], ["help"], True),
                           policy=source_toml("policy", role="obligation"))
        self.assertEqual(self.decide(code=3)["obligation"], "insufficient")
        self.assertIn("not marked as approved", self.decisions["obligation"].reason)
        self.assertIn("draft is a draft", self.decisions["obligation"].reason)

    def test_equal_authorities_conflict_and_a_rule_settles_it(self):
        self.sources["draft"] = source_toml("draft", role="obligation", extra='approval = "approved"')
        self.setup_project()
        self.assertEqual(self.decide()["obligation"], "conflict")
        self.assertEqual(self.findings[self.decisions["obligation"].id].owner, "policy")
        self.assertEqual(len(self.decisions["obligation"].evidence), 2)
        self.setup_project(rule_toml("order", "obligation", "retention", ["policy"], ["draft", "help"]))
        self.assertEqual(self.decide()["obligation"], "supported")
        self.assertEqual(self.findings[self.decisions["obligation"].id].status, "awaiting_verification")

    def test_scope_and_effective_dates(self):
        self.setup_project(policy=source_toml("policy", role="obligation", extra='approval = "approved"\neffective_from = "2027-08-01T00:00:00Z"'))
        self.assertEqual(self.decide(code=3)["obligation"], "insufficient")
        self.assertIn("takes effect on 2027-08-01", self.decisions["obligation"].reason)
        self.assertEqual(self.decisions["obligation"].expires_at, "2027-08-01T00:00:00Z")
        self.assertEqual(self.decide("--as-of", "2027-07-31T23:59:59Z", code=3)["obligation"], "insufficient")
        self.assertEqual(self.decide("--as-of", "2027-08-01T00:00:00Z")["obligation"], "supported")
        self.setup_project(product=source_toml("product", role="behavior", extra='scope = { plan = ["pro"] }'))
        self.assertEqual(self.decide("--as-of", "2027-08-01T00:00:00Z", code=3)["behavior"], "insufficient")
        self.assertIn("statement does not name a plan", self.decisions["behavior"].reason)
        self.claims.write_text((CLAIMS % KEPT).replace("severity =", 'scope = { plan = "basic" }\nseverity ='), encoding="utf-8")
        self.decide("--as-of", "2027-08-01T00:00:00Z", code=3)
        self.assertIn("plan pro excludes basic", self.decisions["behavior"].reason)

    def test_missing_proof_stays_unknown(self):
        self.write("product/settings.toml", "[other]\ndays = 14\n")
        self.assertEqual(self.decide(code=3)["behavior"], "insufficient")
        self.assertIn("its place is missing", self.decisions["behavior"].reason)
        self.assertNotIn(self.decisions["behavior"].id, self.findings)
        (self.base / "product" / "settings.toml").unlink()
        self.assertEqual(self.decide(code=3)["behavior"], "insufficient")

    def test_evidence_for_a_value_that_the_sentence_does_not_name(self):
        """A mistake in the list of statements, and the setting has the value of the list. The page is still wrong or right by its own words."""
        self.write("help/guide.md", "# Guide\n\nRetention is 60 days.\n")
        self.claims.write_text((CLAIMS % KEPT).replace("Retention is 30 days.", "Retention is 60 days."), encoding="utf-8")
        for days in (30, 60, 14):
            self.write("product/settings.toml", f"[retention]\ndays = {days}\n")
            with self.subTest(days):
                self.assertEqual(self.decide(code=3)["behavior"], "insufficient")
                self.assertIn("the statement says 60 days, but the value that was given for it is 30 days", self.decisions["behavior"].reason)
                self.assertNotIn(self.decisions["behavior"].id, self.findings)

    def test_conditions_are_not_silently_supported(self):
        self.write("product/settings.toml", "[retention]\ndays = 30\n")
        self.claims.write_text((CLAIMS % KEPT).replace("severity =", 'conditions = ["only when online"]\nseverity ='), encoding="utf-8")
        self.assertEqual(self.decide(code=3)["behavior"], "partial")
        self.assertEqual([p.verdict for p in self.decisions["behavior"].breakdown], ["supported", "insufficient"])

    def test_unchanged_inputs_write_nothing(self):
        self.decide()
        before = self.result("workspace", "check", self.config)["events"]
        self.report = self.run_json("audit", self.config, code=1)
        self.assertEqual(self.result("workspace", "check", self.config)["events"], before)

    def test_correction_waits_for_verification_and_regression_reopens(self):
        self.decide()
        name = self.decisions["behavior"].id
        self.write("product/settings.toml", "[retention]\ndays = 30\n")
        self.assertEqual(self.decide()["behavior"], "supported")
        self.assertEqual(self.findings[name].status, "awaiting_verification")
        self.write("product/settings.toml", "[retention]\ndays = 7\n")
        self.assertEqual(self.decide()["behavior"], "contradicted")
        self.assertEqual((self.findings[name].status, self.findings[name].rev), ("open", 3))

    def test_interrupted_evaluation_continues(self):
        body = "".join(f"Rule {i}: Retention is 30 days.\n\n" for i in range(5))
        self.write("help/guide.md", body)
        extra = "".join(f'[[claims.occurrences]]\nsource = "help"\npath = "guide.md"\nline = {2 * i + 1}\n' for i in range(5))
        self.claims.write_text((CLAIMS % KEPT).split("[[claims.occurrences]]")[0] + extra, encoding="utf-8")
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.claims)
        with patch.object(auditing, "BATCH", 2), patch.object(auditing, "cancelled", side_effect=[False, True]):
            self.cli("audit", self.config, code=130)
        with patch.object(auditing, "BATCH", 2):
            self.cli("audit", self.config, code=1)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertEqual(store.count("decision"), 10)
            self.assertEqual([(x.attempt, x.status) for x in store.runs("audit")], [(2, "completed")])

    def test_explain_shows_proof_and_alternatives(self):
        self.decide()
        report = self.result("explain", self.config, "claim:retention")
        first = report["occurrences"][0]["questions"][0]
        self.assertEqual((first["question"], first["decision"]["verdict"], first["state"]), ("behavior", "contradicted", "fresh"))
        self.assertEqual({x["reason"] for x in first["set_aside"]}, {"policy answers obligation, not behavior", "draft answers obligation, not behavior"})
        text = self.cli("explain", self.config, self.findings[self.decisions["behavior"].id].id)
        self.assertIn("settings.toml:2", text)
        self.assertIn("days = 14", text)
        self.cli("explain", self.config, "claim:none", code=2)


class OwnerHistoryTests(RetentionCase):
    """Random edits of all sides and decisions of a person. What has to hold is written here without the engine."""

    GUIDE = {30: "Retention is 30 days.", 14: "Retention is 14 days.", 0: "Text."}
    POLICY = {30: KEPT, 14: "Records are kept for 14 days.", 0: "Nothing."}

    def finding(self) -> tuple[str, str]:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertFalse(store.problems())
            self.verdicts = {d.question: d.verdict for d in store.heads("decision")}
            return next(((f.status, f.owner) for f in store.heads("finding") if store.get(f.decisions[0]).question == "behavior"), ("none", ""))

    def history(self, seed: int) -> None:
        choose, state = random.Random(seed), {"days": 14, "policy": 30, "guide": 30, "approval": "approved"}
        values = {"days": (14, 30, 7), "policy": (30, 14, 0), "guide": (30, 14, 0), "approval": ("approved", "draft")}
        self.decide(code=None)
        now, blamed = self.finding(), False  # `blamed` while a person holds something against the same product
        for step in range(8):
            before, was = now, state["days"]
            act = choose.choice(("days", "policy", "guide", "approval", "person", "all"))
            for name in values if act == "all" else (act,) if act in values else ():
                state[name] = choose.choice(values[name])
            self.write("product/settings.toml", f"[retention]\ndays = {state['days']}\n")
            self.write("policy/policy.md", self.POLICY[state["policy"]] + "\n")
            self.write("help/guide.md", f"# Guide\n\n{self.GUIDE[state['guide']]}\n")
            self.setup_project(policy=source_toml("policy", role="obligation", extra=f'approval = "{state["approval"]}"'))
            self.cli("watch", self.config, code=None)
            question, verdict = choose.choice(("behavior", "obligation")), choose.choice(("supported", "contradicted", "insufficient"))
            if act == "person" and state["guide"] == 30:
                self.person(question, verdict)
            else:
                question = ""
            blamed = question == "behavior" and verdict == "contradicted" or blamed and state["days"] == was
            now = self.finding()
            with self.subTest(seed=seed, step=step, act=act, state=dict(state), before=before, now=now, verdicts=self.verdicts):
                if before == ("open", "product") and state["days"] == was and question != "behavior":
                    self.assertEqual(now[0], "open", "only the product or a person can settle it")
                    self.assertIn(now[1], ("product", "docs") if self.verdicts["obligation"] == "contradicted" else ("product",))
                if state["guide"] == 30 and not question and not blamed:
                    self.assertEqual(now[0] == "open", state["days"] != 30)
                if state["guide"] == 30 and now[0] == "open" and self.verdicts["behavior"] == "contradicted" and self.verdicts["obligation"] in ("supported", "contradicted"):
                    self.assertEqual(now[1], "product" if self.verdicts["obligation"] == "supported" else "docs")
                self.assertIn("No change", self.cli("watch", self.config, "--full", code=None))
                self.assertEqual(self.finding(), now)

    def test_random_histories(self):
        root = self.base
        for seed in range(6):
            self.base = root / str(seed)
            self.setup_folder()
            self.history(seed)


if __name__ == "__main__":
    unittest.main()
