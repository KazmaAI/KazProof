"""Questions, authority, approval, effective dates and the treatment of missing proof."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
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


class DecisionTests(ProjectCase):
    def setUp(self):
        super().setUp()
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

    def test_questions_are_judged_apart(self):
        self.assertEqual(self.decide(), {"behavior": "contradicted", "obligation": "supported"})
        self.assertIn("stated 30 days, observed 14 days", self.decisions["behavior"].reason)
        finding = self.findings[self.decisions["behavior"].id]
        self.assertEqual((finding.owner, finding.severity, finding.status), ("docs", "High", "open"))
        self.assertEqual(len(self.findings), 1)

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


if __name__ == "__main__":
    unittest.main()
