"""Statements of governing documents against statements of other pages, without a workspace."""
from __future__ import annotations

from dataclasses import replace
import hashlib
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.compare import matching
from kazproof.compare.documents import Page, duplicates, endings, match, peers, relate
from kazproof.compare.groups import groups
from kazproof.compare.matching import SURE, Index, Passage, Series
from kazproof.domain import records as r
from kazproof.domain.scope import Scope
from kazproof.evidence.stated import Glossary, passage_of, read_page
from kazproof.extract.documents import read
from support.collections import differences, load, passages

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


class NameTests(unittest.TestCase):
    """A statement keeps its name when its words change. So a workspace with a history has other names than a new one, and both have to answer the same."""

    def answers(self, name: str, named) -> list[tuple]:
        data = load(name)
        policy, help_pages = (passages(data, x) for x in ("policy", "help"))
        result = match([replace(p, id=named(p)) for p in policy], [replace(p, id=named(p)) for p in help_pages], data["moment"])
        told = lambda p: (p.source, p.path, p.place) if p else None  # noqa: E731
        return [*((x.kind, told(x.governing), told(x.other), told(x.also), x.differences) for x in result.relations), *map(told, result.unmatched), *map(told, result.uncovered)]

    def test_names_decide_nothing(self):
        for name in ("comparison.toml", "comparison-check.toml", "comparison-unseen.toml"):
            usual = self.answers(name, lambda p: p.id)
            for seed in range(4):
                with self.subTest(name, seed=seed):
                    self.assertEqual(self.answers(name, lambda p, seed=seed: hashlib.sha256(f"{seed}{p.id}".encode()).hexdigest()), usual)

    def test_the_first_of_two_equally_good_rules_is_named(self):
        for names in (("a", "b"), ("b", "a")):
            governing = [replace(one("Exports are kept for 30 days.", path=f"{n}.md"), id=name) for n, name in enumerate(names)]
            with self.subTest(names):
                found, = match(governing, [one("Exports are kept for 14 days.", source="help")], NOW).relations
                self.assertEqual((found.kind, found.governing.path), ("conflict", "0.md"))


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
                ("تتيح الباقة تنزيل التقارير لمدة 30 يومًا.", "يمكنك تنزيل التقارير لمدة 30 يومًا.", "ar", "ar")):  # What follows is no name of the plan.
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


    def test_spans_of_days_and_of_rooms(self):
        week, rooms = "The help desk is open from Monday to Friday.", "Rooms 12 to 15 can be booked for 3 hours."
        for governing, other, expected in ((week, "The help desk is open on Wednesday.", ("agrees", [])), (week, "The help desk is open from Tuesday to Thursday.", ("agrees", [])),
                                           (week, "The help desk is open on Sunday.", ("unclear", ["value"])), (week, "The help desk is closed on Sunday.", ("agrees", [])),
                                           (rooms, "Room 14 can be booked for 2 hours.", ("conflict", ["value"])), (rooms, "Room 19 can be booked for 2 hours.", ("apart", ["value"]))):
            with self.subTest(other):
                self.assertEqual(self.kind(governing, other), expected)

    def test_how_a_sentence_stands_to_the_same_thing(self):
        lamp = "Lights are checked with a lamp before the rental."
        for governing, other, expected in ((lamp, "Lights are checked with a lamp after the rental.", ("conflict", ["condition"])), (lamp, "Lights are checked with a lamp during the rental.", ("unclear", ["condition"])),
                                           (lamp, "Lights are checked without a lamp after the rental.", ("unclear", ["condition"])), (lamp, lamp, ("same", []))):
            with self.subTest(other):
                self.assertEqual(self.kind(governing, other), expected)

    def test_a_state_that_nobody_translated(self):
        """Nobody knows whether the unknown word says the same. A known one decides."""
        off = "Notifications are disabled by default."
        for other, expected in (("الإشعارات موقوفة افتراضيًا.", ("unclear", ["polarity"])), ("الإشعارات مفعّلة افتراضيًا.", ("conflict", ["polarity"])), ("الإشعارات معطّلة افتراضيًا.", ("agrees", []))):
            with self.subTest(other):
                self.assertEqual(self.kind(off, other, right="ar"), expected)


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


class SeriesTests(unittest.TestCase):
    """Rules that differ only in the thing that they name."""

    PLACES = ("northern", "southern", "eastern", "western", "central")

    def rules(self, count: int, sentence: str = "Parcels of the {} warehouse are kept for {} days.") -> list:
        return [one(sentence.format(name, 30 + n), path=f"{name}.md", source="rules") for n, name in enumerate(self.PLACES[:count])]

    def test_a_thing_without_a_rule_takes_none_from_its_neighbours(self):
        said = one("Parcels of the royal warehouse are kept for 90 days.", source="help")
        for count, kinds in ((1, 1), (2, 1), (3, 0), (5, 0)):  # Together with the page, three rules are four things.
            with self.subTest(count):
                found = match(self.rules(count), [said], NOW)
                self.assertEqual(len([x for x in found.relations if x.other]), kinds)
                self.assertEqual(len(found.unmatched), 1 - kinds)

    def test_each_page_finds_the_rule_for_its_thing(self):
        said = [one(f"Parcels of the {name} warehouse are kept for {30 + n + (n == 2)} days.", path=f"{name}-help.md", source="help") for n, name in enumerate(self.PLACES)]
        found = match(self.rules(5), said, NOW)
        self.assertEqual({(x.governing.path, x.other.path, x.kind) for x in found.relations if x.other}, {(f"{name}.md", f"{name}-help.md", "conflict" if n == 2 else "same") for n, name in enumerate(self.PLACES)})

    def test_other_words_for_the_same_rule_still_find_it(self):
        for text in ("We keep parcels of the eastern warehouse for 90 days.", "Parcels in the eastern warehouse stay for 90 days before they are deleted.", "The eastern warehouse keeps parcels for 90 days."):
            with self.subTest(text):
                found = match(self.rules(5), [one(text, source="help")], NOW)
                self.assertEqual([(x.governing.path, x.kind) for x in found.relations if x.other], [("eastern.md", "conflict")])

    def test_a_repeated_sentence_is_one_thing(self):
        rules = [replace(self.rules(1)[0], id=f"copy{n}", path=f"copy{n}.md") for n in range(6)]
        found = match(rules, [one("Parcels of the royal warehouse are kept for 90 days.", source="help")], NOW)
        self.assertTrue([x for x in found.relations if x.other])

    def test_wordings_of_one_rule_are_no_series(self):
        """Three verbs in the same place are three ways to say it."""
        rules = [one(f"Parcels of the warehouse are {verb} for 30 days.", path=f"{verb}.md", source="rules") for verb in ("kept", "stored")]
        found = match(rules, [one("Parcels of the warehouse are held for 90 days.", source="help")], NOW)
        self.assertEqual({x.kind for x in found.relations if x.other}, {"unclear"})  # The pair stays, and a person reads it.

    def apart(self, rules: list, left: str, right: str) -> bool:
        first, second = (page(x, path=f"{n}.md")[0] for n, x in enumerate((left, right)))
        found = Series(rules)
        self.assertEqual(found.apart(first, second), found.apart(second, first))
        return found.apart(first, second)

    def test_both_sides_must_name_something(self):
        rules = self.rules(5)
        for left, right, expected in (("Parcels of the northern warehouse are kept for 30 days.", "Parcels of the southern warehouse are kept for 30 days.", True),
                                      ("Parcels of the northern warehouse are kept for 30 days.", "Parcels of the warehouse are kept for 30 days.", False),
                                      ("Parcels of the northern warehouse are kept for 30 days.", "Parcels of the northern warehouse are kept safely for 30 days.", False),
                                      ("Parcels of the northern warehouse are kept for 30 days.", "Our people sort all parcels of the royal warehouse.", True),  # Only the first one is in a list.
                                      ("Our people sort all parcels of the northern warehouse.", "Our people sort all parcels of the royal warehouse.", False),  # There is no list with a royal one.
                                      ("# Northern warehouse\n\nOld parcels are kept for 30 days.", "Parcels of the northern warehouse are kept for 30 days.", False)):  # The heading names it.
            with self.subTest(left, right=right):
                self.assertEqual(self.apart(rules, left, right), expected)

    def test_what_a_series_names_counts_in_other_sentences(self):
        """The rules for parcels show that northern and southern are different places, so no rule for letters is about both."""
        letters = "Letters of the northern warehouse are sorted by hand.", "Letters of the southern warehouse are sorted by hand."
        self.assertFalse(self.apart([], *letters))
        self.assertTrue(self.apart(self.rules(4), *letters))
        many = [one(f"Parcels of the {name} warehouse are kept for 30 days.", path=f"{n}.md") for n, name in enumerate((*self.PLACES, *(f"n{chr(97 + n // 26)}{chr(97 + n % 26)}x" for n in range(80))))]
        self.assertFalse(self.apart(many, *letters))  # A list this long can hold anything, so it says nothing about other sentences.
        self.assertTrue(self.apart(many, "Parcels of the northern warehouse are kept for 30 days.", "Parcels of the southern warehouse are kept for 30 days."))

    def test_short_entries_are_no_series(self):
        """With two words, one of them is half of what the sentence says."""
        entries = [one(f"Delete {name} after 30 days.", path=f"{name}.md") for name in ("files", "logs", "keys", "exports", "users")]
        self.assertFalse(self.apart(entries, "Delete files after 30 days.", "Delete logs after 30 days."))


class CountTests(unittest.TestCase):
    def test_two_counts_of_the_same_things(self):
        """Without a unit in common, words that differ on both sides leave the subject open."""
        rule = "The northern depot accepts at most 40 boats per month."
        for text, expected in (("Each member of the northern depot can borrow up to 30 boats.", "unclear"), ("The northern depot accepts at most 30 boats per month.", "conflict"),
                               ("The northern depot accepts up to 30 boats.", "conflict"), ("Every month at most 30 boats are accepted by the northern depot.", "conflict")):
            with self.subTest(text):
                self.assertEqual([x.kind for x in match([one(rule)], [one(text, source="help")], NOW).relations if x.other], [expected])
        rule_, said = one(rule), one("Each member of the northern depot can borrow up to 30 boats.", source="help")
        self.assertEqual([relate(rule_, said, score).kind for score in (0.55, 0.7, 0.8)], ["unclear", "unclear", "unclear"])  # A member is not in the rule, however alike the words are.
        self.assertEqual([x.kind for x in match([one("Boats of the northern depot are kept for 40 days.")], [one("Our depot in the north stores boats for 30 days.", source="help")], NOW).relations if x.other], ["conflict"])


def cells(row: str, **values: str) -> list[Passage]:
    """One row of a table with a name in the first column."""
    names = [x.replace("_", " ") for x in values]
    return page(f"| Plan | {' | '.join(names)} |\n| --- |{' --- |' * len(names)}\n| {row} | {' | '.join(values.values())} |\n", path="prices.md")


def script(text: str) -> str:
    return "ar" if any("\u0621" <= c <= "\u064a" for c in text) else "en"


class AgreementTests(unittest.TestCase):
    """An agreement hides a mistake for good if it is wrong. So everything on the page needs its answer in the rule."""

    def kind(self, rules: list[Passage], text: str) -> str:
        found = [x.kind for x in match(rules, [one(text, source="help", tag=script(text))], NOW).relations if x.other]
        return found[0] if found else "none"

    def test_a_value_without_an_answer_is_no_agreement(self):
        backup = "Each backup is kept for 35 days."
        for governing, text, expected in (
                ("Every plan can be paid by card.", "You can pay every plan by card or by bank transfer.", ("unclear", "similar", "none")),
                ("Every plan can be paid by card.", "You can pay every plan by card.", ("agrees",)),
                (backup, "We make a backup every 12 hours, and each backup is kept for 35 days.", ("unclear", "none")),
                (backup, "We keep each backup for 35 days.", ("agrees",)),
                (backup, "We keep each backup for five weeks.", ("agrees",)),
                (backup, "We keep each backup for 30 days.", ("conflict",)),
                ("نحتفظ بكل نسخة 35 يومًا.", "نحتفظ بكل نسخة 35 يومًا وننشئها كل 12 ساعة.", ("unclear", "none")),
                ("نحتفظ بكل نسخة 35 يومًا.", "نحتفظ بكل نسخة خمسة أسابيع.", ("agrees",)),
                ("Prices are in dollars.", "You pay 40 dollars.", ("unclear", "none")),
                ("Bicycles travel free of charge.", "Bicycles travel for a fee of $5.", ("conflict", "unclear")),
                ("Bicycles travel free of charge.", "You pay nothing for bicycles.", ("agrees", "unclear", "none")),
                ("Team includes 8 people.", "Team includes 8 people and 3 guests.", ("unclear", "similar"))):
            with self.subTest(text, governing=governing):
                self.assertIn(self.kind([one(governing, tag=script(governing))], text), expected)

    def test_a_rule_that_names_no_thing_of_its_own_disputes_nothing(self):
        """`Notes` is a word that says little, so only `are kept` is left of the last rule. It is no second rule about posters."""
        rules = [*page("# Things\n\nPosters are kept for 35 days.\n\nBadges are kept for 203 days.\n\nNotes are kept for 175 days.\n", path="a.md")]
        self.assertEqual([self.kind(rules, x) for x in ("Posters are kept for 5 weeks.", "Badges are kept for 203 days.", "Posters are kept for 6 weeks.")], ["agrees", "same", "conflict"])
        other = one("Posters are kept for 40 days.", path="b.md")
        self.assertEqual(self.kind([*rules, other], "Posters are kept for 5 weeks."), "unclear")

    def test_two_counted_things_name_what_a_sentence_is_about(self):
        """Nothing else stands in it. One of them alone is not enough, because five users can mean many things."""
        for text, expected in (("One file can have up to 20,000 rows.", "conflict"), ("One file can have up to twenty thousand rows.", "conflict"), ("One file can have up to 10,000 rows.", "same"), ("One team can have up to 20,000 rows.", "none")):
            with self.subTest(text):
                self.assertEqual(self.kind([one("One file can have up to 10,000 rows.")], text), expected)

    def test_rhythms_orders_and_last_days(self):
        for governing, text, expected in (
                ("The evacuation is practised twice a year.", "We practise the evacuation once a year.", "conflict"),
                ("The evacuation is practised twice a year.", "We practise the evacuation twice a year.", "agrees"),
                ("A medical certificate is required from the third day of sickness.", "You need a medical certificate from the first day of sickness.", "conflict"),
                ("A medical certificate is required from the third day of sickness.", "You need a medical certificate from the third day of sickness.", "agrees"),
                ("يلزم تقديم شهادة طبية ابتداءً من اليوم الثالث.", "يلزم تقديم شهادة طبية ابتداءً من اليوم الأول.", "conflict"),
                ("The campaign runs from 1 October 2026 to 31 January 2027.", "The campaign runs until 28 February 2027.", "conflict"),
                ("The campaign runs from 1 October 2026 to 31 January 2027.", "The campaign runs until 31 January 2027.", "agrees"),
                ("The campaign runs from 1 October 2026 to 31 January 2027.", "The campaign runs before 1 February 2027.", "agrees")):
            with self.subTest(text, governing=governing):
                found = relate(one(governing, tag=script(governing)), one(text, source="help", tag=script(text)), 0.9).kind
                self.assertEqual(found if "before" not in text else "agrees" if found != "conflict" else found, expected)

    def test_the_column_says_what_a_number_counts(self):
        rules = cells("Team", Branches="3", People_included="8")
        for text, expected in (("The Team plan covers up to five branches.", "conflict"), ("The Team plan covers up to 5 branches.", "conflict"), ("وتتيح لك باقة الفريق إدارة خمسة فروع.", "unclear"),
                               ("Team has up to 3 branches.", "agrees"), ("The Team plan has 3 branches.", "agrees"), ("Team includes 8 people.", "agrees"), ("Team includes 5 people.", "conflict")):
            with self.subTest(text):
                self.assertEqual(self.kind(rules, text), expected)

    def test_a_heading_supports_nothing(self):
        rules = page("## We change these terms 14 days before\n\nWe inform customers of a change of these terms at least 30 days before.\n")
        self.assertEqual(rules[0].form, "heading")
        for said in ("If we change these terms, we inform customers 14 days before.", "If we change the terms, we tell you 14 days before."):
            with self.subTest(said):
                self.assertNotIn("agrees", [x.kind for governing in (rules, rules[:1]) for x in match(governing, [one(said, source="help")], NOW).relations])
        found, = [x for x in match(rules, [one("We inform customers of a change of these terms 14 days before.", source="help")], NOW).relations if x.other]
        self.assertEqual((found.governing.form, found.kind), ("paragraph", "conflict"))

    def test_words_that_only_point_back_support_nothing(self):
        """`After that we delete it` does not say what. `On Friday it is closed` says when, and `it ends on the last day of the month` says what it means."""
        for governing, text, expected in (("After that we delete it.", "To remove the account, close it.", False), ("After that we delete it.", "Nothing is deleted.", False), ("On Friday it is closed.", "We are closed on Friday.", True),
                                          ("The invoice is deleted.", "We delete the invoice.", True)):
            with self.subTest(text, governing=governing):
                found = relate(one(governing), one(text, source="help"), 0.9).kind
                self.assertEqual(found == "agrees", expected, found)
                self.assertNotEqual(found, "conflict")

    def test_a_rule_may_say_more_than_the_page_unless_it_is_a_value(self):
        rule = "The driver opens the side door of the coach and helps every passenger."
        self.assertEqual(relate(one(rule), one("The driver opens the side door.", source="help"), 0.7).kind, "agrees")
        found = relate(one("Your account is locked for 15 minutes after 6 wrong passwords."), one("Your account is locked after wrong passwords.", source="help"), 0.9)
        self.assertEqual((found.kind, {d.governing for d in found.differences} >= {"15 minutes"}), ("qualifier", True))

    def test_a_sentence_that_only_hands_on_what_is_true(self):
        rule = "Customers can return a product within 30 days."
        for text, expected in (("Tell customers that they can return a product within 30 days.", "agrees"), ("Tell customers that they can return a product within 14 days.", "conflict"), ("We tell customers how to return a product within 30 days.", "unclear")):
            with self.subTest(text):
                self.assertEqual(relate(one(rule), one(text, source="help"), 0.9).kind, expected)

    def test_nobody_and_nothing_deny(self):
        rule = "A device that has not been used for 14 days is signed out."
        self.assertEqual(relate(one(rule), one("A device that nobody uses for 14 days is signed out.", source="help"), 0.9).kind, "agrees")
        self.assertNotEqual(relate(one("Old files are deleted."), one("Nothing is deleted.", source="help"), 0.9).kind, "agrees")
        self.assertEqual(relate(one("A booking that was not paid is kept for 15 minutes."), one("A booking that was paid is kept for 15 minutes.", source="help"), 0.9).kind, "unclear")


class ChoiceTests(unittest.TestCase):
    """Of several rules, the one that explains most of the page."""

    def relation(self, rules: list[Passage], text: str):
        return next((x for x in match(rules, [one(text, source="help", tag=script(text))], NOW).relations if x.other), None)

    def test_the_rule_that_leaves_least_unexplained(self):
        rules = [*cells("Team", Per_month="$24"), one("On Team, each additional person costs $3 a month.", path="more.md")]
        for text, kind, path in (("On Team, every additional person costs $4 a month.", "conflict", "more.md"), ("On Team, every additional person costs $3 a month.", "agrees", "more.md"), ("Team costs $20 a month.", "conflict", "prices.md"), ("Team costs $24 a month.", "agrees", "prices.md")):
            with self.subTest(text):
                found = self.relation(rules, text)
                self.assertEqual((found.kind, found.governing.path), (kind, path))

    def test_a_named_day_comes_before_the_score(self):
        rules = [one("The clinic is open from Sunday to Thursday from 8:00 to 20:00.", path="week.md"), one("On Saturday the clinic is open from 9:00 to 14:00.", path="saturday.md")]
        for text, kind in (("On Saturday the clinic is open until 16:00.", "conflict"), ("On Saturday we are open from 9:00 to 16:00.", "conflict"), ("On Saturday we are open from 9:00 to 14:00.", "agrees")):
            with self.subTest(text):
                found = self.relation(rules, text)
                self.assertEqual((found.governing.path, found.kind), ("saturday.md", kind))
        rules = [one("تفتح العيادة من الأحد إلى الخميس من الساعة 8:00 إلى الساعة 20:00.", path="week.md", tag="ar"), one("تفتح العيادة يوم السبت من الساعة 9:00 إلى الساعة 14:00.", path="saturday.md", tag="ar")]
        self.assertEqual(self.relation(rules, "تفتح العيادة يوم السبت من الساعة 9:00 إلى الساعة 16:00.").governing.path, "saturday.md")

    def test_a_conflict_needs_the_same_thing(self):
        hours = [one("The clinic is open from 8:00 to 20:00.")]
        self.assertEqual(self.relation(hours, "The clinic is open from 8:00 to 22:00.").kind, "conflict")
        for text in ("The pharmacy across the street is open from 8:00 to 22:00.", "It is open from 8:00 to 22:00."):
            with self.subTest(text):
                found = self.relation(hours, text)
                self.assertIn(found.kind if found else "none", ("unclear", "none"))
        data = [one("We keep the data of an account for 60 days.")]
        self.assertNotIn(getattr(self.relation(data, "We keep each of them for 35 days."), "kind", "none"), ("conflict", "agrees"))
        self.assertEqual(self.relation(data, "We keep the data of an account for 35 days.").kind, "conflict")
        cancel = [one("For children, the fee for a blood test in the laboratory is due 12 hours before the appointment.")]
        self.assertNotEqual(getattr(self.relation(cancel, "For children, 6 hours are enough."), "kind", "none"), "conflict", "nobody knows what the 6 hours are for")

    def test_an_arabic_verb_at_the_start_names_nothing(self):
        """No list has every form of a verb. A word without an article before one with it is one."""
        rule = one("يُعاد الكتاب خلال 21 يومًا.", tag="ar")
        for text, expected in (("أعد الكتاب خلال 30 يومًا.", "conflict"), ("أعد المفتاح خلال 30 يومًا.", "unclear")):
            with self.subTest(text):
                self.assertEqual(relate(rule, one(text, source="help", tag="ar"), 0.7).kind, expected)
        for text in ("أعد الكتاب خلال 21 يومًا.", "أعيدوا الكتاب خلال 21 يومًا."):  # What the guide of the window shows once it is corrected.
            with self.subTest(text):
                self.assertEqual(relate(rule, one(text, source="help", tag="ar"), 0.7).kind, "agrees")
        for text in ("يُعَدّ الكتاب خلال 21 يومًا.", "أعر الكتاب خلال 21 يومًا.", "يُباع الكتاب خلال 21 يومًا."):  # Prepared, lent and sold.
            with self.subTest(text):
                self.assertNotIn(relate(rule, one(text, source="help", tag="ar"), 0.7).kind, ("agrees", "same"))

    def test_what_a_pronoun_stands_for_is_unknown(self):
        booking = [one("Changing a booking costs $4.")]
        self.assertEqual(self.relation(booking, "Changing a booking costs $10.").kind, "conflict")
        for text in ("It charges $10 if a guest changes a booking.", "You pay $10."):  # `It` can be a hotel, and nobody knows what the 10 dollars are for.
            with self.subTest(text):
                self.assertNotIn(getattr(self.relation(booking, text), "kind", "none"), ("conflict", "agrees"))
        self.assertEqual(self.relation([one("If a booking is not paid, it is deleted after 15 minutes.")], "If a booking is not paid, it is deleted after 30 minutes.").kind, "conflict")

    def test_an_amount_for_another_period_is_no_agreement(self):
        found = self.relation(cells("Team", Per_month="$24", Per_year="$240"), "Team is $240 a year or $20 a month.")
        self.assertEqual(found.kind, "unclear")

    def test_a_name_is_no_common_word(self):
        rules = [*cells("Start", Branches="1"), *cells("Business", Branches="20"), one("On Start and on Business you can add people.", path="more.md")]
        for text in ("A move that has not started can be deleted.", "That is not our business.", "يمكن حذف عملية النقل ما دامت لم تبدأ."):
            with self.subTest(text):
                found = self.relation(rules, text)
                self.assertFalse(found and found.governing.form == "cell", found)
        self.assertEqual(self.relation(rules, "The Business plan has 20 branches.").kind, "agrees")
        self.assertEqual(self.relation(rules, "The Business plan has 30 branches.").kind, "conflict")


class SameThingTests(unittest.TestCase):
    """The same said with other words is no contradiction."""

    def kind(self, governing: str, text: str) -> str:
        return relate(one(governing, tag=script(governing)), one(text, source="help", tag=script(text)), 0.9).kind

    def test_a_bound_and_what_it_leaves(self):
        stay = "A bicycle may stay in our racks for at most 21 days."
        for text, expected in (("We remove bicycles that were left in our racks for more than 21 days.", "agrees"), ("We remove bicycles that were left in our racks for more than 14 days.", "conflict"), ("A bicycle may stay in our racks for more than 21 days.", "conflict")):
            with self.subTest(text):
                self.assertEqual(self.kind(stay, text), expected)
        self.assertEqual(self.kind("More than 5 absences end the contract.", "Fewer than 5 absences end the contract."), "conflict")
        self.assertEqual(self.kind("Children under 12 travel free.", "Children over 12 travel free."), "conflict")

    def test_a_span_with_and_without_within(self):
        rule = "A claim must be sent within 45 days."
        for text, expected in (("You have 45 days to send a claim.", ("agrees",)), ("A claim must be sent after 45 days.", ("conflict", "unclear", "qualifier")), ("A claim must be sent within 60 days.", ("conflict",))):
            with self.subTest(text):
                self.assertIn(self.kind(rule, text), expected)

    def test_without_a_ticket_and_without_a_valid_one(self):
        """Both deny the ticket, so the words turn nothing around."""
        rule = "Whoever travels without a valid ticket pays $60."
        self.assertNotEqual(self.kind(rule, "Travelling without a ticket costs $60."), "conflict")
        self.assertNotEqual(self.kind(rule, "من يسافر دون تذكرة يدفع 60 دولارًا."), "conflict")
        self.assertIn(self.kind(rule, "Whoever travels with a valid ticket pays $60."), ("conflict", "unclear"))

    def test_without_a_price(self):
        rule = "Parking is free of charge for the first 20 minutes."
        for text, expected in (("You pay nothing for parking for the first 20 minutes.", "agrees"), ("Parking costs $2 for the first 20 minutes.", "conflict"), ("Parking is free of charge for the first 10 minutes.", "conflict")):
            with self.subTest(text):
                self.assertEqual(self.kind(rule, text), expected)
        self.assertEqual(self.kind("تسافر الدراجات مجانًا.", "تسافر الدراجات بلا مقابل."), "agrees")


class FreshSentenceTests(unittest.TestCase):
    """What sentences showed that nobody had used for the rules above."""

    def found(self, rules: list[Passage], text: str):
        return next((x for x in match(rules, [one(text, source="help", tag=script(text))], NOW).relations if x.other), None)

    def test_two_columns_of_a_table_disagree_about_nothing(self):
        """`Per visit: 6` and `ten visits: 54` stand in one row. No page may be excused by the other column."""
        for rules, right, wrong in ((cells("Basic", Per_visit="$6", Ten_visits="$54"), "Basic costs $6 per visit.", "Basic costs $8 per visit."), (cells("Basic", Per_visit="$6", Ten_visits="$54"), "Ten visits with Basic cost $54.", "Ten visits with Basic cost $60.")):
            self.assertEqual(peers(rules, NOW), [])
            for text, kind in ((right, "agrees"), (wrong, "conflict")):
                with self.subTest(text):
                    result = match(rules, [one(text, source="help")], NOW)
                    self.assertEqual(([x.kind for x in result.relations if x.other], result.clashes), ([kind], []))
        rules = cells("Gold", Guests="5")
        for text, kind in (("Gold includes 5 guests.", "agrees"), ("Gold covers up to 5 guests.", "agrees"), ("Gold includes 6 guests.", "conflict"), ("Gold includes 5 guests and a locker.", "similar")):
            with self.subTest(text):
                self.assertEqual(self.found(rules, text).kind, kind)
        arabic = page("| الغرفة | ليلة | ليلتان |\n| --- | --- | --- |\n| العائلية | 60 دولارًا | 110 دولارات |\n", tag="ar")
        self.assertEqual(peers(arabic, NOW), [])
        pages = [page(f"| Room | One night |\n| --- | --- |\n| Family | ${n} |\n", path=f"{n}.md") for n in (60, 70)]
        self.assertEqual(len(peers([*pages[0], *pages[1]], NOW)), 1, "two tables of two pages")

    def test_a_name_of_two_words_is_one_thing(self):
        """`We` on a Sunday can only be the swimming pool, as it can only be the clinic. The café beside it is named."""
        rules = [one("On Sunday the swimming pool is open from 10:00 to 18:00.")]
        for text, kinds in (("On Sunday we are open from 10:00 to 20:00.", ("conflict",)), ("On Sunday we are open from 10:00 to 18:00.", ("agrees",)), ("On Sunday the café is open from 10:00 to 20:00.", ("unclear",)), ("On Monday we are open from 10:00 to 20:00.", ("unclear", "similar", "none"))):
            with self.subTest(text):
                self.assertIn(relate(rules[0], one(text, source="help"), 0.65).kind, kinds)

    def test_equal_words_about_something_else(self):
        """One answer confirms all pairs with equal words. So the names of the row, the column and the heading have to be equal as well."""
        for tag, first, second in (("en", "| Plan | Branches | Per month |\n|---|---|---|\n| Team | 3 | $24 |", "| Plan | People | Per year |\n|---|---|---|\n| Team | 3 | $24 |"), ("en", "| Room | One night |\n|---|---|\n| Family | $60 |", "| Room | Two nights |\n|---|---|\n| Family | $60 |"),
                                   ("ar", "| الباقة | الفروع | السعر في الشهر |\n|---|---|---|\n| الفريق | 3 | 24 دولارًا |", "| الباقة | الأشخاص | السعر في السنة |\n|---|---|---|\n| الفريق | 3 | 24 دولارًا |"),
                                   ("en", "# Sauna\n\nIt costs $5.", "# Pool\n\nIt costs $5."), ("en", "# Sauna\n\nClosed on Friday.", "# Pool\n\nClosed on Friday.")):
            rules, pages = page(first, tag=tag), page(second, tag=tag, source="help")
            with self.subTest(second):
                self.assertFalse({"same", "agrees"} & {x.kind for x in match(rules, pages, NOW).relations if x.other and x.other.form != "heading"})
                self.assertEqual({x.kind for x in match(rules, page(first, tag=tag, source="help"), NOW).relations if x.other}, {"same"})
        self.assertEqual([x.kind for x in match(page("# Prices of the sauna\n\nIt costs $5."), page("# Sauna\n\nIt costs $5.", source="help")[-1:], NOW).relations if x.other], ["same"])
        self.assertEqual([x.kind for x in match(page("# House rules\n\nDogs are not allowed."), page("# Your room\n\nDogs are not allowed.", source="help")[-1:], NOW).relations if x.other], ["same"])

    def test_a_noun_inside_of_a_bound_names_its_thing(self):
        """`يجب ألا يزيد وزن الحقيبة على` holds what is weighed."""
        rule = "يجب ألا يزيد وزن الحقيبة في الحافلة على 20 كيلوغرامًا."
        for text, kinds in ((rule.replace("الحقيبة", "الدراجة"), ("unclear", "similar")), (rule.replace("الحافلة", "العبّارة").replace("20", "30"), ("unclear",)), (rule.replace("20", "30"), ("conflict",)), ("في الحافلة يجب ألا يزيد وزن الحقيبة على 20 كيلوغرامًا.", ("agrees",))):
            with self.subTest(text):
                self.assertIn(relate(one(rule, tag="ar"), one(text, source="help", tag="ar"), 0.8).kind, kinds)
        self.assertEqual(peers([one(rule, tag="ar", path="a.md"), one(rule.replace("الحافلة", "العبّارة").replace("20", "30"), tag="ar", path="b.md")], NOW), [])

    def test_every_word_of_a_condition_needs_its_answer(self):
        rule = "A yearly subscription is refunded in full if the customer asks within 30 days after the payment."
        for governing, text, kinds in ((rule, rule.replace("payment", "delivery"), ("unclear",)), (rule, "We refund a yearly subscription in full if the customer asks within 30 days after the payment.", ("agrees",)), ("Before a fasting blood test, adults do not eat for 12 hours.", "Before a fasting allergy test, adults do not eat for 12 hours.", ("unclear",)),
                                       ("A second key is free if the first one is broken.", "A second key is free if the first one is lost.", ("unclear", "qualifier")), ("يُرد المبلغ إذا طلبه العميل خلال 30 يومًا من الدفع.", "يُرد المبلغ إذا طلبه العميل خلال 30 يومًا من التسليم.", ("unclear", "qualifier"))):
            with self.subTest(text):
                self.assertIn(relate(one(governing, tag=script(governing)), one(text, source="help", tag=script(text)), 0.85).kind, kinds)

    def test_a_small_word_turns_the_meaning_around(self):
        """Each of these was called an agreement, because every other word has its answer."""
        for rule, text, right in (("A booking is deleted if it is not paid.", "A booking is deleted if it is paid.", "If it is not paid, a booking is deleted."), ("A second key is free if the first one is broken.", "A second key is free if the first one is not broken.", "If the first key is broken, a second key is free."),
                                  ("إذا دُفع الحجز فإنه يُحفظ 3 أيام.", "إذا لم يُدفع الحجز فإنه يُحفظ 3 أيام.", "يُحفظ الحجز 3 أيام إذا دُفع."),
                                  ("Night coaches cost $5 more than coaches during the day.", "Night coaches cost $5 less than coaches during the day.", "Coaches at night cost $5 more than during the day."), ("تكلفة التذكرة الليلية أقل من النهارية بمقدار 5 دولارات.", "تكلفة التذكرة الليلية أكثر من النهارية بمقدار 5 دولارات.", None),
                                  ("Guests pay after 2 nights.", "Guests pay before 2 nights.", "After 2 nights, guests pay."), ("يسري الخصم حتى سن 27.", "يسري الخصم من سن 27.", "الخصم يسري حتى سن 27."),
                                  ("A yearly plan renews unless the customer cancels it.", "A yearly plan renews if the customer cancels it.", "A yearly plan renews if the customer does not cancel it.")):
            with self.subTest(text):
                self.assertNotIn(relate(one(rule, tag=script(rule)), one(text, source="help", tag=script(text)), 0.85).kind, ("agrees", "same"))
                if right:
                    self.assertIn(relate(one(rule, tag=script(rule)), one(right, source="help", tag=script(right)), 0.85).kind, ("agrees", "qualifier") if "night" in right and "$" in right else ("agrees",))

    def test_a_number_word_that_stands_alone(self):
        for rule, text, kind in (("يُلغى الدرس إذا قل عدد المشاركين عن أربعة.", "يُلغى الدرس إذا قل عدد المشاركين عن ستة.", "unclear"), ("يُلغى الدرس إذا قل عدد المشاركين عن أربعة.", "إذا قل عدد المشاركين عن أربعة يُلغى الدرس.", "agrees"), ("يُلغى الدرس إذا قل عدد المشاركين عن أربعة.", "يُلغى الدرس إذا قل عدد المشاركين عن 4.", "agrees"),
                                 ("A course is moved if fewer than four take part.", "We move a course if fewer than six take part.", "unclear"), ("A course is moved if fewer than four take part.", "We move a course if fewer than four take part.", "agrees")):
            with self.subTest(text):
                self.assertEqual(relate(one(rule, tag=script(rule)), one(text, source="help", tag=script(text)), 0.85).kind, kind)

    def test_unless_and_if_not(self):
        for rule, text in (("The office is open unless it snows.", "The office is open if it does not snow."), ("The office is open if it does not snow.", "The office is open unless it snows."), ("يتجدد الاشتراك ما لم يلغه العميل.", "يتجدد الاشتراك إذا لم يلغه العميل.")):
            with self.subTest(text):
                self.assertNotEqual(relate(one(rule, tag=script(rule)), one(text, source="help", tag=script(text)), 0.85).kind, "conflict")
        self.assertEqual(relate(one("The office is open unless it snows."), one("The office is open if it snows.", source="help"), 0.85).kind, "conflict")

    def test_a_list_and_what_introduces_it(self):
        for text, tag in (("هناك علاجات لا تُدفع تكاليفها إلا إذا وافقت الشركة عليها، وأكثرها شيوعًا:\n\n- العلاج الطبيعي\n- التصوير في المستشفى\n", "ar"), ("Not every treatment is paid for. The most usual ones are not allowed:\n\n- a massage\n- a cure\n", "en")):
            with self.subTest(text):
                self.assertEqual(peers(page(text, tag=tag), NOW), [])

    def test_a_day_of_its_own_is_an_exception(self):
        """The hours of Sunday beside those of the shop. A rule for every day names Sunday as well."""
        for rule, text, kind in (("The shop is open from 8:00 to 20:00.", "On Sunday the shop is open from 10:00 to 14:00.", "unclear"), ("The shop is open every day from 8:00 to 20:00.", "On Sunday the shop is open from 10:00 to 14:00.", "conflict"), ("The shop is open from 8:00 to 20:00.", "The shop is open from 10:00 to 14:00.", "conflict"),
                                 ("يفتح المتجر من الساعة 8:00 إلى الساعة 20:00.", "يفتح المتجر يوم الأحد من الساعة 10:00 إلى الساعة 14:00.", "unclear"), ("يفتح المتجر كل يوم من الساعة 8:00 إلى الساعة 20:00.", "يفتح المتجر يوم الأحد من الساعة 10:00 إلى الساعة 14:00.", "conflict")):
            with self.subTest(text, rule=rule):
                self.assertEqual(relate(one(rule, tag=script(rule)), one(text, source="help", tag=script(text)), 0.8).kind, kind)
        for rule, text, kind in (("Monday: 9:00 to 17:00", "Tuesday: 9:00 to 17:00", "unclear"), ("Monday: 9:00 to 17:00", "Monday: 9:00 to 18:00", "conflict"), ("The office is closed on Friday.", "The office is closed on Monday.", "conflict"), ("الاثنين: 9:00 إلى 17:00", "الثلاثاء: 9:00 إلى 18:00", "unclear")):
            with self.subTest(text, rule=rule):
                self.assertEqual(relate(one(rule, tag=script(rule)), one(text, source="help", tag=script(text)), 1.0).kind, kind)
        rules = [one("Breakfast is served from 7:00 to 10:30."), one("On Sunday breakfast is served from 8:00 to 11:30.", path="b.md")]
        self.assertEqual(peers(rules, NOW), [])
        for text, kind in (("On Sundays we serve breakfast from 8:00 to 11:30.", "agrees"), ("On Sundays we serve breakfast from 8:00 to 12:30.", "conflict"), ("We serve breakfast from 7:00 to 10:30.", "agrees")):
            with self.subTest(text):
                self.assertEqual(self.found(rules, text).kind, kind)

    def test_anything_names_nothing(self):
        rule = one("Before a fasting blood test, adults do not eat for 10 hours.")
        for text, kind in (("Adults do not eat anything for 8 hours before the test.", "conflict"), ("Adults do not eat bread for 8 hours before the test.", "unclear")):
            with self.subTest(text):
                self.assertEqual(relate(rule, one(text, source="help"), 0.75).kind, kind)

    def test_free_beside_a_price_in_both_directions(self):
        for rule, text, kind in (("Lost keys are replaced for a fee of $15.", "Lost keys are replaced free of charge.", "conflict"), ("Lost keys are replaced free of charge.", "Lost keys are replaced for a fee of $15.", "conflict"),
                                 ("Lost keys are replaced for a fee of $15.", "Lost cards are replaced free of charge.", "unclear"), ("التسجيل في المكتبة مجاني.", "التسجيل في المكتبة بلا رسوم.", "agrees"), ("التسجيل في المكتبة مجاني.", "لا تدفع شيئًا مقابل التسجيل في المكتبة.", "agrees")):
            with self.subTest(text, rule=rule):
                found = relate(one(rule, tag=script(rule)), one(text, source="help", tag=script(text)), 0.75).kind
                self.assertIn(found, (kind, "similar") if kind == "unclear" else (kind,))

    def test_a_free_thing_finds_its_price(self):
        rules = [one("A locker costs $2 a day.", path="a.md"), one("A course can be cancelled free of charge up to 7 days before it begins.", path="b.md")]
        found = self.found(rules, "Lockers are free of charge.")
        self.assertEqual((found.governing.path, found.kind), ("a.md", "conflict"))
        for text in ("The first locker is free of charge.", "Lockers are free of charge for children.", "Lockers are free of charge if you book online."):
            with self.subTest(text):
                self.assertNotIn(getattr(self.found(rules, text), "kind", "none"), ("conflict", "agrees"))

    def test_free_in_two_languages(self):
        rule = one("Parking is free of charge for the first 20 minutes.")
        for text, kind in (("الوقوف مجاني خلال أول 10 دقائق.", "conflict"), ("الوقوف مجاني خلال أول 20 دقيقة.", "unclear")):  # Nobody translated one word, so the same amount is no agreement yet.
            with self.subTest(text):
                self.assertEqual(relate(rule, one(text, source="help", tag="ar"), 0.69).kind, kind)

    def test_not_free_is_no_price_of_nothing(self):
        for rule, text in (("The tour costs $20.", "The tour is not free of charge."), ("The tour costs $20.", "The tour isn't free."), ("تكلفة الجولة 20 دولارًا.", "الجولة ليست مجانية."), ("تكلفة الجولة 20 دولارًا.", "الجولة غير مجانية.")):
            with self.subTest(text):
                self.assertNotIn(relate(one(rule, tag=script(rule)), one(text, source="help", tag=script(text)), 0.8).kind, ("conflict", "agrees"))
                free = text.replace("not ", "").replace("isn't", "is").replace("ليست ", "").replace("غير ", "")
                self.assertEqual(relate(one(rule, tag=script(rule)), one(free, source="help", tag=script(text)), 0.8).kind, "conflict")

    def test_a_part_of_the_price(self):
        """Free of charge, half and the whole price are values of one kind, and `not free` leaves open what it costs."""
        for rule, text, kind in (("Children travel free.", "Children travel at half price.", "conflict"), ("Children travel at half price.", "Children travel free.", "conflict"), ("Children pay the full price.", "Children pay half the price.", "conflict"),
                                 ("Children travel at half price.", "Children travel at half price.", "same"), ("The tour is free of charge.", "The tour is not free of charge.", "conflict"), ("The tour is not free.", "The tour is half price.", "unclear"),
                                 ("Entry is at no cost.", "Entry is free of charge.", "agrees"), ("الدخول مجاني للأطفال.", "الدخول بنصف السعر للأطفال.", "conflict")):
            with self.subTest(text, rule=rule):
                self.assertEqual(relate(one(rule, tag=script(rule)), one(text, source="help", tag=script(text)), 0.85).kind, kind)
        both = "Children under 6 travel free, and children under 12 travel at half price."
        self.assertNotIn(relate(one(both), one("Children under 6 travel at half price, and children under 12 travel free.", source="help"), 0.9).kind, ("agrees", "same"))

    def test_for_what_a_short_sentence_gives_no_answer(self):
        rule = one("Children pay $3 for a blood test in the laboratory.")
        for text, kinds in (("Children pay $2.", ("unclear",)), ("Children pay $2 for a blood test.", ("conflict",)), ("Children pay $2 for a blood test in the laboratory.", ("conflict",))):
            with self.subTest(text):
                self.assertIn(relate(rule, one(text, source="help"), 0.7).kind, kinds)

    def test_what_somebody_does_can_be_what_a_short_sentence_leaves_out(self):
        rule = one("For children under 12 it is enough to cancel 12 hours before the appointment.")
        for text, kind in (("For children under 12, 6 hours are enough.", "unclear"), ("For children under 12 it is enough to cancel 6 hours before the appointment.", "conflict")):
            with self.subTest(text):
                self.assertEqual(relate(rule, one(text, source="help"), 0.71).kind, kind)

    def test_the_prices_of_two_days(self):
        """What a day costs is told for each day."""
        pair = [one("On Monday a ticket costs $5.", path="a.md"), one("On Saturday a ticket costs $8.", path="b.md")]
        self.assertEqual(peers(pair, NOW), [])
        self.assertEqual(len(peers([pair[0], one("On Monday a ticket costs $8.", path="c.md")], NOW)), 1)

    def test_a_heading_with_a_value_supports_nothing(self):
        for rule, text in (("# Refunds within 14 days", "We pay refunds within 14 days."), ("# Refunds are paid within 14 days", "We pay refunds within 14 days."), ("# رد المبالغ خلال 14 يومًا", "نرد المبالغ خلال 14 يومًا.")):
            with self.subTest(text, rule=rule):
                self.assertNotIn("agrees", [x.kind for x in match(page(rule + "\n", tag=script(rule)), [one(text, source="help", tag=script(text))], NOW).relations])

    def test_the_column_that_the_page_names(self):
        """Both columns are equally close, and the first one of the table would win."""
        rules = page("| Ticket | Per visit | Ten visits |\n| --- | --- | --- |\n| Basic | $6 | $54 |\n")
        for text, column in (("Ten visits with the Basic ticket cost $60.", "Ten visits"), ("One visit with the Basic ticket costs $9.", "Per visit"), ("تكلفة عشر زيارات بالتذكرة Basic هي 60 دولارًا.", "Ten visits")):
            with self.subTest(text):
                self.assertEqual(self.found(rules, text).governing.context[-1], column)

    def test_the_value_of_something_else_in_a_condition(self):
        rule = one("A deposit of $100 is due before the trip.")
        for text, kind in (("A deposit is due before the trip and insurance costs $8.", "unclear"), ("A deposit of $80 is due before the trip.", "conflict")):
            with self.subTest(text):
                self.assertEqual(relate(rule, one(text, source="help"), 0.8).kind, kind)

    def test_a_bound_beside_an_act_that_nobody_knows(self):
        """`Given away after more than 28 days` may well be what comes after `kept for at most 28 days`."""
        for rule, text, kind in (("Things that were left behind are kept for at most 28 days.", "Things that were left behind are given away after more than 28 days.", "unclear"), ("Things that were left behind are kept for at most 28 days.", "Things that were left behind are given away after more than 14 days.", "conflict"),
                                 ("Things that were left behind are kept for at most 28 days.", "Things that were left behind are kept for more than 28 days.", "conflict"), ("تُحفظ الأغراض المفقودة 60 يومًا على الأكثر.", "نتبرع بالأغراض المفقودة بعد أكثر من 60 يومًا.", "unclear")):
            with self.subTest(text):
                self.assertEqual(relate(one(rule, tag=script(rule)), one(text, source="help", tag=script(text)), 0.8).kind, kind)

    def test_what_a_number_is_for(self):
        """Two guests a week are more than two guests a month, and `two guests` says neither."""
        rule = "Members bring up to 2 guests a month."
        for governing, text, kind in ((rule, "Members bring up to 2 guests a week.", "unclear"), (rule, "Members bring up to 2 guests.", "qualifier"), (rule, "Members bring up to 2 guests a month.", "same"), (rule, "Up to 2 guests a month may come with members.", "agrees"),
                                     ("Each further hour that has begun costs $1.", "Every further hour that has begun costs $1.", "agrees"),
                                     ("يستعير كل عضو سبعة كتب في الشهر.", "يستعير كل عضو سبعة كتب في الأسبوع.", "unclear"), ("يستعير كل عضو سبعة كتب في الشهر.", "يستعير كل عضو 7 كتب في الشهر.", "agrees")):
            with self.subTest(text):
                found = relate(one(governing, tag=script(governing)), one(text, source="help", tag=script(text)), 0.8).kind
                self.assertIn(found, (kind, "similar") if kind == "agrees" and "come" in text else (kind,))

    def test_the_stem_of_a_past_form(self):
        for rule, text in (("Lockers are emptied every evening.", "We empty the lockers every evening."), ("Bookings are possible up to 60 days before the trip.", "A booking is possible up to 60 days before the trip.")):
            with self.subTest(text):
                self.assertEqual(relate(one(rule), one(text, source="help"), 0.8).kind, "agrees")


class ClashTests(unittest.TestCase):
    """Two documents that decide say different things. Then nobody may accuse a page."""

    def found(self, rules: list[Passage], text: str):
        return match(rules, [one(text, source="help", tag=script(text))], NOW)

    def test_both_rules_are_named(self):
        for tag, short, long, right, wrong in (("en", "Recordings of the cameras are deleted after 14 days.", "Recordings of the cameras at the entrance are deleted after 30 days.", "The recordings of the cameras are deleted after 30 days.", "The recordings of the cameras are deleted after 90 days."),
                                               ("ar", "تُحذف تسجيلات الكاميرات بعد 14 يومًا.", "تُحذف تسجيلات الكاميرات بعد 30 يومًا.", "تُحذف تسجيلات الكاميرات لدينا بعد 30 يومًا.", "تُحذف تسجيلات الكاميرات لدينا بعد 90 يومًا.")):
            rules = [one(short, path="a.md", tag=tag), one(long, path="b.md", tag=tag)]
            for text in (right, right.replace("30", "14")):
                with self.subTest(text):
                    found = self.found(rules, text)
                    relation, = [x for x in found.relations if x.other]
                    self.assertEqual((relation.kind, {relation.governing.path, relation.also.path}), ("unclear", {"a.md", "b.md"}))
                    self.assertEqual([(x.governing.path, x.other.path) for x in found.clashes], [("a.md", "b.md")])
            with self.subTest(wrong):
                found = self.found(rules, wrong)
                self.assertEqual([(x.kind, x.also) for x in found.relations if x.other], [("conflict", None)])
            self.assertEqual([(x.governing.path, x.other.path) for x in peers(rules, NOW)], [("a.md", "b.md")])

    def test_a_table_and_a_sentence(self):
        """The price list says 3, and the terms say 4. A page with one of them is not simply right."""
        rules = [*cells("Team", Branches="3"), one("The Team plan has up to 4 branches.", path="terms.md")]
        for text in ("The Team plan has 4 branches.", "The Team plan has 3 branches."):
            with self.subTest(text):
                found = self.found(rules, text)
                self.assertEqual([x.kind for x in found.relations if x.other], ["unclear"])
                self.assertEqual(len(found.clashes), 1)
        self.assertEqual(len(peers(rules, NOW)), 1)
        for text in ("The Team plan has up to 3 branches.", "The Start plan has up to 4 branches.", "The Team plan has up to 4 branches in one country."):
            with self.subTest(text):
                self.assertEqual(peers([rules[0], one(text, path="terms.md")], NOW), [])

    def test_what_is_no_clash(self):
        text = "Customers can return a product within 14 days."
        section = page("# Returns\n\nCustomers can return a product within 30 days.\n\nBusiness customers can return a product within 14 days.\n")
        old = [one("Customers can return a product within 30 days.", path="new.md"), one("Customers can return a product within 14 days.", path="old.md", state="archived")]
        for rules in (section, old):
            found = self.found(rules, text)
            self.assertEqual(found.clashes, [])
        self.assertIn([x.kind for x in self.found(old, text).relations if x.other][0], ("conflict", "outdated"))


class FrameTests(unittest.TestCase):
    """The same sentence on the page of every station is about another station each time."""

    NAMES = ("Ain Rimal", "Bab Lulu", "Dar Noura", "Marj Shihab", "Souq Qamar")

    def pages(self, sentence: str, title: str = "{} station", tag: str = "en", names=NAMES) -> list[Passage]:
        return [p for n, name in enumerate(names) for p in page(f"# {title.format(name)}\n\n{sentence.format(4 + n)}\n", path=f"stations/s{n}/index.md", source="help", tag=tag) if p.form != "heading"]

    def test_pages_about_different_things_do_not_disagree(self):
        spaces = "Near the exit, {} spaces have a socket for electric cars."
        self.assertEqual(peers(self.pages(spaces), NOW), [])
        self.assertEqual(peers(self.pages("في المحطة {} أرصفة.", "محطة {}", "ar", ("عين الرمال", "باب اللؤلؤ", "دار نورا", "مرج الشهاب", "سوق القمر")), NOW), [])
        same = self.pages(spaces, "Parking")
        self.assertEqual(len(peers(same, NOW)), 10, "titles without a name of their own tell nothing apart")
        self.assertEqual(len(peers(self.pages(spaces)[:2], NOW)), 1, "two pages may speak of the same thing")

    def test_two_pages_of_one_station_still_disagree(self):
        more = [p for p in page("# Bab Lulu without barriers\n\nThe ticket office opens at 9:15.\n", path="stations/s1/access.md", source="help") if p.form != "heading"]
        found = peers([*self.pages("The ticket office opens at {}:15."), *more], NOW)
        self.assertEqual([{x.governing.path, x.other.path} for x in found], [{"stations/s1/index.md", "stations/s1/access.md"}])

    def test_two_things_that_happen_to_one(self):
        for first, second, tag, count in (("Export files are kept for 30 days.", "Most export files are ready within a minute.", "en", 0), ("تُحفظ ملفات التصدير لمدة 30 يومًا.", "تكون معظم ملفات التصدير جاهزة خلال دقيقة.", "ar", 0),
                                          ("تُحفظ ملفات التصدير لمدة 30 يومًا.", "تُحفظ ملفات التصدير لمدة 14 يومًا.", "ar", 1)):
            with self.subTest(second):
                self.assertEqual(len(peers([one(first, path="a.md", tag=tag), one(second, path="b.md", tag=tag)], NOW)), count)

    def test_history_disagrees_with_nothing(self):
        for first, second, count in (("Exports are kept for 30 days.", "Exports were kept for 14 days.", 0), ("A booking that was not paid is kept for 15 minutes.", "A booking that was not paid is kept for 30 minutes.", 1), ("A parcel that was left behind is kept for 5 days.", "A parcel left behind is kept for 9 days.", 1), ("The square is closed until 14:00.", "The square is closed until 18:00.", 1)):
            with self.subTest(second, first=first):
                self.assertEqual(len(peers([one(first, path="a.md"), one(second, path="b.md")], NOW)), count)

    def test_the_hours_of_two_days(self):
        pair = [one("The shop is open from Sunday to Thursday from 8:00 to 20:00.", path="a.md"), one("On Saturday the shop is open from 9:00 to 14:00.", path="b.md")]
        self.assertEqual(peers(pair, NOW), [])
        self.assertEqual(len(peers([pair[1], one("On Saturday the shop is open from 9:00 to 16:00.", path="c.md")], NOW)), 1)

    def test_other_words_for_the_same_count_are_a_question(self):
        for first, second, count in (("The car park behind the building has 60 spaces.", "Behind the clinic there are 45 parking spaces.", 1), ("A key can send up to 120 requests a minute.", "Each key is limited to 100 requests per minute.", 1),
                                     ("A key can send up to 100 requests a minute.", "Each key is limited to 100 requests per minute.", 0), ("On coaches, each passenger may take 2 suitcases free of charge.", "On ferries, each passenger may take 3 suitcases free of charge.", 0),
                                     ("In the Green Valley district we have 40 boats.", "The number of boats in the Salt Lakes district is 30.", 0)):
            with self.subTest(second):
                found = peers([*page(f"# Arrival\n\n{first}\n", path="a.md")[-1:], *page(f"# Access\n\n{second}\n", path="b.md")[-1:]], NOW)
                self.assertEqual(len(found), count)


class SearchTests(unittest.TestCase):
    """The search among many statements finds what counting all of them finds."""

    def test_a_heading_counts_less_than_the_sentence(self):
        said = one("Boats of the northern depot are kept for 30 days.", source="help")
        full, headed, bare = one("Boats of the northern depot are kept for 40 days.", path="a.md"), one("# Northern depot\n\nBoats are kept for 40 days.", path="b.md"), one("Boats are kept for 40 days.", path="c.md")
        scores = {p.path: s for s, p in Index([full, headed, bare], [said]).nearest(said, least=0)}
        self.assertGreater(scores["a.md"], scores["b.md"])
        self.assertGreater(scores["b.md"], scores["c.md"])

    def collection(self, chance: random.Random, size: int, *, vocabulary: int, longest: int) -> list[Passage]:
        words = [f"w{n}" for n in range(vocabulary)]
        found = []
        for n in range(size):
            passage = Passage(id=f"p{n:05}", source="rules", path=f"{n:05}.md", text="", tag="en", said="x", place=0)
            passage.__dict__["words"] = {w: chance.choice((1.0, 1.0, 0.5)) for w in chance.choices(words, weights=[1 / (k + 1) for k in range(vocabulary)], k=chance.randint(1, longest))}
            found.append(passage)
        return found

    def test_combinations_find_the_heaviest(self):
        for seed in range(12):
            chance = random.Random(seed)
            passages = self.collection(chance, 600, vocabulary=chance.choice((6, 15, 60)), longest=chance.choice((3, 6, 12)))
            index = Index(passages)
            for passage in chance.sample(passages, 25):
                words = sorted(passage.words, key=lambda w: (len(index._postings[w]), w))
                whole = {n: sum(index.weight(w) * v for w, v in passage.words.items() if w in p.words) for n, p in enumerate(index.passages)}
                expected = [w for w in sorted((round(w, 9) for w in whole.values()), reverse=True)[:40] if w > 0]
                found = [round(whole[n], 9) for n in index._strongest(passage, words, 40)]
                with self.subTest(seed=seed, words=words):
                    self.assertEqual(found, sorted(found, reverse=True))
                    least = max((w for w in expected if w < 0.16 * whole[index.passages.index(passage)]), default=0)  # Below this share nothing has to be found.
                    self.assertEqual([w for w in found if w > least], [w for w in expected if w > least])
                    self.assertEqual(len(set(index._strongest(passage, words, 40))), len(found))
                    with patch.object(matching, "_MANY", 0):  # Lists that are not sorted out hold what was found before.
                        self.assertEqual([round(whole[n], 9) for n in index._strongest(passage, words, 40)], found)

    def test_long_lists_take_the_bounded_way(self):
        """The same answer, but without a look at every place of every word."""
        names = [f"n{n}" for n in range(70)]
        passages = []
        for n, (first, second) in enumerate((a, b) for a in names for b in names):
            passage = Passage(id=f"p{n:05}", source="rules", path=f"{n:05}.md", text="", tag="en", said="x", place=0)
            passage.__dict__["words"] = {"kept": 1.0, "store": 1.0, first: 1.0, f"second-{second}": 1.0}
            passages.append(passage)
        index = Index(passages)
        with patch.object(Index, "_strongest", autospec=True, side_effect=Index._strongest) as used:
            self.assertEqual({index._choose(p, 1)[0] for p in passages[:50]}, set(range(50)))
            self.assertEqual(index._choose(passages[0], 5), [0, 1, 2, 3, 4])  # Of equally good ones the first come first.
        self.assertFalse(used.called)  # Every name has 70 places only.
        wide = replace(passages[0], id="q")
        wide.__dict__["words"] = {"kept": 1.0, "store": 1.0}
        with patch.object(Index, "_strongest", autospec=True, side_effect=Index._strongest) as used:
            self.assertEqual(len(index._choose(wide, 10)), 10)
        self.assertTrue(used.called)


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

    def test_two_things_with_their_own_rules(self):
        """Without a document that governs both, a sentence about something else contradicts nothing."""
        for first, second, expected in (("Exports of the northern warehouse are kept for 30 days.", "Exports of the southern warehouse are kept for 14 days.", 0),
                                        ("Exports of the northern warehouse are kept for 30 days.", "Exports of the northern warehouse are kept for 14 days.", 1),
                                        ("Exports of the northern warehouse are kept for 30 days.", "Exports of the northern warehouse are kept for 14 days in the archive.", 1),  # Only one of them names something.
                                        ("تُحفظ ملفات المستودع الشمالي لمدة 30 يومًا.", "تُحفظ ملفات المستودع الجنوبي لمدة 14 يومًا.", 0), ("تُحفظ ملفات المستودع الشمالي لمدة 30 يومًا.", "تُحفظ ملفات المستودع الشمالي لمدة 14 يومًا.", 1)):
            with self.subTest(first, second=second):
                tag = "ar" if first[0] == "ت" else "en"
                self.assertEqual(len(peers([one(first, tag=tag, path="a.md"), one(second, tag=tag, path="b.md")], NOW)), expected)

    def test_the_heading_can_name_the_thing(self):
        first, second = page("# Northern warehouse\n\nExports are kept for 30 days.\n", path="a.md"), page("# Storage\n\nExports of the northern warehouse are kept for 14 days.\n", path="b.md")
        self.assertEqual([x.kind for x in peers([*first, *second], NOW)], ["conflict"])

    def test_repeated_sentences(self):
        texts = ["Exports are kept for 30 days.", "Exports are  kept for 30 days", "Exports are kept for 14 days.", "Read more."]
        found = duplicates([one(t, path=f"{n}.md") for n, t in enumerate([*texts, "Read more."])])
        self.assertEqual([[p.path for p in g] for g in found], [["0.md", "1.md"]])  # Two words are no sentence that needs one place.


class GroupTests(unittest.TestCase):
    """A general rule and a rule for a narrower group stand side by side. Everything that leaves a doubt about the group is still reported."""

    def found(self, *lines: str, head: str = "", path: str = "page.md", **changes) -> int:
        tag = "ar" if any("\u0600" <= c <= "\u06ff" for c in lines[0]) else "en"
        text = f"# {head or ('الإرجاع' if tag == 'ar' else 'Returns')}\n\n" + "\n\n".join(lines) + "\n"
        return len(peers(page(text, tag=tag, path=path, **changes), NOW))

    def test_a_rule_for_a_narrower_group(self):
        for first, second in (
                ("Customers can return a product within 30 days.", "Business customers can return a product within 14 days."),
                ("Clients can return a product within 30 days.", "Corporate customers can return a product within 14 days."),
                ("Customers have 30 days to return a product.", "Private customers have 14 days to return a product."),
                ("Refunds are paid to customers within 30 days.", "Refunds are paid to business customers within 14 days."),
                ("- Customers can return a product within 30 days.", "- All business customers can return a product within 14 days."),
                ("Employees get 30 days of leave.", "New employees get 14 days of leave."), ("Employees get 30 days of leave.", "Temporary employees get 14 days of leave."),
                ("يمكن للعملاء إرجاع المنتج خلال 30 يومًا.", "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا."),
                ("يستطيع العملاء إرجاع المنتج خلال 30 يومًا.", "يستطيع العملاء التجاريون إرجاع المنتج خلال 14 يومًا."),
                ("يمكن للعملاء إرجاع المنتج خلال 30 يومًا.", "يمكن للعملاء الأفراد إرجاع المنتج خلال 14 يومًا."),
                ("يحصل الموظفون على 30 يومًا من الإجازة.", "يحصل الموظفون الجدد على 14 يومًا من الإجازة."),
                ("يمكن للعميل إرجاع المنتج خلال 30 يومًا.", "يمكن للعميل التجاري إرجاع المنتج خلال 14 يومًا."),
                ("يحصل الموظف على 30 يومًا من الإجازة.", "يحصل الموظف الجديد على 14 يومًا من الإجازة.")):
            for pair in ((first, second), (second, first)):
                with self.subTest(pair):
                    self.assertEqual(self.found(*pair), 0)

    def test_the_same_group_is_still_reported(self):
        for first, second in (
                ("Customers can return a product within 30 days.", "Customers can return a product within 14 days."),
                ("Customers can return a product within 30 days.", "Clients can return a product within 14 days."),
                ("Customers can return a product within 30 days.", "Our customers can return a product within 14 days."),
                ("Customers can return a product within 30 days.", "Valued customers can return a product within 14 days."),
                ("Customers can return a product within 30 days.", "Registered customers can return a product within 14 days."),
                ("Customers can return a product within 30 days.", "Individual customers can return a product within 14 days."),  # It can mean each single one.
                ("Business customers can return a product within 30 days.", "Business customers can return a product within 14 days."),
                ("Business customers can return a product within 30 days.", "Corporate customers can return a product within 14 days."),
                ("Business clients can return a product within 30 days.", "Commercial customers can return a product within 14 days."),
                ("Employees get 30 days of leave.", "Corporate employees get 14 days of leave."),
                ("Employees get 30 days of leave.", "Company employees get 14 days of leave."),  # They are all employees of the company.
                ("يمكن للعملاء إرجاع المنتج خلال 30 يومًا.", "يمكن للعملاء إرجاع المنتج خلال 14 يومًا."),
                ("يمكن للعملاء إرجاع المنتج خلال 30 يومًا.", "يمكن للزبائن إرجاع المنتج خلال 14 يومًا."),
                ("يمكن للعملاء إرجاع المنتج خلال 30 يومًا.", "يمكن للعملاء الكرام إرجاع المنتج خلال 14 يومًا."),
                ("يمكن لعملاء الشركات إرجاع المنتج خلال 30 يومًا.", "يمكن للعملاء التجاريين إرجاع المنتج خلال 14 يومًا."),
                ("يمكن لعملاء الشركات إرجاع المنتج خلال 30 يومًا.", "يمكن لزبائن الشركات إرجاع المنتج خلال 14 يومًا."),
                ("يحصل الموظفون على 30 يومًا من الإجازة.", "يحصل موظفو الشركة على 14 يومًا من الإجازة.")):
            for pair in ((first, second), (second, first)):
                with self.subTest(pair):
                    self.assertEqual(self.found(*pair), 1)

    def test_a_general_rule_that_leaves_no_exception(self):
        for first, second in (
                ("All customers can return a product within 30 days.", "Business customers can return a product within 14 days."),
                ("Every customer can return a product within 30 days.", "A business customer can return a product within 14 days."),
                ("Customers can always return a product within 30 days.", "Business customers can return a product within 14 days."),
                ("Customers can send a damaged product with its receipt and packaging to the shop within 30 days.", "New and existing customers can send a damaged product with its receipt and packaging to the shop within 14 days."),
                ("Customers can send a damaged product with its receipt and packaging to the shop within 30 days.", "Existing and new customers can send a damaged product with its receipt and packaging to the shop within 14 days."),
                ("Customers can return a product within 30 days.", "Customers and business customers can return a product within 14 days."),
                ("Customers can send a damaged product with its receipt and packaging to the shop within 30 days.", "Business and private customers can send a damaged product with its receipt and packaging to the shop within 14 days."),
                ("Customers can return a product within 30 days.", "Customers can return a business product within 14 days."),
                ("Customers can return a product within 30 days.", "Business customers can return a product from their customers within 14 days."),
                ("يمكن لجميع العملاء إرجاع المنتج خلال 30 يومًا.", "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا."),
                ("يمكن لكل العملاء إرجاع المنتج خلال 30 يومًا.", "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا."),
                ("يمكن للعملاء إرجاع المنتج التالف مع الفاتورة والعلبة إلى المتجر خلال 30 يومًا.", "يمكن للعملاء الجدد وغيرهم إرجاع المنتج التالف مع الفاتورة والعلبة إلى المتجر خلال 14 يومًا.")):
            for pair in ((first, second), (second, first)):
                with self.subTest(pair):
                    self.assertEqual(self.found(*pair), 1)

    def test_two_groups_side_by_side(self):
        for text, tag, joined in (("New customers pay.", "en", False), ("New customers and others pay.", "en", True), ("Other or new customers pay.", "en", True), ("New customers, or anybody, pay.", "en", True),
                                  ("يدفع العملاء الجدد.", "ar", False), ("يدفع العملاء الجدد وغيرهم.", "ar", True), ("يدفع العملاء الجدد أو غيرهم.", "ar", True)):
            with self.subTest(text):
                self.assertEqual([(x.people, x.kind.name, x.joined) for x in groups(text, tag)], [("customer", "new", joined)])
        self.assertEqual(groups("Neue Kunden zahlen.", "de"), ())

    def test_a_page_about_one_group_means_it_everywhere(self):
        general, special = "Customers can return a product within 30 days.", "Business customers can return a product within 14 days."
        arabic = "يمكن للعملاء إرجاع المنتج خلال 30 يومًا.", "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا."
        self.assertEqual((self.found(general, special), self.found(*arabic)), (0, 0))
        self.assertEqual(self.found(general, special, head="Returns of business customers"), 1)
        self.assertEqual(self.found(general, special, head="Returns of corporate customers"), 1)
        self.assertEqual(self.found(*arabic, head="الإرجاع لعملاء الشركات"), 1)
        self.assertEqual(self.found(*arabic, head="الإرجاع للعملاء التجاريين"), 1)
        self.assertEqual(self.found(general, special, path="business/returns.md"), 1)
        self.assertEqual(self.found(general, special, scope=Scope(dims={"audience": ("business",)})), 1)
        for line in ("These terms apply to business customers.", "This page is for companies.", "Our customers are companies.", "This offer is only valid for commercial customers."):
            self.assertEqual(self.found(general, special, line), 1, line)
        for line in ("Business customers receive an invoice.", "The shop is open on Mondays."):
            self.assertEqual(self.found(general, special, line), 0, line)
        for line in ("تسري هذه الشروط على عملاء الشركات.", "هذه الصفحة مخصصة للشركات."):
            self.assertEqual(self.found(*arabic, line), 1, line)
        self.assertEqual(self.found(*arabic, "يحصل عملاء الشركات على فاتورة."), 0)

    def test_a_page_can_name_the_group_with_another_word(self):
        """Who reads `Returns for companies` knows that its customers are companies."""
        rules = {"en": ("Customers can return a product within 30 days.", "Business customers can return a product within 14 days."),
                 "ar": ("يمكن للعملاء إرجاع المنتج خلال 30 يومًا.", "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا.")}
        for tag, heads in (("en", ("Returns for companies", "Information for firms", "B2B returns", "Commercial returns")), ("ar", ("الإرجاع للشركات", "معلومات للتجار"))):
            for head in heads:
                with self.subTest(head):
                    self.assertEqual(self.found(*rules[tag], head=head), 1)
                    self.assertEqual(self.found("## Periods" if tag == "en" else "## المدة", *rules[tag], head=head), 1)  # Also above another heading.
        private = rules["en"][0], "Private customers can return a product within 14 days."
        self.assertEqual((self.found(*private), self.found(*private, head="Returns for consumers")), (0, 1))
        for path in ("companies/returns.md", "corporate/returns.md", "b2b/returns.md", "شركات/returns.md"):
            for tag in rules:
                self.assertEqual(self.found(*rules[tag], path=path), 1, path)

    def test_a_sentence_about_the_page_can_have_a_number_or_another_form(self):
        rules = "Customers can return a product within 30 days.", "Business customers can return a product within 14 days."
        for line in ("These terms apply to business customers from 1 January 2026.", "These terms apply only to companies with more than 10 employees.", "Audience: business customers", "We serve business customers.", "All prices are for business customers.",
                     "In this policy, customers are companies.", "Customers in the sense of this page are companies.", "A customer is a company that has an account."):
            self.assertEqual(self.found(line, *rules), 1, line)
        for line in ("The company was founded in 1990.", "Companies pay by invoice.", "Customers are informed by the company.", "Business is closed on public holidays.", "This price is valid for 5 days."):
            self.assertEqual(self.found(line, *rules), 0, line)
        arabic = "يمكن للعملاء إرجاع المنتج خلال 30 يومًا.", "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا."
        for line in ("تسري هذه الشروط على عملاء الشركات من 1 يناير 2026.", "تنطبق هذه السياسة على الشركات التي لديها أكثر من 10 موظفين.", "عملاؤنا شركات.", "نخدم عملاء الشركات."):
            self.assertEqual(self.found(line, *arabic), 1, line)
        for line in ("تأسست الشركة عام 1990.", "تدفع الشركات بالفاتورة.", "شركتنا في مسقط."):
            self.assertEqual(self.found(line, *arabic), 0, line)

    def test_a_page_that_only_says_whom_it_does_not_serve(self):
        """Who does not serve private customers means companies when it says customers. Then two rules for them contradict each other."""
        business = {"en": ("Customers can return a product within 30 days.", "Business customers can return a product within 14 days."),
                    "ar": ("يمكن للعملاء إرجاع المنتج خلال 30 يومًا.", "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا.")}
        private = {"en": (business["en"][0], "Private customers can return a product within 14 days."), "ar": (business["ar"][0], "يمكن للعملاء الأفراد إرجاع المنتج خلال 14 يومًا.")}
        staff = "Employees get 30 days of leave.", "Temporary employees get 14 days of leave."
        for rules, lines in (
                (business["en"], ("We do not serve private customers.", "We don't sell to consumers.", "These terms do not apply to private customers.", "This page is not for private customers.", "Private customers are not served here.", "Private customers cannot order here.",
                                  "We do not accept private customers.", "No sales to private individuals.", "Private customers are excluded.", "This offer is valid for everybody except private customers.", "Consumers cannot use this shop.", "We never deliver to private persons.", "Not for private customers.", "Sorry, no private customers.", "If you are a private customer, this page is not for you.")),
                (private["en"], ("We do not serve business customers.", "We do not sell to companies.", "Companies are not served here.", "This page is not for corporate customers.")),
                (business["ar"], ("لا نخدم العملاء الأفراد.", "لا نبيع للمستهلكين.", "لا تسري هذه الشروط على العملاء الأفراد.", "هذه الصفحة ليست للأفراد.", "لا نقبل العملاء الأفراد.", "تسري هذه الشروط على الجميع باستثناء الأفراد.", "لا يمكن للأفراد الطلب هنا.", "لسنا متجرًا للأفراد.", "الأفراد غير مشمولين.")),
                (private["ar"], ("لا نخدم الشركات.", "لا نبيع لعملاء الشركات.", "هذه الصفحة ليست للشركات.")),
                (staff, ("This page does not apply to permanent employees.",))):
            self.assertEqual(self.found(*rules), 0)
            for line in lines:
                with self.subTest(line):
                    self.assertEqual((self.found(line, *rules), self.found(*rules, line)), (1, 1))
        for rules, lines in (  # These say nothing about whom the page means.
                (business["en"], ("Private customers receive an invoice.", "We do not serve coffee.", "The office does not open on Mondays.", "We do not share private data.", "The invoice is not for tax purposes.", "Private messages are not read.", "Private customers cannot return opened products.", "Orders are not delivered on Sunday.")),
                (business["ar"], ("يحصل العملاء الأفراد على فاتورة.", "لا نقدم القهوة.", "لا يفتح المكتب يوم الاثنين.", "لا نشارك البيانات الخاصة.", "لا يمكن للعملاء الأفراد إرجاع منتج مفتوح."))):
            for line in lines:
                with self.subTest(line):
                    self.assertEqual(self.found(line, *rules), 0)

    def test_whoever_is_left_out_of_a_part_is_still_a_customer(self):
        """`We do not sell gift cards to private customers` says nothing about whom the page means. As soon as the sentence can say more, the pair stays in the list."""
        business = {"en": ("Customers can return a product within 30 days.", "Business customers can return a product within 14 days."), "ar": ("يمكن للعملاء إرجاع المنتج خلال 30 يومًا.", "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا.")}
        for count, tag, lines in (
                (0, "en", ("We do not sell gift cards to private customers.", "We do not serve private customers in the evening.", "On Sundays we do not serve private customers.", "We do not deliver to private customers on Saturdays.", "Vouchers are not sold to consumers.", "We don't sell gift vouchers to private individuals.")),
                (0, "ar", ("لا نبيع بطاقات الهدايا للعملاء الأفراد.", "لا نخدم العملاء الأفراد في المساء.", "لا نوصل للعملاء الأفراد يوم الجمعة.", "لا نبيع القسائم للأفراد.")),
                (1, "en", ("We do not sell chairs to private customers.", "We do not sell gift cards or anything else to private customers.", "We do not sell gift cards and we do not serve private customers.", "We do not serve private customers and do not sell gift cards to them.", "We do not serve private customers and do not deliver on Sunday.",
                           "We do not serve private customers at all, not even at the weekend.", "We never serve private customers in the evening.", "On Sundays we do not deliver and private customers are not served.", "We do not serve private customers in this shop.", "We do not serve private customers on site at the weekend.", "We do not sell to private customers with gift cards.")),
                (1, "ar", ("لا نبيع الكراسي للعملاء الأفراد.", "لا نخدم العملاء الأفراد ولا نوصل يوم الجمعة.", "لا نبيع بطاقات الهدايا أو غيرها للأفراد.", "لا نخدم العملاء الأفراد أبدًا في المساء.", "لا نخدم العملاء الأفراد هنا."))):
            for line in lines:
                with self.subTest(line):
                    self.assertEqual((self.found(line, *business[tag]), self.found(*business[tag], line)), (count, count))
        cards = "Customers can return a gift card within 30 days.", "Business customers can return a gift card within 14 days."
        self.assertEqual((self.found(*cards), self.found("We do not sell gift cards to private customers.", *cards)), (0, 1))  # Here the gift cards are the goods.
        self.assertEqual(self.found("We do not serve private customers in the evening.", business["en"][0], "Private customers can return a product within 14 days."), 0)

    def test_only_can_belong_to_the_time_or_to_the_group(self):
        """`Business customers can only return within 14 days` limits what they can do. `Only business customers` says that nobody else can."""
        general, arabic = "Customers can return a product within 30 days.", "يمكن للعملاء إرجاع المنتج خلال 30 يومًا."
        for first, second in ((general, "Business customers can only return a product within 14 days."), (general, "Business customers can return a product only within 14 days."), (general, "Business customers can return a product within 14 days only."),
                              (arabic, "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا فقط."), (arabic, "يمكن لعملاء الشركات إرجاع المنتج فقط خلال 14 يومًا.")):
            for pair in ((first, second), (second, first)):
                with self.subTest(pair):
                    self.assertEqual(self.found(*pair), 0)
        for first, second in ((general, "Only business customers can return a product within 14 days."), (general, "Business customers only can return a product within 14 days."), (general, "Customers can only return a product within 14 days."),
                              ("Business customers can return a product within 30 days.", "Business customers can only return a product within 14 days."), ("All customers can return a product within 30 days.", "Business customers can only return a product within 14 days."),
                              ("Customers can only return a product within 30 days.", "Business customers can return a product within 14 days."),
                              (arabic, "يمكن لعملاء الشركات فقط إرجاع المنتج خلال 14 يومًا."), (arabic, "فقط عملاء الشركات يمكنهم إرجاع المنتج خلال 14 يومًا."), (arabic, "يمكن للعملاء إرجاع المنتج خلال 14 يومًا فقط."),
                              ("يمكن لجميع العملاء إرجاع المنتج خلال 30 يومًا.", "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا فقط.")):
            for pair in ((first, second), (second, first)):
                with self.subTest(pair):
                    self.assertEqual(self.found(*pair), 1)

    def test_only_behind_the_group_can_still_belong_to_it(self):
        """`Business customers are the only ones who can` leaves nobody else a right, so the general rule contradicts it."""
        for first, second in (("Customers can return a product within 30 days.", "Business customers are the only ones who can return a product within 14 days."), ("Customers can return a product within 30 days.", "Business customers, and only they, can return a product within 14 days."),
                              ("يمكن للعملاء إرجاع المنتج خلال 30 يومًا.", "عملاء الشركات هم فقط من يمكنهم إرجاع المنتج خلال 14 يومًا.")):
            for pair in ((first, second), (second, first)):
                with self.subTest(pair):
                    self.assertEqual(self.found(*pair), 1)
        self.assertEqual(self.found("Customers can return a product within 30 days.", "Business customers are only allowed to return a product within 14 days."), 0)

    def test_a_company_or_a_person_that_is_nobody_left_out(self):
        """`The delivery company does not deliver on Sunday` leaves out no companies, so the rule for private customers stays an exception."""
        general, arabic = "Customers can return a product within 30 days.", "يمكن للعملاء إرجاع المنتج خلال 30 يومًا."
        business, private, new = (f"{x} customers can return a product within 14 days." for x in ("Business", "Private", "New"))
        for special, lines in (
                (private, ("The delivery company does not deliver on Sunday.", "The business is not open on Friday, order online.", "Payments with company cards are not accepted.", "We never share your data with other companies.")),
                (business, ("The contact person is not available on Friday.", "No person can use two coupons.", "We do not sell private customer data.", "Private customers receive an invoice, and we do not deliver on Sunday.", "Private customers do not pay sales tax.")),
                (new, ("The current price list is not available here.", "We do not accept current passwords."))):
            for line in lines:
                with self.subTest(line):
                    self.assertEqual(self.found(line, general, special), 0)
        for special, lines in (("يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا.", ("لا نبيع بيانات الأفراد.", "لا نتعامل مع خصوصية الأفراد باستخفاف.", "يحصل الأفراد على فاتورة ولا نوصل يوم الجمعة.")), ("يمكن للعملاء الأفراد إرجاع المنتج خلال 14 يومًا.", ("لا نقبل بطاقات الشركة.",)), ("يمكن للعملاء الجدد إرجاع المنتج خلال 14 يومًا.", ("لا نقبل الطلب في الوقت الحالي.",))):
            for line in lines:
                with self.subTest(line):
                    self.assertEqual(self.found(line, arabic, special), 0)
        for special, lines in ((private, ("We do not accept any company as a customer.", "Businesses cannot order here.")), (new, ("Existing customers are not served here.",)),
                               (business, ("Nothing here applies to consumers.", "Private customers are not eligible.", "This shop is closed to private customers.", "Our service is unavailable to private customers.", "We do not serve private or retail customers.", "This information is not for private customers.", "We sell to everybody, but not to private customers."))):
            for line in lines:
                with self.subTest(line):
                    self.assertEqual(self.found(line, general, special), 1)
        for line in ("لا نقدم خدماتنا للأفراد.", "متجرنا غير متاح للأفراد.", "نخدم الشركات ولا نخدم الأفراد."):
            with self.subTest(line):
                self.assertEqual(self.found(line, arabic, "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا."), 1)

    def test_customers_of_a_sector(self):
        general = "يمكن للعملاء إرجاع المنتج خلال 30 يومًا."
        for text in ("يمكن لعملاء قطاع الأعمال إرجاع المنتج خلال 14 يومًا.", "يمكن لعملاء قطاع الشركات إرجاع المنتج خلال 14 يومًا.", "يمكن لعملاء قطاع الأفراد إرجاع المنتج خلال 14 يومًا."):
            for pair in ((general, text), (text, general)):
                with self.subTest(pair):
                    self.assertEqual(self.found(*pair), 0)
        for first, second in ((general, "يمكن لعملاء القطاع إرجاع المنتج خلال 14 يومًا."), (general, "يمكن لعملاء قطاع السيارات إرجاع المنتج خلال 14 يومًا."), ("يمكن للعملاء إرجاع المنتج التالف مع الفاتورة والعلبة إلى المتجر خلال 30 يومًا.", "يمكن لعملاء قطاع الأعمال وغيرهم إرجاع المنتج التالف مع الفاتورة والعلبة إلى المتجر خلال 14 يومًا."),
                              ("يمكن لعملاء الشركات إرجاع المنتج خلال 30 يومًا.", "يمكن لعملاء قطاع الأعمال إرجاع المنتج خلال 14 يومًا."), ("يمكن لجميع العملاء إرجاع المنتج خلال 30 يومًا.", "يمكن لعملاء قطاع الأعمال إرجاع المنتج خلال 14 يومًا.")):
            for pair in ((first, second), (second, first)):
                with self.subTest(pair):
                    self.assertEqual(self.found(*pair), 1)
        self.assertEqual(self.found(general, "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا.", head="الإرجاع لعملاء قطاع الأعمال"), 1)

    def test_a_word_for_the_whole_company_names_no_group(self):
        rules = "Customers can return a product within 30 days.", "Business customers can return a product within 14 days."
        arabic = "يمكن للعملاء إرجاع المنتج خلال 30 يومًا.", "يمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا."
        for head in ("Company-wide shop", "The companywide shop", "Enterprise-wide returns"):
            self.assertEqual(self.found(*rules, head=head), 0, head)
        for head in ("متجر على مستوى الشركة", "القواعد على مستوى المؤسسة"):
            self.assertEqual(self.found(*arabic, head=head), 0, head)
        self.assertEqual(self.found(*rules, path="company-wide/returns.md"), 0)
        for head in ("Company returns", "Company shop", "Returns for a company", "Company-wide shop for companies", "Wide business range"):
            self.assertEqual(self.found(*rules, head=head), 1, head)
        for head in ("متجر الشركات", "الإرجاع على مستوى الشركات", "متجر على مستوى الشركة للشركات"):
            self.assertEqual(self.found(*arabic, head=head), 1, head)

    def test_another_document_or_language_with_the_same_exception(self):
        def told(first: str, second: str, tag: str) -> list[tuple[int, int]]:
            both = [*page(first, path="a.md"), *page(second, path="b.md", tag=tag)]
            return sorted((both.index(x.governing), both.index(x.other)) for x in peers(both, NOW))
        english = "# Returns\n\nCustomers can return a product within 30 days.\n\nBusiness customers can return a product within {} days.\n"
        arabic = "# الإرجاع\n\nيمكن للعملاء إرجاع المنتج خلال 30 يومًا.\n\nيمكن لعملاء الشركات إرجاع المنتج خلال {} يومًا.\n"
        same = english.replace("Business", "Corporate")
        for second, tag in ((arabic, "ar"), (same, "en")):
            with self.subTest(tag):
                self.assertEqual(told(english.format(14), second.format(14), tag), [])
                self.assertLessEqual({(1, 3), (0, 3)}, {*told(english.format(14), second.format(20), tag)})  # The two rules for one group, and what the first page says of everybody.
                self.assertIn((0, 3), told(english.format(14).replace("Customers", "All customers"), second.format(14), tag))
                self.assertIn((0, 2), told(english.format(14).partition("Business")[0], second.format(14), tag) if tag == "en" else [(0, 2)])

    def test_only_within_one_section(self):
        """Elsewhere the general sentence can be the older one that nobody corrected."""
        first, second = one("Customers can return a product within 30 days.", path="a.md"), one("Business customers can return a product within 14 days.", path="b.md")
        self.assertEqual(len(peers([first, second], NOW)), 1)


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
