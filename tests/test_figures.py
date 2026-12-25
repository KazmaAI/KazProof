"""Figures without a basis, dates that have passed, and recorded runs that measured something else."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.compare.figures import inspect, measured, unlike
from kazproof.compare.matching import Passage
from kazproof.evidence.stated import Glossary, passage_of, read_page
from kazproof.extract.documents import read
from support.collections import figure_differences
from support.project import ProjectCase, rule_toml, source_toml
from kazproof.project import load_project
from kazproof.storage.store import Store

NOW = "2027-07-02T00:00:00Z"
RUN = {"name": "renewals", "method": "count", "outcome": "measured", "performed_at": "2027-05-20T10:00:00Z", "revision": "3.1.4", "population": "1,200 customers", "value": 82, "unit": "percent"}


def page(text: str, tag: str = "en") -> list[Passage]:
    found = read_page(read(text.encode("utf-8"), "text/markdown", "page.md"), tag, Glossary(()), "sample")
    return [passage_of(f"help/page.md#{n}", item.claim, Glossary(()), source="help", path="page.md", place=n) for n, item in enumerate(found.items)]


def doubts(text: str, tag: str = "en", moment: str = NOW, **options) -> list[str]:
    return [d.aspect for x in inspect(page(text, tag), moment, **options)[0] for d in x.differences]


class CollectionTests(unittest.TestCase):
    """Labelled statements. The first run on each set is recorded in evidence/S05.md."""

    def check(self, name: str, allowed: tuple[str, ...] = ()) -> None:
        wrong, statements = figure_differences(name)
        self.assertGreater(statements, 30)
        self.assertEqual([x for x in wrong if not x.startswith(allowed or "\0")], [])
        self.assertEqual(len(wrong), len(allowed), wrong)

    def test_development_set(self):
        self.check("figures.toml")

    def test_second_set(self):
        self.check("figures-check.toml")

    def test_unseen_set_keeps_its_known_difference(self):
        self.check("figures-unseen.toml", ("يتحقق 71% من الصيادلة من المخزون عبر الهاتف.",))  # The pack does not know the plural of `pharmacist`.


class BasisTests(unittest.TestCase):
    def test_every_part_of_a_basis_counts(self):
        for text, expected in (
                ("82% of 1,200 customers renewed in May 2027.", []),
                ("82% of customers renewed in May 2027.", ["population"]),
                ("82% of 1,200 customers renew.", ["date"]),
                ("Exports were 40% faster than in version 2 in May 2027.", []),
                ("Exports were 40% faster in May 2027.", ["reference"]),
                ("Exports are 40% faster than before.", ["reference", "date"]),
                ("The median export takes 9 seconds (version 3.1, May 2027).", []),
                ("The median export takes 9 seconds (May 2027).", ["revision"])):
            with self.subTest(text):
                self.assertEqual(doubts(text), expected)

    def test_a_basis_is_only_borrowed_from_the_same_section_and_group(self):
        asked = "In May 2027 we asked 400 teams."
        self.assertEqual(doubts(f"{asked} 64% of teams export weekly."), [])
        self.assertEqual(doubts(f"{asked} 64% of invoices are paid late."), ["population", "date"])
        self.assertEqual(doubts(f"# A\n\n## Survey\n\n{asked}\n\n## Exports\n\n64% of teams export weekly."), ["population", "date"])
        self.assertEqual(doubts(f"# Survey\n\n{asked}\n\n## Exports\n\n64% of teams export weekly."), [])

    def test_what_nobody_measures_needs_no_basis(self):
        for text in ("Save 20% with a yearly plan.", "VAT is 5%.", "A warning appears at 80% of the limit.", "At least 95% of requests must be answered in two days.",
                     "We guarantee 99.9% uptime.", "The fee is 2% of the price.", "Exports are kept for 30 days.", "Zoom to 150%."):
            with self.subTest(text):
                self.assertEqual(doubts(text), [])

    def test_arabic_words_inside_other_words(self):
        """`Usually` stands in `return`, `limit` in `one`, `guarantees` in `contains` and `grew` in `while`. What is written together with a word still belongs to it."""
        for text, kind in (("يمكن للعملاء إعادة الطرد خلال 14 يومًا.", ""), ("تستغرق إعادة التشغيل 5 دقائق.", ""), ("بينما يحصل الأعضاء على خصم بنسبة 20%، يدفع الآخرون السعر.", ""),
                           ("يمكنك المحاولة 3 مرات قبل قفل الحساب.", ""), ("نرسل التقرير مرتين في الأسبوع.", ""), ("الحد الأقصى للمتوسط 3 دقائق.", ""),
                           ("يستغرق الرد عادةً 14 دقيقة.", "performance"), ("وعادةً ما يستغرق الرد 14 دقيقة.", "performance"), ("يستغرق طلب واحد في المتوسط 3 أيام.", "performance"),
                           ("يتضمن التقرير متوسط الانتظار وهو 3 دقائق.", "performance"), ("الإصدار الجديد أسرع مرتين من القديم.", "change"), ("الإصدار الجديد أسرع بثلاث مرات.", "change"),
                           ("وارتفعت المبيعات بنسبة 20%.", "change"), ("تبلغ الدقة 95%.", "score")):
            with self.subTest(text):
                self.assertEqual(measured(Passage("x", "help", "page.md", text, "ar"))[0], kind)

    def test_a_statement_with_a_recorded_run_is_left_to_the_evaluation(self):
        found = page("82% of customers renew.")
        self.assertEqual(len(inspect(found, NOW)[0]), 1)
        self.assertEqual(inspect(found, NOW, proven=frozenset({found[0].id}))[0], [])


class CrowdTests(unittest.TestCase):
    """How many there are, how often something is reached and how fast most of them are: somebody has to have counted that."""

    def test_what_somebody_has_to_have_counted(self):
        for text, tag, expected in (("Most shops are ready to sell within 20 minutes.", "en", ["population", "date"]), ("More than 4,000 shops work with us every day.", "en", ["date"]), ("Last year we reached 99.9%.", "en", ["date"]),
                                    ("تصبح معظم المتاجر جاهزة للبيع خلال 20 دقيقة.", "ar", ["population", "date"]), ("يعمل أكثر من 4,000 متجر معنا كل يوم.", "ar", ["date"]), ("بلغنا في العام الماضي 99.9%.", "ar", ["date"])):
            with self.subTest(text):
                self.assertEqual(doubts(text, tag), expected)

    def test_a_limit_a_price_a_target_and_a_promise_are_decided(self):
        for text, tag in (("We promise an availability of 99.5% in every month.", "en"), ("Registered charities pay 30% less for every yearly plan.", "en"), ("Up to 500 people can attend.", "en"), ("You can import more than 1,000 rows.", "en"),
                          ("Most plans cost $20.", "en"), ("There are 3 shops in the hall.", "en"), ("© 2026 Friends of the library", "en"), ("نعدك بأن تكون الخدمة متاحة 99.5% من كل شهر.", "ar"), ("نرد نصف الثمن إذا تأخرت الحافلة 60 دقيقة.", "ar")):
            with self.subTest(text):
                self.assertEqual(doubts(text, tag), [])

    def test_a_value_that_a_document_decides_needs_no_source(self):
        found = page("82% of customers renew.")
        self.assertEqual(inspect(found, NOW, decided=frozenset({found[0].id}))[0], [])


class NotationTests(unittest.TestCase):
    """A date whose day and month nobody can tell apart is a question."""

    def test_day_and_month(self):
        for text, tag, expected in (("The next check is on 04/05/2028.", "en", ["notation"]), ("موعد الصيانة القادمة 04/05/2028.", "ar", ["notation"]), ("The next check is on 04/05/2028 (4 May 2028).", "en", []), ("The next check is on 24/05/2028.", "en", []),
                                    ("The next check is on 04/05/2028.\n\nPrices hold on 31/12/2028.", "en", []), ("The next check is on 4 May 2028.", "en", [])):
            with self.subTest(text):
                self.assertEqual(doubts(text, tag), expected)


class TimeTests(unittest.TestCase):
    def test_a_notice_that_names_its_own_period(self):
        """It never read as current. `The offer ends on 30 June` is the control."""
        for text, tag, aspect in (("From 2 May 2026 to 23 June 2026 the lift is out of order.", "en", "over"), ("المصعد متوقف عن العمل من 2 مايو 2026 إلى 23 يونيو 2026.", "ar", "over"), ("The offer ends on 30 June 2026.", "en", "ended"),
                                   ("From 5 May 2026 to 9 June 2026 the bridge is closed.", "en", "over"), ("The bridge is closed until 9 June 2026.", "en", "ended"), ("The bridges are closed until 9 June 2026.", "en", "ended"), ("The bridge closed on 9 June 2026.", "en", None), ("The bridge was closed until 9 June 2026.", "en", None)):  # Told as history.
            with self.subTest(text):
                self.assertEqual([(x.kind, x.differences[0].aspect) for x in inspect(page(text, tag), NOW)[0]], [("stale", aspect)] if aspect else [])

    def test_a_date_passes_at_the_end_of_its_day(self):
        text = "The offer ends on 30 June 2027."
        found, until = inspect(page(text), "2027-06-30T23:59:59Z")
        self.assertEqual((found, until), ([], "2027-07-01T00:00:00Z"))
        found, until = inspect(page(text), "2027-07-01T00:00:00Z")
        self.assertEqual(([(x.differences[0].aspect, x.differences[0].other, x.since) for x in found], until), ([("ended", "2027-06-30", "2027-07-01T00:00:00Z")], None))

    def test_history_is_not_stale(self):
        for text in ("The offer ended on 30 June 2027.", "Version 2 was supported until 1 May 2027.", "Accounts created before 1 January 2027 keep the old limit."):
            with self.subTest(text):
                self.assertEqual(doubts(text), [])

    def test_age_needs_a_limit(self):
        text = "As of June 2026, Basic costs $12 per month."
        self.assertEqual(doubts(text), [])
        self.assertEqual(doubts(text, max_age=365), ["age"])
        self.assertEqual(doubts(text, max_age=400), [])
        self.assertEqual(inspect(page(text), NOW, max_age=400)[1], "2027-08-05T00:00:00Z")

    def test_a_page_that_ended_is_reported_once(self):
        text = "---\neffective_date: 2026-01-01\nexpires: 2027-01-01\n---\n# Prices\n\nBasic costs $12 per month.\n\nPro costs $29 per month.\n"
        found = [replace(p, scope=replace(p.scope, effective_to="2027-01-01T00:00:00Z")) for p in page(text)]
        self.assertEqual([d.aspect for x in inspect(found, NOW)[0] for d in x.differences], ["page"])
        self.assertEqual(inspect(found, NOW, replaced=frozenset(p.id for p in found))[0], [])
        self.assertEqual(inspect([replace(p, state="archived") for p in found], NOW)[0], [])


class RunTests(unittest.TestCase):
    """An equal value of another population, date or version proves nothing."""

    def why(self, text: str, tag: str = "en", **changes) -> str:
        return unlike(page(text, tag)[0], {**RUN, **changes})

    def test_the_run_has_to_measure_what_the_statement_tells(self):
        text = "82% of 1,200 customers renewed in May 2027 (version 3.1)."
        self.assertEqual(self.why(text), "")
        for changes, told in (({"population": "900 customers"}, "counts 1,200"), ({"population": None}, "names no population"), ({"performed_at": "2027-06-01T00:00:00Z"}, "May 2027"),
                              ({"revision": "3.2"}, "version 3.1"), ({"revision": "8c1f2ab"}, "version 3.1")):
            with self.subTest(changes):
                self.assertIn(told, self.why(text, **changes))
        self.assertEqual(self.why(text, revision="8c1f2ab", scope={"version": "3.1"}), "")
        self.assertNotEqual(self.why("بلغت الدقة 82% على 1200 رسالة في أبريل 2027.", "ar"), "")
        self.assertEqual(self.why("بلغت الدقة 82% على 1200 رسالة في مايو 2027.", "ar"), "")

    def test_a_version_after_than_is_the_reference(self):
        self.assertEqual(self.why("Exports are 40% faster than in version 2."), "")

    def test_other_dates_and_numbers_are_not_compared(self):
        self.assertEqual(self.why("The plan of 5 January 2026 includes 3 projects."), "")


class WorkspaceTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.page("82% of customers renew their plan.", "The offer ends on 30 June 2027.", "Exports are kept for 30 days.")
        self.configure(source_toml("help"))
        self.cli("init", self.config)

    def page(self, *lines: str, name: str = "data") -> None:
        self.write(f"help/{name}.md", "# Facts\n\n" + "\n\n".join(lines) + "\n")

    def compared(self, *args, code: int | None = None) -> dict[tuple[str, str], dict]:
        return {(x["relation"], (x["other"] or x["governing"])["text"]): x for x in self.result("compare", self.config, *args, code=code)["comparisons"]}

    def problems(self) -> list:
        with Store.open(load_project(self.config).state) as store:
            return store.problems()

    def test_a_period_that_is_over_comes_last(self):
        self.page("From 2 May 2027 to 23 June 2027 the lift is out of order.", "The offer ends on 30 June 2027.", "The next check is on 04/05/2028.")
        told = self.cli("compare", self.config, code=1)
        self.assertIn("this period is over, it lasted from 2027-05-02 to 2027-06-23", told)
        self.assertIn("does not say whether the day or the month comes first", told)
        self.assertNotIn("2027-06-23 and reads as current", told)
        self.assertEqual([x["differences"][0]["aspect"] for x in self.result("compare", self.config, code=1)["comparisons"]], ["ended", "notation", "over"])

    def test_pages_without_a_governing_document(self):
        found = self.compared(code=1)
        self.assertEqual({k: ([d["aspect"] for d in x["differences"]], x["rule"], x["question"]) for k, x in found.items()}, {
            ("basis", "82% of customers renew their plan."): (["population", "date"], None, "measurement"),
            ("stale", "The offer ends on 30 June 2027."): (["ended"], None, "publication")})
        text = self.cli("compare", self.config, code=1)
        for part in ("No document governs these pages", "does not say how many were counted, when it was measured", "it ended on 2027-06-30 and reads as current"):
            self.assertIn(part, text)
        self.assertEqual(self.problems(), [])

    def test_the_sentence_above_a_table_is_its_basis(self):
        table = "| Task | Average time |\n| --- | --- |\n| Import | 4 seconds |\n| Export | 9 seconds |"
        self.page(table)
        self.assertEqual({k for k, _ in self.compared()}, {"basis"})
        self.page("The following table shows times measured in May 2027 with version 4.1.", table)
        self.assertEqual(self.compared(), {})

    def test_time_alone_brings_a_date_up(self):
        self.assertEqual({k for k, _ in self.compared("--as-of", "2027-06-30T12:00:00Z")}, {"basis"})
        self.assertEqual({k for k, _ in self.compared("--as-of", "2027-06-30T23:00:00Z")}, {"basis"})
        report = self.result("watch", self.config, "--as-of", "2027-07-01T00:00:00Z", code=None)
        self.assertEqual([x["relation"] for x in report["comparisons"]], ["stale"])

    def test_time_alone_ends_a_deadline_and_ages_a_figure(self):
        """Neither date is part of the scope of its statement."""
        self.page("Registration closes on 30 June 2027.", "As of 1 June 2027, Basic costs $12 per month.")
        self.write("project.toml", self.config.read_text(encoding="utf-8") + "\n[figures]\nmax_age_days = 30\n")
        self.assertEqual(self.compared("--as-of", "2027-06-30T12:00:00Z", code=0), {})
        for moment, new in (("2027-06-30T23:59:59Z", []), ("2027-07-01T00:00:00Z", ["ended"]), ("2027-07-01T23:59:59Z", []), ("2027-07-02T00:00:00Z", ["age"]), ("2027-08-01T00:00:00Z", [])):
            report = self.result("watch", self.config, "--as-of", moment, code=None)
            self.assertEqual([x["differences"][0]["aspect"] for x in report["comparisons"]], new, moment)

    def test_another_age_limit_counts_at_once(self):
        self.page("As of 1 March 2027, Basic costs $12 per month.")
        text = self.config.read_text(encoding="utf-8")
        for limit, expected in ((365, []), (30, ["stale"]), (365, [])):
            self.write("project.toml", f"{text}\n[figures]\nmax_age_days = {limit}\n")
            self.assertEqual([k for k, _ in self.compared()], expected, limit)

    def test_an_answer_holds_until_the_statement_changes(self):
        found = self.compared()
        idents = [x["comparison"] for x in found.values()]
        self.cli("review", "accept", self.config, idents[0], "--reason", "fine", "--actor", "rana", code=2)
        self.assertIn("has no pair", self.stderr)
        self.cli("review", "dismiss", self.config, *idents, "--reason", "marketing agreed", "--actor", "rana")
        self.assertEqual(self.compared(code=0), {})
        self.page("New first line.", "82% of customers renew their plan.", "The offer ends on 30 June 2027.")
        self.assertEqual(self.compared(code=0), {})
        self.page("83% of customers renew their plan.", "The offer ends on 30 June 2027.")
        self.assertEqual(list(self.compared(code=1)), [("basis", "83% of customers renew their plan.")])
        self.page("83% of 1,200 customers renewed in May 2027.", "The offer ends on 30 June 2027.")
        self.assertEqual(self.compared(code=0), {})

    def test_pages_that_contradict_each_other(self):
        self.page("The Pro plan costs $29 per month.", name="prices")
        self.page("The Pro plan costs €29 per month.", name="order")
        found = self.compared()
        self.assertEqual([[d["aspect"] for d in x["differences"]] for (k, _), x in found.items() if k == "disagreement"], [["currency"]])
        self.page("The Pro plan costs $29 per month.", name="order")
        self.assertNotIn("disagreement", {k for k, _ in self.compared()})

    def test_a_rule_reports_its_own_pairs_once(self):
        self.write("policy/rules.md", "# Rules\n\nChat messages are deleted after 30 days.\n\n90% of requests are answered within one day.\n")
        self.page("Chat messages are deleted after 90 days.", "The Pro plan costs $29 per month.", name="one")
        self.page("The Pro plan costs $39 per month.", name="two")
        self.write("blog/news.md", "# News\n\nThe Pro plan costs $49 per month.\n")
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("help"), source_toml("blog"),
                       rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True))
        found = [(x["relation"], x["rule"]) for x in self.result("compare", self.config, "--relation", "conflict", "--relation", "disagreement", code=None)["comparisons"]]
        self.assertEqual(sorted(found, key=str), [("conflict", "policy"), ("disagreement", "policy"), ("disagreement", None), ("disagreement", None)])
        self.assertNotIn(("basis", "90% of requests are answered within one day."), self.compared())  # A policy states a duty, not a result.

    def test_a_later_edition_ends_the_earlier_one_quietly(self):
        head = "---\ndocument_id: P-1\neffective_date: {}\nversion: {}\n---\n# Prices\n\n"
        self.write("help/old.md", head.format("2026-01-01", 1) + "Basic costs $12 per month.\n")
        self.write("help/new.md", head.format("2027-01-01", 2) + "Basic costs $14 per month.\n")
        self.assertEqual({t for _, t in self.compared()}, {"82% of customers renew their plan.", "The offer ends on 30 June 2027."})

    def test_a_statement_of_an_earlier_edition_does_not_ask_for_evidence(self):
        """It ended before the day of the check. The report and the list of what lacks evidence knew that, and the totals and the overview counted it as open."""
        head = "---\ndocument_id: P-1\neffective_date: {}\nversion: {}\n---\n# Exports\n\n"
        self.page("Exports are kept for 30 days.")
        self.write("help/old.md", head.format("2026-01-01", 1) + "Exports were kept for 60 days.\n")
        counts = {}
        for edition, day in (("ended", "2027-01-01"), ("still valid", "2028-01-01")):
            self.write("help/new.md", head.format(day, 2) + "Read the list.\n")
            self.compared()
            state = self.result("audit", self.config, code=None)["state"]
            counts[edition] = state["unlinked"], state["set_aside"]
            blocked = {b["reason"]: b["count"] for b in self.result("baseline", "freeze", self.config, code=None)["blockers"]}
            self.assertEqual(blocked["statements without evidence"], state["unlinked"], edition)
            self.assertEqual(self.result("status", self.config, code=None)["standing"]["unlinked"], state["unlinked"], edition)
        self.assertEqual(counts["ended"][1] - counts["still valid"][1], 1, counts)
        self.assertEqual(counts["still valid"][0] - counts["ended"][0], 1, counts)

    def test_a_page_that_nobody_should_follow_needs_no_evidence(self):
        text = "\n---\n# Exports\n\nExports were kept for 60 days.\n"
        self.page("Exports are kept for 30 days.")
        counts = {}
        for state in ("current", "archived", "draft"):
            self.write("help/other.md", f"---\nstatus: {state}{text}")
            self.compared()
            standing = self.result("audit", self.config, code=None)["state"]
            counts[state] = standing["unlinked"], standing["set_aside"]
            blocked = {b["reason"]: b["count"] for b in self.result("baseline", "freeze", self.config, code=None)["blockers"]}
            self.assertEqual(blocked["statements without evidence"], counts[state][0], state)
        self.assertEqual(counts, {"current": (2, 0), "archived": (1, 1), "draft": (1, 1)})

    def test_a_baseline_waits_for_open_figures(self):
        self.compared()
        self.cli("audit", self.config, code=None)
        reasons = {b["reason"] for b in self.result("baseline", "freeze", self.config, code=None)["blockers"]}
        self.assertIn("differences, figures or dates in documents that nobody reviewed", reasons)

    def test_configuration(self):
        text = self.config.read_text(encoding="utf-8")
        for value in ("0", "-1", '"30"', "true", "40000", "1.5"):
            self.write("project.toml", f"{text}\n[figures]\nmax_age_days = {value}\n")
            self.cli("compare", self.config, code=2)
            self.assertIn("figures.max_age_days", self.stderr)
        self.write("project.toml", f"{text}\n[figures]\nmax_age = 3\n")
        self.cli("compare", self.config, code=2)


CLAIMS = """schema = 1

[[selectors]]
id = "run"
source = "runs"
path = "results.json"
form = "receipt"
key = "renewals"

[[claims]]
id = "renewals"
text = "82% of 1,200 customers renewed in May 2027."
language = "en"
subject = "renewals"
operator = "eq"
value = 82
unit = "percent"
question = "measurement"
evidence = ["run"]

[[claims.occurrences]]
source = "help"
path = "data.md"
"""


class RecordedRunTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write("help/data.md", "# Facts\n\n82% of 1,200 customers renewed in May 2027.\n")
        self.claims = self.write("claims.toml", CLAIMS)
        self.record()
        self.setting()
        self.cli("init", self.config)

    def setting(self, extra: str = "") -> None:
        self.configure(source_toml("help"), source_toml("runs", role="measurement"), rules=extra)

    def record(self, **changes) -> None:
        self.write("runs/results.json", json.dumps({"format": "kazproof.receipts", "schema": 1, "receipts": [{k: v for k, v in {**RUN, **changes}.items() if v is not None}]}))

    def verdict(self, *args) -> tuple[str, str]:
        self.cli("claims", self.config, self.claims, code=None)
        self.cli("audit", self.config, *args, code=None)
        with Store.open(load_project(self.config).state) as store:
            (decision,) = store.heads("decision")
            return decision.verdict, decision.reason

    def test_a_run_that_somebody_names_later_is_a_basis(self):
        """That changes no statement, but the figure is no open question any more. If the link is taken back, it is one again."""
        self.write("help/data.md", "# Facts\n\n82% of customers renewed.\n")
        self.cli("compare", self.config, code=None)
        waits = lambda: [x["text"] for x in self.result("review", "list", self.config)["items"] if x["kind"] == "comparison"]  # noqa: E731
        self.cli("audit", self.config, code=None)
        self.assertEqual(waits(), ["82% of customers renewed."])
        claim = self.result("statements", self.config)["statements"][0]["claim"]
        self.cli("review", "link", self.config, claim, "--source", "runs", "--path", "results.json", "--run", "renewals", "--question", "measurement", "--reason", "x", "--actor", "rana")
        self.cli("audit", self.config, code=None)
        self.assertEqual(waits(), [])
        self.cli("review", "unlink", self.config, claim, "--question", "measurement", "--reason", "x", "--actor", "rana")
        self.cli("audit", self.config, code=None)
        self.assertEqual(waits(), ["82% of customers renewed."])

    def test_only_a_run_with_the_same_basis_supports_a_figure(self):
        self.assertEqual(self.verdict()[0], "supported")
        for changes, verdict, told in (({"value": 71}, "contradicted", "71"), ({"population": "900 customers"}, "insufficient", "900 customers"), ({"performed_at": "2027-06-20T10:00:00Z"}, "insufficient", "2027-06-20"),
                                       ({"population": "900 customers", "value": 71}, "insufficient", "900 customers"), ({"scope": {"language": "ar"}}, "insufficient", "scope"), ({}, "supported", "82")):
            with self.subTest(changes):
                self.record(**changes)
                found = self.verdict()
                self.assertEqual(found[0], verdict, found)
                self.assertIn(told, found[1])

    def test_a_run_gets_too_old(self):
        self.setting("[figures]\nmax_age_days = 60\n")
        self.assertEqual(self.verdict("--as-of", "2027-07-19T09:59:59Z")[0], "supported")
        self.assertEqual(self.result("watch", self.config, "--as-of", "2027-07-19T09:59:59Z")["assessed"], 0)  # A run without a change reads nothing.
        report = self.result("watch", self.config, "--as-of", "2027-07-19T10:00:00Z", code=None)
        self.assertEqual([(x["before"], x["after"]) for x in report["direct"]], [("supported", "insufficient")])
        self.assertIn("too old since 2027-07-19", report["direct"][0]["reason"])

    def test_another_age_limit_decides_again(self):
        self.verdict()
        for limit, after in ((30, "insufficient"), (365, "supported")):
            self.setting(f"[figures]\nmax_age_days = {limit}\n")
            report = self.result("watch", self.config, code=None)
            self.assertEqual([x["after"] for x in report["direct"]], [after], limit)

    def test_a_baseline_keeps_the_age_it_was_decided_with(self):
        self.setting("[figures]\nmax_age_days = 60\n")
        self.verdict()
        self.cli("baseline", "freeze", self.config, code=None)
        self.setting()
        self.assertTrue(self.result("baseline", "verify", self.config, code=None)["verified"])

    def test_the_figure_is_not_listed_while_a_run_is_linked(self):
        self.write("help/data.md", "# Facts\n\n82% of customers renew.\n")
        self.claims.write_text(CLAIMS.replace("82% of 1,200 customers renewed in May 2027.", "82% of customers renew."), encoding="utf-8")
        self.assertEqual(self.verdict()[0], "supported")
        found = self.result("compare", self.config, code=None)["comparisons"]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
