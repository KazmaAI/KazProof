"""Labels say what they leave open, somebody else gives them, and taking one back changes nothing but the label."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import approving, baselines
from kazproof.domain import records as r
from kazproof.domain.errors import Conflict, InvalidInput
from kazproof.project import load_project
from kazproof.report import view
from kazproof.storage.store import Store
from support.project import ProjectCase, source_toml

CLAIMS = """schema = 1
[[selectors]]
id = "days"
source = "product"
path = "settings.toml"
key = "retention.days"
[[selectors]]
id = "seats"
source = "product"
path = "settings.toml"
key = "plan.seats"
[[claims]]
id = "retention"
text = "Retention is 30 days."
subject = "retention.days"
operator = "eq"
value = 30
unit = "day"
question = "behavior"
evidence = ["days"]
[[claims.occurrences]]
source = "help"
path = "guide.md"
[[claims]]
id = "seats"
text = "The plan has 5 seats."
subject = "plan.seats"
operator = "eq"
value = 5
question = "behavior"
evidence = ["seats"]
[[claims.occurrences]]
source = "help"
path = "guide.md"
"""


class ApprovalCase(ProjectCase):
    """A page with two statements. Each test decides how many of them are right."""

    def setUp(self):
        super().setUp()
        self.write("help/guide.md", "# Guide\n\nRetention is 30 days.\n\nThe plan has 5 seats.\n")
        self.write("claims.toml", CLAIMS)
        self.product(30, 5)
        self.configure(source_toml("help"), source_toml("product", role="behavior"))
        for command in ("init", "snapshot"):
            self.cli(command, self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        with self.store(readonly=False) as store, store.change("coverage", actor="tester") as change:
            change.save(r.Coverage(id="coverage:guide", rev=1, project="sample-help", source="source:help", path="guide.md", method="read", status="checked"))

    def store(self, readonly: bool = True) -> Store:
        return Store.open(load_project(self.config).state, readonly=readonly)

    def product(self, days: int, seats: int) -> None:
        self.write("product/settings.toml", f"[retention]\ndays = {days}\n\n[plan]\nseats = {seats}\n")

    def frozen(self, days: int, seats: int, actor: str = "finn") -> str:
        self.product(days, seats)
        self.cli("audit", self.config, code=None)
        return self.result("baseline", "freeze", self.config, "--actor", actor)["baseline"]["id"]

    def findings(self) -> list[r.Finding]:
        with self.store() as store:
            return list(store.heads("finding"))

    def accept(self, until: str, actor: str = "ada", number: int = 0) -> str:
        item = [f for f in self.findings() if f.status in ("open", "accepted")][number]
        self.cli("review", "triage", self.config, item.id, "--status", "accepted", "--until", until, "--reason", "The provider changes it in summer", "--actor", actor)
        return item.id

    def promote(self, *args, approver: str = "rita", code: int = 0) -> dict:
        return self.result("baseline", "promote", self.config, *args, "--approver", approver, code=code)

    def refused(self, *args, approver: str = "rita") -> str:
        """The message of a request that is not recorded."""
        before = self.records()
        self.cli("baseline", *args, *(["--approver", approver] if args[0] == "promote" else []), code=2)
        self.assertEqual(self.records(), before)
        return self.stderr

    def records(self, *kinds: str) -> list[str]:
        """Every record with its whole history."""
        with self.store() as store:
            return [r.dump(old) for kind in kinds or r.KINDS if kind != "event" for item in store.heads(kind) for old in store.history(item.id)]

    def standings(self) -> dict[str, str]:
        return {b["id"]: b["standing"] for b in self.result("baseline", "list", self.config)["baselines"] if b["label"] != "audit"}

    def reasons(self, report: dict) -> set[str]:
        return {b["reason"] for b in report["blockers"]}


class LabelTests(ApprovalCase):
    WRONG = {"findings that are not closed", "statements that are contradicted or in conflict"}

    def test_clean_needs_that_nothing_is_open(self):
        self.frozen(30, 5)
        done = self.promote()
        self.assertEqual((done["baseline"]["label"], done["baseline"]["approved_by"], done["baseline"]["expires_at"], done["baseline"]["standing"], done["blockers"]), ("clean", "rita", None, "current", []))
        self.assertIn("no end", self.refused("promote", self.config, "--until", "2090-01-01T00:00:00Z"))

    def test_a_file_that_nobody_can_name(self):
        """Nobody looked at it, so nobody can say that it is right. It is read by nobody until somebody saves it in another format or leaves it out."""
        self.write("help/more.xyz", "Retention is 99 days.")
        self.write("product/tool.xyz", "Not written for readers.")
        self.cli("snapshot", self.config)
        self.frozen(30, 5)
        refused = self.promote(code=1)
        self.assertEqual([(b["count"], b["examples"]) for b in refused["blockers"]], [(1, ["help/more.xyz"])])
        self.assertIn("unknown format", refused["blockers"][0]["reason"])
        (self.base / "help/more.xyz").unlink()
        self.cli("snapshot", self.config)
        self.frozen(30, 5)
        self.assertEqual(self.promote()["blockers"], [])

    def test_an_accepted_finding_is_an_exception_and_not_clean(self):
        self.frozen(14, 5)
        self.accept("2090-01-01T00:00:00Z")
        self.frozen(14, 5)
        refused = self.promote(code=1)
        self.assertEqual((refused["promoted"], self.reasons(refused)), (False, self.WRONG))
        done = self.promote("--label", "exceptions")
        self.assertEqual((done["baseline"]["label"], done["baseline"]["expires_at"], done["blockers"]), ("exceptions", "2090-01-01T00:00:00Z", []), "it ends with its exception")
        self.assertEqual(done["baseline"]["exceptions"], [f.id for f in self.findings()])
        self.assertTrue(self.result("baseline", "verify", self.config, "approved")["verified"])

    def test_exceptions_cover_nothing_else(self):
        self.frozen(14, 9)
        self.accept("2090-01-01T00:00:00Z")
        self.frozen(14, 9)
        refused = self.promote("--label", "exceptions", code=1)
        self.assertEqual({b["reason"]: b["count"] for b in refused["blockers"]}, dict.fromkeys(self.WRONG, 1), "the other finding is not accepted")
        self.accept("2089-01-01T00:00:00Z", number=1)
        self.write("help/new.md", "Another page.\n")
        self.frozen(14, 9)
        self.assertEqual(self.reasons(self.promote("--label", "exceptions", code=1)), {"pages that nobody reviewed"}, "a gap is no exception")
        (self.base / "help/new.md").unlink()
        self.frozen(14, 9)
        self.assertEqual(self.promote("--label", "exceptions")["baseline"]["expires_at"], "2089-01-01T00:00:00Z", "the first end counts")

    def test_the_end_of_exceptions(self):
        self.frozen(14, 5)
        self.accept("2090-01-01T00:00:00Z")
        self.frozen(14, 5)
        self.assertIn("cannot last longer", self.refused("promote", self.config, "--label", "exceptions", "--until", "2090-01-01T00:00:01Z"))
        for wrong in ("2020-01-01T00:00:00Z", "soon"):
            self.assertIn("in the future", self.refused("promote", self.config, "--label", "exceptions", "--until", wrong))
        self.assertEqual(self.promote("--label", "exceptions", "--until", "2089-01-01T00:00:00Z")["baseline"]["expires_at"], "2089-01-01T00:00:00Z")

    def test_exceptions_need_one(self):
        self.frozen(30, 5)
        self.assertIn("no accepted finding", self.refused("promote", self.config, "--label", "exceptions"))

    def test_an_exception_that_ended_does_not_count(self):
        """The frozen state still says accepted. The time of the approval decides."""
        self.frozen(14, 5)
        self.accept("2030-01-01T00:00:00Z")
        ident = self.frozen(14, 5)
        clock = lambda: datetime(2030, 1, 1, tzinfo=timezone.utc)  # noqa: E731
        with self.assertRaisesRegex(Conflict, "no accepted finding that still counts"):
            approving.promote(self.config, ident, approver="rita", label="exceptions", clock=clock)
        done = approving.promote(self.config, ident, approver="rita", label="exceptions", clock=lambda: clock() - timedelta(seconds=1))
        self.assertEqual(done.result["baseline"]["expires_at"], "2030-01-01T00:00:00Z")

    def test_provisional_names_what_is_open(self):
        self.write("help/new.md", "Another page.\n")
        self.frozen(14, 9)
        self.accept("2090-01-01T00:00:00Z")
        self.frozen(14, 9)
        end, why = ("--until", "2089-01-01T00:00:00Z"), ("--reason", "The release cannot wait for the seats")
        self.assertIn("needs --until", self.refused("promote", self.config, "--label", "provisional", *why))
        self.assertIn("needs --reason", self.refused("promote", self.config, "--label", "provisional", *end))
        done = self.promote("--label", "provisional", *end, *why)
        item = done["baseline"]
        self.assertEqual((item["label"], item["open_findings"], len(item["exceptions"]), item["expires_at"], item["reason"]), ("provisional", 1, 1, end[1], why[1]))
        self.assertEqual({b["reason"]: b["count"] for b in done["blockers"]}, {**dict.fromkeys(self.WRONG, 1), "pages that nobody reviewed": 1})
        self.assertEqual(item["left_open"], [{"reason": b["reason"], "count": b["count"]} for b in done["blockers"]], "the approval itself says it")
        text = self.cli("baseline", "list", self.config)
        self.assertRegex(text, r"provisional +baseline:\w+  1 open  0 unknown  1 accepted\n +provisional, current, approved by rita on [\d-]+, until 2089-01-01T00:00:00Z")

    def test_statements_without_an_answer_are_counted(self):
        (self.base / "product/settings.toml").write_text("[plan]\nseats = 5\n", encoding="utf-8")
        self.cli("audit", self.config, code=None)
        self.cli("baseline", "freeze", self.config, "--actor", "finn")
        item = self.promote("--label", "provisional", "--until", "2090-01-01T00:00:00Z", "--reason", "x")["baseline"]
        self.assertEqual((item["unknowns"], item["frozen_by"]), (1, None), "who froze it stands in the state")
        self.assertRegex(self.cli("baseline", "list", self.config), r"provisional +baseline:\w+  \d open  1 unknown")

    def test_an_answer_that_ended_since(self):
        """Everything was settled when the state was frozen. The approval comes later."""
        self.product(30, 5)
        self.cli("audit", self.config)
        with self.store(readonly=False) as store, store.change("limit", actor="x") as change:
            change.save(replace(next(store.heads("decision")), expires_at="2030-01-01T00:00:00Z"))
        ident = self.result("baseline", "freeze", self.config, "--actor", "finn")["baseline"]["id"]
        clock = lambda: datetime(2030, 1, 1, tzinfo=timezone.utc)  # noqa: E731
        late = approving.promote(self.config, ident, approver="rita", clock=clock)
        self.assertEqual((late.status, self.reasons(late.result)), ("findings", {"decisions that expired"}))
        self.assertTrue(approving.promote(self.config, ident, approver="rita", clock=lambda: clock() - timedelta(seconds=1)).result["promoted"])

    def test_the_word_of_a_frozen_state_is_no_label(self):
        ident = self.frozen(30, 5)
        before = self.records()
        for label in ("audit", "great"):
            with self.assertRaisesRegex(InvalidInput, "choose one of the labels"):
                approving.promote(self.config, ident, approver="rita", label=label)
        self.assertEqual(self.records(), before)

    def test_changed_records_get_no_label(self):
        """The rules would still give the same answers. Only the digest tells that a record is not the frozen one."""
        ident = self.frozen(30, 5)
        with self.store(readonly=False) as store:
            store.db.execute("DROP TRIGGER revision_update")
            item = store.get("coverage:guide")
            store.db.execute("UPDATE revision SET body=? WHERE id=?", (r.dump(replace(item, method="scan")), item.id))
        self.cli("baseline", "promote", self.config, ident, "--approver", "rita", code=2)
        self.assertIn("coverage:guide@1 was modified", self.stderr)

    def test_a_state_that_cannot_be_verified_gets_no_label(self):
        self.frozen(14, 5)
        with self.store(readonly=False) as store, store.change("tamper", actor="somebody") as change:
            change.save(replace(next(d for d in store.heads("decision") if d.verdict == "contradicted"), verdict="supported"))
        self.result("baseline", "freeze", self.config)
        self.assertIn("cannot be verified", self.refused("promote", self.config, "--label", "provisional", "--until", "2090-01-01T00:00:00Z", "--reason", "x"))


class PeopleTests(ApprovalCase):
    def test_whoever_froze_it(self):
        ident = self.frozen(30, 5)
        for name in (" Finn ", "f\u200dinn", "\uff26inn", "\ufb01nn"):
            self.assertIn("froze this baseline", self.refused("promote", self.config, approver=name), ascii(name))
        clean = self.promote()["baseline"]["id"]
        self.assertNotEqual(clean, ident)
        self.assertIn("froze this baseline", self.refused("promote", self.config, clean, approver="finn"), "not by way of the approval either")

    def test_the_record_says_who_froze_it(self):
        """After a move to another workspace the author of every record is whoever imported it."""
        ident = self.frozen(30, 5, actor=" finn")
        self.assertIn("froze this baseline", self.refused("promote", self.config, approver="finn"))
        with self.store(readonly=False) as store, store.change("import", actor="ivan") as change:
            item = store.get(ident)
            self.assertEqual(item.frozen_by, " finn")
            change.save(replace(item, frozen_by="fay"))
        self.assertIn("froze this baseline", self.refused("promote", self.config, approver="fay"))
        with self.store(readonly=False) as store, store.change("import", actor="ivan") as change:
            change.save(replace(item, frozen_by=None))
        self.assertIn("froze this baseline", self.refused("promote", self.config, approver="finn"), "older records only have an author")

    def test_whoever_accepted_the_exception(self):
        self.frozen(14, 5)
        self.accept("2090-01-01T00:00:00Z", actor="ada")
        self.frozen(14, 5)
        self.assertIn("accepted finding:", self.refused("promote", self.config, "--label", "exceptions", approver="Ada"))
        self.accept("2091-01-01T00:00:00Z", actor="uma")
        self.frozen(14, 5)
        for name in ("ada", "uma"):
            self.refused("promote", self.config, "--label", "exceptions", approver=name)
        self.promote("--label", "exceptions")

    def test_whoever_only_sorted_the_findings(self):
        self.frozen(14, 5)
        item = next(f for f in self.findings() if f.status == "open")
        self.cli("review", "triage", self.config, item.id, "--status", "triaged", "--reason", "It is real", "--actor", "tess")
        self.cli("review", "triage", self.config, item.id, "--status", "accepted", "--until", "2090-01-01T00:00:00Z", "--reason", "Later", "--actor", "ada")
        self.frozen(14, 5)
        self.promote("--label", "exceptions", approver="tess")

    def test_whoever_corrected_something(self):
        """Also an earlier attempt of somebody else. What an approval covered before is not counted again."""
        def fix(ident: str, *names: str) -> None:
            with self.store(readonly=False) as store, store.change("fix", actor="x") as change:
                for name in names:
                    old = store.find(ident)
                    change.save(replace(old, editor=name) if old else r.Remediation(id=ident, rev=1, project=store.project, cause="cause:days", status="rejected", editor=name, summary="Changed the page"))
        with self.store(readonly=False) as store, store.change("group", actor="x") as change:
            change.save(r.Cause(id="cause:days", rev=1, project=store.project, title="Days", mechanism="m", owner="docs", status="withdrawn", members=(), remedy="x", reason="y"))
        fix("fix:one", "lee", "sue")
        self.frozen(30, 5)
        for name in ("lee", "Sue"):
            self.assertIn("worked on fix:one", self.refused("promote", self.config, approver=name))
        self.promote()
        self.assertIn("worked on fix:one", self.refused("promote", self.config, approver="lee"), "an approval of the same state is not an earlier one")
        fix("fix:two", "tom")
        state = self.frozen(30, 5)
        self.promote("--label", "provisional", "--until", "2090-01-01T00:00:00Z", "--reason", "No time")
        fix("fix:three", "zoe")
        fix("fix:two", "zoe")
        self.frozen(30, 5)
        for name, number in (("tom", "two"), ("zoe", "t")):
            self.assertIn(f"worked on fix:{number}", self.refused("promote", self.config, approver=name), "a provisional approval answers for nothing")
        self.assertIn("worked on fix:two", self.refused("promote", self.config, state, approver="tom"))
        self.promote(state, approver="zoe")
        self.promote(approver="lee")


class RollbackTests(ApprovalCase):
    def setUp(self):
        super().setUp()
        self.frozen(30, 5)
        self.first = self.promote("--reason", "All read")["baseline"]["id"]
        self.write("help/guide.md", "# Guide\n\nRetention is 30 days.\n\nThe plan has 5 seats.\n\n<!-- second -->\n")
        with self.store(readonly=False) as store, store.change("coverage", actor="tester") as change:
            change.save(replace(store.get("coverage:guide"), extra={"edition": 2}))
        self.frozen(30, 5)
        self.second = self.promote()["baseline"]["id"]

    def rollback(self, *args) -> dict:
        return self.result("baseline", "rollback", self.config, *args, "--reason", "A page is missing", "--actor", "olga")

    def test_the_newest_approval_counts(self):
        self.assertNotEqual(self.first, self.second)
        self.assertEqual(self.standings(), {self.first: "superseded", self.second: "current"})
        before = self.records(*(k for k in r.KINDS if k not in ("baseline", "event")))
        done = self.rollback()
        self.assertEqual((done["current"]["id"], done["current"]["standing"], [b["id"] for b in done["revoked"]], done["problems"]), (self.first, "current", [self.second], []))
        self.assertEqual(self.standings(), {self.first: "current", self.second: "revoked"})
        self.assertEqual(self.records(*(k for k in r.KINDS if k not in ("baseline", "event"))), before, "no statement, finding or decision changed")
        with self.store() as store:
            history = store.history(self.second)
            self.assertEqual([(x.approved_by, x.reason, x.revoked_by) for x in history][0], ("rita", "", None), "who approved it stays on record")
            self.assertEqual((history[-1].reason, history[-1].revoked_by, history[-1].created_at), ("A page is missing", "olga", history[0].created_at))
        text = self.cli("baseline", "list", self.config)
        self.assertRegex(text, r"clean, revoked, approved by rita on [\d-]+, taken back by olga on [\d-]+: A page is missing")

    def test_nothing_that_was_frozen_is_lost(self):
        self.rollback()
        self.product(14, 9)
        self.cli("audit", self.config, code=None)
        for ident in (self.first, self.second, "approved"):
            found = self.result("baseline", "verify", self.config, ident)
            self.assertEqual((found["verified"], found["blockers"]), (True, []))
            self.assertTrue(view.from_wire(self.result("report", self.config, "--baseline", ident)["report"]).complete)

    def test_back_to_a_chosen_one_and_forward_again(self):
        self.write("help/guide.md", "# Guide\n\nRetention is 30 days.\n\nThe plan has 5 seats.\n\n<!-- third -->\n")
        self.frozen(30, 5)
        third = self.promote("--label", "provisional", "--until", "2090-01-01T00:00:00Z", "--reason", "x")["baseline"]["id"]
        done = self.rollback(self.first)
        self.assertEqual(([b["id"] for b in done["revoked"]], self.standings()), ([third, self.second], {self.first: "current", self.second: "revoked", third: "revoked"}))
        self.assertIn("counts now", self.refused("rollback", self.config, self.first, "--reason", "x", "--actor", "y"))
        self.assertIn("was taken back", self.refused("rollback", self.config, self.second, "--reason", "x", "--actor", "y"))
        with self.store() as store:
            state = store.get(self.first).parent
        self.assertIn("no approval", self.refused("rollback", self.config, state, "--reason", "x", "--actor", "y"))
        again = self.promote(self.second, approver="sam")["baseline"]
        self.assertEqual((again["id"], again["approved_by"], again["revoked_at"], self.standings()[self.second], self.standings()[self.first]), (self.second, "sam", None, "current", "superseded"))
        with self.store() as store:
            self.assertEqual([x.revoked_at is not None for x in store.history(self.second)], [False, True, False])

    def test_until_none_is_left(self):
        self.rollback()
        done = self.rollback()
        self.assertEqual((done["current"], set(self.standings().values())), (None, {"revoked"}))
        self.assertIn("nothing to take back", self.refused("rollback", self.config, "--reason", "x", "--actor", "y"))
        self.cli("baseline", "verify", self.config, "approved", code=2)
        self.assertEqual(self.promote(self.first, approver="sam")["baseline"]["standing"], "current", "the first one again")
        self.assertIn("needs a reason", self.refused("rollback", self.config, "--reason", " ", "--actor", "y"))

    def test_an_expired_approval_does_not_make_room(self):
        """The release is still out there. Somebody has to look at it, and an older approval says nothing about it."""
        end = "2030-01-01T00:00:00Z"
        self.write("help/new.md", "Another page.\n")
        self.frozen(30, 5)
        third = self.promote("--label", "provisional", "--until", end, "--reason", "x")["baseline"]["id"]
        late = lambda: datetime(2030, 1, 1, tzinfo=timezone.utc)  # noqa: E731
        self.assertEqual(self.standings()[third], "current")
        rows = {b["id"]: b["standing"] for b in baselines.listing(self.config, clock=late).result["baselines"]}
        self.assertEqual((rows[third], rows[self.second]), ("expired", "superseded"))
        self.assertIn(f"provisional, expired, approved by rita on {datetime.now(timezone.utc):%Y-%m-%d}, ended {end}", "\n".join(baselines.verify(self.config, "approved", clock=late).lines))
        with self.assertRaisesRegex(InvalidInput, "in the future"):
            approving.promote(self.config, third, approver="rita", label="provisional", until=end, reason="x", clock=late)
        longer = approving.promote(self.config, third, approver="rita", label="provisional", until="2031-01-01T00:00:00Z", reason="x", clock=late).result["baseline"]
        self.assertEqual((longer["id"], longer["rev"], longer["standing"]), (third, 2, "current"))

    def test_the_time_of_an_approval_decides(self):
        """An import writes all records at once, in the order of their names."""
        with self.store(readonly=False) as store:
            first, second = store.get(self.first), store.get(self.second)
            for one, other in ((first, second), (second, first)):
                with store.change("import", actor="ivan") as change:
                    change.save(replace(one, created_at="2027-01-01T00:00:00Z"))
                with store.change("import", actor="ivan") as change:
                    change.save(replace(other, created_at="2026-01-01T00:00:00Z"))
                self.assertEqual([b.id for b in baselines.approvals(store)], [one.id, other.id])

    def test_the_same_approval_twice(self):
        before = self.records()
        self.assertEqual(self.promote(approver="sam")["baseline"]["approved_by"], "rita")
        self.assertEqual(self.records(), before)

    def test_a_damaged_state_is_named_after_a_rollback(self):
        with self.store() as store:
            manifest = store.blobs.path(store.get(self.first).manifest)
        manifest.write_bytes(manifest.read_bytes().replace(b"kazproof.baseline", b"kazproof.basemine"))
        said = self.result("baseline", "rollback", self.config, "--reason", "x", "--actor", "y", code=1)
        self.assertEqual((said["current"]["id"], len(said["problems"])), (self.first, 1), "the wrong approval is gone all the same")

    def test_a_changed_record_is_named_after_a_rollback(self):
        with self.store(readonly=False) as store:
            store.db.execute("DROP TRIGGER revision_update")
            item = store.history("coverage:guide")[0]
            store.db.execute("UPDATE revision SET body=? WHERE id=? AND rev=1", (r.dump(replace(item, method="scan")), item.id))
        text = self.cli("baseline", "rollback", self.config, "--reason", "x", "--actor", "y", code=1)
        self.assertIn("It cannot be used: coverage:guide@1 was modified", text)


class ReportTests(ApprovalCase):
    def view(self, *args) -> view.Report:
        return view.from_wire(self.result("report", self.config, *args)["report"])

    def test_a_folder_in_arabic_letters_gives_the_name(self):
        """The project is called `check` inside. In the title and the footer stands what the person called it."""
        given = [x for x in self.base.iterdir() if x.name != ".kazproof"]
        place = self.base / "أرشيف العملاء"
        for project, folder, shown in (("check", place, place.name), ("2026", self.base / "عملاء 2026", "عملاء 2026"), ("check", self.base / "Audit", "check"), ("billing", self.base / "فحصي", "billing")):
            folder.mkdir()
            for item in given:
                (shutil.copytree if item.is_dir() else shutil.copy)(item, folder / item.name)
            config = folder / "project.toml"
            config.write_text(re.sub("(?m)^project = .*$", f'project = "{project}"', self.config.read_text(encoding="utf-8")), encoding="utf-8")
            for command in ("init", "snapshot", "audit"):
                self.cli(command, config, code=None)
            self.cli("report", config, "--format", "json", "--format", "markdown", "--in", "en", "--in", "ar", "--output", folder / "out")
            told = json.loads((folder / "out/report.json").read_text(encoding="utf-8"))
            self.assertEqual((told["project"], told.get("name")), (project, shown if shown != project else None))
            self.assertIn(f"# Audit report: {shown}\n", (folder / "out/report.en.md").read_text(encoding="utf-8"))
            self.assertIn(f"# تقرير التدقيق: {shown}\n", (folder / "out/report.ar.md").read_text(encoding="utf-8"))

    def page(self, *args) -> str:
        self.cli("report", self.config, "--format", "markdown", "--in", "en", "--in", "ar", "--output", self.base / "out", *args)
        return (self.base / "out/report.en.md").read_text(encoding="utf-8") + (self.base / "out/report.ar.md").read_text(encoding="utf-8")

    def test_an_approval_changes_no_comparison(self):
        """An older state that is approved later must not become the one to compare with."""
        first, second = self.frozen(30, 5), self.frozen(14, 5)
        self.assertEqual(self.view().since.id, second)
        clean = self.promote(first)["baseline"]["id"]
        self.assertEqual(self.view().since.id, second)
        self.assertEqual(self.view("--baseline", second).since.id, first)
        self.assertIsNone(self.view("--baseline", clean).since)
        third = self.result("baseline", "freeze", self.config)["baseline"]
        self.assertEqual(third["id"], second)
        self.product(14, 9)
        self.cli("audit", self.config, code=None)
        self.assertEqual(self.result("baseline", "freeze", self.config)["baseline"]["parent"], second)
        self.assertEqual(self.view("--compared-with", "approved").since.id, clean)

    def test_what_a_report_says_about_it(self):
        ident = self.frozen(30, 5)
        with self.store(readonly=False) as store, store.change("test", actor="x") as change:
            change.save(replace(store.get(ident), created_at="2026-01-02T03:04:05Z"))
        self.assertIsNone(self.view("--baseline", ident).baseline.approval)
        clean = self.promote("--reason", "All read")["baseline"]
        shown = self.view("--baseline", clean["id"]).baseline
        self.assertEqual((shown.created_at, shown.approval), ("2026-01-02T03:04:05Z", view.Approval(at=clean["created_at"], until=None, standing="current", by="rita", reason="All read")))
        page, day = self.page("--baseline", "approved"), clean["created_at"][:10]
        for text in ("It was frozen on 2026-01-02.", f"It was approved on {day}, with nothing open at that time. Approved by: rita. Reason given: All read", "جهة الاعتماد: ", "، ولم يكن فيها حينها شيء مفتوح."):
            self.assertIn(text, page)
        self.assertNotIn("clean", page, "nobody knows that the documents are right")
        self.frozen(14, 5)
        self.accept("2090-01-01T00:00:00Z")
        self.frozen(14, 5)
        self.promote("--label", "exceptions")
        self.assertIn("Only accepted findings were left, and the approval ends on 2090-01-01.", self.page("--baseline", "approved"))
        self.assertIn("Another approval came later and counts now.", self.page("--baseline", clean["id"]))
        self.promote("--label", "provisional", "--until", "2089-01-01T00:00:00Z", "--reason", "No time")
        self.assertIn("Not everything was settled, and the approval ends on 2089-01-01.", self.page("--baseline", "approved"))
        taken = self.result("baseline", "rollback", self.config, "--reason", "Too early", "--actor", "olga")["revoked"][0]
        page = self.page("--baseline", taken["id"])
        self.assertIn(f"The approval was taken back on {taken['revoked_at'][:10]}. Reason given: Too early", page)
        self.assertIn("سُحب الاعتماد بتاريخ", page)

    def test_the_clock_does_not_change_a_report(self):
        self.frozen(30, 5)
        self.promote("--label", "provisional", "--until", "2030-01-01T00:00:00Z", "--reason", "x")
        from kazproof.app import reporting
        past, late = (reporting.report(self.config, ident="approved", clock=lambda year=year: datetime(year, 1, 1, tzinfo=timezone.utc)).result for year in (2029, 2031))
        self.assertEqual(past, late)


if __name__ == "__main__":
    unittest.main()
