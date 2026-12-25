"""What stands today where an earlier audit had read a sentence. No answer tells an old sentence as the text of a page that does not have it now, and none calls a verdict of that audit its own."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import present, searching
from kazproof.project import load_project
from kazproof.report import view
from kazproof.storage.store import Store
from support import archive
from support.office import cell, docx, lines, par, row, sheet, table, xlsx
from support.old import BESIDE, FOUND, NOW, PAGES, SAID, OldCase, rows, write

GONE_WORDS = {k: x[3] for k, x in SAID.items() if x[5] != "stands"}
LOST = "Not on the page now"


class BecameTests(OldCase):
    def setUp(self):
        super().setUp()
        self.bring()

    def test_each_old_finding_by_its_number(self):
        for checked in (False, True):  # Nobody has to check again to see it.
            with self.subTest(checked=checked):
                if checked:
                    self.check()
                told = self.earlier()
                self.assertEqual([(x["number"], x["became"]) for x in told["findings"]], [(k, x[5]) for k, x in SAID.items()])  # F-5 stands before F-10.
                self.assertEqual(told["counts"], {"stands": 2, "changed": 3, "gone": 1})
                self.assertEqual({x["number"]: x["places"][0]["said"] for x in told["findings"]}, {k: x[3] for k, x in SAID.items()})
                self.assertEqual({x["number"]: x["places"][0]["today"]["text"] for x in told["findings"] if x["places"][0]["today"]["near"]}, NOW)
                self.assertEqual({x["number"]: x["found"] for x in told["findings"]}, FOUND)
        self.assertEqual(present.BECAME, view.BECAME)

    def test_old_findings_whose_sentence_is_gone_come_last(self):
        """They need no correction, only somebody who looks whether they were corrected. One that still stands does not wait behind the questions."""
        self.check()
        rows = json.loads(self.cli("review", "search", self.config, "--limit", "200", "--json", code=None))["result"]["items"]
        self.assertEqual({x["number"]: x["stage"] for x in rows if x["number"]}, {k: "sure" if x[5] == "stands" else "past" for k, x in SAID.items()})
        self.assertEqual({x["number"] is not None for x in rows[-4:]}, {True})
        told = json.loads(self.cli("next", self.config, "--limit", "10", "--json", code=None))["result"]["items"]
        self.assertNotEqual(told[0]["severity"] if "severity" in told[0] else "", "Critical")

    def test_the_list_is_narrowed(self):
        self.assertEqual([x["number"] for x in self.earlier("--text", "f-10")["findings"]], ["F-10"])
        self.assertEqual([x["number"] for x in self.earlier("--became", "changed", "--became", "gone")["findings"]], ["F-2", "F-3", "F-4", "F-5"])
        self.assertEqual([x["number"] for x in self.earlier("--text", "21 يوما")["findings"]], [])  # Its words are read as they are written.
        part = self.earlier("--skip", "2", "--limit", "2")
        self.assertEqual(([x["number"] for x in part["findings"]], part["total"], part["left"]), (["F-3", "F-4"], 6, 2))
        self.assertEqual(self.earlier("--audit", "october")["total"], 6)
        self.assertEqual(self.earlier("--audit", "winter")["total"], 0)
        self.assertIn("No earlier audit here is called winter, only october", self.cli("review", "earlier", self.config, "--audit", "winter", code=None))

    def test_the_console_says_that_only_words_were_compared(self):
        told = self.cli("review", "earlier", self.config, code=None)
        for part in ("F-2  High  open  Its sentence is not on the page now", f"The most similar sentence: “{NOW['F-3']}” (help/ar/returns.md:3)", "Not in the source now: the page itself", "What became of a sentence compares only words"):
            self.assertIn(part, told)
        self.assertNotIn("corrected since", told)

    def test_a_piece_shows_the_page_of_today(self):
        self.check()
        for number, (path, _, _, said, _, became) in SAID.items():
            with self.subTest(number):
                piece = self.seen(number)
                side, old = piece["sides"][0], piece["earlier"]
                self.assertEqual((old["number"], old["audit"], old["said"], old["found"], old["became"], old["judged"]), (number, "october", said, FOUND[number], became, False))
                self.assertEqual("today" in side, became != "stands")
                if became == "stands":
                    self.assertTrue(side["before"])  # Its neighbours of today.
                    continue
                self.assertNotIn("before", side)  # Neighbours of today beside a sentence of October would tell that it stands there.
                self.assertNotIn("after", side)
                self.assertEqual(side["today"]["became"], became)
                self.assertEqual(side["today"]["text"], NOW.get(number, BESIDE if number == "F-5" else ""))
                self.assertEqual(side["today"]["near"], number in NOW)
                if side["today"]["text"]:
                    self.assertIn(side["today"]["text"], PAGES[f"help/{path}"])
        self.assertEqual(["".join(p["text"] for p in self.seen("F-2")["earlier"][x]["pieces"] if p["marked"]) if x == "today" else "".join(p["text"] for p in self.seen("F-2")["earlier"]["pieces"] if p["marked"]) for x in ("said", "today")], ["9", "4"])

    def test_evidence_that_says_the_same_now_is_named(self):
        self.check()
        same = {k: [bool(s.get("equal")) for s in self.seen(k)["sides"][1:]] for k in SAID}
        self.assertEqual(same, {"F-1": [False], "F-2": [True], "F-3": [False], "F-4": [False], "F-5": [False], "F-10": [True]})
        self.assertIn("This says the same, word for word", self.cli("review", "show", self.config, self.of("F-10"), code=None))

    def test_no_answer_tells_an_old_sentence_as_one_of_today(self):
        self.check()
        cause = {x["title"]: x["id"] for x in self.result("group", "list", self.config)["proposals"]}["Old point 2"]
        for words in (("explain", self.config, self.of("F-2")), ("review", "show", self.config, self.of("F-2")), ("next", self.config, "--limit", "10"), ("statements", self.config, "--path", "en/returns.md"), ("group", "show", self.config, cause)):
            with self.subTest(words[0]):
                told = self.cli(*words, code=None)
                self.assertIn(SAID["F-2"][3], told)
                self.assertIn(f"{LOST}. The most similar sentence: “{NOW['F-2']}”", told.partition(SAID["F-2"][3])[2][:400])
        found = self.result("review", "search", self.config, "--text", "F-2", code=None)["items"]
        self.assertEqual([(x["number"], x["became"], x["said"], x["today"]) for x in found], [("F-2", "changed", SAID["F-2"][3], NOW["F-2"])])
        tasks = self.result("inbox", self.config, code=None)
        self.assertFalse([x for x in tasks["items"] if x["text"] in GONE_WORDS.values()])
        new = self.result("status", self.config, code=None)
        self.assertEqual(new["earlier"], 6)
        for point in new["since"]["listed_points"]:
            self.assertEqual("today" in point, point["text"] in GONE_WORDS.values(), point)

    def test_a_verdict_of_that_audit_is_not_told_as_one_of_today(self):
        self.check()
        told = self.cli("next", self.config, "--limit", "10", code=None)
        self.assertIn("An earlier audit said that these places are wrong, and nobody judged them here", told)
        self.assertNotIn("The evidence speaks against these places", told)
        self.assertIn("said by the earlier audit only", self.cli("audit", self.config, code=None))
        self.cli("review", "decide", self.config, self.seen("F-1")["decision"], "--verdict", "contradicted", "--reason", "The rules say 21 days", "--actor", "Rana")
        self.assertTrue(self.seen("F-1")["earlier"]["judged"])
        self.assertEqual(self.seen("F-1")["earlier"]["number"], "F-1")

    def test_a_list_shows_only_a_sentence_that_is_like_the_old_one(self):
        """It has no room for the words that nothing there is like it."""
        self.check()
        found = self.result("review", "search", self.config, "--text", "F-5", code=None)["items"]
        self.assertEqual([(x["number"], x["became"], x["today"]) for x in found], [("F-5", "changed", "")])
        store = Store.open(load_project(self.config).state, readonly=True)  # The same holds for the place of a question that somebody answers.
        self.addCleanup(store.close)
        shown = {x["number"]: searching._now(store, present.newest(store), x["places"][0]["occurrence"]) for x in self.earlier()["findings"]}
        self.assertEqual([(shown[x]["became"], shown[x]["today"]) for x in ("F-5", "F-2")], [("changed", ""), ("changed", NOW["F-2"])])
        target = self.base / "rows"
        self.cli("report", self.config, "--format", "csv", "--output", target, code=None)
        told = {x["number"]: (x["became"], x["today"]) for x in csv.DictReader(io.StringIO((target / "findings.csv").read_text(encoding="utf-8").lstrip("\ufeff")))}
        self.assertEqual((told["F-5"], told["F-2"]), (("changed", ""), ("changed", NOW["F-2"])))

    def test_an_edit_goes_both_ways(self):
        self.check()
        self.write("help/en/returns.md", PAGES["help/en/returns.md"].replace(SAID["F-1"][3], "You can return a chair within 21 days.").replace(NOW["F-2"], SAID["F-2"][3]))
        self.check()
        told = {x["number"]: (x["became"], x["places"][0]["today"]["text"]) for x in self.earlier("--text", "F-")["findings"]}
        self.assertEqual(told["F-1"], ("changed", "You can return a chair within 21 days."))
        self.assertEqual(told["F-2"], ("stands", ""))  # The mistake came back.

    def test_a_page_with_another_name(self):
        """The sentence is not at its old place, and the same words stand elsewhere."""
        self.write("help/en/offers.md", f"# Offers\n\n{SAID['F-4'][3]}\n")
        self.check()
        self.cli("extract", self.config, "--source", "help", code=None)
        found = self.earlier("--text", "F-4")["findings"][0]
        self.assertEqual((found["became"], found["places"][0]["also"]), ("gone", ["help/en/offers.md:3"]))
        self.assertIn("The same sentence stands in help/en/offers.md:3", self.cli("review", "show", self.config, self.of("F-4"), code=None))

    def test_a_page_that_nobody_can_read(self):
        self.write("help/en/returns.md", b"\x00\x01\x02 no text")
        self.check()
        self.assertEqual({x["number"]: x["became"] for x in self.earlier()["findings"]}["F-1"], "unread")
        self.assertIn("Nobody can tell whether it still stands there", self.cli("review", "show", self.config, self.of("F-1"), code=None))


class WordingTests(OldCase):
    """What counts as the same sentence."""

    def became(self, said: str, page: str, *, name: str = "en/words.md", line: int = 3) -> tuple[str, str]:
        self.write(f"help/{name}", page)
        claims, findings = rows()
        self.archive = write(self.base / f"audit-{len(list(self.base.iterdir()))}", [{**claims[0], "id": "C-1", "doc": name, "claim": said, "line": line}], findings[:1], name=f"a{len(list(self.base.iterdir()))}")
        self.check()
        self.bring()
        found = self.earlier()["findings"][-1]["places"][0]
        return found["became"], found["today"]["text"]

    def test_signs_around_the_words_make_no_other_sentence(self):
        self.assertEqual(self.became("Press Save and choose “A chair”", "# W\n\nPress **Save** and choose \"A chair\".\n"), ("stands", ""))

    def test_another_number_does(self):
        self.assertEqual(self.became("Press 3 and choose “A chair”", "# W\n\nPress 4 and choose \"A chair\".\n"), ("changed", "Press 4 and choose \"A chair\"."))

    def test_one_sentence_of_a_paragraph(self):
        self.assertEqual(self.became("A desk is sent within 9 days.", "# W\n\nWe pack all day. A desk is sent within 8 days. Then we rest.\n"), ("changed", "A desk is sent within 8 days."))

    def test_old_words_in_a_longer_sentence(self):
        """A correction often adds a word. In Arabic a `لا` before the verb leaves all the old words as they were."""
        for said, now, name in (("يمكن إعادة الطاولة بعد الشراء.", "لا يمكن إعادة الطاولة بعد الشراء.", "ar/words.md"), ("You can pay with a card", "You can pay with a card, but only in the shop.", "en/words.md"),
                                ("customers can pay later.", "Only customers can pay later.", "en/words.md"), ("We send a desk. We take it back.", "We send a desk. We take it back within 3 days.", "en/words.md")):
            with self.subTest(now):
                if said == "We send a desk. We take it back.":
                    said = said.rstrip(".")
                self.assertEqual(self.became(said, f"# W\n\n{now}\n", name=name), ("unread", now))
        told = self.cli("review", "earlier", self.config, "--became", "unread", code=None)
        self.assertIn("the page has these words only in a longer sentence: “لا يمكن إعادة الطاولة بعد الشراء.”", told)

    def test_the_whole_sentence_beside_others(self):
        for said, page in (("A desk is sent within 9 days.", "We pack all day. A desk is sent within 9 days. Then we rest."), ("We pack all day. A desk is sent", "We pack all day. A desk is sent. Then we rest."), ("See the guide", "See [the guide](https://example.invalid/a).")):
            with self.subTest(said):
                self.assertEqual(self.became(said, f"# W\n\n{page}\n"), ("stands", ""))

    def test_a_number_within_another_one(self):
        for said, now in (("A desk costs 30", "A desk costs 300 EUR."), ("A desk costs 3", "A desk costs 3.5 EUR."), ("تكلفة الطاولة 30", "تكلفة الطاولة 300 يورو.")):
            with self.subTest(now):
                self.assertEqual(self.became(said, f"# W\n\n{now}\n")[0], "changed")


    def test_a_part_that_was_read_here(self):
        """A statement can be a part of its sentence from the start. Another line of the page changes nothing about it, and a new `not` in its own sentence does."""
        page = "# W\n\nYou can return a desk if the box is closed, and you can return a lamp within 9 days.\n\nWe rest at night.\n"
        self.write("help/en/words.md", page)
        self.cli("snapshot", self.config, code=None)
        self.cli("extract", self.config, "--source", "help", code=None)
        parts = {x["text"] for x in self.result("statements", self.config, "--path", "en/words.md", code=None)["statements"]}
        self.assertTrue(any(x != "We rest at night." and x not in page.splitlines() for x in parts), parts)
        for change, lost in ((("We rest at night.", "We rest all day."), False), (("you can return a lamp", "nobody says that you can return a lamp"), True)):
            with self.subTest(change):
                self.write("help/en/words.md", page.replace(*change))
                self.cli("snapshot", self.config, code=None)
                told = {x["text"] for x in self.result("statements", self.config, "--path", "en/words.md", code=None)["statements"] if "today" in x} - {"We rest at night."}
                self.assertEqual(bool(told), lost, told)

    def test_a_document_without_lines(self):
        self.write("help/en/desk.docx", docx(par("Desks") + par("A desk is sent within 8 days.") + par("Nobody works at night.")))
        page = (self.base / "help/en/desk.docx").read_bytes()
        self.assertEqual(self.became("A desk is sent within 9 days.", page, name="en/desk.docx", line=2), ("changed", "A desk is sent within 8 days."))


class SettlingCase(OldCase):
    def setUp(self):
        super().setUp()
        self.bring()
        self.check()

    def confirmed(self, number: str) -> str:
        return self.result("group", "confirm", self.config, self.of(number), "--title", "One point", "--mechanism", "An old rule", "--remedy", "Say what the rules say", "--reason", "It was real", "--actor", "Rana")["causes"][0]["id"]

    def status(self, number: str) -> str:
        return next(x["status"] for x in self.earlier()["findings"] if x["number"] == number)


class ClosingTests(SettlingCase):
    """A sentence that was corrected before anybody imported the audit. No capture shows the mistake, so only people can bring such a finding to its end, and one of them did not write the correction."""

    def test_people_bring_it_to_its_end(self):
        cause = self.confirmed("F-2")
        self.cli("fix", "applied", self.config, cause, "--actor", "Rana", code=None)
        self.assertEqual(self.seen("F-2")["sides"][0]["text"], NOW["F-2"])  # From now on it is about the words of today.
        self.assertEqual(self.seen("F-2")["earlier"]["said"], SAID["F-2"][3])
        self.cli("fix", "verify", self.config, cause, "--actor", "Kim", "--reason", "Read it", code=None)
        self.assertNotEqual(self.status("F-2"), "closed")  # Nobody has compared the new words with the rules yet.
        self.cli("review", "decide", self.config, self.seen("F-2")["decision"], "--verdict", "supported", "--reason", "Both say 4 EUR", "--actor", "Kim", code=None)
        self.cli("fix", "verify", self.config, cause, "--actor", "Rana", "--reason", "Read it", code=2)
        self.assertIn("somebody else has to verify", self.stderr)
        self.cli("fix", "verify", self.config, cause, "--actor", "Kim", "--reason", "Read it", code=None)
        self.assertEqual(self.status("F-2"), "closed")
        self.assertEqual({x["number"]: x["became"] for x in self.earlier()["findings"]}["F-2"], "changed")
        self.assertEqual(self.result("workspace", "check", self.config)["problems"], [])

    def test_new_words_that_are_wrong_as_well(self):
        cause = self.confirmed("F-3")
        self.cli("fix", "applied", self.config, cause, "--actor", "Rana", code=None)
        self.cli("review", "decide", self.config, self.seen("F-3")["decision"], "--verdict", "contradicted", "--reason", "The rules say something else", "--actor", "Kim", code=None)
        self.cli("fix", "verify", self.config, cause, "--actor", "Kim", "--reason", "Read it", code=None)
        self.assertNotEqual(self.status("F-3"), "closed")

    def test_a_sentence_that_is_still_there_or_has_no_successor(self):
        for number in ("F-1", "F-5"):
            with self.subTest(number):
                self.assertEqual("remove" in self.seen(number)["answers"], number == "F-5")
                self.cli("fix", "applied", self.config, self.confirmed(number), "--actor", "Rana", code=2)
                self.assertIn("has changed since it was found wrong", self.stderr)


    def test_a_sentence_without_a_successor_was_removed(self):
        place = self.seen("F-5")["place"]
        self.cli("review", "remove", self.config, self.seen("F-1")["place"], "--reason", "It is gone", "--actor", "Rana", code=2)
        self.assertIn("still in its document", self.stderr)
        self.cli("review", "remove", self.config, place, "--reason", "It is gone", "--actor", "Rana")
        self.assertNotEqual(self.status("F-5"), "closed")
        cause = self.confirmed("F-5")
        self.cli("fix", "applied", self.config, cause, "--actor", "Rana", code=None)
        self.cli("fix", "verify", self.config, cause, "--actor", "Rana", "--reason", "Read it", code=2)
        self.cli("fix", "verify", self.config, cause, "--actor", "Kim", "--reason", "Read it", code=None)
        self.assertEqual(self.status("F-5"), "closed")


class ReturningTests(SettlingCase):
    """People settled that a sentence was gone, and later it stands on its page again. The finding goes back to a person with its history, wherever it is told."""

    AGAIN = "The statement stands on its page again."

    def back(self, number: str, beside: str = "") -> None:
        """The old sentence takes the place of the new one, or stands beside it."""
        name, now = f"help/{SAID[number][0]}", NOW.get(number, BESIDE)
        self.write(name, PAGES[name].replace(now, f"{beside}{SAID[number][3]}"))

    def open_again(self, number: str, *history: str) -> None:
        found = next(x for x in self.earlier()["findings"] if x["number"] == number)
        self.assertEqual((found["became"], found["status"], found["state"], found["reason"]), ("stands", "open", "waiting", self.AGAIN))
        piece = self.seen(number)
        self.assertEqual((piece["status"], piece["state"], piece["sides"][0]["text"], piece["sides"][0]["found"]), ("open", "waiting", SAID[number][3], "resolved"))
        self.assertIn("confirm", piece["answers"])
        told = [x["now"]["status"] for x in piece["history"] if x["about"] == "finding" and "status" in x["now"]]
        self.assertEqual(tuple(told), ("open", *history))
        self.assertIn(self.of(number), [x["id"] for x in self.result("review", "search", self.config, "--kind", "finding", "--state", "waiting", code=None)["items"]])
        row = next(x for x in self.result("report", self.config, code=None)["report"]["findings"] if x["id"] == self.of(number))
        self.assertEqual((row["status"], row["reason"]), ("open", self.AGAIN))
        out = Path(tempfile.mkdtemp(dir=self.base))
        self.cli("report", self.config, "--output", out, "--format", "html", "--format", "markdown", "--in", "en", "--in", "ar", code=None)
        for language, words in (("en", self.AGAIN), ("ar", "عادت العبارة إلى صفحتها.")):
            for form in ("html", "md"):
                self.assertTrue(any(words in x.read_text(encoding="utf-8") for x in out.rglob(f"*{language}.{form}")), (language, form, sorted(x.name for x in out.iterdir())))
        self.assertEqual(self.result("workspace", "check", self.config)["problems"], [])

    def removed(self) -> None:
        self.cli("review", "remove", self.config, self.seen("F-5")["place"], "--reason", "It is gone", "--actor", "Rana")

    def closed(self, number: str) -> str:
        cause = self.confirmed(number)
        self.cli("fix", "applied", self.config, cause, "--actor", "Rana", code=None)
        if number != "F-5":
            self.cli("review", "decide", self.config, self.seen(number)["decision"], "--verdict", "supported", "--reason", "Both say the same", "--actor", "Kim", code=None)
        self.cli("fix", "verify", self.config, cause, "--actor", "Kim", "--reason", "Read it", code=None)
        self.assertEqual(self.status(number), "closed")
        return cause

    def test_after_the_removal_was_confirmed(self):
        for command in ("audit", "watch"):
            with self.subTest(command):
                self.anew()
                self.removed()
                self.cli(command, self.config, code=None)
                self.assertEqual(self.status("F-5"), "awaiting_verification")  # Nothing came back, so nothing opens.
                self.back("F-5")
                self.cli(command, self.config, code=None)
                self.open_again("F-5", "awaiting_verification", "open")
                self.cli(command, self.config, code=None)
                self.open_again("F-5", "awaiting_verification", "open")

    def anew(self) -> None:
        shutil.rmtree(self.base / ".kazproof")
        for name, text in PAGES.items():
            self.write(name, text)
        self.cli("init", self.config)
        self.check()
        self.bring()
        self.check()

    def test_after_it_was_closed(self):
        self.removed()
        cause = self.closed("F-5")
        self.back("F-5")
        self.check()
        self.open_again("F-5", "closed", "awaiting_verification", "open")
        told = self.result("group", "list", self.config, code=None)["causes"]
        self.assertEqual([(x["status"], x["fixes"][0].split()[-1]) for x in told if x["id"] == cause], [("confirmed", "reopened")])
        # It can come to its end once more.
        self.write("help/en/delivery.md", PAGES["help/en/delivery.md"])
        self.check()
        self.assertEqual(self.status("F-5"), "awaiting_verification")

    def test_after_other_words_had_taken_its_place(self):
        for beside in ("", f"{NOW['F-2']}\n\n"):
            with self.subTest(beside=beside):
                self.anew()
                self.closed("F-2")
                self.back("F-2", beside)
                self.check()
                self.assertEqual((self.status("F-2"), self.seen("F-2")["sides"][0]["text"]), ("open", SAID["F-2"][3]))
                self.assertEqual([x["text"] for x in self.result("review", "list", self.config, code=None)["items"] if x["kind"] == "recheck"], [SAID["F-2"][3]])
                self.assertIn("nobody has looked at the evidence", self.cli("review", "withdraw", self.config, self.of("F-2"), "--reason", "It was right", "--actor", "Rana", code=2) + self.stderr)  # Kim read other words.

    def test_what_did_not_come_back_stays_settled(self):
        self.removed()
        self.closed("F-2")
        for text in (f"# Delivery\n\nNobody says that {SAID['F-5'][3]}\n", f"# Delivery\n\n{SAID['F-5'][3].replace('hall', 'house')}\n"):
            self.write("help/en/delivery.md", text)
            self.check()
            self.assertEqual((self.status("F-5"), self.status("F-2")), ("awaiting_verification", "closed"))

    def test_what_a_person_confirmed_holds_while_the_page_says_the_same(self):
        """Without its full stop the exact sentence is missing, although the page still says nearly the same. Somebody confirmed that, and only the exact words are news."""
        said, page = SAID["F-1"][3], PAGES["help/en/returns.md"]
        shorter = page.replace(said, said.rstrip("."))
        self.write("help/en/returns.md", shorter)
        self.check()
        self.cli("review", "remove", self.config, self.seen("F-1")["place"], "--reason", "It is gone", "--actor", "Rana")
        for text, status in ((shorter + "\nWe answer fast.\n", "awaiting_verification"), (page + "\nWe answer fast.\n", "open")):
            with self.subTest(status):
                self.write("help/en/returns.md", text)
                self.check()
                self.assertEqual(self.status("F-1"), status)


class OwnReadingTests(OldCase):
    """An earlier audit called a sentence right that contradicts a rule. Nobody read the values in its record, so it must not take the place of what KazProof reads there itself."""

    def test_the_difference_stays_whenever_the_audit_comes(self):
        said = SAID["F-1"][3]  # 30 days. The rules say 21.
        claims, _ = rows()
        self.archive = write(self.base / "right", [{**claims[0], "verdict": "TRUE"}], [], name="right")
        for first in (False, True):
            with self.subTest(imported_first=first):
                self.shop_again()
                steps = [self.bring, self.check_all] if first else [self.check_all, self.bring]
                for step in (*steps, self.check_all, self.check_all):  # The second check after the import lost it.
                    step()
                found = self.result("compare", self.config, code=None)["comparisons"]
                self.assertIn(said, [side["text"] for x in found for side in (x["governing"], x["other"]) if side])

    def shop_again(self) -> None:
        shutil.rmtree(self.base / ".kazproof")
        self.cli("init", self.config)
        self.cli("snapshot", self.config, code=None)

    def check_all(self) -> None:
        self.cli("compare", self.config, code=None)
        self.cli("audit", self.config, code=None)


class PartTests(OldCase):
    """The old words were found once, and now they are only a part of another number. The list, the finding and the record of the place give one answer."""

    def test_a_number_that_became_longer(self):
        said, now, claims, findings = "A return costs 4", "A return costs 40 EUR.", *rows()
        self.archive = write(self.base / "short", [{**claims[1], "claim": said}], findings[1:2])
        self.bring()
        self.check()
        self.assertEqual((self.seen("F-2")["earlier"]["became"], self.seen("F-2")["sides"][0]["found"]), ("unread", "resolved"))  # “EUR” stands behind it now.
        self.write("help/en/returns.md", PAGES["help/en/returns.md"].replace(NOW["F-2"], now))
        self.check()
        piece = self.seen("F-2")
        self.assertEqual((piece["earlier"]["became"], piece["sides"][0]["today"]["text"], piece["sides"][0]["found"]), ("changed", now, "missing"))
        self.assertIn("remove", piece["answers"])

    def test_evidence_that_somebody_named(self):
        self.bring()
        claim = self.seen("F-2")["claim"]
        self.cli("review", "link", self.config, claim, "--source", "policy", "--path", "rules.md", "--quote", "A return costs 4", "--at", "line 5", "--question", "obligation", "--reason", "It stands there", "--actor", "Rana")
        self.check()
        read = lambda: [x["side"]["read"] for x in self.result("review", "show", self.config, claim, code=None)["links"]]  # noqa: E731
        self.assertEqual(read(), ["resolved"])
        self.write("policy/rules.md", PAGES["policy/rules.md"].replace("costs 4 EUR", "costs 40 EUR"))
        self.check()
        self.assertEqual(read(), ["missing"])


class LongerTests(OldCase):
    """The correction added a condition, so the page still has all the old words."""

    def setUp(self):
        super().setUp()
        self.now = SAID["F-1"][3].rstrip(".") + ", if it has no scratches."
        self.write("help/en/returns.md", PAGES["help/en/returns.md"].replace(SAID["F-1"][3], self.now))
        claims, findings = rows()
        self.archive = write(self.base / "short", [{**claims[0], "claim": SAID["F-1"][3].rstrip(".")}], findings[:1])
        self.check()
        self.bring()
        self.check()

    def test_the_longer_sentence_is_shown_and_can_be_closed(self):
        piece = self.seen("F-1")
        self.assertEqual((piece["earlier"]["became"], piece["sides"][0]["today"]["text"], "".join(x["text"] for x in piece["earlier"]["today"]["pieces"] if x["marked"])), ("unread", self.now, "ifithasnoscratches"))
        cause = self.result("group", "confirm", self.config, self.of("F-1"), "--title", "One", "--mechanism", "Old", "--remedy", "Say it", "--reason", "Real", "--actor", "Rana")["causes"][0]["id"]
        self.cli("fix", "applied", self.config, cause, "--actor", "Rana", code=None)
        self.assertEqual(self.seen("F-1")["sides"][0]["text"], self.now)
        self.cli("fix", "verify", self.config, cause, "--actor", "Kim", "--reason", "Read it", code=None)
        self.assertNotEqual(self.earlier()["findings"][0]["status"], "closed")  # Nobody has judged the longer sentence.
        self.cli("review", "decide", self.config, self.seen("F-1")["decision"], "--verdict", "supported", "--reason", "The rules say so", "--actor", "Kim", code=None)
        self.cli("fix", "verify", self.config, cause, "--actor", "Kim", "--reason", "Read it", code=None)
        self.assertEqual(self.earlier()["findings"][0]["status"], "closed")

    def test_another_number_that_begins_alike_can_be_closed(self):
        """Neither the first look nor the look at the corrected page takes the 30 in 300 for the old number."""
        self.write("help/en/desk.md", "# Desk\n\nA desk costs 300 EUR.\n")
        claims, findings = rows()
        self.archive = write(self.base / "desk", [{**claims[1], "doc": "en/desk.md", "line": 3, "claim": "A desk costs 30"}], findings[1:2], name="desk")
        self.check()
        self.bring()
        self.check()
        found = next(x for x in self.earlier("--audit", "desk")["findings"])
        self.assertEqual(found["became"], "changed")
        cause = self.result("group", "confirm", self.config, found["id"], "--title", "One", "--mechanism", "Old", "--remedy", "Say it", "--reason", "Real", "--actor", "Rana")["causes"][0]["id"]
        self.cli("fix", "applied", self.config, cause, "--actor", "Rana", code=None)
        decision = self.result("review", "show", self.config, found["id"], code=None)["decision"]
        self.cli("review", "decide", self.config, decision, "--verdict", "supported", "--reason", "The rules say so", "--actor", "Kim", code=None)
        self.cli("fix", "verify", self.config, cause, "--actor", "Kim", "--reason", "Read it", code=None)
        self.assertEqual(self.earlier("--audit", "desk")["findings"][0]["status"], "closed")

    def test_the_report_says_that_nobody_knows(self):
        for language, words in (("en", "The page has the words only in a longer sentence"), ("ar", "الكلمات موجودة في الصفحة ضمن عبارة أطول فقط")):
            target = self.base / f"out-{language}"
            self.cli("report", self.config, "--format", "markdown", "--in", language, "--output", target, code=None)
            told = (target / f"report.{language}.md").read_text(encoding="utf-8")
            self.assertIn(words, told)
            self.assertIn("if it has no scratches", told)


class OldAnswerTests(OldCase):
    """What the earlier audit called right, and its page has got a condition since. Every page and report counts it in the same way, and none calls the check complete."""

    def test_nobody_knows_whether_it_still_holds(self):
        self.write("policy/rules.md", "# Rules\n\nA return costs 4 EUR.\n")
        for name in ("ar/returns.md", "en/delivery.md"):
            (self.base / "help" / name).unlink()
        self.archive = write(self.base / "short", [archive.claim("C-1", "en/returns.md", 3, "A return costs 4 EUR", "TRUE", ["rules.md:3"], "en", question="obligation")], [])
        for page, reach in (("A return costs 4 EUR.", "waiting"), ("A return costs 4 EUR only for members.", "partial")):
            self.write("help/en/returns.md", f"# Returns\n\n{page}\n")
            self.check()
            self.bring() if reach == "waiting" else None
            told = self.cli("audit", self.config, code=None)
            found = self.result("status", self.config, code=None)
            self.assertEqual((found["reach"], found["standing"]["unfound"], found["standing"]["verdicts"]), (reach, int(reach == "partial"), {"supported": 1}))
            self.assertEqual("statements that were not found again" in told, reach == "partial")
            self.assertEqual(self.places(), found["standing"]["unfound"])
        ident = self.result("statements", self.config, code=None)["statements"][0]["occurrence"]
        self.cli("review", "decide", self.config, ident, "--question", "obligation", "--verdict", "supported", "--reason", "The rules hold for members too", "--actor", "Rana")
        self.check()
        self.assertEqual((self.result("status", self.config, code=None)["reach"], self.places()), ("waiting", 0))

    def places(self) -> int:
        """How many statements the report lists as not found again."""
        out = self.base / "out"
        shutil.rmtree(out, ignore_errors=True)
        self.cli("report", self.config, "--output", out, "--format", "json", code=None)
        return sum(x.kind == "place" for x in view.read((out / "report.json").read_text(encoding="utf-8")).open)


class PlaceTests(OldCase):
    def test_without_a_source_nobody_can_tell(self):
        self.bring("--name", "x")
        told = self.earlier()
        self.assertEqual((told["counts"], told["unmapped"]), ({"unread": 6}, 6))
        self.assertIn("The import did not say which source holds the documents of 6 findings", self.cli("review", "earlier", self.config, code=None))

    def test_one_of_several_places(self):
        claims, findings = rows()
        self.write("help/en/returns.md", f"# Returns\n\n{SAID['F-1'][3]}\n\nThe shop sends a label.\n\nChairs come back in 21 days.\n")
        self.archive = write(self.base / "two", [{**claims[0], "also_at": [7]}], findings[:1])
        self.check()
        self.bring()
        (found,) = self.earlier()["findings"]
        self.assertEqual((found["became"], len(found["places"])), ("stands", 2))

    def test_without_an_earlier_audit(self):
        self.assertEqual(self.earlier()["findings"], [])
        self.assertIn("No earlier audit was imported", self.cli("review", "earlier", self.config))


class RowTests(OldCase):
    """A row of a table is one sentence, whatever the page and the earlier audit write between its cells."""

    EN = (("Plan", "Per month", "Per year", "People", "Storage"), ("Start", "$9", "$90", "2", "5 GB"), ("Team", "$24", "$240", "8", "100 GB"), ("Business", "$59", "$590", "25", "250 GB"))
    AR = (("", "البداية", "الفريق"), ("عدد الأشخاص", "2", "8"), ("الفروع", "1", "3"))

    @staticmethod
    def html(rows_: tuple[tuple[str, ...], ...]) -> str:
        return "<h1>P</h1>\n<table>\n" + "\n".join("<tr>" + "\n".join(f"<td><b>{x}</b></td>" for x in row) + "</tr>" for row in rows_) + "\n</table>\n"

    @staticmethod
    def markdown(rows_: tuple[tuple[str, ...], ...]) -> str:
        lines = [f"| {' | '.join(row)} |" for row in rows_]
        return "\n".join(["# P", "", lines[0], "|" + " --- |" * len(rows_[0]), *lines[1:]]) + "\n"

    def became(self, said: str, name: str, page: str | bytes, line: int | None = 30) -> tuple[str, str]:
        """In the list, and whether an import with these sources counts the sentence as found."""
        self.write(f"help/{name}", page)
        claims, findings = rows()
        number = len(list(self.base.iterdir()))
        claim = {**claims[0], "id": "C-1", "doc": name, "claim": said, "lang": "ar" if name.startswith("ar/") else "en", "line": line}
        self.archive = write(self.base / f"audit-{number}", [claim], findings[:1], name=f"a{number}")
        self.check()
        fit = self.result("import", self.config, self.archive, *self.MAP, "--dry-run")["fit"]["found"]
        self.bring()
        found = self.earlier("--audit", f"a{number}")["findings"][0]["places"][0]
        self.assertEqual(fit["found"], int(found["became"] == "stands"))
        return found["became"], found["today"]["text"]

    def test_the_row_stands_there_in_every_format(self):
        word = docx(par("P") + table(*(row(*(cell(par(x)) for x in line)) for line in self.EN)))
        pages = {"en/a.html": self.html(self.EN), "en/a.md": self.markdown(self.EN), "en/a.docx": word, "en/a.xlsx": xlsx(sheet(lines(*self.EN)))}
        for name, page in pages.items():
            for said in ("Team $24 $240 8 100 GB", "Team | $24 | $240 | 8 | 100 GB", "| Team | $24 | $240 | 8 | 100 GB |", "Team\t$24\t$240\t8\t100 GB", "Team \u00a6 $24 \u00a6 $240 \u00a6 8 \u00a6 100 GB", "Team: $24, $240, 8, 100 GB"):
                with self.subTest(name, said=said):
                    self.assertEqual(self.became(said, name, page), ("stands", ""))

    def test_in_arabic(self):
        for name, page in (("ar/a.html", self.html(self.AR)), ("ar/a.md", self.markdown(self.AR))):
            for said, told in (("عدد الأشخاص 2 8", ("stands", "")), ("| عدد الأشخاص | 2 | 8 |", ("stands", "")), ("| عدد الأشخاص | 2 | 10 |", ("changed", "عدد الأشخاص | 2 | 8")), ("عدد الأشخاص 2 10", ("changed", "عدد الأشخاص | 2 | 8"))):
                with self.subTest(name, said=said):
                    self.assertEqual(self.became(said, name, page), told)

    def test_another_row_is_no_such_row(self):
        page = self.html(self.EN)
        for said, told in (("Team $24 $240 8 50 GB", "Team | $24 | $240 | 8 | 100 GB"), ("Business $65 $650 25 250 GB", "Business | $59 | $590 | 25 | 250 GB"), ("Team $240 $24 8 100 GB", "Team | $24 | $240 | 8 | 100 GB"), ("Team | $24 $240 | 8 | 100 GB", "Team | $24 | $240 | 8 | 100 GB"),
                           ("Team | $19 | $190 | 5 | 20 GB", "Team | $24 | $240 | 8 | 100 GB"), ("Enterprise $24 $240 8 100 GB", "")):
            with self.subTest(said):
                self.assertEqual(self.became(said, "en/a.html", page), ("changed", told))

    def test_paragraphs_and_lists_inside_of_cells(self):
        """Many programs put a paragraph into each cell. A cell with several is still one cell, and none of it may be left out."""
        page = "<table>" + "".join(f"<tr>{x}</tr>" for x in ("<th>Cabin</th><th>Price</th><th>Beds</th>", "<td><p>Sea view</p></td><td><p>80 EUR</p><p>per night</p></td><td><p>2</p></td>", "<td>Inside</td><td><ul><li>50 EUR</li><li>40 EUR in winter</li></ul></td><td>4</td>")) + "</table>"
        for said, told in (("Sea view | 80 EUR per night | 2", ("stands", "")), ("Sea view 80 EUR per night 2", ("stands", "")), ("Inside | 50 EUR 40 EUR in winter | 4", ("stands", "")), ("Inside 4", ("changed", "")),
                           ("Sea view | 80 EUR per night | 3", ("changed", "Sea view | 80 EUR per night | 2")), ("per night", ("stands", ""))):
            with self.subTest(said):
                self.assertEqual(self.became(said, "en/a.html", page), told)

    def test_a_page_that_a_table_only_holds_in_place(self):
        long = " ".join(["We wash every blanket in our own house and dry it in the sun."] * 6)
        page = f"<table><tr><td>Menu</td><td><h1>Cabins</h1><p>{long}</p><p>A cabin has 3 beds.</p></td></tr></table>"
        self.assertEqual(self.became("A cabin has 2 beds.", "en/a.html", page), ("changed", "A cabin has 3 beds."))
        self.assertNotIn("Menu |", str(self.earlier()["findings"][-1]["places"][0]["today"]))

    def test_a_value_in_another_column(self):
        """The same cells, but the empty one stood elsewhere. Without bars for the empty cells nobody can tell."""
        rows_ = (("Trip", "Adult", "Child", "Car"), ("Lighthouse", "9 EUR", "", "30 EUR"))
        for name, page in (("en/a.html", self.html(rows_)), ("en/a.md", self.markdown(rows_)), ("en/a.xlsx", xlsx(sheet(lines(*rows_))))):
            for said, became in (("Lighthouse | 9 EUR | | 30 EUR", "stands"), ("| Lighthouse | 9 EUR | | 30 EUR |", "stands"), ("Lighthouse 9 EUR 30 EUR", "stands"), ("Lighthouse | 9 EUR | 30 EUR", "stands"), ("Lighthouse | | 9 EUR | 30 EUR", "changed")):
                with self.subTest(name, said=said):
                    self.assertEqual(self.became(said, name, page)[0], became)

    def test_the_row_of_the_same_name_comes_first(self):
        """Another row that still has the old values is about something else."""
        for name, rows_, said, now in (("en/a.html", (("Line", "Adult", "Child"), ("Line 4", "15 EUR", "6 EUR"), ("Line 5", "12 EUR", "6 EUR")), "Line 4 | 12 EUR | 6 EUR", "Line 4 | 15 EUR | 6 EUR"), ("ar/a.md", (("الخط", "البالغ", "الطفل"), ("الخط 4", "15 دينارًا", "6 دنانير"), ("الخط 5", "12 دينارًا", "6 دنانير")), "الخط 4 12 دينارًا 6 دنانير", "الخط 4 | 15 دينارًا | 6 دنانير")):
            page = self.html(rows_) if name.endswith("html") else self.markdown(rows_)
            with self.subTest(name):
                self.assertEqual(self.became(said, name, page), ("changed", now))

    def test_a_cell_alone_is_still_a_cell(self):
        for said, told in (("100 GB", ("stands", "")), ("Storage", ("stands", ""))):
            self.assertEqual(self.became(said, "en/a.html", self.html(self.EN)), told)

    def test_the_neighbours_of_a_row_are_rows(self):
        self.became("Team $24 $240 8 50 GB", "en/a.html", self.html(self.EN))
        found = self.earlier("--text", "$240")["findings"][0]["places"][0]["today"]
        self.assertEqual((found["before"], found["after"]), ([" | ".join(self.EN[0]), " | ".join(self.EN[1])], [" | ".join(self.EN[3])]))

    def test_a_corrected_row_can_be_closed(self):
        self.became("Team $24 $240 8 50 GB", "en/a.html", self.html(self.EN))
        found = self.earlier("--text", "$240")["findings"][0]
        cause = self.result("group", "confirm", self.config, found["id"], "--title", "One", "--mechanism", "Old", "--remedy", "Say it", "--reason", "Real", "--actor", "Rana")["causes"][0]["id"]
        self.cli("fix", "applied", self.config, cause, "--actor", "Rana", code=None)
        piece = self.result("review", "show", self.config, found["id"], code=None)
        self.assertEqual(piece["sides"][0]["text"], "Team | $24 | $240 | 8 | 100 GB")
        self.cli("review", "decide", self.config, piece["decision"], "--verdict", "supported", "--reason", "The list says so", "--actor", "Kim", code=None)
        self.cli("fix", "verify", self.config, cause, "--actor", "Kim", "--reason", "Read it", code=None)
        self.assertEqual(self.earlier("--text", "$240")["findings"][0]["status"], "closed")


class OldLineTests(OldCase):
    """What stands at the old line is no successor of the old sentence, and it is only told as long as the line is still the same part of the page."""

    def told(self, page: str, *said: tuple[int | None, str], name: str = "en/words.md") -> tuple[str, bool, str]:
        """The first of the old sentences, with the others of the same audit on that page."""
        self.write(f"help/{name}", page)
        claims, findings = rows()
        number = len(list(self.base.iterdir()))
        old = [{**claims[0], "id": f"C-{n}", "doc": name, "line": line, "claim": words, "lang": name[:2]} for n, (line, words) in enumerate(said, 1)]
        self.archive = write(self.base / f"audit-{number}", old, findings[:1], name=f"a{number}")
        self.check()
        self.bring()
        now = self.earlier("--audit", f"a{number}")["findings"][0]["places"][0]["today"]
        self.assertEqual(now["became"], "changed")
        return now["text"], now["near"], self.cli("review", "earlier", self.config, "--audit", f"a{number}", code=None)

    def test_the_same_subject_in_other_words(self):
        for name, said, now in (("en/words.md", "A password needs at least 8 characters.", "Choose a password with twelve characters or more."), ("ar/words.md", "تحتاج كلمة المرور إلى 8 أحرف على الأقل.", "اختر كلمة مرور لا تقل عن عشرة أحرف.")):
            text, near, console = self.told(f"# W\n\n{now}\n", (3, said), name=name)
            self.assertEqual((text, near), (now, False))
            self.assertIn(f"KazProof found no sentence that is like it. At the old place stands now: “{now}”", console)

    def test_another_subject_with_the_same_small_words(self):
        """Most words are the same, and none of them says what the sentence is about."""
        for name, said, now in (("en/words.md", "Your car may stay in our car park for at most 7 days.", "A bicycle may stay in our racks for at most 21 days."), ("ar/words.md", "يمكن أن تبقى سيارتك في موقفنا مدة لا تزيد على 7 أيام.", "يمكن أن تبقى أمتعتك في خزانتنا مدة لا تزيد على 21 يومًا.")):
            for line in (3, 7):
                with self.subTest(now, line=line):
                    self.assertEqual(self.told(f"# W\n\n{now}\n\nOne.\n\nTwo.\n", (line, said), name=name)[:2], ("", False))

    def test_a_page_that_became_longer(self):
        """Another old sentence of the page stands further down now, so its lines do not say what they said."""
        said, stays, fresh = "A password needs at least 8 characters.", "Nobody works at night.", "Choose a password with twelve characters or more."
        self.assertEqual(self.told(f"# W\n\n{fresh}\n\n{stays}\n", (3, said), (5, stays))[0], fresh)
        self.assertEqual(self.told(f"# W\n\n{fresh}\n\nA new one.\n\n{stays}\n", (3, said), (5, stays))[0], "")

    def test_a_title_and_a_missing_line(self):
        page = "# Your password\n\nChoose a word with eight letters or more.\n"
        for line in (1, None):
            text, _, console = self.told(page, (line, "A password needs at least 8 characters."))
            self.assertEqual(text, "")
            self.assertIn("KazProof found none that is like it", console)

    def test_the_only_sentence_with_the_old_value(self):
        """It says the same in quite other words. That is an open question and no successor, and a value that stands twice names neither."""
        for name, said, now in (("en/words.md", "Refunds take 14 days.", "The money is on your account after two weeks."), ("ar/words.md", "انتظر 10 دقائق بعد اللقاح.", "نرجو أن تبقى عندنا عشر دقائق حتى نطمئن عليك.")):
            with self.subTest(name):
                text, near, console = self.told(f"# W\n\nOne.\n\n{now}\n", (None, said), name=name)
                self.assertEqual((text, near), (now, False))
                self.assertIn("Only this one has the same value and can be the old one in other words", console)
                self.assertEqual(self.told(f"# W\n\n{now}\n\n{now.rstrip('.')} x.\n", (None, said), name=name)[0], "")
        for now in ("The money is on your account after 15 days.", "The money is on your account after 14 hours.", "Our 14 shops are open."):
            self.assertEqual(self.told(f"# W\n\n{now}\n", (None, "Refunds take 14 days."))[0], "")

    def test_several_sentences_at_one_line(self):
        """Nobody can say which of them took its place."""
        now = "You pay 6 dinars for a bicycle on the coach. Bicycles travel free on our ferries."
        self.assertEqual(self.told(f"# W\n\n{now}\n", (3, "Your bicycle crosses with you on the ferry for a fee of 5 dinars."))[:2], (now, False))


class DecidingTests(OldCase):
    """An old finding stands beside what the documents that decide say today about the same place. Nothing is judged, and nothing is closed."""

    def setUp(self):
        super().setUp()
        self.bring()
        self.cli("compare", self.config, code=None)
        self.check()

    def decides(self, number: str) -> tuple | None:
        found = next(x for x in self.earlier()["findings"] if x["number"] == number)["places"][0]["decides"]
        self.assertEqual(found, self.seen(number)["earlier"]["decides"])
        return found and (found["says"], found["old"], [(x["page"]["text"], x["governing"]["text"], x["governing"]["place"]) for x in found["pairs"]])

    def test_each_old_finding(self):
        said = {k: SAID[k][3] for k in SAID}
        self.assertEqual(self.decides("F-1"), ("against", True, [(said["F-1"], "A chair can be returned within 21 days.", "policy/rules.md:3")]))
        self.assertEqual(self.decides("F-2"), ("same", False, [(NOW["F-2"], "A return costs 4 EUR.", "policy/rules.md:5")]))
        self.assertEqual(self.decides("F-10"), ("same", True, [(said["F-10"], said["F-10"], "policy/rules.md:7")]))
        self.assertEqual([self.decides(x) for x in ("F-4", "F-5")], [None, None])  # Nothing speaks about these.
        self.assertEqual({x["number"]: x["status"] for x in self.earlier()["findings"]}, dict.fromkeys(SAID, "open"))
        told = self.cli("review", "earlier", self.config, "--text", "F-10", code=None)
        self.assertIn("A document that decides says the same as this sentence. So the earlier audit may be wrong here", told)
        self.assertIn(f"“{said['F-10']}” (policy/rules.md:7)", told)
        self.assertIn("A document that decides says something else than this sentence", self.cli("review", "show", self.config, self.of("F-1"), code=None))

    def test_what_only_the_rules_found_is_called_that(self):
        """As long as the judge is on and nobody has judged the pair. With the judge off the rules have the last word."""
        who = lambda: next(x for x in self.earlier()["findings"] if x["number"] == "F-1")["places"][0]["decides"]["who"]  # noqa: E731
        self.assertEqual(who(), "rules")
        self.assertIn("something else than this sentence. Found by rules, not judged yet:", self.cli("review", "earlier", self.config, "--text", "F-1", code=None))
        self.cli("judge", "off", self.config, code=None)
        self.assertIsNone(who())
        self.assertNotIn("not judged yet", self.cli("review", "earlier", self.config, "--text", "F-1", code=None))

    def test_a_part_that_agrees_does_not_speak_for_the_whole_sentence(self):
        """One of two values is right, and nobody has compared the other one."""
        said = "We deliver every chair within 5 days, and we store it for 12 months."
        self.write("help/en/delivery.md", f"# Delivery\n\n{said}\n")
        claims, findings = rows()
        self.archive = write(self.base / "two", [{**claims[5], "id": "C-1", "line": 3, "claim": said}], findings[:1], name="two")
        self.check()
        self.bring()
        found = self.earlier("--audit", "two")["findings"][0]["places"][0]
        self.assertEqual((found["became"], (found["decides"] or {}).get("says")), ("stands", None))

    def test_a_pair_with_equal_values_is_no_contradiction_here(self):
        """The comparison sets two sentences against each other because of one word. Nobody is told that the document says something else about the value."""
        said = "A chair that you keep for 21 days cannot be returned."
        self.write("help/en/returns.md", f"# Returns\n\n{said}\n")
        claims, findings = rows()
        self.archive = write(self.base / "equal", [{**claims[0], "id": "C-1", "line": 3, "claim": said}], findings[:1], name="equal")
        self.check()
        self.bring()
        found = self.earlier("--audit", "equal")["findings"][0]["places"][0]
        self.assertEqual((found["became"], (found["decides"] or {}).get("says") == "against"), ("stands", False))

    def test_the_opposite_with_the_same_number_and_the_same_time_in_another_unit(self):
        """A denied duty contradicts its rule although the numbers are the same. One year and 12 months are no difference at all."""
        self.write("policy/more.md", "# More\n\nGuests have to be at the desk 30 minutes before closing.\n\nA visit lasts at least 45 minutes.\n\nA card that was not used for 24 months is deleted.\n\nWe store your data for 12 months.\n")
        said = {"Guests do not have to be at the desk 30 minutes before closing.": "against", "A visit lasts at most 45 minutes.": "against", "Your data is kept for one year.": "same", "If you do not use your card for 24 months, it is deleted.": None}
        self.write("help/en/visit.md", "# Visit\n\n" + "\n\n".join(said) + "\n")
        claims, _ = rows()
        self.archive = write(self.base / "visit", [{**claims[0], "id": f"C-{n}", "doc": "en/visit.md", "line": n * 2 + 1, "claim": x} for n, x in enumerate(said, 1)], [dict(id=f"F-{n}", claim_id=f"C-{n}", severity="High", fix_in="docs", topic="T", actual="A") for n in range(1, 5)], name="visit")
        self.cli("compare", self.config, code=None)
        self.check()
        self.bring()
        found = [x["places"][0] for x in self.earlier("--audit", "visit")["findings"]]
        self.assertEqual({x["said"]: (x["decides"] or {}).get("says") for x in found}, said)

    def test_the_old_mistake_in_other_words(self):
        """Two sentences of the page have the old value. The one that a document contradicts is named."""
        now = "You can return a chair for 30 days after you have it."
        self.write("help/en/returns.md", f"# Returns\n\n{now}\n\nOur letters reach you in 30 days.\n")
        claims, findings = rows()
        self.archive = write(self.base / "other", [{**claims[0], "id": "C-1", "line": None, "claim": "The time for sending goods back is 30 days."}], findings[:1], name="other")
        self.check()
        self.bring()
        found = self.earlier("--audit", "other")["findings"][0]["places"][0]
        self.assertEqual((found["today"]["text"], found["decides"]["says"], [x["page"]["text"] for x in found["decides"]["pairs"]]), ("", "words", [now]))
        self.assertIn("It can be the old mistake in other words", self.cli("review", "earlier", self.config, "--audit", "other", code=None))

    def test_a_check_without_a_comparison(self):
        self.shop_without()
        self.assertIsNone(self.earlier()["findings"][0]["places"][0]["decides"])

    def shop_without(self) -> None:
        shutil.rmtree(self.base / ".kazproof")
        self.cli("init", self.config)
        self.check()
        self.bring()


class LaterPassTests(OldCase):
    """The audit itself recorded a sentence as corrected in a later pass. The finding is about the wrong one."""

    WRONG, RIGHT = {"en": "A parcel waits for 10 days.", "ar": "ينتظر الطرد 10 أيام."}, {"en": "A parcel waits for 14 days.", "ar": "ينتظر الطرد 14 يومًا."}

    def became(self, language: str, page: str, last: str, verdict: str) -> dict:
        name, number = f"{language}/parcels.md", len(list(self.base.iterdir()))
        self.write(f"help/{name}", f"# P\n\n{page}\n")
        one = lambda words, said: archive.jsonl([archive.claim("C-1", name, 3, words, said, ["rules.md:3"], language, question="obligation")])  # noqa: E731
        finding = dict(id="F-1", claim_id="C-1", severity="High", fix_in="docs", topic="Parcels", actual="14 days")
        files = {"one/claims.jsonl": one(self.WRONG[language], "FALSE"), "one/findings.jsonl": archive.jsonl([finding]), "two/claims.jsonl": one(last, verdict), "two/findings.jsonl": archive.jsonl([finding] if verdict == "FALSE" else [])}
        passes = [{"id": x, "performed_at": f"2026-1{n}-10T00:00:00Z", "scope": ("sample", "full")[n == 0], **({"predecessor": "one"} if n else {}), "members": {"claims": f"{x}/claims.jsonl", "findings": f"{x}/findings.jsonl"}} for n, x in enumerate(("one", "two"))]
        self.archive = archive.write_folder(self.base / f"audit-{number}", archive.build(files, archive=f"a{number}", namespaces={}, owners={}, passes=passes))
        self.check()
        self.bring()
        self.check()
        return self.earlier("--audit", f"a{number}")["findings"][0]

    def test_its_correction_is_named_as_such(self):
        for language in ("en", "ar"):
            with self.subTest(language):
                found = self.became(language, self.RIGHT[language], self.RIGHT[language], "TRUE")
                place = found["places"][0]
                self.assertEqual((found["status"], found["became"], place["said"], place["today"]["text"], place["today"]["corrected"]), ("closed", "changed", self.WRONG[language], self.RIGHT[language], True))
        self.assertIn("The correction of the earlier audit stands there: “A parcel waits for 14 days.”", self.cli("review", "earlier", self.config, "--text", "parcel", code=None))
        self.assertIn("The correction of the earlier audit stands there", self.cli("review", "show", self.config, self.earlier("--text", "parcel")["findings"][0]["id"], code=None))

    def test_the_mistake_came_back(self):
        found = self.became("en", self.WRONG["en"], self.RIGHT["en"], "TRUE")
        self.assertEqual((found["status"], found["became"]), ("closed", "stands"))

    def test_a_later_pass_that_found_it_wrong_again(self):
        again = "A parcel waits for 12 days."
        for page, became in ((again, "stands"), (self.RIGHT["en"], "changed")):
            found = self.became("en", page, again, "FALSE")
            self.assertEqual((found["status"], found["became"], found["places"][0]["said"], found["places"][0]["today"]["corrected"]), ("open", became, again, False))


class ReportTests(OldCase):
    def setUp(self):
        super().setUp()
        self.bring()
        self.check()

    def made(self, kind: str, language: str = "en") -> dict[str, str]:
        target = self.base / f"out-{kind}-{language}"
        self.cli("report", self.config, "--format", kind, "--in", language, "--output", target, code=None)
        return {p.name: p.read_text(encoding="utf-8") for p in target.iterdir() if p.suffix != ".xlsx"}

    def test_both_languages_tell_what_became_of_each(self):
        for language, lost, near in (("en", "Not on the page now", "The most similar sentence now"), ("ar", "غير موجودة في الصفحة الآن", "أقرب عبارة إليها الآن")):
            told = self.made("markdown", language)[f"report.{language}.md"]
            part = told.partition('<a id="earlier"></a>')[2].partition('<a id="open"></a>')[0]
            with self.subTest(language):
                self.assertEqual([line.count("|") > 3 and number in line for number, line in zip(SAID, [x for x in part.splitlines() if "F-" in x])], [True] * 6)
                self.assertEqual(part.count(lost), 3)
                self.assertEqual(part.count(near), 2)
                for number, words in GONE_WORDS.items():
                    for line in told.splitlines():
                        if words in line:
                            self.assertRegex(line, r"not on the page now|its page is not there now|Not on the page now|The page is not there now|غير موجودة|غير موجودة الآن", number)

    def test_the_rows_for_programs(self):
        data = json.loads(self.made("json")["report.json"])
        old = {f["origin"]: f["earlier"][0] for f in data["findings"]}
        self.assertEqual({k: x["now"]["became"] for k, x in old.items()}, {k: x[5] for k, x in SAID.items()})
        self.assertEqual({f["audit"] for f in data["findings"]}, {"october"})
        view.read(json.dumps(data))
        found = {x["number"]: x for x in csv.DictReader(io.StringIO(self.made("csv")["findings.csv"].lstrip("\ufeff")))}
        self.assertEqual((found["F-3"]["earlier_statement"], found["F-3"]["became"], found["F-3"]["today"], found["F-3"]["audit"]), (SAID["F-3"][3], "changed", NOW["F-3"], "october"))
        self.assertEqual((found["F-1"]["became"], found["F-1"]["today"]), ("stands", ""))
        for name, text in self.made("sarif").items():
            if name.endswith(".sarif"):
                self.assertNotIn(SAID["F-2"][3], json.dumps([r["locations"] for r in json.loads(text)["runs"][0]["results"]], ensure_ascii=False))

    def test_a_frozen_state_keeps_what_it_said(self):
        self.cli("baseline", "freeze", self.config, "--actor", "Rana", code=None)
        self.write("help/en/returns.md", PAGES["help/en/returns.md"].replace(SAID["F-1"][3], "You can return a chair within 21 days."))
        self.check()
        name = self.result("baseline", "list", self.config)["baselines"][-1]["id"]
        target = self.base / "kept"
        self.cli("report", self.config, "--baseline", name, "--format", "json", "--output", target, code=None)
        kept = {f["origin"]: f["earlier"][0]["now"]["became"] for f in json.loads((target / "report.json").read_text(encoding="utf-8"))["findings"]}
        self.assertEqual((kept["F-1"], {x["number"]: x["became"] for x in self.earlier()["findings"]}["F-1"]), ("stands", "changed"))


if __name__ == "__main__":
    unittest.main()
