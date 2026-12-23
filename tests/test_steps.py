"""What a report asks people to decide next, and what it tells about causes and their corrections."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.permissions import DETAILS, Sharing
from kazproof.report import view
from kazproof.report.compose import Composer
from kazproof.report.document import Heading, Table, spoken, texts
from kazproof.report.machine import tables
from kazproof.report.select import select
from kazproof.report.share import share
from support import invented
from support.causes import DAYS
from test_verifying import VerifyCase

ACTIVE = ("candidate", "confirmed", "disputed")


def given(cause: str = "", correction: str = "", status: str = "triaged", left: bool = False) -> view.Report:
    """Two findings of one cause, or of none. The third finding of the report is closed."""
    report = invented.report(3)
    findings = tuple(replace(f, status="closed" if f.cause is None else status, cause=f.cause and (f.cause if cause else None)) for f in report.findings)
    done = replace(report.causes[0].correction, status=correction, outstanding=(findings[1].places[0],) if left else ()) if correction else None
    return view.verify(view.counted(replace(report, findings=findings, causes=(replace(report.causes[0], status=cause, correction=done),) if cause else ())))


def kinds(report: view.Report) -> list[tuple[str, int]]:
    return [(d.kind, len(d.findings)) for d in view.decisions(report)]


class DecisionTests(unittest.TestCase):
    def test_what_has_to_be_decided(self):
        """Only what a person can do now. The rest is work, or it is done."""
        cases = [(given(status="open"), [("triage", 1)] * 2), (given(status="awaiting_verification"), [("verify", 1)] * 2)]
        cases += [(given(status=x), []) for x in ("triaged", "proposed", "applied", "deferred", "accepted", "closed", "withdrawn")]
        cases += [(given("confirmed", status=x), y) for x, y in (("triaged", []), ("open", [("triage", 2)]), ("awaiting_verification", [("verify", 2)]))]
        cases += [(given("disputed"), [("dispute", 2)]), (given("disputed", status="closed"), [])]
        cases += [(given("confirmed", "proposed", "proposed"), [("approve", 2)]), (given("confirmed", "approved", "proposed"), []), (given("confirmed", "rejected"), [])]
        cases += [(given("confirmed", "applied", "applied", left=True), []), (given("confirmed", "awaiting_verification", "awaiting_verification"), [("verify", 2)]), (given("confirmed", "failed"), []), (given("confirmed", "reopened", "open"), [("triage", 2)])]
        cases += [(given("confirmed", "awaiting_verification", "awaiting_verification", left=True), []), (given("resolved", "verified", "closed"), [])]
        for number, (report, expected) in enumerate(cases):
            with self.subTest(number, cause=[(c.status, c.correction and c.correction.status) for c in report.causes], status=report.findings[1].status):
                self.assertEqual(kinds(report), expected)
                self.assertEqual(report.count("decisions"), len(expected))

    def test_what_is_read_together_is_one_decision(self):
        """Four copies of a statement with one piece of evidence are not four questions."""
        report = invented.report(60, shared=60, places=1)
        one = [d for d in view.decisions(report) if d.kind == "triage"]
        alike = {(f.owner, f.type, f.questions) for f in report.findings if f.status == "open" and not f.differences and not f.cause}
        self.assertEqual(len([d for d in one if not d.findings[0].differences and not d.findings[0].cause]), len(alike))
        self.assertGreater(max(len(d.findings) for d in one), 1)
        self.assertEqual(Counter(f.id for d in one for f in d.findings), Counter(f.id for f in report.findings if f.status == "open"), "each open finding once")

    def test_the_page_has_one_row_for_each(self):
        report = invented.report(72)
        for language, title in (("en", "Next decisions"), ("ar", "القرارات المطلوبة")):
            blocks = Composer(report, language).detailed().blocks
            at = next(n for n, b in enumerate(blocks) if isinstance(b, Heading) and b.anchor == "decisions")
            self.assertEqual((blocks[at].text if isinstance(blocks[at].text, str) else "".join(map(str, blocks[at].text)), len(blocks[at + 1].rows)), (title, report.count("decisions")))
            self.assertIsInstance(blocks[at + 1], Table)

    def test_nothing_to_decide(self):
        report = given("confirmed")
        blocks = Composer(report, "en").detailed().blocks
        at = next(n for n, b in enumerate(blocks) if isinstance(b, Heading) and b.anchor == "decisions")
        self.assertIn("Nobody has to decide anything now.", str(blocks[at + 1]))
        self.assertNotIn("Next decisions", str(Composer(report, "en").brief()), "an empty row helps nobody")

    def test_a_replaced_cause_is_history(self):
        """The findings of a cause that was split belong to its parts."""
        for status in ("split", "merged", "withdrawn"):
            report = given("confirmed")
            report = view.counted(replace(report, causes=(replace(report.causes[0], status=status),), findings=tuple(replace(f, cause=None) for f in report.findings)))
            self.assertEqual(report.count("causes"), 0)
            self.assertFalse(any(isinstance(b, Heading) and b.anchor == "causes" for b in Composer(report, "en").detailed().blocks))

    def test_what_is_settled_comes_last(self):
        """The first row is the worst cause that still needs somebody."""
        report = invented.report(72)
        causes = tuple(replace(c, status="resolved" if n % 2 else "confirmed") for n, c in enumerate(reversed(report.causes)))
        report = view.counted(replace(report, causes=causes))
        blocks = Composer(report, "en").detailed().blocks
        at = next(n for n, b in enumerate(blocks) if isinstance(b, Heading) and b.anchor == "causes")
        shown = [row.ident for row in blocks[at + 2].rows]
        state = {c.id: c.status for c in causes}
        worst = {c.id: min(("Critical", "High", "Medium", "Low").index(f.severity) for f in report.findings if f.cause == c.id) for c in causes}
        self.assertEqual(sorted(shown), sorted(c.id for c in causes if c.findings))
        self.assertGreater(len(set(worst.values())), 1)
        self.assertEqual([(state[c] == "resolved", worst[c]) for c in shown], sorted((state[c] == "resolved", worst[c]) for c in shown))

    def test_a_part_of_a_report_counts_its_own_decisions(self):
        report = invented.report(72)
        part = select(report, {"owner": ["docs"]})
        self.assertEqual(part.count("decisions"), len(list(view.decisions(part))))
        self.assertLess(part.count("decisions"), report.count("decisions"))
        places = {p.id for p in part.places}
        self.assertLessEqual({p for c in part.causes if c.correction for p in c.correction.outstanding}, places)


class RowTests(unittest.TestCase):
    """What a reader sees about a cause, in the page and in the tables."""

    @classmethod
    def setUpClass(cls):
        cls.report = invented.report(13)

    def block(self, report: view.Report, name: str, brief: bool = False) -> list:
        blocks = (Composer(report, "en").brief() if brief else Composer(report, "en").detailed()).blocks
        at = next((n for n, b in enumerate(blocks) if isinstance(b, Heading) and b.anchor == name), None)
        end = next((n for n, b in enumerate(blocks) if at is not None and n > at and isinstance(b, Heading) and b.level <= 2), len(blocks))
        return blocks[at:end] if at is not None else []

    def said(self, blocks: list) -> str:
        return "\n".join(spoken(t, "ltr") for b in blocks for t in texts(b))

    def rows(self, report: view.Report, name: str) -> list[list[str]]:
        return [[spoken(c, "ltr") for c in row.cells] for b in self.block(report, name) if isinstance(b, Table) for row in b.rows]

    def with_cause(self, **change) -> view.Report:
        """The report with its first cause changed."""
        return view.verify(view.counted(replace(self.report, causes=(replace(self.report.causes[0], **change), *self.report.causes[1:]))))

    def test_a_row_about_a_cause(self):
        places = {f.id: f.places for f in self.report.findings if f.cause == "cause:1"}
        self.assertEqual([len(p) for p in places.values()], [2, 1])
        done = view.Correction("fix:9", "applied", "Say 14 days", places["finding:1"], "lee", "kim", "ann", "Two are left")
        report = self.with_cause(title="Days", status="confirmed", since="reopened", correction=done)
        self.assertIn(["Days", "Documentation", "Confirmed · Open again", "3", "Applied · written by lee · approved by kim · verified by ann · places left: 2"], self.rows(report, "causes"))
        self.assertIn("Applied: Two are left", self.said(Composer(report, "en").detailed().blocks))
        report = self.with_cause(title="Days", status="confirmed", since=None, correction=None)
        self.assertIn(["Days", "Documentation", "Confirmed", "3", "–"], self.rows(report, "causes"))

    def test_the_same_in_a_table(self):
        found = {f.id: f.places for f in self.report.findings if f.cause == "cause:1"}
        shared = tuple(replace(f, places=found["finding:1"], answers=next(x.answers for x in self.report.findings if x.id == "finding:1"), differences=()) if f.id == "finding:2" else f for f in self.report.findings)
        done = view.Correction("fix:9", "applied", "Say 14 days", found["finding:1"], "lee", "kim", "", "Two are left")
        report = replace(self.with_cause(correction=done), findings=shared)
        table = next(t for t in tables(report) if t.name == "causes")
        row = dict(zip(table.columns, table.rows[0], strict=True))
        spots = {p.id: p.spot.label() for p in report.places}
        self.assertEqual({k: row[k] for k in ("findings", "places", "correction", "summary", "editor", "approved_by", "verifier", "reason", "outstanding")},
                         {"findings": 2, "places": 2, "correction": "applied", "summary": "Say 14 days", "editor": "lee", "approved_by": "kim", "verifier": "", "reason": "Two are left", "outstanding": "\n".join(spots[p] for p in found["finding:1"])})
        bare = next(t for t in tables(self.with_cause(correction=None)) if t.name == "causes").rows[0]
        self.assertEqual(set(bare[table.columns.index("correction"):-1]), {""})

    def test_the_figures_of_the_summary(self):
        told = self.said(self.block(self.report, "summary"))
        self.assertIn("Common causes since then", told)
        self.assertRegex(told, r"(?m)^New 1 · Open again 1 · Resolved 1$")
        still = view.counted(replace(self.report, causes=tuple(replace(c, since=None) for c in self.report.causes)))
        self.assertNotIn("Common causes since then", self.said(self.block(still, "summary")), "nothing changed")

    def test_what_an_audience_may_not_see(self):
        def shared(*left_out: str) -> view.Report:
            return share(self.report, Sharing("partners", "Help", tuple(s.name for s in self.report.sources), datetime(2100, 1, 1, tzinfo=timezone.utc), tuple(d for d in DETAILS if d not in left_out)))
        for left_out, has, columns in (((), {"causes", "decisions"}, 5), (("owners",), {"causes", "decisions"}, 4), (("open",), {"causes"}, 5), (("remarks",), set(), 0)):
            with self.subTest(left_out=left_out):
                report = shared(*left_out)
                self.assertEqual({n for n in ("causes", "decisions") if self.block(report, n)}, has)
                self.assertEqual({len(b.columns) for n in has for b in self.block(report, n) if isinstance(b, Table)}, {columns} - {0})
                summary = self.said(self.block(report, "summary"))
                self.assertEqual({n for n, t in (("causes", "Common causes"), ("decisions", "Next decisions")) if t in summary}, has)

    def test_the_most_urgent_decision_comes_first(self):
        """A dispute stops everything else, and a finding that nobody looked at can wait."""
        order = ["Settle a dispute", "Approve a correction", "Verify a correction", "Confirm a finding"]
        rows = [r[0] for r in self.rows(self.report, "decisions")]
        self.assertEqual((sorted(set(rows), key=order.index), rows), (order, sorted(rows, key=order.index)))

    def test_differences_between_pages_are_one_question_each(self):
        report = invented.report(300, shared=300)
        alone = [f for f in report.findings if f.differences and f.status == "open" and not f.cause]
        self.assertGreater(len(alone), len({f.type for f in alone}))
        self.assertEqual(sum(d.kind == "triage" and bool(d.findings[0].differences) and not d.findings[0].cause for d in view.decisions(report)), len(alone))

    def test_a_cause_without_findings_is_not_counted(self):
        """The report may leave all of them out, for example because somebody withdrew them."""
        report = replace(self.report, findings=tuple(replace(f, cause=None) if f.cause == "cause:1" else f for f in self.report.findings), causes=(replace(self.report.causes[0], findings=()), *self.report.causes[1:]))
        self.assertEqual(view.counted(report).count("causes"), self.report.count("causes") - 1)
        self.assertNotIn("cause:1", str([r.ident for b in self.block(view.counted(report), "causes") if isinstance(b, Table) for r in b.rows]))

    def test_a_place_that_nobody_knows(self):
        report = self.report
        wrong = replace(report, causes=(replace(report.causes[0], correction=replace(report.causes[0].correction, outstanding=("occurrence:none",))), *report.causes[1:]))
        self.assertEqual((view.problems(report), len(view.problems(wrong))), ([], 1))
        self.assertIn("occurrence:none", view.problems(wrong)[0])


class SharedTests(unittest.TestCase):
    """Who works on what is for colleagues. Others see it only if the permission says so."""

    def shared(self, *left_out: str) -> view.Report:
        report = invented.report(72)
        report = replace(report, causes=tuple(replace(c, correction=c.correction and replace(c.correction, id=f"fix:inside-{c.id[6:]}")) for c in report.causes))
        return share(report, Sharing("partners", "Help", tuple(s.name for s in report.sources), datetime(2100, 1, 1, tzinfo=timezone.utc), tuple(d for d in DETAILS if d not in left_out)))

    def test_names_and_words(self):
        full, anonymous = self.shared(), self.shared("people")
        self.assertTrue(all(c.correction.editor for c in full.causes if c.correction))
        self.assertEqual({(c.correction.editor, c.correction.approved_by, c.correction.verifier) for c in anonymous.causes if c.correction}, {("", "", "")})

    def test_a_name_in_the_words_of_a_correction(self):
        """Nobody but the correction itself tells that this word is the name of a person."""
        report = invented.report(12, compared=False)
        self.assertNotIn("morgan", str(report))
        done = view.Correction("fix:1", "awaiting_verification", "Say 14 days as morgan does", (), "morgan", reason="morgan was told. Ready")
        report = view.verify(view.counted(replace(report, causes=(replace(report.causes[0], correction=done), *report.causes[1:]))))
        rule = Sharing("partners", "Help", tuple(s.name for s in report.sources), datetime(2100, 1, 1, tzinfo=timezone.utc), DETAILS)
        for show, told in ((DETAILS, (done.reason, done.summary, "morgan")), (tuple(d for d in DETAILS if d != "people"), ("", "", ""))):
            shown = share(report, replace(rule, show=show)).causes[0].correction
            self.assertEqual((shown.reason, shown.summary, shown.editor), told)

    def test_words_about_a_source_that_stays_inside(self):
        """A cause that rests on a source that the audience does not get is not told at all."""
        report = invented.report(72)
        report = replace(report, causes=tuple(replace(c, rests_on=("source-1",)) for c in report.causes))
        for source, told in (("source-1", False), ("source-2", True)):
            rule = Sharing("partners", "Help", tuple(s.name for s in report.sources if s.name != source), datetime(2100, 1, 1, tzinfo=timezone.utc), DETAILS)
            shown = share(report, rule)
            self.assertEqual((bool(shown.causes), "summary1q" in str(shown), bool({f.cause for f in shown.findings} - {None})), (told,) * 3)

    def test_a_place_that_is_left_out(self):
        """Its answer rests on a source that stays inside, and so the correction cannot name it either."""
        report = invented.report(13)
        cause = next(c for c in report.causes if c.correction and c.correction.outstanding)
        where = cause.correction.outstanding[0]
        source = next(p.spot.source for p in report.places if p.id == where)
        inside = next(s.name for s in report.sources if s.name not in (source, *cause.rests_on))
        report = replace(report, answers=tuple(replace(a, rests_on=(*a.rests_on, inside)) if a.place == where else a for a in report.answers))
        for show, left in ((DETAILS, (where,)), (tuple(d for d in DETAILS if d != "conclusions"), ())):
            rule = Sharing("partners", "Help", tuple(s.name for s in report.sources if s.name != inside), datetime(2100, 1, 1, tzinfo=timezone.utc), show)
            self.assertEqual([c.correction.outstanding for c in share(report, rule).causes if c.id == cause.id], [left])

    def test_new_names_for_the_places_that_are_left(self):
        full, numbered = self.shared(), self.shared("ids")
        left = [c.correction for c in full.causes if c.correction and c.correction.outstanding]
        self.assertTrue(left)
        places = {p.id: p for p in numbered.places}
        here = [c.correction for c in numbered.causes if c.correction and c.correction.outstanding]
        self.assertEqual([[places[p].text for p in d.outstanding] for d in here], [[next(x.text for x in full.places if x.id == p) for p in d.outstanding] for d in left])
        self.assertFalse({c.correction.id for c in full.causes if c.correction} & {c.correction.id for c in numbered.causes if c.correction})

    def test_open_work_can_stay_inside(self):
        inside = self.shared("open")
        self.assertTrue(inside.causes)
        self.assertEqual(({c.correction for c in inside.causes}, inside.count("decisions")), ({None}, 0))
        blocks = Composer(inside, "en").detailed().blocks
        self.assertFalse(any(isinstance(b, Heading) and b.anchor == "decisions" for b in blocks))

    def test_a_cause_without_remarks(self):
        bare = self.shared("remarks")
        self.assertEqual((bare.causes, bare.count("causes"), bare.count("decisions")), ((), 0, 0))


class RealTests(VerifyCase):
    def look(self, *args: str) -> view.Report:
        return view.from_wire(self.result("report", self.config, *args)["report"])

    def told(self, report: view.Report) -> tuple:
        (cause,) = [c for c in report.causes if c.title == DAYS]
        done = cause.correction
        return cause.status, cause.since, done and (done.status, done.editor, done.approved_by, done.verifier, len(done.outstanding)), dict(report.total("decisions", "kind").counts)

    def test_a_correction_from_its_proposal_to_its_end(self):
        """The other two findings of the guide stay open all the time."""
        self.evaluate()
        start = self.result("baseline", "freeze", self.config, "--reason", "Before")["baseline"]["id"]
        self.assertEqual(self.look().total("decisions", "kind").counts, {"triage": 3})
        cause = self.confirm()
        self.assertEqual(self.told(self.look()), ("confirmed", "new", None, {"triage": 2}))
        self.folder = self.base / "patches"
        self.propose(cause, "--claims", self.base / "claims.toml", "--output", self.folder, code=None)
        self.assertEqual(self.told(self.look()), ("confirmed", "new", ("proposed", "lee", "", "", 0), {"approve": 1, "triage": 2}))
        self.cli("fix", "approve", self.config, cause, "--reason", "Fine", "--actor", "kim")
        self.assertEqual(self.told(self.look()), ("confirmed", "new", ("approved", "lee", "kim", "", 0), {"triage": 2}))
        self.corrected("page-00.md")
        self.fix("applied", cause)
        self.assertEqual(self.told(self.look()), ("confirmed", "new", ("applied", "lee", "kim", "", 2), {"triage": 2}))
        self.corrected()
        self.fix("applied", cause)
        self.assertEqual(self.told(self.look()), ("confirmed", "new", ("awaiting_verification", "lee", "kim", "", 0), {"verify": 1, "triage": 2}))
        self.fix("verify", cause)
        self.assertEqual(self.told(self.look()), ("resolved", "resolved", ("verified", "lee", "kim", "ann", 0), {"triage": 2}))
        self.result("baseline", "freeze", self.config, "--reason", "Corrected")
        self.assertEqual(self.told(self.look())[:2], ("resolved", None))
        self.corrected("page-01.md", days=30)
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.told(self.look())[:2], ("confirmed", "reopened"))
        self.assertEqual(self.told(self.look("--compared-with", start))[:2], ("confirmed", "new"))

    def test_the_parts_of_a_cause_are_as_old_as_the_cause(self):
        """Somebody divides a cause. That is no new mistake, unless the cause itself is new."""
        self.evaluate()
        start = self.result("baseline", "freeze", self.config, "--reason", "Before")["baseline"]["id"]
        cause = self.confirm()
        self.result("baseline", "freeze", self.config, "--reason", "Confirmed")
        self.cli("group", "split", self.config, cause, self.members(cause)[0].id, "--reason", "One is about another plan", "--actor", "kim")
        for since, told in (((), None), (("--compared-with", start), "new")):
            report = self.look(*since)
            self.assertEqual(sorted((c.status, c.since, len(c.findings)) for c in report.causes if c.id == cause), [("split", None, 3)])
            self.assertEqual(sorted((c.status, c.since, len(c.findings)) for c in report.causes if c.id != cause), [("confirmed", told, 1), ("confirmed", told, 2)])
        with self.store() as store:
            parts = [c.id for c in store.heads("cause") if c.status == "confirmed"]
        self.cli("group", "merge", self.config, *parts, "--reason", "It is one after all", "--actor", "kim")
        for since, told in (((), None), (("--compared-with", start), "new")):
            self.assertEqual([(c.since, len(c.findings)) for c in self.look(*since).causes if c.status == "confirmed"], [(told, 3)], "two steps later")

    def test_a_place_that_moved_away(self):
        """The page has another name now and still says it. The report still names the place that the finding knew."""
        cause = self.approved()
        (self.base / "help/page-02.md").rename(self.base / "help/moved.md")
        del self.said["page-02.md"]
        self.corrected("page-00.md", "page-01.md")
        fix = self.fix("applied", cause)
        self.assertEqual(len(fix["outstanding"]), 1)
        report = self.look()
        (done,) = [c.correction for c in report.causes if c.id == cause]
        self.assertEqual((done.status, done.reason), ("applied", self.record_of(fix["id"]).reason))
        self.assertEqual([next(p for p in report.places if p.id == o).spot.label() for o in done.outstanding], ["help/page-02.md:3"])


if __name__ == "__main__":
    unittest.main()
