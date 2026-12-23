"""Statements of governing documents against statements of other pages, without a workspace."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.compare.documents import Page, duplicates, endings, match, peers, relate
from kazproof.compare.matching import SURE, Passage
from kazproof.domain import records as r
from kazproof.domain.scope import Scope
from kazproof.evidence.stated import Glossary, passage_of, read_page
from kazproof.extract.documents import read
from support.collections import differences

NOW = "2027-07-02T00:00:00Z"


def page(text: str, source: str = "policy", path: str = "page.md", tag: str = "en", **changes) -> list[Passage]:
    found = read_page(read(text.encode("utf-8"), "text/markdown", path), tag, Glossary(()), "sample")
    return [replace(passage_of(f"{source}/{path}#{n}", item.claim, Glossary(()), source=source, path=path, place=n, state=found.info.state), **changes)
            for n, item in enumerate(found.items)]


def one(text: str, **options) -> Passage:
    return page(text, **options)[0]


class CollectionTests(unittest.TestCase):
    """Labelled collections. The first run on each set is recorded in evidence/S05.md."""

    def check(self, name: str, allowed: tuple[str, ...] = ()) -> None:
        wrong, labels, _ = differences(name)
        self.assertGreater(labels, 20)
        self.assertEqual([x for x in wrong if not x.startswith(allowed or "\0")], [])
        self.assertEqual(len(wrong), len(allowed), wrong)

    def test_development_set(self):
        self.check("comparison.toml")

    def test_second_set(self):
        self.check("comparison-check.toml")

    def test_unseen_set_keeps_its_known_difference(self):
        self.check("comparison-unseen.toml", ("All data is encrypted in transit.: expected agrees, got similar",))


class RelationTests(unittest.TestCase):
    def kind(self, governing: str, other: str, score: float = 0.9, left: str = "en", right: str = "en") -> tuple[str, list[str]]:
        found = relate(one(governing, tag=left), one(other, source="help", tag=right), score)
        return found.kind, sorted({d.aspect for d in found.differences})

    def test_values(self):
        for governing, other, expected in (
                ("Exports are kept for 30 days.", "Exports are kept for 30 days.", ("same", [])),
                ("Exports are kept for 30 days.", "Exports are kept for 14 days.", ("conflict", ["value"])),
                ("Each key can send 100 requests per minute.", "Each key can send 100 requests per hour.", ("conflict", ["rate"])),
                ("The plan costs $5 per month.", "The plan costs $5 per year.", ("conflict", ["rate"])),
                ("The plan costs $5 per month.", "The plan costs $60 a year.", ("agrees", [])),
                ("The plan costs $5 per month.", "The plan costs $50 per year.", ("unclear", ["rate"])),
                ("The plan costs $5 monthly or $50 yearly.", "The plan costs $50 per year or $5 per month.", ("agrees", [])),
                ("Each user gets 10 GB per project.", "Each user gets 10 GB per month.", ("agrees", [])),
                ("Exports are kept for 2 weeks.", "Exports are kept for 14 days.", ("agrees", [])),
                ("The limit is 1 GB.", "The limit is 1000 MB.", ("agrees", [])),
                ("The limit is 1 GB.", "The limit is 1024 MB.", ("conflict", ["value"])),
                ("The plan costs $29 per month.", "The plan costs €29 per month.", ("conflict", ["currency"])),
                ("Uploads can be at most 100 MB.", "Uploads can be at least 100 MB.", ("conflict", ["value"])),
                ("Exports are kept for 30 days.", "Exports are kept forever.", ("conflict", ["value"])),
                ("Exports are kept indefinitely.", "Exports are kept forever.", ("agrees", [])),
                ("The Pro plan includes 5 projects.", "The Pro plan includes unlimited projects.", ("conflict", ["value"])),
                ("Exports are kept for 30 days.", "تُحفظ عمليات التصدير إلى أجل غير مسمى.", ("conflict", ["value"])),
                ("Exports are kept for 30 days.", "تُحفظ عمليات التصدير لمدة 30 يومًا.", ("agrees", [])),
                ("Exports are kept for 30 days.", "تُحفظ عمليات التصدير لمدة 14 يومًا.", ("conflict", ["value"]))):
            with self.subTest(governing=governing, other=other):
                self.assertEqual(self.kind(governing, other, right="ar" if "ت" in other else "en"), expected)

    def test_a_month_and_thirty_days_are_not_equal_and_not_wrong(self):
        self.assertEqual(self.kind("Exports are kept for 1 month.", "Exports are kept for 30 days.")[0], "unclear")

    def test_times_of_day(self):
        for governing, other, expected in (
                ("Orders placed before 2 pm ship on the same day.", "Orders placed before 14:00 ship on the same day.", ("agrees", [])),
                ("Orders placed before 2 pm ship on the same day.", "Orders placed before 4 pm ship on the same day.", ("conflict", ["value"])),
                ("Orders placed before 2 pm ship on the same day.", "Orders placed after 2 pm ship on the same day.", ("conflict", ["value"])),
                ("Orders placed before 2 pm ship on the same day.", "Orders placed before 2:00 ship on the same day.", ("agrees", [])),
                ("The gate opens at 9 am.", "The gate opens at 9 pm.", ("conflict", ["value"])),
                ("The gate opens at 9 am.", "تفتح البوابة في الساعة التاسعة صباحًا.", ("agrees", [])),
                ("The old key works until 1 July 2027.", "The old key works from 1 July 2027.", ("conflict", ["date"])),
                ("The old key works until 1 July 2027.", "The old key works until 1 July 2028.", ("conflict", ["date"])),
                ("The old key works until 1 July 2027.", "The old key works before 1 July 2027.", ("agrees", [])),
                ("From 1 July 2027 exports are kept for 30 days.", "From 1 August 2027 exports are kept for 30 days.", ("conflict", ["date"])),
                ("From 1 July 2027 exports are kept for 30 days.", "Until 1 July 2027 exports are kept for 30 days.", ("agrees", [])),
                ("From 1 July 2027 exports are kept for 30 days.", "Exports are kept for 30 days.", ("agrees", [])),
                ("The key works after 14 days.", "The key works before 14 days.", ("conflict", ["value"]))):
            with self.subTest(governing=governing, other=other):
                self.assertEqual(self.kind(governing, other, right="ar" if "ت" in other else "en"), expected)

    def test_a_rhythm_measures_the_same_in_every_wording(self):
        self.assertEqual(one("We send a report every seven days.").measures, one("We send a report weekly.").measures)
        self.assertEqual(one("We keep the report for seven days.").measures, ("time",))
        self.assertEqual(one("The gate opens at 9 am.").measures, one("The gate opens at 17:00.").measures)
        self.assertNotEqual(one("The gate opens at 9 am.").measures, ())

    def test_denial_and_its_double(self):
        self.assertEqual(self.kind("Guests can invite others.", "Guests cannot invite others.")[0], "conflict")
        self.assertIn(self.kind("Refunds are not included.", "Refunds are excluded.")[0], ("agrees", "similar"))

    def test_a_weak_match_never_claims_a_conflict(self):
        for score in (0.43, 0.5, SURE - 0.01):
            self.assertEqual(self.kind("Exports are kept for 30 days.", "Exports are kept for 14 days.", score)[0], "unclear")

    def test_conditions_and_strength(self):
        self.assertEqual(self.kind("Refunds are paid within 14 days if the item is unused.", "Refunds are paid within 14 days."), ("qualifier", ["condition"]))
        self.assertEqual(self.kind("Passwords must have 12 characters.", "Passwords should have 12 characters."), ("qualifier", ["strength"]))


    def test_a_governing_statement_for_some_plans_only(self):
        """The project declares none of these plans, so only the words can tell."""
        every, arabic = "Admins can export reports for 30 days.", "يمكن للمسؤولين تصدير التقارير لمدة 30 يومًا."
        for governing, other, left, right in (
                ("Admins can export reports for 30 days on paid plans.", every, "en", "en"),
                ("On paid plans, admins can export reports for 30 days.", every, "en", "en"),
                ("Admins on the Pro plan can export reports for 30 days.", "Admins on the Free and Pro plans can export reports for 30 days.", "en", "en"),
                ("Admins on the Business plan can export reports for 30 days.", "Admins on the Enterprise plan can export reports for 30 days.", "en", "en"),
                ("Annual subscriptions can be refunded within 30 days.", "Subscriptions can be refunded within 30 days.", "en", "en"),
                ("Admins can export reports for 30 days on paid plans.", arabic, "en", "ar"),
                ("يمكن للمسؤولين في باقة الأعمال تصدير التقارير لمدة 30 يومًا.", arabic, "ar", "ar"),
                ("يمكن للمسؤولين تصدير التقارير لمدة 30 يومًا في الخطط المدفوعة.", "يمكن للمسؤولين تصدير التقارير لمدة 30 يومًا في الخطط المدفوعة والمجانية.", "ar", "ar")):
            with self.subTest(governing, other=other):
                self.assertEqual(self.kind(governing, other, left=left, right=right), ("qualifier", ["plan"]))

    def test_plans_that_make_no_difference(self):
        for governing, other, left, right in (
                ("Admins can export reports for 30 days.", "Admins on the Business plan can export reports for 30 days.", "en", "en"),  # The page says less, and that is right.
                ("Admins on the Free and Pro plans can export reports for 30 days.", "Admins on the Pro plan can export reports for 30 days.", "en", "en"),
                ("On the Pro plan, admins can export reports for 30 days.", "Admins with a Pro plan can export reports for 30 days.", "en", "en"),
                ("The plan includes 5 projects.", "You get 5 projects.", "en", "en"),
                ("Every plan includes 5 projects.", "You get 5 projects.", "en", "en"),
                ("We plan to keep exports for 30 days.", "Exports are kept for 30 days.", "en", "en"),
                ("If you change plans, exports are kept for 30 days.", "Exports are kept for 30 days if you change to another plan.", "en", "en"),
                ("Admins can export reports for 30 days on paid plans.", "يمكن للمسؤولين تصدير التقارير لمدة 30 يومًا في الخطط المدفوعة.", "en", "ar"),
                ("تتيح الباقة تنزيل التقارير لمدة 30 يومًا.", "يمكنك تصدير التقارير لمدة 30 يومًا.", "ar", "ar")):  # What follows is no name of the plan.
            with self.subTest(governing, other=other):
                self.assertEqual(self.kind(governing, other, left=left, right=right), ("agrees", []))

    def test_a_plan_in_the_heading_or_the_scope_of_the_page(self):
        policy = one("Admins on the Business plan can export reports for 30 days.")
        page_ = one("Admins can export reports for 30 days.", source="help")
        for known in (replace(page_, context=("Business plan",)), replace(page_, scope=Scope(dims={"plan": ("business",)}))):
            self.assertEqual(relate(policy, known, 0.9).kind, "agrees")
        for unknown in (replace(page_, context=("Exports",)), replace(page_, scope=Scope(dims={"plan": ("free",)}))):
            self.assertEqual(relate(policy, unknown, 0.9).kind, "qualifier")
        self.assertEqual(relate(replace(policy, scope=Scope(dims={"plan": ("business",)})), page_, 0.9).kind, "agrees")  # The project declares it, so the scopes are compared.
        self.assertEqual(relate(replace(policy, scope=Scope(dims={"plan": ("*",)})), page_, 0.9).kind, "qualifier")

    def test_a_governing_statement_for_a_version(self):
        for governing, other, tag, shown in (("Admins can export reports for 30 days in version 3.", "Admins can export reports for 30 days.", "en", "version 3"),
                                             ("يمكن للمسؤولين تصدير التقارير لمدة 30 يومًا في الإصدار 3.", "يمكن للمسؤولين تصدير التقارير لمدة 30 يومًا.", "ar", "الإصدار 3")):
            policy, page_ = one(governing, tag=tag), one(other, source="help", tag=tag)
            found = relate(policy, page_, 0.9)
            self.assertEqual((found.kind, [(d.aspect, d.governing, d.other) for d in found.differences]), ("qualifier", [("version", shown, "")]))
            for value, kind in (("3", "agrees"), ("3.2", "agrees"), ("4", "qualifier"), ("*", "qualifier")):
                self.assertEqual(relate(policy, replace(page_, scope=Scope(dims={"version": (value,)})), 0.9).kind, kind, value)
            for value, kind in (("3", "agrees"), ("*", "qualifier")):  # Any version is what a source says about itself, and the sentence says more.
                self.assertEqual(relate(replace(policy, scope=Scope(dims={"version": (value,)})), page_, 0.9).kind, kind, value)
            self.assertEqual(relate(page_, policy, 0.9).kind, "agrees")
        self.assertEqual(self.kind("Admins can export reports for 30 days in version 3.", "In version 3, admins can export reports for 30 days."), ("agrees", []))


class ScopeTests(unittest.TestCase):
    def relations(self, governing: list[Passage], others: list[Passage], moment: str = NOW) -> list[tuple[str, str | None, str | None]]:
        return [(x.kind, x.governing.id if x.governing else None, x.other.id if x.other else None) for x in match(governing, others, moment).relations]

    def test_another_plan_is_never_compared(self):
        governing = [one("Exports are kept for 30 days.", scope=Scope(dims={"plan": ("pro",)}))]
        basic = [one("Exports are kept for 14 days.", source="help", scope=Scope(dims={"plan": ("basic",)}))]
        result = match(governing, basic, NOW)
        self.assertEqual((result.relations, [p.id for p in result.unmatched]), ([], ["help/page.md#0"]))
        self.assertEqual(result.skipped["only statements for another scope match"], 1)
        self.assertEqual(self.relations(governing, [replace(basic[0], scope=governing[0].scope)])[0][0], "conflict")  # the control

    def test_time(self):
        old = one("Exports are kept for 30 days.", path="v1.md", scope=Scope(effective_to="2027-09-01T00:00:00Z"))
        new = one("Exports are kept for 14 days.", path="v2.md", scope=Scope(effective_from="2027-09-01T00:00:00Z"))
        other = one("Exports are kept for 30 days.", source="help")
        found = match([old, new], [other], NOW).relations[0]
        self.assertEqual((found.kind, found.governing.path, found.also.path, found.since), ("upcoming", "v2.md", "v1.md", "2027-09-01T00:00:00Z"))
        self.assertEqual(match([old, new], [other], "2027-08-31T23:59:59Z").relations[0].kind, "upcoming")
        after = match([old, new], [other], "2027-09-01T00:00:00Z").relations[0]
        self.assertEqual((after.kind, after.governing.path), ("outdated", "v2.md"))
        early = one("Exports are kept for 14 days.", source="help")
        self.assertEqual(match([old, new], [early], NOW).relations[0].kind, "conflict")  # The page is ahead of the policy.

    def test_drafts_and_archives_are_named_and_not_used(self):
        governing = [one("Exports are kept for 30 days.", state="draft")]
        result = match(governing, [one("Exports are kept for 14 days.", source="help")], NOW)
        self.assertEqual((result.relations, result.skipped["the governing page is a draft"]), ([], 1))
        result = match([replace(governing[0], state="current")], [one("Exports are kept for 14 days.", source="help", state="archived")], NOW)
        self.assertEqual((result.relations, result.skipped["the page is an archive"]), ([], 1))

    def test_plans_that_differ_make_a_page_without_a_plan_unclear(self):
        governing = [one("Exports are kept for 30 days.", path="a.md", scope=Scope(dims={"plan": ("pro",)})),
                     one("Exports are kept for 14 days.", path="b.md", scope=Scope(dims={"plan": ("basic",)}))]
        found = match(governing, [one("Exports are kept for 30 days.", source="help")], NOW).relations
        self.assertEqual([x.kind for x in found if x.other], ["unclear"])


class ProcedureTests(unittest.TestCase):
    POLICY = "# Reset a key\n\n1. Open the settings page.\n2. Select the old key.\n3. Confirm with your password.\n4. Save the new key.\n"

    def steps(self, text: str) -> list[tuple[str, str]]:
        found = match(page(self.POLICY), page("# Reset a key\n\n" + text, source="help"), NOW).relations
        return [(x.kind, (x.other or x.governing).said) for x in found if x.kind in ("missing", "extra", "order")]

    def test_missing_extra_and_swapped_steps(self):
        same = "1. Open the settings page.\n2. Select the old key.\n3. Confirm with your password.\n4. Save the new key.\n"
        self.assertEqual(self.steps(same), [])
        self.assertEqual(self.steps("1. Open the settings page.\n2. Select the old key.\n3. Save the new key.\n"), [("missing", "Confirm with your password.")])
        self.assertEqual(self.steps(same.replace("4. Save", "4. Restart every device.\n5. Save")), [("extra", "Restart every device.")])
        self.assertEqual(self.steps("1. Open the settings page.\n2. Confirm with your password.\n3. Select the old key.\n4. Save the new key.\n"),
                         [("order", "Select the old key.")])


class PeerTests(unittest.TestCase):
    def test_two_governing_pages_that_disagree(self):
        first, second = one("Exports are kept for 30 days.", path="a.md"), one("Exports are kept for 14 days.", path="b.md")
        self.assertEqual([(x.governing.path, x.other.path) for x in peers([second, first], NOW)], [("a.md", "b.md")])
        self.assertEqual(peers([first, replace(second, scope=Scope(effective_from="2027-08-01T00:00:00Z"))], NOW), [])
        self.assertEqual(peers([replace(first, scope=Scope(dims={"plan": ("pro",)})), replace(second, scope=Scope(dims={"plan": ("basic",)}))], NOW), [])
        self.assertEqual(peers([first, replace(second, text="Exports are kept for 30 days.", said="Exports are kept for 30 days.")], NOW), [])

    def test_pages_that_give_another_rate(self):
        found = peers([*page("# Limits\n\nEach key can send up to 100 requests per minute.\n", path="a.md"), *page("# API\n\nEach key can send up to 100 requests per hour.\n", path="b.md")], NOW)
        self.assertEqual([(x.kind, [(d.aspect, d.governing, d.other) for d in x.differences]) for x in found], [("conflict", [("rate", "at most 100 requests per minute", "at most 100 requests per hour")])])

    def test_pages_that_name_another_time(self):
        for one_, other, expected in (
                ("Backups run every night.", "Backups run every hour.", ("rate", "every day", "every hour")), ("Backups run every night.", "Backups run daily.", None), ("The key is renewed weekly.", "The key is renewed every 7 days.", None),
                ("The office is closed on Fridays.", "The office is closed on Saturdays.", ("value", "Friday", "Saturday")), ("Files are kept for a year.", "Files are kept for a month.", ("value", "1 year", "1 month")),
                ("Files are kept for a year.", "Files are kept for 12 months.", None), ("The filter must be cleaned every month.", "The filter must be cleaned every 30 days.", None), ("Backups run daily, and logs are deleted weekly.", "Backups run daily.", None)):
            with self.subTest(one_, other=other):
                found = peers([*page(f"# Data\n\n{one_}\n", path="a.md"), *page(f"# Data\n\n{other}\n", path="b.md")], NOW)
                self.assertEqual([(x.kind, [(d.aspect, d.governing, d.other) for d in x.differences]) for x in found], [("conflict", [expected])] if expected else [])

    def test_repeated_sentences(self):
        texts = ["Exports are kept for 30 days.", "Exports are  kept for 30 days", "Exports are kept for 14 days.", "Read more."]
        found = duplicates([one(t, path=f"{n}.md") for n, t in enumerate([*texts, "Read more."])])
        self.assertEqual([[p.path for p in g] for g in found], [["0.md", "1.md"]])  # Two words are no sentence that needs one place.


class EditionTests(unittest.TestCase):
    def test_later_editions_end_earlier_ones(self):
        pages = [Page("v3.md", "RET-1", "2027-09-01T00:00:00Z"), Page("v1.md", "RET-1", "2026-01-01T00:00:00Z"), Page("v2.md", "RET-1", "2027-01-01T00:00:00Z"),
                 Page("other.md", "RET-2", "2027-02-01T00:00:00Z"), Page("next.md", "RET-1", "2028-01-01T00:00:00Z", draft=True)]
        self.assertEqual(endings(pages), {"v1.md": "2027-01-01T00:00:00Z", "v2.md": "2027-09-01T00:00:00Z"})

    def test_numbers_count_without_dates(self):
        self.assertEqual(endings([Page("b.md", "X", None, "1.10"), Page("a.md", "X", None, "1.9")]), {"a.md": ""})
        self.assertEqual(endings([Page("b.md", "X", None, "1"), Page("a.md", "X", None, "1")]), {})  # Nobody can say which is newer.

    def test_a_page_can_name_what_it_replaces(self):
        self.assertEqual(endings([Page("new.md", "B", "2027-01-01T00:00:00Z", supersedes="A"), Page("old.md", "A")]), {"old.md": "2027-01-01T00:00:00Z"})

    def test_a_version_is_an_edition_only_for_a_controlled_document(self):
        def info(head: str):
            return read_page(read(f"---\n{head}\n---\n\nExports are kept for 30 days.\n".encode(), "text/markdown", "p.md"), "en", Glossary(()), "sample").info
        self.assertEqual((info("document_id: RET-1\nversion: '2'").edition, dict(info("document_id: RET-1\nversion: '2'").scope.dims)), ("2", {}))
        plain = info("id: exports\nversion: '2'")  # A site generator gives every page an ID, and both versions of a product can be current.
        self.assertEqual((plain.document, dict(plain.scope.dims)), (None, {"version": ("2",)}))
        self.assertEqual(info("id: exports\nversion: '2'\neffective_date: 2027-01-01").document, "exports")


class DigestTests(unittest.TestCase):
    def test_an_answer_covers_meaning_and_wording(self):
        claim = r.Claim(id="claim:a", rev=1, project="sample", text="Exports are kept for 30 days.", language="en")
        same = r.pair_digest(claim, claim)
        self.assertEqual(same, r.pair_digest(replace(claim, id="claim:b", rev=4, context=("Exports",)), claim))
        for change in (dict(text="Exports are kept for 31 days."), dict(modality="must"), dict(scope=Scope(dims={"plan": ("pro",)}))):
            self.assertNotEqual(same, r.pair_digest(claim, replace(claim, **change)))


if __name__ == "__main__":
    unittest.main()
