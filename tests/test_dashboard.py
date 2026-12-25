"""The dashboard counts what the report and the inbox count, tells the history as it was, and is one file that reaches out to nothing."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from html import unescape
import json
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import upcoming
from kazproof.app.dashboard import trend
from kazproof.report import board
from support import invented
from support.causes import DAYS
from test_approving import ApprovalCase
from test_inbox import CalendarCase, InboxCase
from test_viewing import ViewCase
from test_withheld import telling

NOW = "2027-03-20T09:00:00Z"


def task(number: int, **fields) -> board.Task:
    known = dict(id=f"cause:{number}", kind="correct", side="docs", owners=("Writers",), severity="High", text=f"Statement {number}.", language="en", place=f"help/page.md:{number}", places=1, question="behavior", person=None, without=None,
                 since="2027-03-10T09:00:00Z", commands=(f"kazproof fix propose project.toml cause:{number} --actor NAME",))
    return board.Task(**{**known, **fields})


def plain(text: str) -> str:
    return " ".join(unescape(re.sub(r"<style>.*?</style>|<[^>]+>", " ", text, flags=re.S)).split())


def written(tasks=(), days=(), kept=(), language: str = "en", made_at: str = NOW, report=None) -> str:
    shown = board.Board(report or invented.report(3), tuple(tasks), tuple(days), tuple(kept), made_at, "kazproof dashboard project.toml")
    return board.pages(shown, (language,))[f"dashboard.{language}.html"]


def tile(text: str, anchor: str, position: int = 0) -> str:
    return plain(re.findall(rf'<li><a href="#{anchor}" class=.*?</li>', text)[position])


class DashboardCase(InboxCase):
    def page(self, language: str = "en", *args: object, code: object = None) -> str:
        self.cli("dashboard", self.config, "--in", language, *args, code=code)
        return (self.base / "reports" / "dashboard" / f"dashboard.{language}.html").read_text(encoding="utf-8")


class NumberTests(DashboardCase):
    def test_the_page_counts_like_the_report_and_the_inbox(self):
        self.evaluate()
        self.day(4)
        text = self.page()
        report, box = self.run_json("report", self.config, code=None)["result"]["report"], self.box()["result"]
        outstanding = next(t["total"] for t in report["totals"] if t["table"] == "outstanding")
        self.assertEqual((outstanding > 0, box["waiting"]), (True, 3))
        self.assertTrue(tile(text, "findings").startswith(f"Outstanding findings {outstanding} "), tile(text, "findings"))
        self.assertEqual(tile(text, "inbox"), "Waiting for somebody 3 The oldest: 4 days")
        rows = re.findall(r'<tr[^>]*data-id="([^"]+)"', text)
        self.assertEqual(rows, [x["id"] for x in box["items"]])
        for item in box["items"]:
            for word in (item["text"], item["place"], *(x.replace(str(self.config), self.config.name) for x in item["commands"])):  # A page for others names no folder of this computer.
                self.assertIn(word, plain(text).replace("/ ", "/"))
        told = self.run_json("dashboard", self.config, code=None)["result"]
        self.assertEqual((told["outstanding"], told["waiting"], told["owners"]), (outstanding, 3, {"Writers": 3}))

    def test_nothing_is_written_into_the_state(self):
        self.evaluate()
        with self.store() as store:
            before = store.last_event()
        self.page()
        with self.store() as store:
            self.assertEqual(store.last_event(), before)

    def test_a_change_after_the_evaluation_is_refused(self):
        self.evaluate()
        (self.base / "help" / "page-00.md").write_text("# Page\n", encoding="utf-8")
        self.cli("snapshot", self.config)
        self.cli("dashboard", self.config, code=2)
        self.assertIn("run kazproof watch", self.stderr)
        self.assertFalse((self.base / "reports" / "dashboard").exists())

    def test_a_correction_that_only_has_to_be_verified_is_told(self):
        self.evaluate()
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 30"))
        self.evaluate(code=None)
        self.assertRegex(tile(self.page(), "findings"), r"· Corrected and waiting to be verified: \d+$")


class HistoryTests(DashboardCase):
    def days(self) -> list[tuple[str, int, int, int]]:
        with self.store() as store:
            return [(x.date[5:], x.new, x.settled, x.left) for x in trend(store)]

    def test_what_came_and_went_on_each_day(self):
        self.evaluate()
        first = self.days()
        self.assertEqual([(d, s, left == n) for d, n, s, left in first], [("03-01", 0, True)])
        count = first[0][3]
        self.day(3)
        self.evaluate()  # Nothing happened, so there is no such day.
        self.assertEqual(self.days(), first)
        cause = self.items()[DAYS]["id"]
        self.group("confirm", cause)
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 30"))
        self.evaluate(code=None)
        self.assertEqual(self.days(), first)  # Right again, but nobody verified it.
        self.cli("fix", "applied", self.config, cause, "--actor", "kim")
        self.day(5)
        self.cli("fix", "verify", self.config, cause, "--reason", "Seen", "--actor", "sam", code=None)
        closed = count - self.days()[-1][3]
        self.assertGreater(closed, 0)
        self.assertEqual(self.days(), [*first, ("03-06", 0, closed, count - closed)])
        self.cli("baseline", "freeze", self.config, code=None)
        self.cli("baseline", "promote", self.config, "--label", "provisional", "--until", "2027-06-01T00:00:00Z", "--reason", "Enough for now", "--approver", "rita", code=None)
        self.day(9)
        self.write("product/settings.toml", self.SETTINGS)
        self.evaluate(code=None)
        self.assertEqual(self.days()[-1], ("03-10", closed, 0, count))
        self.day(12)
        text = self.page()
        self.assertTrue(tile(text, "history").endswith(f"{closed} new since then"), tile(text, "history"))
        self.assertEqual(re.findall(r"<title>(2027-[^<]+)</title>", text), [
            f"2027-03-01: {count} outstanding, {count} new, 0 settled", f"2027-03-06: {count - closed} outstanding, 0 new, {closed} settled",
            f"2027-03-10: {count} outstanding, {closed} new, 0 settled", f"2027-03-13: {count} outstanding, 0 new, 0 settled"])

    def test_one_day_makes_no_picture(self):
        self.evaluate()
        text = self.page()
        self.assertNotIn('class="trend"', text)
        self.assertIn("2027-03-01", plain(text).partition("Settled")[2])


class ApprovedTests(CalendarCase, ApprovalCase):
    def page(self) -> str:
        self.cli("dashboard", self.config, code=None)
        return (self.base / "reports" / "dashboard" / "dashboard.en.html").read_text(encoding="utf-8")

    def test_an_approval_covers_the_state_that_was_frozen(self):
        self.cli("audit", self.config, code=None)
        self.assertEqual(tile(self.page(), "history"), "Approval – Nobody has approved a state.")
        self.cli("baseline", "freeze", self.config, code=None)
        self.day(2)
        self.cli("baseline", "promote", self.config, "--label", "provisional", "--until", "2027-04-01T00:00:00Z", "--reason", "Enough for now", "--approver", "rita", code=None)
        self.assertEqual(tile(self.page(), "history"), "Approval Approved provisionally state of 2027-03-01 , until 2027-04-01")
        self.assertIn('href="#history" class="good"', self.page())
        self.product(14, 5)
        self.cli("watch", self.config, code=None)
        self.assertEqual(tile(self.page(), "history"), "Approval Approved provisionally state of 2027-03-01 , until 2027-04-01 , 1 new since then")
        self.assertIn('href="#history" class="warning"', self.page())
        self.day(40)
        self.assertTrue(tile(self.page(), "history").startswith("Approval Ended state of 2027-03-01"))
        rows = [plain(x) for x in re.findall(r"<tr.*?</tr>", self.page().partition("States that were kept")[2].partition("<h2")[0], re.S)]
        self.assertEqual(rows[1:], ["2027-03-03 Approved provisionally 2027-03-01 rita 2027-04-01 Ended 0", "2027-03-01 Frozen 2027-03-01 operator – – 0"])
        self.cli("baseline", "rollback", self.config, "--reason", "Wrong", "--actor", "rita", code=None)
        self.assertEqual(tile(self.page(), "history"), "Approval – Nobody has approved a state.")
        self.assertIn("Taken back", plain(self.page()))


class FileTests(DashboardCase):
    def test_the_page_reaches_out_to_nothing_and_every_link_arrives(self):
        self.evaluate()
        self.cli("dashboard", self.config, "--in", "en", "--in", "ar", code=None)
        folder = self.base / "reports" / "dashboard"
        texts = {p.name: p.read_text(encoding="utf-8") for p in folder.glob("*.html")}
        self.assertEqual(set(texts), {f"{n}.{x}.html" for n in ("dashboard", "report") for x in ("en", "ar")})
        anchors = {name: set(re.findall(r'\bid="([^"]+)"', text)) for name, text in texts.items()}
        for name, text in texts.items():
            self.assertNotRegex(text, r"(?i)<script|<iframe|<object|<img|\bon\w+=|\bsrc=|https?://|@import|url\(")
            links = re.findall(r'\bhref="([^"]+)"', text)
            self.assertGreater(len(links), 5)
            for link in links:
                file, _, target = link.partition("#")
                self.assertIn(file or name, texts, link)
                if target:
                    self.assertIn(target, anchors[file or name], link)
        self.assertIn("default-src 'none'", unescape(texts["dashboard.en.html"]))
        self.assertIn('dir="rtl"', texts["dashboard.ar.html"])

    def test_two_runs_at_the_same_time_write_the_same_page(self):
        self.evaluate()
        self.assertEqual(self.page(), self.page())

    def test_files_of_somebody_else_stay(self):
        self.evaluate()
        self.write("reports/dashboard/dashboard.en.html", "mine")
        self.cli("dashboard", self.config, code=2)
        self.assertIn("made by somebody else", self.stderr)
        self.assertEqual((self.base / "reports/dashboard/dashboard.en.html").read_text(encoding="utf-8"), "mine")
        self.cli("dashboard", self.config, "--output", self.base / "help" / "new", code=2)
        self.assertFalse((self.base / "help" / "new").exists())

    def test_a_browser_opens_only_if_somebody_asks(self):
        self.evaluate()
        with mock.patch("webbrowser.open", return_value=True) as opened:
            self.cli("dashboard", self.config, code=None)
            opened.assert_not_called()
            told = json.loads(self.cli("dashboard", self.config, "--in", "ar", "--open", "--json", code=None))
            opened.assert_called_once_with((self.base / "reports" / "dashboard" / "dashboard.ar.html").resolve().as_uri())
            self.assertNotIn("opens", told)
            self.assertNotIn(str(self.base), json.dumps(told))
        with mock.patch("webbrowser.open", return_value=False):
            self.cli("dashboard", self.config, "--open", code=None)
            self.assertIn("open dashboard.en.html yourself", self.stderr)


class OthersTests(ViewCase):
    def test_a_page_for_others_tells_nothing_of_the_rest(self):
        self.work()
        self.cli("dashboard", self.config, "--as", "support", code=2)
        self.assertIn("--output", self.stderr)
        for name, seen in (("legal", True), ("support", False)):
            with self.subTest(name):
                folder = self.base / f"for-{name}"
                self.cli("dashboard", self.config, "--as", name, "--output", folder, "--in", "en", "--in", "ar", code=None)
                texts = [p.read_text(encoding="utf-8") for p in folder.iterdir()]
                self.assertEqual(any(map(telling, texts)), seen)
                text = (folder / "dashboard.en.html").read_text(encoding="utf-8")
                self.assertIn(f"kazproof dashboard project.toml --as {name}", text)
                self.assertNotIn("kazproof fix", text)
                self.assertNotIn("kazproof review", text)

    def test_the_operator_sees_the_commands(self):
        self.work()
        self.cli("dashboard", self.config, code=None)
        text = (self.base / "reports/dashboard/dashboard.en.html").read_text(encoding="utf-8")
        self.assertIn("kazproof fix", text)
        self.assertTrue(telling(text))


class PageTests(unittest.TestCase):
    """What does not depend on a workspace."""

    def test_an_empty_audit_says_so(self):
        empty = invented.report(0, complete=True)
        text = plain(written(report=empty))
        for word in ("Nothing waits for anybody.", "There was no finding so far.", "No state was kept so far.", "Nobody has approved a state."):
            self.assertIn(word, text)

    def test_text_from_sources_stays_text(self):
        hostile = '<script>alert(1)</script> "\' &amp; \u202e'
        text = written([task(1, text=hostile, place=f"help/{hostile}:1", person=hostile, owners=(hostile,), language='en" onclick="x')], kept=[board.Kept("audit", NOW, NOW, hostile, None, "", 3)])
        self.assertNotIn("<script", text)
        self.assertNotIn('onclick="x"', text)
        self.assertNotIn("\u202e", text)
        self.assertIn("&lt;script&gt;", text)

    def test_what_does_not_fit_is_counted(self):
        text = written([task(n) for n in range(board.MOST + 7)], [board.Day(f"2027-01-{n:02}", 1, 0, n) for n in range(1, 32)] + [board.Day("2027-02-01", 0, 1, 30)])
        self.assertIn("7 more pieces of work: kazproof inbox (in the window: the page “Review”)", plain(text))
        self.assertEqual(len(re.findall(r'<tr[^>]*data-id="cause:', text)), board.MOST)
        self.assertIn("2 earlier days are not listed.", plain(text))
        self.assertTrue(tile(text, "inbox").startswith(f"Waiting for somebody {board.MOST + 7} "))

    def test_every_owner_has_the_work_that_several_share(self):
        text = written([task(1), task(2, owners=("Partners", "Writers"), severity="Low", kind="verify", without="kim"), task(3, owners=(board.REVIEW,), side=board.REVIEW, severity=None, kind="recheck", person=None)])
        rows = [plain(x) for x in re.findall(r"<tr.*?</tr>", text.partition('id="inbox"')[2], re.S)]
        self.assertEqual(rows[1:4], ["Writers 2 10 days High 1 · Low 1 Correct a mistake 1 · Verify a correction 1", "Partners 1 10 days Low 1 Verify a correction 1", "Somebody who decides 1 10 days – Confirm an answer again 1"])
        self.assertIn("Verify a correction (somebody other than kim )", plain(text))

    def test_the_age_is_counted_as_the_language_does(self):
        for days, english, arabic in ((1, "1 day", "يوم واحد"), (3, "3 days", "3 أيام"), (20, "20 days", "20 يومًا")):
            since = f"2027-03-{20 - days:02}T09:00:00Z" if days < 20 else "2027-02-28T09:00:00Z"
            self.assertEqual(tile(written([task(1, since=since)]), "inbox"), f"Waiting for somebody 1 The oldest: {english}")
            self.assertEqual(tile(written([task(1, since=since)], language="ar"), "inbox"), f"في انتظار شخص 1 الأقدم: {arabic}")

    def test_the_line_has_steps_on_a_true_scale(self):
        text = written(days=[board.Day("2027-03-01", 8, 0, 8), board.Day("2027-03-11", 0, 6, 2)], made_at="2027-03-21T09:00:00Z")
        self.assertEqual(re.findall(r'class="line"[^>]* d="([^"]+)"', text), ["M0.0 20.00H500.0V80.00H1000.0V80.00"])
        self.assertEqual(re.findall(r'class="scale">(.*?)</div>', text), ["<span>10</span><span>5</span><span>0</span>"])
        same = written(days=[board.Day("2027-03-01", 8, 0, 8), board.Day("2027-03-11", 0, 6, 2)], made_at="2027-03-11T23:00:00Z")
        self.assertEqual(re.findall(r'class="line"[^>]* d="([^"]+)"', same), ["M0.0 20.00H1000.0V80.00"])

    def test_the_scale_ends_at_a_round_number(self):
        for most, end in ((0, 2), (1, 2), (2, 2), (3, 4), (4, 4), (5, 10), (10, 10), (11, 20), (21, 40), (41, 100), (100, 100), (101, 200), (4001, 10000)):
            with self.subTest(most):
                self.assertEqual(board.scale(most), end)

    def test_the_oldest_of_several_is_told(self):
        report = invented.report(3)
        report = replace(report, sources=tuple(replace(s, completeness="complete", captured_at=f"2027-03-{n:02}T09:00:00Z") for n, s in enumerate(report.sources, 11)))
        text = written([task(1, since="2027-03-15T09:00:00Z"), task(2, since="2027-03-05T09:00:00Z"), task(3)], report=report)
        self.assertEqual(tile(text, "inbox"), "Waiting for somebody 3 The oldest: 15 days")
        self.assertEqual(tile(text, "sources"), f"Sources that were read completely {len(report.sources)}/{len(report.sources)} The oldest: 9 days")

    def test_the_filters_stand_above_the_tables_that_they_filter(self):
        text = written([task(1), task(2, severity="Low", owners=("Partners",))])
        self.assertEqual(sorted(("<fieldset", 'id="findings"', 'id="inbox"', 'id="history"'), key=text.index), ['id="findings"', "<fieldset", 'id="inbox"', 'id="history"'])
        self.assertEqual(re.findall(r"<label[^>]*>([^<]+)<", text), ["Responsible ", "Severity "])

    def test_a_clock_behind_the_state_counts_no_negative_days(self):
        self.assertEqual(board.days_since("2027-03-20T09:00:00Z", datetime(2027, 3, 1, tzinfo=timezone.utc)), 0)

    def test_the_kinds_are_those_of_the_queue(self):
        self.assertEqual(board.KINDS, upcoming.KINDS)

    def test_an_unread_source_is_no_old_source(self):
        report = invented.report(3)
        report = replace(report, sources=tuple(replace(s, completeness="missing", captured_at=None) for s in report.sources))
        self.assertEqual(tile(written(report=report), "sources"), f"Sources that were read completely 0/{len(report.sources)} –")


if __name__ == "__main__":
    unittest.main()
