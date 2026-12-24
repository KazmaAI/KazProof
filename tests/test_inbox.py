"""Everything that waits for somebody, by the people who own it: whose work it is, since when, and how it leaves the list."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import inbox
from kazproof.domain.errors import Conflict
from kazproof.storage import store as storage
from support import reference
from support.causes import DAYS, LIMIT, TRIAL, CauseCase
from support.project import ProjectCase, source_toml

START = datetime(2027, 3, 1, 9, tzinfo=timezone.utc)


class CalendarCase(ProjectCase):
    def setUp(self):
        case, self.now = self, START

        class Calendar(datetime):
            @classmethod
            def now(cls, tz=None):
                return case.now
        patched = mock.patch.object(storage, "datetime", Calendar)
        patched.start()
        self.addCleanup(patched.stop)
        super().setUp()

    def day(self, number: int) -> None:
        """Everything after this happens on that day."""
        self.now = START + timedelta(days=number)

    def box(self, *args: str, code: int = 0) -> dict:
        return self.run_json("inbox", self.config, *args, code=code)

    def items(self, *args: str, code: int | tuple[int, ...] = (0, 3)) -> dict[str, dict]:
        return {x["text"]: x for x in self.box(*args, code=code)["result"]["items"]}


class InboxCase(CalendarCase, CauseCase):
    """The guide belongs to the writers and the product to the builders."""

    def setUp(self):
        super().setUp()
        self.owned()

    def owned(self, help_owner: str = 'owner = "Writers"', product_owner: str = 'owner = "Builders"') -> None:
        self.configure(source_toml("help", extra=help_owner), source_toml("product", role="behavior", extra=product_owner))


class OwnerTests(InboxCase):
    def test_every_piece_that_next_shows_stands_in_the_inbox_once(self):
        self.evaluate()
        self.cli("review", "classify", self.config, "claim:rows", "--as", "unclassified", "--reason", "Not sure", "--actor", "sam", code=(0, 2))
        ahead = self.run_json("next", self.config, "--limit", "10")["result"]
        found = self.box()["result"]
        self.assertEqual([(x["id"], x["kind"], x["commands"]) for x in found["items"]], [(x["id"], x["kind"], x["commands"]) for x in ahead["items"]])
        self.assertEqual((found["waiting"], sum(q["waiting"] for q in found["queues"])), (ahead["waiting"],) * 2)

    def test_the_owner_of_the_page_acts_on_a_page(self):
        self.evaluate()
        found = self.box()["result"]
        self.assertEqual([(q["owner"], q["waiting"], q["kinds"], q["severity"]) for q in found["queues"]], [("Writers", 3, {"correct": 3}, {"Medium": 3})])
        self.assertEqual({x["side"] for x in found["items"]}, {"docs"})
        days = self.items()[DAYS]
        self.assertEqual((days["places"], days["place"], days["language"]), (3, "help/page-00.md:3", "en"))

    def test_the_owner_of_the_product_acts_on_a_broken_promise(self):
        self.evaluate()
        cause = self.items()[DAYS]["id"]
        self.group("confirm", cause)
        self.group("assign", cause, "--owner", "product")
        self.assertEqual((self.items()[DAYS]["side"], self.items()[DAYS]["owners"]), ("product", ["Builders"]))
        self.group("assign", cause, "--owner", "policy")  # No source of the evidence is a promise.
        self.assertEqual(self.items()[DAYS]["owners"], ["policy"])
        self.owned(product_owner="")
        self.evaluate(code=None)
        self.group("assign", cause, "--owner", "product")
        self.assertEqual(self.items()[DAYS]["owners"], ["product"])

    def test_work_of_two_owners_stands_with_both_and_counts_once(self):
        self.configure(source_toml("help", extra='owner = "Writers"'), source_toml("more", extra='owner = "Partners"'), source_toml("product", role="behavior"))
        self.write("more/page.md", f"# More\n\n{DAYS}\n")
        self.claims.append('[[claims.occurrences]]\nid = "elsewhere"\nsource = "more"\npath = "page.md"\nquote = "Records are kept for 30 days."\n')
        self.claims.insert(0, self.claims.pop())  # The next occurrence of the statement about the days, which stands before.
        self.evaluate()
        found = self.box()["result"]
        self.assertEqual({q["owner"]: q["waiting"] for q in found["queues"]}, {"Writers": 3, "Partners": 1})
        self.assertEqual((found["waiting"], self.items()[DAYS]["owners"]), (3, ["Partners", "Writers"]))
        self.assertEqual([x["text"] for x in self.box("--owner", "partners")["result"]["items"]], [DAYS])

    def test_a_name_finds_an_owner_a_side_or_a_person(self):
        self.evaluate()
        for name in ("Writers", "writers", "docs"):
            found = self.box("--owner", name)["result"]
            self.assertEqual((found["waiting"], [q["owner"] for q in found["queues"]]), (3, [name]))
        self.assertIn("Nothing waits for nobody. Work waits for Writers", self.cli("inbox", self.config, "--owner", "nobody"))
        self.assertEqual(self.box("--owner", "nobody")["result"]["queues"], [])

    def test_who_has_to_do_it_and_who_must_not(self):
        self.evaluate()
        cause = self.items()[DAYS]["id"]
        self.group("confirm", cause)
        fix = self.result("fix", "propose", self.config, cause, "--actor", "kim")["fix"]["id"]
        self.assertEqual([self.items()[DAYS][k] for k in ("kind", "person", "without")], ["approve", None, "kim"])
        self.assertIn("approve, not by kim", self.cli("inbox", self.config))
        self.cli("fix", "approve", self.config, fix, "--reason", "Right", "--actor", "sam")
        self.assertEqual([self.items()[DAYS][k] for k in ("kind", "person", "without")], ["apply", "kim", None])
        self.assertEqual(list(self.items("--owner", "Kim")), [DAYS])


class TimeTests(InboxCase):
    def test_since_when_something_waits(self):
        self.day(0)
        self.evaluate()
        self.day(10)
        self.evaluate()  # Seen again, not new.
        found = self.box()["result"]
        self.assertEqual({(x["since"], x["days"]) for x in found["items"]}, {("2027-03-01T09:00:00Z", 10)})
        self.assertEqual((found["queues"][0]["oldest"], found["queues"][0]["days"]), ("2027-03-01T09:00:00Z", 10))

    def test_a_step_starts_a_new_wait(self):
        self.day(0)
        self.evaluate()
        cause = self.items()[DAYS]["id"]
        self.day(3)
        self.group("confirm", cause)
        self.assertEqual(self.items()[DAYS]["since"][:10], "2027-03-01")  # Still nobody corrected it.
        self.day(5)
        fix = self.result("fix", "propose", self.config, cause, "--actor", "kim")["fix"]["id"]
        self.assertEqual(self.items()[DAYS]["since"][:10], "2027-03-06")
        self.day(8)
        self.cli("fix", "reject", self.config, fix, "--reason", "Wrong", "--actor", "sam")
        self.assertEqual((self.items()[DAYS]["kind"], self.items()[DAYS]["since"][:10]), ("correct", "2027-03-01"))

    def test_a_correction_waits_for_its_next_step(self):
        self.evaluate()
        cause = self.items()[DAYS]["id"]
        self.group("confirm", cause)
        self.day(5)
        fix = self.result("fix", "propose", self.config, cause, "--actor", "kim")["fix"]["id"]
        self.day(7)
        self.cli("fix", "approve", self.config, fix, "--reason", "Right", "--actor", "sam")
        self.assertEqual((self.items()[DAYS]["kind"], self.items()[DAYS]["since"][:10]), ("apply", "2027-03-08"))

    def test_a_correction_that_nobody_recorded_waits_since_the_last_place_was_right(self):
        self.evaluate()
        self.day(2)
        page = self.config.parent / "help" / "page-00.md"
        page.write_text(page.read_text(encoding="utf-8").replace("30 days", "14 days"), encoding="utf-8")
        self.cli("watch", self.config, code=None)
        self.day(6)
        path = self.config.parent / "product" / "settings.toml"
        path.write_text(path.read_text(encoding="utf-8").replace("days = 14", "days = 30"), encoding="utf-8")
        self.cli("watch", self.config, code=None)
        self.day(8)
        found, = (x for x in self.box()["result"]["items"] if x["kind"] == "record")
        self.assertEqual([found[k] for k in ("text", "since", "days", "places")], [DAYS, "2027-03-07T09:00:00Z", 2, 3])

    def test_only_what_still_waits_counts(self):
        self.evaluate()
        cause = self.items()[DAYS]["id"]
        self.group("confirm", cause)
        with self.store() as store:
            first, *_ = store.get(cause).members
        self.cli("review", "triage", self.config, first, "--status", "deferred", "--reason", "Later", "--actor", "sam")
        self.assertEqual(self.items()[DAYS]["places"], 2)

    def test_what_somebody_put_off_waits_since_it_came_back(self):
        self.day(0)
        self.evaluate()
        cause = self.items()[LIMIT]["id"]
        self.group("confirm", cause)
        self.day(2)
        self.cli("review", "triage", self.config, cause, "--status", "deferred", "--reason", "Later", "--actor", "sam")
        self.assertNotIn(LIMIT, self.items())
        self.day(6)
        self.cli("review", "triage", self.config, cause, "--status", "triaged", "--reason", "Now", "--actor", "sam")
        self.assertEqual(self.items()[LIMIT]["since"][:10], "2027-03-07")

    def test_the_order_and_the_oldest_of_a_queue(self):
        items = [inbox.Task(str(n), "correct", "docs", owners, "Low", "", "en", "", 1, None, None, None, since, ()) for n, (owners, since) in enumerate(((("b",), "2027-01-02T00:00:00Z"), (("a", "b"), "2027-01-01T00:00:00Z"), (("c",), "2027-01-03T00:00:00Z")))]
        found = inbox.queues(items)
        self.assertEqual({k: [x.id for x in v] for k, v in found.items()}, {"b": ["0", "1"], "a": ["1"], "c": ["2"]})
        self.assertEqual(list(found), ["b", "a", "c"])
        told = inbox._summary("b", found["b"], START)
        self.assertEqual((told["oldest"], told["days"]), ("2027-01-01T00:00:00Z", 59))
        self.assertEqual(inbox.days_since("2027-03-05T00:00:00Z", START), 0)  # The clock of another computer.


class QuestionTests(CalendarCase):
    """Work that only needs a decision. The sample has a command that no rule can judge."""

    def setUp(self):
        super().setUp()
        self.config = reference.copy(self.base / "sample", "sample-help") / "project.toml"
        text = self.config.read_text(encoding="utf-8")
        self.assertEqual(text.count('id = "help"'), 1)
        self.config.write_text(text.replace('id = "help"', 'id = "help"\nowner = "Writers"'), encoding="utf-8")
        for step in (("init", self.config), ("snapshot", self.config), ("claims", self.config, self.config.parent / "claims.toml"), ("watch", self.config)):
            self.cli(*step, code=None)

    def test_a_question_waits_for_the_owner_of_the_page(self):
        self.day(4)
        self.cli("watch", self.config, "--full", code=None)
        item, = self.items().values()
        self.assertEqual([item[k] for k in ("kind", "side", "owners", "severity", "question", "place", "since", "days")], ["undecided", "review", ["Writers"], None, "behavior", "help/guide.md:11", "2027-03-01T09:00:00Z", 4])
        self.assertEqual(self.box("--owner", "review")["result"]["waiting"], 1)

    def test_an_answer_that_has_to_be_confirmed_again_waits_since_then(self):
        item, = self.items().values()
        self.cli("review", "decide", self.config, item["id"], "--verdict", "supported", "--reason", "Read it", "--actor", "kim")
        self.assertEqual(self.items(), {})
        self.day(7)
        path = self.config.parent / "product" / "cli.py"
        path.write_text(path.read_text(encoding="utf-8").replace("today() - days", "today() - days - 1"), encoding="utf-8")
        self.cli("watch", self.config, code=None)
        self.day(9)
        self.cli("watch", self.config, "--full", code=None)
        again, = (x for x in self.items().values() if x["kind"] == "recheck")
        self.assertEqual([again[k] for k in ("side", "owners", "since", "days")], ["review", ["Writers"], "2027-03-08T09:00:00Z", 2])

    def test_a_sentence_that_nobody_classified_waits_since_it_is_there(self):
        self.day(3)
        path = self.config.parent / "help" / "guide.md"
        path.write_text(path.read_text(encoding="utf-8") + "\nPineapple Weather Lantern\n\nEverything works everywhere for everybody and at any time.\n", encoding="utf-8")
        self.cli("snapshot", self.config)
        self.cli("extract", self.config, code=None)
        self.cli("watch", self.config, code=None)
        found = [x for x in self.items().values() if x["kind"] == "unclassified"]
        self.assertTrue(found)
        self.assertEqual({(x["side"], *x["owners"], x["since"][:10]) for x in found}, {("review", "Writers", "2027-03-04")})
        self.day(6)
        (path.parent / "again.md").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        self.cli("snapshot", self.config)
        self.cli("extract", self.config, code=None)
        self.cli("watch", self.config, code=None)
        later = {(x["place"].partition(":")[0], x["since"][:10]) for x in self.box(code=(0, 3))["result"]["items"] if x["kind"] == "unclassified"}
        self.assertEqual(later, {("help/guide.md", "2027-03-04"), ("help/again.md", "2027-03-07")})


class StateTests(InboxCase):
    def test_nothing_is_written_and_nothing_is_hidden(self):
        self.evaluate()
        with self.store() as store:
            before = store.last_event()
        with mock.patch.object(inbox, "SHOWN", 1):
            told, wire = self.cli("inbox", self.config), self.box()
        self.assertIn("2 more in --json", told)
        self.assertEqual((wire["suppressed"], len(wire["result"]["items"])), (2, 3))
        with self.store() as store:
            self.assertEqual(store.last_event(), before)

    def test_an_old_evaluation_is_told(self):
        self.evaluate()
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 30"))
        self.cli("snapshot", self.config)
        self.assertEqual([x["reason"] for x in self.box(code=3)["diagnostics"]], ["outdated"])

    def test_an_empty_inbox_and_one_before_the_first_evaluation(self):
        with self.assertRaises(Conflict):
            inbox.inbox(self.config)
        self.write("product/settings.toml", "[retention]\ndays = 30\ntrial = 30\n[export]\nrows = 500\n")
        self.evaluate(code=0)
        self.assertEqual(self.cli("inbox", self.config).strip(), "0 pieces of work")
        self.assertNotIn(TRIAL, self.items())


if __name__ == "__main__":
    unittest.main()
