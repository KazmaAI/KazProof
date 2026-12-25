"""Verification: only somebody else closes a cause, only all places together, and only if the check finds the former mistake."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain import records as r
from kazproof.project import load_project
from kazproof.storage.store import Store
from support.causes import DAYS, LIMIT, REST, claim_toml, selector_toml
from support.project import rule_toml, source_toml
from test_comparing import ComparingCase
from test_earlier import EarlierCase
from test_fixing import FixCase
from test_release import BUILD, SCENARIOS, ReleaseCase

NEW = "Records are kept for 14 days."


class Steps:
    """Recording and verifying a correction. Every step leaves a consistent state."""

    def fix(self, action: str, ident: str, *args: object, code: int | None = 0, actor: str = "", reason: str = "Read every page") -> dict:
        self.outcome = self.run_json("fix", action, self.config, ident, "--actor", actor or ("lee" if action == "applied" else "ann"), *(("--reason", reason) if action == "verify" else ()), *args, code=code)
        self.assertEqual(self.result("workspace", "check", self.config)["problems"], [])
        return self.outcome["result"]["fix"]

    def state(self) -> tuple[object, ...]:
        """Every record with its revisions, every run and all content."""
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return store.last_event(), [x.ref for k in r.KINDS for x in store.heads(k)], [(x.id, x.status) for x in store.runs()], sorted(store.blobs)

    def refuses(self, action: str, ident: str, *args: object, actor: str = "", reason: str = "Read every page") -> str:
        """The step is refused, and nothing at all has changed."""
        before = self.state()
        self.cli("fix", action, self.config, ident, "--actor", actor or ("lee" if action == "applied" else "ann"), *(("--reason", reason) if action == "verify" else ()), *args, code=2)
        self.assertEqual(self.state(), before)
        return self.stderr

    def members(self, cause: str) -> list[r.Finding]:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return [store.get(f) for f in store.get(cause).members]

    def statuses(self, cause: str) -> set[str]:
        return {f.status for f in self.members(cause)}

    def record_of(self, ident: str) -> r.Record:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return store.get(ident)

    @staticmethod
    def at(fix: dict) -> dict[str, str]:
        return {p["place"]: p["state"] for p in fix["places"]}


class VerifyCase(Steps, FixCase):
    def approved(self, text: str = DAYS) -> str:
        """An approved correction that nobody has applied yet."""
        self.evaluate()
        cause = self.confirm(text)
        self.folder = self.base / "patches"
        self.propose(cause, "--claims", self.base / "claims.toml", "--output", self.folder, code=None)
        self.cli("fix", "approve", self.config, cause, "--reason", "Fine", "--actor", "kim")
        return cause

    def record(self, code: int = 0) -> None:
        """Somebody records the file with the claims as the pages are now."""
        said = [claim_toml(f"days-{n}", f"Records are kept for {n} days.", "days", [("help", p) for p, x in self.said.items() if x == n], value=n) for n in sorted(set(self.said.values()))]
        self.write("claims.toml", REST + "".join([*self.selectors, *said, *self.claims]))
        self.cli("snapshot", self.config, code=None)
        self.cli("claims", self.config, self.base / "claims.toml", code=code)

    def corrected(self, *names: str, days: int = 14) -> None:
        self.correct(*(names or self.names), days=days)
        self.record()


class ReturnTests(VerifyCase):
    """The mistake is back before anybody verified its correction."""

    def awaiting(self) -> str:
        cause = self.approved()
        self.corrected()
        self.assertEqual(self.fix("applied", cause)["status"], "awaiting_verification")
        return cause

    def fixed(self, cause: str) -> r.Record:
        return self.record_of(r.make_id("remediation", cause))

    def test_one_place_is_wrong_again(self):
        cause = self.awaiting()
        self.corrected("page-01.md", days=30)
        self.cli("watch", self.config, code=None)
        self.assertEqual((self.fixed(cause).status, self.record_of(cause).status), ("reopened", "confirmed"))
        self.assertIn("is wrong again", self.fixed(cause).reason)

    def test_a_new_member_was_never_corrected(self):
        """Its evidence changes, and it is as wrong as before. The correction of the others still holds."""
        cause = self.awaiting()
        with self.store() as store:
            other = next(f for f in store.heads("finding") if f.cause is None and f.status == "open")
        self.cli("group", "join", self.config, cause, other.id, "--reason", "The same table", "--actor", "kim")
        before = self.record_of(other.id)
        self.assertEqual(before.status, "triaged")
        self.write("product/settings.toml", self.SETTINGS.replace("rows = 400", "rows = 333"))
        self.cli("snapshot", self.config)
        self.cli("watch", self.config, code=None)
        now = self.record_of(other.id)
        self.assertEqual((now.status, self.fixed(cause).status), ("triaged", "awaiting_verification"))
        self.assertIn("333", now.actual)


class ClosingTests(VerifyCase):
    def test_from_the_approval_to_the_end(self):
        cause = self.approved()
        self.use(self.folder)
        self.use(self.folder, "claims", "")
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        fix = self.fix("applied", cause)
        self.assertEqual((fix["status"], fix["states"], fix["approved_by"], fix["editors"], fix["outstanding"]), ("awaiting_verification", {"right": 3}, "kim", ["lee"], []))
        self.assertEqual(self.statuses(cause), {"awaiting_verification"})
        fix = self.fix("verify", cause)
        self.assertEqual((fix["status"], fix["verifier"], fix["states"], {p["control"] for p in fix["places"]}), ("verified", "ann", {"right": 3}, {"contradicted"}))
        self.assertEqual((self.statuses(cause), self.record_of(cause).status), ({"closed"}, "resolved"))
        self.assertEqual({f.reason for f in self.members(cause)}, {"ann verified the correction by lee. Read every page"})
        with self.store() as store:
            item = store.get(fix["id"])
            new, former = map(store.get, item.checks)
            self.assertEqual((new.outcome, former.outcome, new.population, new.method, new.artifact), ("passed", "passed", "3 places", "kazproof fix verify", former.artifact))
            self.assertEqual({store.get(s).source for s in (*item.before, *item.after)}, {"source:help", "source:product"})
            self.assertFalse(set(item.before) & set(item.after) - {s for s in item.after if store.get(s).source == "source:product"}, "the help pages have another capture")
            proof = json.loads(store.blobs.get(new.artifact))
            self.assertEqual((proof["format"], proof["schema"], proof["cause"].partition("@")[0], [(p["before"], p["after"], p["state"], p["control"]) for p in proof["places"]]), ("kazproof-verification", 1, cause, [(DAYS, NEW, "right", "contradicted")] * 3))
            self.assertEqual({store.get(ref).id for ref in item.affected}, {p["occurrence"] for p in proof["places"]}, "every affected place is recorded")
        self.assertIn("is verified", self.refuses("verify", fix["id"]))
        self.assertIn("is verified", self.refuses("applied", fix["id"]))

    def test_the_report_shows_the_old_and_the_new_words(self):
        """Once it is corrected the page only states the new words. Whoever reads the report wants to see what was changed."""
        cause = self.approved()
        out = self.base / "out"

        def told() -> tuple[list, str, str, dict, list]:
            self.cli("report", self.config, *(x for kind in ("json", "markdown", "csv", "sarif") for x in ("--format", kind)), "--in", "en", "--in", "ar", "--output", out)
            view = json.loads((out / "report.json").read_text(encoding="utf-8"))
            fix = next(c["correction"] for c in view["causes"] if c["id"] == cause)
            rows = [x for x in csv.DictReader(io.StringIO((out / "findings.csv").read_text(encoding="utf-8-sig"))) if x["cause"] == cause]
            sarif = [x["properties"].get("correction") for x in json.loads((out / "report.sarif").read_text(encoding="utf-8"))["runs"][0]["results"]]
            return fix, (out / "report.en.md").read_text(encoding="utf-8"), (out / "report.ar.md").read_text(encoding="utf-8"), rows, [x for x in sarif if x]
        fix, english, arabic, rows, sarif = told()
        self.assertEqual([(x["before"], x["after"]) for x in fix["words"]], [(DAYS, NEW)] * 3)
        self.assertIn("Old and new words of the correction: Approved\n", english)
        self.assertEqual({(x["words_before"], x["words_after"]) for x in rows}, {(DAYS, NEW)})
        self.assertEqual([(w["before"], w["after"]) for x in sarif for w in x["words"]], [(DAYS, NEW)] * 3)
        left = ("This place still has to follow.", "ما زال هذا الموضع بحاجة إلى التصحيح.")
        self.assertEqual([page.count(x) for page, x in zip((english, arabic), left)], [0, 0])  # Nobody has begun.
        self.corrected(self.names[0])
        self.fix("applied", cause)
        self.cli("watch", self.config, code=None)
        _, english, arabic, _, _ = told()
        for page, x in zip((english, arabic), left):
            lines = [line for line in page.splitlines() if NEW in line and DAYS in line]
            self.assertEqual({name: [x in line for line in lines if name in line] for name in self.names}, {name: [name != self.names[0]] for name in self.names})
        self.corrected()
        self.fix("applied", cause)
        self.fix("verify", cause)
        fix, english, arabic, rows, _ = told()
        self.assertEqual((fix["status"], [(x["before"], x["after"]) for x in fix["words"]]), ("verified", [(DAYS, NEW)] * 3))
        for page, head in ((english, "Old and new words of the correction: Verified"), (arabic, "الصياغة السابقة والجديدة في التصحيح: تم التحقق منه")):
            table = page.partition(head)[2].partition("\n\n- ")[0]
            self.assertEqual((table.count(DAYS), table.count(NEW)), (3, 3))
        self.assertEqual({(x["words_before"], x["words_after"]) for x in rows}, {(DAYS, NEW)})

    def test_nothing_changed(self):
        cause = self.approved()
        self.assertIn("nobody recorded that it was applied", self.refuses("verify", cause))
        self.assertIn(f"no place of {cause} has changed", self.refuses("applied", cause))
        self.assertEqual((self.record_of(cause).status, self.statuses(cause)), ("confirmed", {"proposed"}))
        self.write("help/export.md", "# Export\n\nSomething else.\n")
        self.assertIn(f"no place of {cause} has changed", self.refuses("applied", cause))

    def test_all_places_or_none(self):
        cause = self.approved()
        self.corrected("page-00.md")
        fix = self.fix("applied", cause)
        self.assertEqual((fix["status"], len(fix["outstanding"]), self.at(fix)), ("applied", 2, {"help/page-00.md:3": "right", "help/page-01.md:3": "waits", "help/page-02.md:3": "waits"}))
        fix = self.fix("verify", cause, code=3)
        self.assertEqual((fix["status"], fix["verifier"], fix["checks"], len(fix["outstanding"]), self.outcome["result"]["verified"]), ("applied", None, [], 2, False))
        self.assertEqual((self.statuses(cause), self.record_of(cause).status), ({"awaiting_verification", "proposed"}, "confirmed"))
        self.corrected("page-01.md")
        self.assertEqual(self.fix("verify", cause, code=3)["states"], {"right": 2, "waits": 1}, "these are the approved words, so nobody has to say who typed them")
        self.corrected("page-02.md")
        self.fix("applied", cause)
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_a_wrong_correction_fails(self):
        cause = self.approved()
        self.corrected("page-00.md", "page-01.md")
        self.corrected("page-02.md", days=41)
        fix = self.fix("applied", cause, code=1)
        self.assertEqual((fix["status"], fix["states"]), ("applied", {"right": 2, "wrong": 1}))
        fix = self.fix("verify", cause, code=1)
        self.assertEqual((fix["status"], fix["verifier"], len(fix["outstanding"]), len(fix["checks"])), ("failed", "ann", 1, 2))
        self.assertEqual({self.record_of(c).outcome for c in fix["checks"]}, {"failed", "passed"}, "the check itself works")
        self.assertEqual((self.statuses(cause), self.record_of(cause).status), ({"awaiting_verification", "triaged"}, "confirmed"))
        self.assertIn("is failed", self.refuses("verify", cause))
        self.corrected("page-02.md")
        fix = self.fix("applied", cause, "--summary", "The last page as well")
        self.assertEqual((fix["status"], fix["editor"], fix["approved_by"], fix["summary"]), ("awaiting_verification", "lee", None, "The last page as well"))
        self.assertEqual(self.fix("verify", cause, actor="kim")["status"], "verified")

    def test_a_change_that_nobody_recorded(self):
        """Without approved words, somebody has to answer for each of them."""
        self.evaluate()
        cause = self.confirm()
        self.corrected("page-00.md")
        self.fix("applied", cause)
        self.corrected("page-01.md")
        self.assertIn("page-01.md:3 changed after the correction was recorded", self.refuses("verify", cause))
        self.assertEqual(self.fix("applied", cause, actor="bob")["editors"], ["bob", "lee"])
        self.fix("verify", cause, code=3)
        self.corrected("page-00.md", days=15)
        self.assertIn("page-00.md:3 changed after the correction was recorded", self.refuses("verify", cause))

    def test_nobody_verifies_the_own_work(self):
        cause = self.approved()
        self.corrected()
        self.fix("applied", cause)
        for name in ("lee", "LEE", "lee ", "\uff4cee"):
            self.assertIn("wrote a part of this correction", self.refuses("verify", cause, actor=name))
        self.assertIn("needs a reason", self.refuses("verify", cause, reason=" "))
        self.assertEqual(self.fix("verify", cause, actor="kim")["verifier"], "kim", "whoever approved the words did not write them")

    def test_other_words_have_another_editor(self):
        cause = self.approved()
        for name in self.names:
            self.write(f"help/{name}", f"# {name}\n\nWe keep records for 14 days.\n")
        self.write("claims.toml", REST + "".join([*self.selectors, claim_toml("days-14", "We keep records for 14 days.", "days", [("help", n) for n in self.names], value=14), *self.claims]))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        fix = self.fix("applied", cause, actor="bob")
        self.assertEqual((fix["editor"], fix["approved_by"], fix["editors"], [p["after"] for p in fix["places"]]), ("bob", None, ["bob", "lee"], ["We keep records for 14 days."] * 3))
        for name in ("bob", "lee"):
            self.assertIn("wrote a part", self.refuses("verify", cause, actor=name))
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_the_approved_words_keep_their_editor(self):
        cause = self.approved()
        self.corrected()
        fix = self.fix("applied", cause, actor="bob")
        self.assertEqual((fix["editor"], fix["approved_by"], fix["editors"]), ("lee", "kim", ["lee"]), "bob only typed what lee wrote and kim approved")

    def test_a_correction_without_a_proposal(self):
        self.evaluate()
        offered = self.proposal(DAYS)["id"]
        self.corrected()
        self.assertIn(offered, self.refuses("applied", offered))
        cause = self.confirm()
        self.assertIn("nobody recorded a correction", self.refuses("verify", cause))
        fix = self.fix("applied", cause)
        self.assertEqual((fix["status"], fix["editor"], fix["approved_by"], fix["states"]), ("awaiting_verification", "lee", None, {"right": 3}))
        self.assertIn("wrote a part", self.refuses("verify", cause, actor="lee"))
        self.assertEqual(self.fix("verify", cause)["status"], "verified")
        shown = self.cli("fix", "show", self.config, cause)
        self.assertRegex(shown, r"verified  by lee  for cause:(?s:.*)3 places: 3 changed(?s:.*)applied by lee|awaiting_verification by lee(?s:.*)verified by ann")

    def test_a_proposal_waits_for_its_approval(self):
        self.evaluate()
        cause = self.confirm()
        self.propose(cause)
        self.corrected()
        self.assertIn("is only proposed", self.refuses("applied", cause))
        self.cli("fix", "reject", self.config, cause, "--reason", "Other words", "--actor", "kim")
        self.assertEqual(self.fix("applied", cause)["editors"], ["lee"])

    def test_a_disputed_cause_is_not_corrected(self):
        self.evaluate()
        cause = self.confirm()
        self.group("dispute", cause, "--owner", "product")
        self.corrected()
        self.assertIn("disputed", self.refuses("applied", cause))


class PlaceTests(VerifyCase):
    def test_the_recorded_words_have_to_follow(self):
        cause = self.approved()
        self.use(self.folder)
        fix = self.fix("applied", cause, code=None)
        self.assertEqual((fix["status"], fix["states"]), ("applied", {"record": 3}))
        self.assertIn("record that file again", fix["places"][0]["note"])
        self.correct(*self.names)
        self.record()
        self.fix("applied", cause)
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_a_page_that_was_deleted(self):
        cause = self.approved()
        (self.base / "help/page-02.md").unlink()
        del self.said["page-02.md"]
        self.corrected("page-00.md", "page-01.md")
        fix = self.fix("applied", cause)
        self.assertEqual((fix["status"], self.at(fix)), ("awaiting_verification", {"help/page-00.md:3": "right", "help/page-01.md:3": "right", "help/page-02.md:3": "gone"}))
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_a_page_with_a_new_name_still_says_it(self):
        cause = self.approved()
        (self.base / "help/page-02.md").rename(self.base / "help/moved.md")
        del self.said["page-02.md"]
        self.corrected("page-00.md", "page-01.md")
        fix = self.fix("applied", cause)
        self.assertEqual(fix["states"], {"right": 2, "waits": 1})
        self.assertIn("The same sentence stands in moved.md now.", [p["note"] for p in fix["places"]])
        self.fix("verify", cause, code=3)
        self.assertEqual(self.record_of(cause).status, "confirmed")

    def test_a_statement_that_was_only_taken_from_the_record(self):
        """The page says the same as before. Without the record nobody would look at it any more."""
        cause = self.approved()
        self.correct("page-00.md", "page-01.md")
        del self.said["page-02.md"]
        self.record()
        fix = self.fix("applied", cause)
        self.assertEqual((fix["status"], self.at(fix)["help/page-02.md:3"]), ("applied", "waits"))
        self.assertIn("The page still has the same sentence.", [p["note"] for p in fix["places"]])

    def test_a_finding_ends_with_its_statement(self):
        """Without any correction on record. The page and the record have to change together."""
        self.evaluate()
        cause = self.confirm()
        del self.said["page-02.md"]
        self.record()
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.statuses(cause), {"triaged"}, "the page still says it")
        self.write("help/page-02.md", "# page-02.md\n")
        self.write("help/new.md", f"# New\n\n{DAYS}\n")
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.statuses(cause), {"triaged"}, "another page says it now")
        (self.base / "help/new.md").unlink()
        self.cli("watch", self.config, code=None)
        self.assertEqual(sorted((f.status, f.reason) for f in self.members(cause)), [("awaiting_verification", "The statement was removed from its page and from the record."), *[("triaged", "")] * 2])
        self.said["page-02.md"] = 30
        self.write("help/page-02.md", f"# page-02.md\n\n{DAYS}\n")
        self.record()
        self.cli("watch", self.config, code=None)
        self.assertEqual({f.status for f in self.members(cause)}, {"triaged", "open"})

    def test_a_file_that_the_project_leaves_out(self):
        cause = self.approved()
        self.correct("page-00.md", "page-01.md")
        self.configure(source_toml("help", extra='exclude = ["page-02.md"]'), source_toml("product", role="behavior"))
        del self.said["page-02.md"]
        self.record()
        fix = self.fix("applied", cause, code=None)
        hidden = next(p for p in fix["places"] if p["place"].startswith("help/page-02.md"))
        self.assertEqual(hidden["state"], "unread")
        self.fix("verify", cause, code=3)
        self.assertEqual(self.record_of(cause).status, "confirmed")
        self.assertIn("is no place of this correction", self.refuses("verify", cause, "--inspected", hidden["occurrence"], "--inspected", "occ:other"))
        fix = self.fix("verify", cause, "--inspected", hidden["occurrence"])
        self.assertEqual(fix["status"], "verified")
        self.assertIn("The verifier read 1 place, because no rule could judge it", self.record_of(fix["checks"][0]).limitations)

    def test_reading_does_not_overrule_a_check(self):
        cause = self.approved()
        self.corrected("page-00.md", "page-01.md")
        fix = self.fix("applied", cause)
        late = next(p["occurrence"] for p in fix["places"] if p["state"] == "waits")
        self.assertIn("reading it does not change that", self.refuses("verify", cause, "--inspected", late))

    def test_an_accepted_exception_is_left_alone(self):
        self.evaluate()
        cause = self.confirm()
        kept = next(f.id for f in self.members(cause) if self.place(f).endswith("page-02.md"))
        self.cli("review", "triage", self.config, kept, "--status", "accepted", "--until", "2028-01-01T00:00:00Z", "--reason", "Old page", "--actor", "kim")
        self.corrected("page-00.md", "page-01.md")
        self.assertEqual(self.fix("applied", cause)["states"], {"right": 2})
        self.fix("verify", cause)
        self.assertEqual((self.statuses(cause), self.record_of(cause).status), ({"accepted", "closed"}, "resolved"))

    def place(self, found: r.Finding) -> str:
        with self.store() as store:
            return store.get(store.get(found.decisions[0]).occurrence).path

    def test_a_product_that_follows_its_guide(self):
        self.evaluate()
        cause = self.confirm()
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 30"))
        fix = self.fix("applied", cause)
        self.assertEqual((fix["states"], {p["before"] == p["after"] for p in fix["places"]}), ({"right": 3}, {True}))
        self.assertEqual(self.fix("verify", cause)["status"], "verified")


class ControlTests(VerifyCase):
    def test_other_evidence_proves_nothing(self):
        """The pages stay as they are. The selector points at another setting that has the wanted value."""
        self.write("product/settings.toml", self.SETTINGS + "[archive]\ndays = 30\n")
        cause = self.approved()
        self.selectors[0] = selector_toml("days", "archive.days")
        self.record()
        fix = self.fix("applied", cause)
        self.assertEqual(fix["states"], {"right": 3}, "by the new evidence")
        fix = self.fix("verify", cause, code=3)
        self.assertEqual((fix["states"], {p["note"] for p in fix["places"]}), ({"untested": 3}, {"The check calls the former state supported."}))
        self.assertEqual((self.statuses(cause), self.record_of(cause).status), ({"awaiting_verification"}, "confirmed"))

    def test_the_control_leaves_no_trace(self):
        cause = self.approved()
        self.corrected()
        self.fix("applied", cause)
        with self.store() as store:
            before = {k: [x.ref for x in store.heads(k)] for k in ("occurrence", "evidence", "decision", "binding", "claim")}
        self.fix("verify", cause)
        with self.store() as store:
            self.assertEqual({k: [x.ref for x in store.heads(k)] for k in before}, before)
            self.assertNotIn("control", {e.operation for e in store.events()})

    def place_of(self, cause: str) -> str:
        with self.store() as store:
            return store.get(store.get(store.get(cause).members[0]).decisions[0]).occurrence.partition("@")[0]

    def test_the_editor_does_not_decide(self):
        """No rule can compare the setting with the new words, so a person has to. That cannot be the editor."""
        self.evaluate()
        cause = self.confirm()
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", 'days = "a while"'))
        self.corrected()
        self.assertEqual(self.fix("applied", cause, code=None)["states"], {"review": 3})
        with self.store() as store:
            places = [store.get(store.get(f).decisions[0]).occurrence.partition("@")[0] for f in store.get(cause).members]
        for who, state in (("LEE", "own"), ("ann", "right")):
            for place in places:
                self.cli("review", "decide", self.config, place, "--question", "behavior", "--verdict", "supported", "--reason", "Asked the team", "--actor", who)
            self.assertEqual(self.fix("verify", cause, code=None)["states"], {state: 3})
        self.assertEqual(self.record_of(cause).status, "resolved")

    def test_a_list_that_says_something_else_than_the_page(self):
        """Somebody changes the list of claims so that it is right, while the pages still say something wrong."""
        S, N = "Records are kept for 30 days.", "Records are kept for 14 days."
        for title, page, said, value, state in (("the page has another wrong number", "Records are kept for 21 days.", N, 14, "record"), ("the page says the former number in other words", "All records are kept for 30 days.", N, 14, "record"),
                                                ("only the value is changed", S + "\n\nThank you.", S, 14, "review"), ("the words change and stay wrong", "All records are kept for 30 days.", "All records are kept for 30 days.", 14, "review"),
                                                ("both are right", N, N, 14, "right")):
            with self.subTest(title):
                self.setUp()
                self.evaluate()
                cause = self.confirm()
                for name in self.names:
                    path = self.base / "help" / name
                    path.write_text(path.read_text(encoding="utf-8").replace(S, page), encoding="utf-8")
                self.write("claims.toml", REST + "".join([*self.selectors, claim_toml("days-14", said, "days", [("help", p) for p in self.names], value=value), *self.claims]))
                self.cli("snapshot", self.config, code=None)
                self.cli("claims", self.config, self.base / "claims.toml", code=None)
                self.assertEqual(self.fix("applied", cause, code=None)["states"], {state: 3})
                if state == "right":
                    continue
                self.assertEqual(self.fix("verify", cause, code=3)["states"], {state: 3})
                self.assertNotIn("closed", self.statuses(cause))

    def test_the_editor_does_not_choose_the_evidence(self):
        self.write("product/settings.toml", self.SETTINGS + "[archive]\ndays = 15\n")
        self.evaluate()
        cause = self.confirm()
        self.correct(*self.names, days=15)
        self.selectors[0] = selector_toml("days", "archive.days")
        said = [claim_toml("days-15", "Records are kept for 15 days.", "days", [("help", p) for p in self.names], value=15)]
        self.write("claims.toml", REST + "".join([*self.selectors, *said, *self.claims]))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml", "--actor", "lee")
        fix = self.fix("applied", cause)
        self.assertEqual((fix["states"], {p["note"] for p in fix["places"]}), ({"own": 3}, {"lee made the correction and also chose the evidence."}))
        self.fix("verify", cause, code=3)

    def test_the_evidence_has_a_new_place(self):
        """The setting was renamed together with the correction. The former state has it at the former place only."""
        self.evaluate()
        cause = self.confirm()
        self.write("product/settings.toml", self.SETTINGS.replace("[retention]\ndays", "[storage]\ndays").replace("trial = 14", "[retention]\ntrial = 14"))
        self.selectors[0] = selector_toml("days", "storage.days")
        self.corrected()
        self.fix("applied", cause)
        fix = self.fix("verify", cause)
        self.assertEqual((fix["status"], self.record_of(fix["checks"][1]).limitations), ("verified", ("The evidence of 3 places stands elsewhere now, where the former state had nothing, so the former place was read",)))

    def test_a_lower_severity_is_no_correction(self):
        self.evaluate()
        cause = self.confirm()
        first = self.members(cause)[0].id
        self.cli("review", "triage", self.config, first, "--severity", "Low", "--reason", "Not important", "--actor", "lee")
        self.corrected()
        self.fix("applied", cause)
        self.fix("verify", cause, code=3)
        self.assertEqual(self.outcome["result"]["fix"]["eased"], [f"lee made the correction and lowered the severity of {first}. Somebody else has to set it with kazproof review triage"])
        self.cli("review", "triage", self.config, first, "--severity", "Low", "--reason", "Never mind", "--actor", "lee", code=None)
        self.cli("review", "triage", self.config, first, "--severity", "High", "--reason", "It is", "--actor", "kim")
        self.cli("review", "triage", self.config, first, "--severity", "Low", "--reason", "Read it again", "--actor", "kim")
        self.assertEqual(self.fix("verify", cause)["status"], "verified")


class AroundTests(VerifyCase):
    def test_a_copy_that_nobody_added(self):
        cause = self.approved()
        self.corrected()
        self.write("help/page-07.md", f"# page-07.md\n\n{DAYS}\n")
        self.said["page-07.md"] = 30
        self.record()
        self.fix("applied", cause)
        fix = self.fix("verify", cause, code=3)
        self.assertEqual([x["places"] for x in fix["others"]], [["help/page-07.md:3"]])
        self.assertEqual(self.statuses(cause), {"awaiting_verification"})
        self.group("join", cause, fix["others"][0]["finding"])
        self.corrected("page-07.md")
        self.fix("applied", cause)
        fix = self.fix("verify", cause)
        self.assertEqual((fix["status"], fix["states"]), ("verified", {"right": 4}))

    def test_a_new_mistake_on_a_corrected_page(self):
        cause = self.approved()
        self.correct(*self.names)
        self.write("help/page-00.md", f"# page-00.md\n\n{NEW}\n\n{LIMIT}\n")
        self.claims[0] = claim_toml("rows", LIMIT, "rows", [("help", "export.md"), ("help", "page-00.md")], value=500, unit=None)
        self.record()
        fix = self.fix("applied", cause, code=1)
        self.assertEqual((fix["states"], [x["places"] for x in fix["brought"]]), ({"right": 3}, [["help/page-00.md:5"]]))
        fix = self.fix("verify", cause, code=1)
        self.assertEqual((fix["status"], self.record_of(cause).status), ("failed", "confirmed"))

    def test_an_old_mistake_on_a_corrected_page(self):
        """The other sentence was on the page before. It has its own finding and does not count here."""
        self.write("help/page-00.md", f"# page-00.md\n\n{DAYS}\n\n{LIMIT}\n")
        self.claims[0] = claim_toml("rows", LIMIT, "rows", [("help", "export.md"), ("help", "page-00.md")], value=500, unit=None)
        cause = self.approved()
        self.correct(*self.names)
        self.write("help/page-00.md", f"# page-00.md\n\n{NEW}\n\n{LIMIT}\n")
        self.record()
        self.assertEqual(self.fix("applied", cause)["brought"], [])
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_a_mistake_that_comes_back(self):
        cause = self.approved()
        self.corrected()
        self.fix("applied", cause)
        fix = self.fix("verify", cause)
        self.corrected("page-01.md", days=30)
        self.cli("watch", self.config, code=None)
        self.assertEqual((self.statuses(cause), self.record_of(cause).status, self.record_of(fix["id"]).status), ({"closed", "open"}, "confirmed", "reopened"))
        self.assertIn("is reopened", self.refuses("verify", cause))
        self.assertIn("has changed since it was found wrong", self.refuses("applied", cause))
        self.corrected("page-01.md")
        fix = self.fix("applied", cause, actor="ann")
        self.assertEqual((fix["states"], fix["editors"]), ({"right": 1}, ["ann"]), "a new correction with a new editor")
        self.assertEqual((self.fix("verify", cause, actor="lee")["status"], self.statuses(cause)), ("verified", {"closed"}))


class SiteTests(Steps, ReleaseCase):
    def started(self, scenario: str) -> str:
        self.prepare()
        self.step(SCENARIOS[scenario])
        (row,) = self.result("group", "list", self.config)["proposals"]
        self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        return row["id"]

    def test_a_site_that_nobody_published(self):
        cause = self.started("the default becomes 14 days")
        folder = self.base / "patches"
        self.run_json("fix", "propose", self.config, cause, "--actor", "lee", "--claims", self.root / "claims.toml", "--output", folder)
        self.cli("fix", "approve", self.config, cause, "--reason", "Fine", "--actor", "kim")
        FixCase.use(self, folder, "guide", f"{self.root.name}/guide")
        FixCase.use(self, folder, "claims", self.root.name)
        self.cli("snapshot", self.config, code=None)
        self.cli("claims", self.config, self.root / "claims.toml", code=None)
        fix = self.fix("applied", cause, code=None)
        self.assertEqual({p["place"].partition("/")[0]: p["state"] for p in fix["places"]}, {"guide": "right", "site": "waits"})
        fix = self.fix("verify", cause, code=3)
        self.assertEqual((fix["status"], self.record_of(cause).status, "closed" in self.statuses(cause)), ("applied", "confirmed", False))
        BUILD(self.root)
        self.fix("applied", cause)
        fix = self.fix("verify", cause)
        self.assertEqual((fix["status"], self.record_of(cause).status, self.statuses(cause)), ("verified", "resolved", {"closed"}))


class ComparedTests(Steps, ComparingCase):
    def test_a_governing_document_that_says_something_else(self):
        said = "Chat messages are deleted after 90 days."
        self.policy("retention", [said])
        self.page("data", [said])
        self.write("product/settings.toml", "[retention]\ndays = 30\n")
        self.write("claims.toml", REST + selector_toml("days", "retention.days") + claim_toml("chat", said, "days", [("help", "data.md")], value=90))
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("help"), source_toml("product", role="behavior"), rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.compared()
        self.watch()
        (row,) = self.result("group", "list", self.config)["proposals"]
        self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        new = said.replace("90", "30")
        self.page("data", [new])
        self.write("claims.toml", REST + selector_toml("days", "retention.days") + claim_toml("chat", new, "days", [("help", "data.md")], value=30))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.fix("applied", row["id"])
        fix = self.fix("verify", row["id"], code=3)
        self.assertEqual((fix["states"], [x["places"] for x in fix["disagreeing"]]), ({"right": 1}, [["policy/retention.md:8", "help/data.md:3"]]))
        self.assertEqual(self.record_of(row["id"]).status, "confirmed")
        self.policy("retention", [new])
        self.assertEqual(self.fix("verify", row["id"])["status"], "verified")


class TableTests(Steps, ComparingCase):
    """A correction in a cell. Its record also names the row and the column, and the approved words are those of the cell alone."""

    PLANS = {"en": ("| Plan | Storage |", "| Team | {} GB |"), "ar": ("| الباقة | مدة الحفظ |", "| الفريق | {} يومًا |")}
    RIGHT, WRONG = {"en": 50, "ar": 14}, {"en": 100, "ar": 30}

    def table(self, language: str, value: object) -> str:
        head, row = self.PLANS[language]
        return "\n".join((head, "| --- | --- |", row.format(value)))

    def approved(self, language: str) -> str:
        self.policy("retention", [self.table(language, self.RIGHT[language])])
        self.page("data", [self.table(language, self.WRONG[language])])
        self.cli("snapshot", self.config)
        (row,) = [x for x in self.compared("--relation", "conflict").values()]
        self.accept(row["comparison"])
        self.watch()
        (found,) = self.result("group", "list", self.config)["proposals"]
        self.cli("group", "confirm", self.config, found["id"], "--reason", "Read it", "--actor", "sam")
        fix = self.run_json("fix", "propose", self.config, found["id"], "--actor", "lee", code=None)["result"]["fix"]
        self.assertEqual([(x["before"], x["after"]) for x in fix["places"]], [(self.cell(language, self.WRONG[language]), self.cell(language, self.RIGHT[language]))])
        self.cli("fix", "approve", self.config, found["id"], "--reason", "Fine", "--actor", "kim")
        return found["id"]

    def cell(self, language: str, value: object) -> str:
        return self.PLANS[language][1].format(value).split("|")[2].strip()

    def test_the_approval_of_a_cell_stays(self):
        for number, language in enumerate(("en", "ar")):
            with self.subTest(language):
                if number:
                    self.setUp()
                    self.configure(source_toml("policy", role="obligation", extra='approval = "approved"\nlanguage = "ar"'), source_toml("help", extra='language = "ar"'), rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True))
                cause = self.approved(language)
                self.page("data", [self.table(language, self.RIGHT[language])])
                fix = self.fix("applied", cause, actor="bob")
                self.assertEqual((fix["status"], fix["editor"], fix["approved_by"], fix["editors"]), ("awaiting_verification", "lee", "kim", ["lee"]))
                self.assertEqual(self.fix("verify", cause, actor="bob")["status"], "verified")

    def test_other_words_in_the_cell_or_around_it(self):
        right = self.table("en", 50)
        for page in (right.replace("50 GB", "50 GB per person"), right.replace("Storage", "Storage per person"), self.table("en", 60)):
            with self.subTest(page):
                self.setUp()
                cause = self.approved("en")
                self.page("data", [page])
                fix = self.fix("applied", cause, actor="bob", code=None)
                self.assertEqual((fix["editor"], fix["approved_by"]), ("bob", None))


class EarlierTests(Steps, EarlierCase):
    def cause(self, name: str) -> str:
        found = self.finding(name).id
        (row,) = [x for x in self.result("group", "list", self.config)["proposals"] if found in x["findings"]]
        self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        return row["id"]

    def test_the_product_follows_the_guide(self):
        """An earlier audit found it, and a rule judges it now."""
        self.start()
        cause = self.cause("F-1")
        self.product(30)
        fix = self.fix("applied", cause)
        self.assertEqual(fix["states"], {"right": 1})
        fix = self.fix("verify", cause)
        self.assertEqual((fix["status"], [p["control"] for p in fix["places"]], self.record_of(fix["checks"][1]).limitations), ("verified", ["contradicted"], ()))
        self.assertEqual(self.finding("F-1").status, "closed")

    def test_the_words_of_an_earlier_audit_are_corrected(self):
        """Nobody records the claims of an archive again. The words that stand on the page now are read."""
        self.start()
        cause = self.cause("F-1")
        page = self.base / "help/guide.md"
        page.write_text(page.read_text(encoding="utf-8").replace("30 days", "14 days"), encoding="utf-8", newline="\n")
        fix = self.fix("applied", cause)
        self.assertEqual((fix["states"], [(p["before"], p["after"]) for p in fix["places"]]), ({"right": 1}, [("`--days` defaults to 30 days.", "--days defaults to 14 days.")]), "as a reader sees it")
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_only_the_earlier_audit_can_say_what_was_wrong(self):
        self.start("Retention is 30 days.", option=False)
        cause = self.cause("F-1")
        page = self.base / "help/guide.md"
        page.write_text(page.read_text(encoding="utf-8").replace("30 days", "14 days"), encoding="utf-8", newline="\n")
        fix = self.fix("applied", cause)
        self.assertEqual((fix["status"], self.at(fix)), ("applied", {"help/guide.ar.md:2": "unread", "help/guide.ar.md:9": "unread", "help/guide.md:2": "review"}), "one page is only known from the archive, and no rule can judge the new words")
        self.assertEqual(fix["places"][-1]["note"], "The former answer no longer holds, and nobody has given a new one (the statement changed).")
        *unread, new = [p["occurrence"] for p in fix["places"]]
        self.cli("review", "decide", self.config, new, "--question", "behavior", "--verdict", "supported", "--reason", "Read the settings", "--actor", "ann")
        self.assertEqual(self.fix("verify", cause, code=3)["states"], {"right": 1, "unread": 2})
        fix = self.fix("verify", cause, *(x for place in unread for x in ("--inspected", place)))
        self.assertEqual((fix["status"], [self.record_of(c).limitations for c in fix["checks"]]), ("verified", [("The verifier read 2 places, because no rule could judge them",), ("An earlier audit found the mistake at 3 places, and no rule repeated that",)]))


class PromiseTests(Steps, ReleaseCase):
    def test_a_promise_that_was_only_deleted(self):
        """The product breaks a promise of the policy. Without the promise nothing is wrong, but somebody has to say so."""
        self.prepare()
        self.step(SCENARIOS["only the Regulated plan gets 14 days"])
        rows = self.result("group", "list", self.config)["proposals"]
        row = next(x for x in rows if x["places"] == ["policy/support.md:3"])
        self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        policy = self.root / "policy/support.md"
        policy.write_text(policy.read_text(encoding="utf-8").replace("Records on the Regulated plan are kept for 30 days.", "Ask us about the Regulated plan."), encoding="utf-8", newline="\n")
        claims = self.root / "claims.toml"
        parts = claims.read_text(encoding="utf-8").split("\n[[claims]]\n")
        claims.write_text("\n[[claims]]\n".join(p for p in parts if not p.startswith('id = "duty"')), encoding="utf-8", newline="\n")
        self.cli("snapshot", self.config, code=None)
        self.cli("claims", self.config, claims, code=None)
        fix = self.fix("applied", row["id"], code=None)
        self.assertEqual((fix["states"], fix["places"][0]["note"]), ({"inspect": 1}, "The statement was removed, the product is the same. Somebody has to confirm that nobody promises this any more."))
        self.fix("verify", row["id"], code=3)
        self.assertEqual(self.fix("verify", row["id"], "--inspected", fix["places"][0]["occurrence"], code=None)["status"], "verified")


class TransferTests(VerifyCase):
    def test_another_computer_verifies(self):
        """The whole history arrives in one step there, so times do not tell what came first."""
        cause = self.approved()
        self.corrected()
        self.fix("applied", cause)
        self.cli("export", self.config, self.base / "state.zip")
        self.cli("init", self.config, "--state-dir", self.base / "elsewhere")
        self.cli("import", self.config, self.base / "state.zip", "--state-dir", self.base / "elsewhere")
        fix = self.run_json("fix", "verify", self.config, cause, "--reason", "Read it", "--actor", "ann", "--state-dir", self.base / "elsewhere", code=None)["result"]["fix"]
        self.assertEqual((fix["status"], fix["states"], {p["control"] for p in fix["places"]}), ("verified", {"right": 3}, {"contradicted"}))
        self.cli("fix", "verify", self.config, cause, "--reason", "Read it", "--actor", "lee", "--state-dir", self.base / "elsewhere", code=2)


if __name__ == "__main__":
    unittest.main()
