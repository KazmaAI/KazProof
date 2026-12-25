"""Limits for what is new. They stop a job only where a project wants it, and an error is never a pass."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import differing, gating, releasing
from kazproof.domain.errors import Conflict
from kazproof.project import Gate
from kazproof.report import view
from test_approving import ApprovalCase
from test_changing import PROJECT, ChangeCase


class ChangeGateTests(ChangeCase):
    """A change makes two sentences wrong, both of them Medium."""

    def base_with(self, limits: str) -> None:
        self.git(self.folder, "checkout", "-q", "main")
        self.save("project.toml", PROJECT + "\n[gate]\n" + limits)
        self.keep("limits")
        self.git(self.folder, "checkout", "-q", "-B", "feature")

    def two_problems(self) -> None:
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()

    def test_a_limit_decides_about_the_exit_code_and_about_nothing_else(self):
        found = {}
        for allowed, state, code in ((1, "failed", 1), (2, "passed", 0)):
            with self.subTest(allowed=allowed):
                self.base_with(f"new = {{ High = 0, Medium = {allowed} }}\n")
                self.two_problems()
                answer = self.check("--output", self.base / "out", "--in", "en", "--in", "ar", code=code)
                gate = answer["result"]["gate"]
                self.assertEqual((gate["state"], gate["limits"]), (state, [{"what": "High", "allowed": 0, "found": 0}, {"what": "Medium", "allowed": allowed, "found": 2}]))
                self.assertEqual((answer["status"], len(answer["result"]["new"])), ("findings" if code else "ok", 2))
                found[state] = [(self.base / "out" / f"comment.{x}.md").read_text(encoding="utf-8") for x in ("en", "ar")]
                self.assertIn("- **New problems:** 2\n", found[state][0], "a pass hides nothing")
                self.assertIn("A job may stop at these limits. A person decides", found[state][0])
        self.assertIn("- **Limits of the project:** Above the limits: Medium 2 (at most 1)\n", found["failed"][0])
        self.assertIn("- **Limits of the project:** Within the limits: High 0 (at most 0) · Medium 2 (at most 2)\n", found["passed"][0])
        self.assertIn("- **حدود المشروع:** فوق الحدود: ", found["failed"][1])
        told = self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main")
        self.assertIn("Gate: passed\n  High 0 (at most 0), Medium 2 (at most 2)\n", told)

    def test_without_limits(self):
        self.two_problems()
        self.assertEqual(self.check(code=1)["result"]["gate"], {"state": "not_configured"})
        answer = self.check("--gate-only", "--output", self.base / "out")
        self.assertEqual((answer["status"], len(answer["result"]["new"])), ("ok", 2))
        self.assertIn("Gate: none. project.toml sets no limits, so this only gives advice", self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main", "--gate-only"))
        text = (self.base / "out" / "comment.en.md").read_text(encoding="utf-8")
        self.assertNotIn("Limits of the project", text)
        self.assertIn("KazProof only gives advice here", text)

    def test_the_change_cannot_move_its_limits(self):
        self.base_with("new = { Medium = 0 }\n")
        self.save("project.toml", PROJECT + "\n[gate]\nnew = { Medium = 99 }\nenabled = false\n")
        self.two_problems()
        answer = self.check("--gate-only", code=1)["result"]
        self.assertEqual((answer["gate"]["state"], answer["policy"]["changed"]), ("failed", ["project.toml"]))
        self.assertEqual(self.check("--gate-only", "--policy", "feature")["result"]["gate"]["state"], "off", "only somebody who names it can")

    def test_what_was_wrong_before_uses_no_limit_up(self):
        self.git(self.folder, "checkout", "-q", "main")
        self.two_problems()
        self.base_with("new = { Critical = 0, High = 0, Medium = 0, Low = 0 }\n")
        self.save("guide/en/more.md", "# More\n")
        self.keep()
        result = self.check()["result"]
        self.assertEqual((result["gate"]["state"], result["existing"], result["new"]), ("passed", {"Medium": 2}, []))
        self.assertIn("Found before this change: Medium 2\n", self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main"))
        self.edit("product/limits.toml", "days = 7", "days = 9")
        self.keep()
        self.assertEqual(self.check(code=1)["result"]["gate"]["state"], "failed")

    def test_an_incomplete_check_passes_no_gate(self):
        for limits in ("new = { Medium = 0 }\n", "new = { Medium = 99 }\n"):
            with self.subTest(limits):
                self.base_with(limits)
                shutil.rmtree(self.repo / "product")
                self.keep()
                for more in ((), ("--gate-only",)):
                    answer = self.check("--output", self.base / "out", *more, code=3)
                    self.assertEqual((answer["result"]["gate"]["state"], answer["completeness"]), ("undecided", "partial"))
                self.assertIn("Undecided, because the check is incomplete", (self.base / "out" / "comment.en.md").read_text(encoding="utf-8"))
                self.git(self.folder, "checkout", "-q", "main")

    def test_no_result_is_no_pass(self):
        self.base_with("new = { Medium = 99 }\n")
        for code, *more in ((3, "--base", "gone"), (2, "--base", "main", "--limit", "0")):
            told = self.cli("change", "check", "project.toml", "--repository", self.repo, "--gate-only", *more, "--json", code=code)
            self.assertNotIn("passed", told + self.stderr)

    def test_limits_can_be_switched_off_and_stay_visible(self):
        self.base_with("enabled = false\nnew = { Medium = 0 }\n")
        self.two_problems()
        gate = self.check(code=1)["result"]["gate"]
        self.assertEqual((gate["state"], gate["limits"]), ("off", [{"what": "Medium", "allowed": 0, "found": 2}]))
        self.check("--gate-only")
        self.assertIn("Gate: off, because project.toml says enabled = false\n  Medium 2 (at most 0, too many)\n", self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main", "--gate-only"))

    def test_questions_and_tables(self):
        self.git(self.folder, "checkout", "-q", "main")
        self.save("guide/en/table.md", "# Table\n")
        self.base_with('questions = 0\ntables = 0\n\n[[references]]\nid = "limits"\nsource = "product"\npath = "limits.toml"\nshow = "values"\n')
        self.edit("guide/en/limits.md", "after 7 days", "after one week")
        self.keep()
        gate = self.check(code=1)["result"]["gate"]
        self.assertEqual(gate["limits"], [{"what": "questions", "allowed": 0, "found": 1}, {"what": "tables", "allowed": 0, "found": 0}])
        self.edit("guide/en/limits.md", "after one week", "after 7 days")
        self.save("guide/en/table.md", "# Table\n\n<!-- kazproof:reference limits -->\n<!-- kazproof:end limits -->\n")
        self.edit("product/limits.toml", "files = 30", "files = 50")
        self.keep()
        self.check("--output", self.base / "out", code=1)
        text = (self.base / "out" / "comment.en.md").read_text(encoding="utf-8")
        self.assertIn("Above the limits: Generated tables to renew 1 (at most 0)", text)
        gate = self.check(code=1)["result"]["gate"]
        self.assertEqual((gate["without_limit"], gate["state"]), ({"Medium": 2}, "failed"))
        self.assertIn("  Without a limit: Medium 2\n", self.cli("change", "check", "project.toml", "--repository", self.repo, "--base", "main", code=1))

    def test_an_audience_sees_only_the_state(self):
        self.base_with("new = { Medium = 0 }\n")
        self.two_problems()
        allowed = self.write("permissions.toml", 'schema = 1\nproject = "sample-help"\n[[sharing]]\naudience = "public"\ntitle = "Help center"\nsources = ["guide"]\nuntil = "2099-12-31"\nshow = []\n')
        answer = self.check("--for", "public", "--permissions", allowed, "--output", self.base / "out", code=1)
        self.assertEqual((answer["result"]["gate"], answer["result"]["new"]), ({"state": "failed"}, []))
        text = (self.base / "out" / "comment.en.md").read_text(encoding="utf-8")
        self.assertIn("- **Limits of the project:** Above the limits\n", text)
        self.assertNotIn("Medium", text)

    def test_limits_that_are_none(self):
        for limits, told in (("", "gate has no limit"), ("enabled = true\n", "gate has no limit"), ("new = {}\n", "gate has no limit"), ("new = { medium = 0 }\n", "unknown key gate.new.medium"), ("new = { High = -1 }\n", "gate.new.High expected"),
                             ("new = { High = true }\n", "gate.new.High expected"), ("questions = 1.0\n", "gate.questions expected"), ('enabled = "no"\ntables = 1\n', "gate.enabled expected boolean"), ("new = 5\n", "gate.new expected table"), ("old = 1\n", "unknown key gate.old")):
            with self.subTest(limits):
                self.base_with(limits)
                self.assertIn(told, self.refused("--gate-only"))


class CountingTests(unittest.TestCase):
    """What counts as new, with findings that differ in one thing."""

    @staticmethod
    def report(*rows: tuple[str, str | None, str, str]) -> view.Report:
        findings = tuple(view.Finding(id=f"finding:{ident}", revision=2, status=status, severity=severity, type="x", title="x", detail="", impact="", fix="", reason="", owner="docs", cause=None, answers=(), places=(), questions=(), rests_on=(), since=since)
                         for ident, since, severity, status in rows)
        return view.Report(project="p", engine="e", release="1", moment="2027-01-01T00:00:00Z", complete=True, baseline=None, since=None, selection={}, left_out={}, sources=(), findings=findings, places=(), answers=(), proofs=(), open=(), causes=())

    def test_what_is_new(self):
        earlier = differing.Earlier({"finding:same": (2, "High"), "finding:graver": (1, "Medium"), "finding:milder": (1, "High"), "finding:edited": (1, "High"), "finding:again": (1, "High")}, frozenset(), True)
        whole = self.report(("same", None, "High", "open"), ("graver", None, "High", "open"), ("milder", None, "Low", "open"), ("edited", None, "High", "open"), ("again", "reopened", "High", "open"), ("fresh", "new", "Low", "open"),
                            ("fixed", "corrected", "High", "awaiting_verification"), ("over", "closed", "High", "closed"), ("taken", "accepted", "High", "accepted"), ("brief", "passed", "High", "closed"))
        self.assertEqual([f.id.partition(":")[2] for f in differing.introduced(whole, earlier)], ["graver", "again", "fresh"])

    def test_states(self):
        one = list(self.report(("a", "new", "High", "open")).findings)
        for gate, complete, state in ((None, True, "not_configured"), (Gate((("High", 0),)), True, "failed"), (Gate((("High", 1),)), True, "passed"), (Gate((("High", 0),)), False, "undecided"), (Gate((("High", 9),)), False, "undecided"),
                                      (Gate((("High", 0),), enabled=False), True, "off"), (Gate((("Low", 0),)), True, "passed")):
            with self.subTest(state=state, gate=gate):
                result = gating.judge(gate, one, (), 0, complete=complete)
                self.assertEqual(result["state"], state)
                for weighty in (True, False):
                    for only in (True, False):
                        self.assertEqual(gating.fails(result, weighty, only), state == "failed" if state in ("passed", "failed") else weighty and not only)
        self.assertEqual(gating.judge(Gate((("Low", 0),)), one, (), 0, complete=True)["without_limit"], {"High": 1})
        without = gating.judge(Gate((), tables=0), (), (), None, complete=True)
        self.assertEqual(without, {"state": "not_configured", "not_compared": ["tables"]}, "a limit that cannot be checked is not kept either")


    def test_a_statement_without_evidence_is_no_open_question_for_a_limit(self):
        row = lambda kind: view.Open(kind=kind, id=f"occ:{kind}", spot=view.Spot(source="guide", path="a.md"), text="x", reason="y")  # noqa: E731
        for kinds, found in ((("unlinked",), 0), (("unlinked", "recheck", "gap"), 2)):
            result = gating.judge(Gate((), questions=0), (), map(row, kinds), 0, complete=True)
            self.assertEqual(result["limits"], [{"what": "questions", "allowed": 0, "found": found}])


class ReleaseTests(ApprovalCase):
    """The state of the last release is approved. Then the product changes."""

    def setUp(self):
        super().setUp()
        self.product(30, 7)
        self.debt = self.frozen(30, 7)
        self.release = self.promote("--label", "provisional", "--until", "2030-01-01T00:00:00Z", "--reason", "Seats follow")["baseline"]["id"]

    def limits(self, text: str) -> None:
        self.config.write_text(self.plain + text, encoding="utf-8")

    @property
    def plain(self) -> str:
        return self.config.read_text(encoding="utf-8").partition("\n[gate]")[0]

    def compare(self, *args, code: int = 0) -> dict:
        return self.run_json("baseline", "compare", self.config, *args, code=code)

    def refuse(self, *args) -> str:
        self.cli("baseline", "compare", self.config, *args, code=2)
        return self.stderr

    def change(self, days: int, seats: int) -> None:
        self.product(days, seats)
        self.cli("watch", self.config, code=None)

    def test_only_what_is_new_counts(self):
        nothing = self.compare()
        self.assertEqual((nothing["result"]["new"], nothing["result"]["existing"], nothing["result"]["earlier"]["standing"]), ([], {"Medium": 1}, "current"))
        self.change(14, 7)
        answer = self.compare(code=1)
        self.assertEqual(([(x["title"], x["since"], x["places"][0]["file"]) for x in answer["result"]["new"]], answer["result"]["existing"]), ([("Retention is 30 days.", "new", "help/guide.md")], {"Medium": 1}))
        self.assertEqual(answer["result"]["gate"], {"state": "not_configured"})
        self.compare("--gate-only")
        for allowed, code, state in ((0, 1, "failed"), (1, 0, "passed")):
            self.limits(f"\n[gate]\nnew = {{ Medium = {allowed} }}\n")
            self.assertEqual(self.compare(code=code)["result"]["gate"]["state"], state)
        told = self.cli("baseline", "compare", self.config)
        self.assertIn(f"Compared the last evaluation with {self.release} (provisional, current, approved by rita", told)
        self.assertIn("\nOutstanding in both: Medium 1\nGate: passed\n  Medium 1 (at most 1)\n", told)

    def test_what_nobody_had_read_may_be_old(self):
        """A mistake can have stood there all the time. If nobody had read the document when the state was frozen, it is no news."""
        words = "In the earlier state 1 document was not read or only in part, so something new there may be old"
        self.assertEqual((self.compare()["result"]["earlier"]["unread"], "may be old" in self.cli("baseline", "compare", self.config)), (0, False))  # A person had read the guide.
        self.write("help/more.md", "# More\n\nThe plan has 9 seats.\n")
        self.cli("audit", self.config, code=None)
        self.release = self.result("baseline", "freeze", self.config, "--actor", "finn")["baseline"]["id"]
        self.assertEqual(self.compare("--with", self.release)["result"]["earlier"]["unread"], 1)
        self.cli("extract", self.config, "--source", "help", code=None)
        self.cli("audit", self.config, code=None)
        self.assertIn(words, self.cli("baseline", "compare", self.config, "--with", self.release, code=None))  # It is about the state of that time.
        read = self.result("baseline", "freeze", self.config, "--actor", "finn")["baseline"]["id"]
        told = self.cli("baseline", "compare", self.config, "--with", read, code=None)
        self.assertEqual((self.compare("--with", read, code=None)["result"]["earlier"]["unread"], "may be old" in told), (0, False))
        self.write("help/scan.pdf", b"%PDF-1.4 damaged")
        self.cli("audit", self.config, code=None)
        partly = self.result("baseline", "freeze", self.config, "--actor", "finn")["baseline"]["id"]
        self.assertEqual(self.compare("--with", partly, code=None)["result"]["earlier"]["unread"], 1)

    def test_nothing_is_written(self):
        self.change(14, 7)
        before = {p: p.read_bytes() for p in (self.base / ".kazproof").rglob("*") if p.is_file() and not p.name.endswith(("-shm", "-wal"))}
        self.compare(code=1)
        self.assertEqual({p: p.read_bytes() for p in before}, before)

    def test_what_is_settled_or_accepted_is_no_new_problem(self):
        self.change(30, 5)
        done = self.compare()["result"]
        self.assertEqual(([(x["title"], x["since"]) for x in done["settled"]], done["existing"]), ([("The plan has 5 seats.", "corrected")], {}))
        self.change(30, 7)
        self.accept("2029-01-01T00:00:00Z")
        taken = self.compare()["result"]
        self.assertEqual(([x["since"] for x in taken["settled"]], taken["accepted"], taken["existing"]), (["accepted"], {"Medium": 1}, {}))
        self.assertIn("No longer outstanding: 1\n", self.cli("baseline", "compare", self.config))
        self.assertIn("\nAccepted: Medium 1\n", self.cli("baseline", "compare", self.config))

    def test_two_frozen_states(self):
        later = self.frozen(14, 7)
        self.change(30, 5)
        answer = self.compare(later, code=1)["result"]
        self.assertEqual((answer["later"]["id"], len(answer["new"])), (later, 1), "the state as it was, not as it is now")
        self.assertEqual(self.compare(later, "--with", later)["result"]["new"], [])
        self.assertIn("is older than", self.refuse(self.debt, "--with", later))

    def test_an_approval_that_counts_no_more(self):
        self.cli("baseline", "rollback", self.config, "--reason", "Wrong state", "--actor", "sam", code=None)
        self.assertIn("no baseline is approved", self.refuse())
        self.refuse("--with", self.release)
        self.assertIn(f"was taken back by sam: Wrong state. Approve a state again, or name one with --with, such as {self.debt}", self.stderr)
        self.assertEqual(self.compare("--with", self.debt)["result"]["earlier"]["standing"], "")
        self.assertIn(f"with {self.debt}, which nobody approved", self.cli("baseline", "compare", self.config, "--with", self.debt))

    def test_an_approval_that_ended(self):
        late = lambda: datetime(2031, 1, 1, tzinfo=timezone.utc)  # noqa: E731
        with self.assertRaisesRegex(Conflict, "ended on 2030-01-01T00:00:00Z"):
            releasing.compare(self.config, clock=late)
        self.assertEqual(releasing.compare(self.config, earlier=self.debt, clock=late).exit_code, 0)

    def test_an_evaluation_that_is_out_of_date_is_no_pass(self):
        self.product(14, 7)
        self.cli("snapshot", self.config)
        self.limits("\n[gate]\nnew = { Medium = 9 }\n")
        self.assertIn("changed since the last evaluation", self.refuse("--gate-only"))

    def test_a_source_with_gaps_is_no_pass(self):
        self.limits("\n[gate]\nnew = { Medium = 9 }\n")
        shutil.rmtree(self.base / "product")
        self.cli("watch", self.config, code=None)
        answer = self.compare("--gate-only", code=3)
        self.assertEqual((answer["completeness"], answer["result"]["gate"]["state"]), ("partial", "undecided"))
        self.assertEqual([(x["source"], x["reason"]) for x in answer["diagnostics"]], [("product", "source_unavailable")])
        self.assertIn("The audit is incomplete.", self.cli("report", self.config))
        self.assertEqual(self.run_json("watch", self.config, "--no-snapshot", code=3)["completeness"], "partial")
        self.assertIn("sources that could not be read when they were last asked for", {x["reason"] for x in self.run_json("baseline", "freeze", self.config, "--actor", "finn")["result"]["blockers"]})
        self.product(30, 7)
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.compare("--gate-only")["result"]["gate"]["state"], "passed", "it can be read again")

    def test_new_questions(self):
        self.write("help/guide.md", "# Guide\n\nRetention is 30 days.\n\nSeats depend on the plan.\n")
        self.cli("watch", self.config, code=None)
        self.limits("\n[gate]\nquestions = 0\ntables = 0\n")
        answer = self.compare(code=1)["result"]
        self.assertEqual((answer["gate"]["state"], answer["gate"]["not_compared"]), ("failed", ["tables"]))
        self.assertEqual({x["kind"] for x in answer["questions"]}, {"recheck"})
        self.assertIn("The limit for tables counts only where a change is checked", self.cli("baseline", "compare", self.config, code=1))
        self.limits("\n[gate]\ntables = 0\n")
        self.assertIn("Gate: none. project.toml sets no limits that count here, so this only gives advice\n  The limit for tables", self.cli("baseline", "compare", self.config, code=1))

    def test_a_long_answer(self):
        self.change(14, 7)
        self.refuse("--limit", "0")
        short = self.compare("--limit", "1", code=1)["result"]
        self.assertEqual((len(short["new"]), short["more"]), (1, {}))


if __name__ == "__main__":
    unittest.main()
