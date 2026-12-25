"""Finding one piece of review work among many, showing it with everything that an answer needs, and answers of two people at once."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import reader, searching, showing
from kazproof.compare import marking
from kazproof.domain import records as r
from kazproof.project import load_project
from kazproof.storage.store import Store
from support.causes import CauseCase
from support.desk import AR, EN, KEPT, MARKED, NOTED, TURNED, VAGUE, DeskCase
from support.models import AssistCase, Fake, quoting
from support.office import docx, par, run

COMMANDS = {"accept": ("accept",), "dismiss": ("dismiss",), "confirm": ("triage", "--status", "triaged"), "reopen": ("triage", "--status", "open"), "defer": ("triage", "--status", "deferred"),
            "except": ("triage", "--status", "accepted", "--until", "2099-01-01T00:00:00Z"), "assign": ("triage", "--owner", "product"), "withdraw": ("withdraw",), "remove": ("remove",),
            **{x: ("decide", "--verdict", x) for x in showing.VERDICTS}, **{x: ("classify", "--as", x) for x in showing.SORTS}}


class SearchTests(DeskCase):
    def test_it_finds_what_the_review_list_and_the_findings_hold(self):
        listed = self.result("review", "list", self.config)["items"]
        found = self.search("--limit", "200")
        self.assertEqual(sorted((x["kind"], x["occurrence"]) for x in found["items"] if x["kind"] != "finding"), sorted((x["kind"], x["occurrence"]) for x in listed))
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertEqual({x["id"] for x in found["items"] if x["kind"] == "finding"}, {f.id for f in store.heads("finding")})
        self.assertEqual((found["found"], found["waiting"]), (len(listed) + 1,) * 2)
        self.assertEqual([x["kind"] for x in found["items"]], ["finding", "comparison", "undecided", *["comparison"] * 3, "unclassified"])  # The contradiction with a document that decides stands before every question.

    def test_every_filter_and_what_it_leaves(self):
        texts = lambda *args: [x["text"] for x in self.search(*args)["items"]]  # noqa: E731
        self.assertEqual(texts("--kind", "finding"), [KEPT])
        self.assertEqual(texts("--severity", "Medium"), [KEPT])
        self.assertEqual(texts("--severity", "High"), [])
        self.assertEqual(texts("--owner", "docs"), [KEPT])
        self.assertEqual(texts("--language", "ar"), [AR])
        self.assertEqual(texts("--source", "product"), [KEPT, NOTED])
        self.assertEqual(texts("--document", "help/en/shelves.md"), [VAGUE])
        self.assertEqual(texts("--kind", "unclear", "--kind", "unclassified"), [AR, MARKED, VAGUE])
        self.assertEqual(set(texts("--document", "policy/lending.md")), {EN, AR, MARKED, "Only librarians can delete a member account."})  # Also the document on the other side.
        self.assertEqual(texts("--text", "LETTER every"), [NOTED])
        self.assertEqual(texts("--text", "الكتاب"), [AR])
        self.assertEqual(texts("--text", "letter 30"), [])
        self.assertEqual(texts("--state", "answered"), [])

    def test_the_numbers_beside_a_filter_keep_the_others(self):
        found = self.search("--kind", "comparison", "--language", "ar")
        self.assertEqual(found["found"], 1)
        self.assertEqual(found["counts"]["language"], {"ar": 1, "en": 3})  # What another language would show with this kind.
        self.assertEqual(found["counts"]["kind"], {"comparison": 1, "unclear": 1})
        self.assertEqual(found["counts"]["source"], {"help": 1, "policy": 1})
        self.assertEqual(self.search("--text", "shelves")["counts"]["kind"], {"unclassified": 1})

    def test_pages_and_the_place_of_one(self):
        every = [x["id"] for x in self.search("--limit", "200")["items"]]
        self.assertEqual([x["id"] for n in range(0, 9, 2) for x in self.search("--limit", "2", "--skip", str(n))["items"]], every)
        self.assertEqual(self.search("--limit", "0", "--around", every[2])["around"], {"id": every[2], "at": 2, "before": every[1], "after": every[3]})
        self.assertEqual(self.search("--around", every[0])["around"]["before"], None)
        self.assertEqual(self.search("--around", every[-1])["around"]["after"], None)
        self.assertEqual(self.search("--around", every[0], "--kind", "comparison")["around"], {"id": every[0], "at": None, "before": None, "after": None})
        self.assertEqual(self.search("--skip", "99")["items"], [])
        self.cli("review", "search", self.config, "--limit", "201", code=2)
        self.cli("review", "search", self.config, "--limit", "-1", code=2)

    def test_what_was_answered_can_be_found_again(self):
        self.say("dismiss", self.of("conflict"), reason="Two shelves")
        self.say("decide", self.of("undecided"), "--verdict", "supported", reason="Saw it", actor="kim")
        found = self.search("--state", "answered")["items"]
        self.assertEqual({(x["kind"], x["status"], x["by"], x["reason"]) for x in found}, {("comparison", "dismissed", "sam", "Two shelves"), ("decided", "supported", "kim", "Saw it")})
        self.assertEqual([x["at"] for x in found], sorted((x["at"] for x in found), reverse=True))
        self.assertEqual(self.search()["waiting"], 5)
        self.say("triage", self.of("finding"), "--status", "triaged")
        self.assertEqual([x["kind"] for x in self.search("--state", "confirmed")["items"]], ["finding"])
        self.assertEqual(self.search("--state", "all")["found"], 7)

    def test_the_answers_of_one_second(self):
        """Times are whole seconds, and the newest answer stands first all the same."""
        waiting = sorted(x["id"] for x in self.search("--limit", "200", "--kind", "comparison")["items"])
        self.assertEqual(len(waiting), 4)
        with mock.patch("kazproof.storage.store.utc_text", lambda moment: "2027-07-02T00:00:00Z"):
            for ident in waiting[::-1]:  # By their names alone it would come out the other way round.
                self.say("dismiss", ident)
        found = self.search("--state", "answered")["items"]
        self.assertEqual({x["at"] for x in found}, {"2027-07-02T00:00:00Z"})
        self.assertEqual([x["id"] for x in found], waiting)
        self.say("dismiss", self.of("undecided"), code=2)
        self.say("decide", self.of("undecided"), "--verdict", "supported")
        self.assertEqual([x["kind"] for x in self.search("--state", "answered")["items"]], ["decided", *["comparison"] * 4])

    def test_an_answer_that_is_written_once_more_keeps_its_place(self):
        """Its evidence can move without a change. That is no new answer."""
        self.say("decide", self.of("undecided"), "--verdict", "supported")
        self.say("dismiss", self.of("conflict"))
        before = [x["id"] for x in self.search("--state", "answered")["items"]]
        with Store.open(load_project(self.config).state) as store, store.change("test", actor="test") as change:
            answer = store.get(before[1])
            change.save(replace(answer, extra={**(answer.extra or {}), "again": 1}))
        self.assertEqual([x["id"] for x in self.search("--state", "answered")["items"]], before)

    def test_an_empty_list_tells_what_was_looked_at(self):
        self.assertIsNone(self.search()["standing"])
        for item in self.search("--limit", "200")["items"]:
            self.say({"finding": "triage", "undecided": "decide", "comparison": "dismiss", "unclassified": "classify"}[item["kind"]], item["id"], *{"finding": ("--status", "triaged"), "undecided": ("--verdict", "supported"), "unclassified": ("--as", "narrative")}.get(item["kind"], ()))
            self.cli("watch", self.config, "--no-snapshot", code=None)
        found = self.search()
        self.assertEqual((found["waiting"], found["found"]), (0, 0))
        self.assertGreater(found["standing"]["unlinked"], 0)  # An empty list is no proof for these.

    def test_the_memory_of_the_window_never_tells_an_older_state(self):
        look = lambda: searching.search(self.config, states=searching.STATES, limit=200).result["items"]  # noqa: E731
        first = look()
        with mock.patch.object(searching, "entries", side_effect=AssertionError("read again")):
            self.assertEqual(look(), first)
        self.say("dismiss", self.of("conflict"))
        self.write("help/en/shelves.md", "# Shelves\n\nOur shelves sing.\n")
        self.cli("watch", self.config, code=None)
        after = look()
        self.assertNotEqual(after, first)
        with mock.patch.object(reader.Reader, "_known", {}):
            self.assertEqual(look(), after)

    def test_the_memory_of_the_window_ends_with_the_history_that_it_comes_from(self):
        """After a restore the same revision of a record can say something else."""
        def answered() -> list[str]:
            return [x["reason"] for x in searching.search(self.config, states=["answered"], kinds=["comparison"]).result["items"]]
        ident = self.of("conflict")
        self.cli("workspace", "backup", self.config, self.base / "copy")
        self.say("dismiss", ident, reason="Said before the restore")
        self.assertEqual(answered(), ["Said before the restore"])
        self.cli("workspace", "restore", self.config, self.base / "copy", "--aside")
        self.say("dismiss", ident, reason="Said after the restore")
        self.assertEqual(answered(), ["Said after the restore"])
        self.cli("workspace", "swap", self.config, ".kazproof-before-restore-1")
        self.assertEqual(answered(), ["Said before the restore"])

    def test_thousands(self):
        with Store.open(load_project(self.config).state) as store, store.change("test", actor="test") as change:
            place = next(o for o in store.heads("occurrence") if store.get(o.claim).text == KEPT)
            claim, finding = store.get(place.claim), next(iter(store.heads("finding")))
            answer = store.get(finding.decisions[0])
            for n in range(3000):
                change.save(replace(claim, id=f"claim:many-{n}", rev=1, text=f"Shelf {n} holds 30 books."))
                change.save(replace(place, id=f"occ:many-{n}", rev=1, claim=f"claim:many-{n}@1"))
                change.save(replace(answer, id=f"decision:many-{n}", rev=1, occurrence=f"occ:many-{n}@1"))
                change.save(replace(finding, id=f"finding:many-{n}", rev=1, decisions=(f"decision:many-{n}",), severity=r.SEVERITIES[n % 4]))
        read = []
        find = Store.find
        with mock.patch.object(Store, "find", lambda self, ref: (read.append(ref) if ref.startswith(("claim:", "occ:", "finding:", "decision:")) else None, find(self, ref))[1]):
            found = searching.search(self.config, kinds=["finding"], limit=50, skip=2950).result
            self.assertEqual((found["found"], len(found["items"]), found["counts"]["severity"]), (3001, 50, {"Medium": 751, "Critical": 750, "High": 750, "Low": 750}))
            read.clear()
            self.assertEqual(searching.search(self.config, text="shelf 2999").result["found"], 1)
            self.assertEqual(read, [])  # Going through the pages reads no record twice.
            self.say("triage", "finding:many-7", "--status", "triaged")
            read.clear()
            self.assertEqual(searching.search(self.config, kinds=["finding"]).result["found"], 3000)
            self.assertLess(len(read), 20)  # After an answer only what it changed.


class ShowTests(DeskCase):
    def every(self) -> list[str]:
        return [x["id"] for x in self.search("--state", "all", "--limit", "200")["items"]]

    def test_the_offered_answers_are_those_that_the_commands_take(self):
        """In every state, on copies of the project. What is not offered is refused, with the same words."""
        def check(step: str) -> set[str]:
            offered = set()
            for ident in self.every():
                shown = self.show(ident)
                offered |= set(shown["answers"])
                self.assertFalse(set(shown["answers"]) & shown["refused"].keys())
                for answer in (*shown["answers"], *shown["refused"]):
                    with self.subTest(step, kind=shown["kind"], answer=answer):
                        copy = self.base.parent / f"{self.base.name}-copy"
                        self.addCleanup(shutil.rmtree, copy, True)
                        shutil.copytree(self.base, copy)
                        words = COMMANDS[answer]
                        target = shown["decision"] if words[0] == "decide" else shown["place"] if words[0] in ("classify", "remove") else shown["id"]
                        self.cli("review", words[0], copy / "project.toml", target, *words[1:], "--reason", "x", "--actor", "sam", code=0 if answer in shown["answers"] else 2)
                        if answer in shown["refused"]:
                            self.assertIn(shown["refused"][answer], self.stderr)
                        shutil.rmtree(copy)
            return offered
        seen = check("new")
        self.say("decide", self.of("undecided"), "--verdict", "insufficient")
        self.say("triage", self.of("finding"), "--status", "deferred")
        self.say("dismiss", self.of("conflict"))
        seen |= check("answered")
        self.say("decide", self.show(self.of("finding", "--state", "all"))["decision"], "--verdict", "supported", actor="kim")
        seen |= check("a second person")
        self.say("accept", self.of("unclear"))
        self.assertIn("run kazproof watch first", self.show(self.of("decided", "--state", "all"))["refused"]["supported"])
        self.write("help/en/records.md", "# Records\n")
        self.cli("watch", self.config, code=None)
        seen |= check("the statement is gone")
        self.assertEqual(seen, set(COMMANDS) - {"conflict"})

    def test_the_sides_with_what_makes_them_stronger(self):
        shown = self.show(self.of("conflict", "--text", "within"))
        said, rule = shown["sides"]
        self.assertEqual([(s["role"], s["place"], s["text"], s["language"]) for s in (said, rule)], [("statement", "help/en/loans.md:5", EN, "en"), ("governing", "policy/lending.md:3", "A book is returned within 21 days.", "en")])
        self.assertEqual([[p["text"] for p in s["pieces"] if p["marked"]] for s in (said, rule)], [["30 days"], ["21 days"]])
        self.assertEqual((rule["strength"]["approval"], rule["strength"]["role"], rule["strength"]["owner"], said["strength"]["approval"]), ("approved", "obligation", "Board", "unstated"))
        self.assertTrue(rule["strength"]["revision"] and rule["strength"]["captured"])
        self.assertEqual((said["before"], said["heading"]), (["Loans", "Welcome to the live library."], ["Loans"]))
        self.assertEqual((shown["rule"], shown["sure"], shown["differences"]), ("lending", "rule", [{"aspect": "value", "governing": "at most 21 days", "other": "at most 30 days"}]))

    def test_two_languages(self):
        said, rule = self.show(self.of("unclear"))["sides"]
        self.assertEqual((said["language"], rule["language"]), ("ar", "en"))
        self.assertEqual([p["text"] for s in (said, rule) for p in s["pieces"] if p["marked"]], ["30 يومًا", "21 days"])

    def test_the_page_on_which_a_statement_is_missing(self):
        shown = self.show(self.of("missing"))
        self.assertEqual((shown["page"], [s["role"] for s in shown["sides"]]), ("help/en/loans.md", ["governing"]))
        self.assertIsNone(self.show(self.of("conflict"))["page"])

    def test_a_statement_and_a_setting(self):
        shown = self.show(self.of("finding"))
        said, found = shown["sides"]
        self.assertEqual((found["role"], found["form"], found["key"], found["value"], found["place"]), ("evidence", "value", "retention.days", "14", "product/settings.toml:2"))
        self.assertEqual([p["text"] for s in (said, found) for p in s["pieces"] if p["marked"]], ["30 days", "14"])
        self.assertEqual((shown["severity"], shown["owner"], shown["verdict"], shown["question"]), ("Medium", "docs", "contradicted", "behavior"))

    def test_words_of_a_document_stay_as_they_are(self):
        side = self.show(self.of("comparison", "--text", "characters"))["sides"][0]
        self.assertEqual(side["text"], MARKED)
        self.assertEqual("".join(p["text"] for p in side["pieces"]), MARKED)
        self.assertEqual(self.show(self.of("conflict"))["sides"][0]["before"], ["Loans", "Welcome to the live library."])  # Marks that turn the text around are gone.
        self.assertIn(TURNED, (self.base / "help/en/loans.md").read_text(encoding="utf-8"))

    def test_the_history_tells_who_when_what_and_why(self):
        ident = self.of("finding")
        self.say("triage", ident, "--owner", "product", reason="The setting is wrong")
        self.say("triage", ident, "--status", "triaged", reason="Seen it", actor="kim")
        steps = [(x["actor"], x["about"], x["now"], x["reason"]) for x in self.show(ident)["history"] if x["person"] and x["about"] == "finding"]
        self.assertEqual(steps, [("kim", "finding", {"status": "triaged"}, "Seen it"), ("sam", "finding", {"owner": "product"}, "The setting is wrong")])
        first = next(x for x in self.show(ident)["history"] if x["about"] == "decision")
        self.assertEqual((first["person"], first["now"]), (False, {"verdict": "contradicted"}))  # What the program found is told as well.
        self.assertRegex(first["at"], r"^\d{4}-\d\d-\d\dT")
        self.assertNotIn("Not stated", str([x["now"] for x in self.show(ident)["history"]]))  # A default is nothing that somebody said.

    def test_a_piece_that_is_gone_names_the_one_that_took_its_place(self):
        ident = self.of("conflict", "--text", "within")
        self.write("policy/lending.md", "# Lending\n\nWelcome.\n")
        self.write("policy/rules.md", "# Rules\n\nA book is returned within 25 days.\n")
        self.cli("watch", self.config, code=None)
        shown = self.show(ident)
        self.assertEqual((shown["state"], shown["answers"]), ("closed", []))
        self.assertIn("no longer exists", shown["refused"]["dismiss"])
        (newer,) = shown["newer"]
        self.assertEqual(self.show(newer)["state"], "waiting")
        self.cli("review", "show", self.config, "finding:nothing", code=2)
        self.cli("review", "show", self.config, "source:help", code=2)

    def test_an_answer_whose_evidence_changed(self):
        self.say("decide", self.of("undecided"), "--verdict", "supported", reason="Saw it")
        self.write("product/notes.md", "# Notes\n\nLetters lie in a drawer.\n")
        self.cli("watch", self.config, code=None)
        ident = self.of("recheck")
        shown = self.show(ident)
        self.assertEqual((shown["kind"], shown["state"], shown["decided"]["by"], shown["decided"]["reason"], shown["verdict"]), ("recheck", "waiting", "sam", "Saw it", "supported"))
        self.say("decide", shown["decision"], "--verdict", "insufficient")
        self.assertEqual((self.show(ident)["state"], self.show(ident)["newer"], self.show(ident)["answers"]), ("closed", [shown["decision"]], []))

    def test_only_a_known_person_may_be_refused(self):
        ident = self.of("finding")
        self.say("decide", self.show(ident)["decision"], "--verdict", "supported", actor="sam")
        self.assertIn("somebody else has to", self.show(ident, actor="Sam ")["refused"]["withdraw"])
        self.assertIn("withdraw", self.show(ident, actor="kim")["answers"])

    def test_looking_changes_nothing(self):
        events = lambda: self.result("workspace", "check", self.config)["events"]  # noqa: E731
        before = events()
        for ident in self.every():
            self.show(ident)
            self.assertIn(ident, self.cli("review", "show", self.config, ident, code=None))
        self.cli("review", "search", self.config, code=None)
        self.assertEqual(events(), before)


class PlaceTests(CauseCase):
    pages = 3

    def test_after_an_answer_about_one_place_the_next_one_is_shown(self):
        self.evaluate()
        for ident in [x["id"] for x in json.loads(self.cli("review", "search", self.config, "--json", code=None))["result"]["items"]]:
            shown = json.loads(self.cli("review", "show", self.config, ident, "--json", code=None))["result"]
            self.assertEqual(shown["in_places"], len(shown["places"]))
            self.assertIn(shown["decision"], [p["decision"] for p in shown["places"]])


class SeenTests(DeskCase):
    def refused(self, *words: str) -> str:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            before = store.last_event()
        self.say(*words, code=2)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertEqual(store.last_event(), before)
        return self.stderr

    def test_an_answer_to_an_older_state_overwrites_nothing(self):
        for kind, first, second in (("conflict", ("accept",), ("dismiss",)), ("undecided", ("decide", "--verdict", "supported"), ("decide", "--verdict", "contradicted")), ("unclassified", ("classify", "--as", "example"), ("classify", "--as", "procedure")),
                                    ("finding", ("triage", "--status", "triaged"), ("triage", "--status", "deferred"))):
            with self.subTest(kind):
                self.cli("watch", self.config, "--no-snapshot", code=None)
                ident = self.of(kind)
                seen = [w for x in self.show(ident)["seen"] for w in ("--seen", x)]
                self.say(first[0], ident, *first[1:], *seen, reason="Looked first", actor="kim")
                told = self.refused(second[0], ident, *second[1:], *seen)
                self.assertIn("changed since you looked at it, by kim", told)
                self.assertIn("Looked first", told)
                self.assertIn("Nothing was recorded", told)
        self.say("dismiss", self.of("comparison", "--state", "answered"))  # Without it, the console works as before.

    def test_evidence_that_somebody_else_named_meanwhile(self):
        """Both read the same state and name different evidence. The second one is told, and no link stays that nobody looked at beside the first."""
        words = {"settings": ("--source", "product", "--path", "settings.toml", "--key", "retention.days"), "notes": ("--source", "product", "--path", "notes.md", "--quote", "Letters lie in a box.")}
        for kind in ("unclassified", "finding", "conflict", "undecided"):
            with self.subTest(kind):
                self.cli("watch", self.config, "--no-snapshot", code=None)
                ident = self.of(kind)
                shown = self.show(ident)
                seen, place = [w for x in shown["seen"] for w in ("--seen", x)], shown["place"]
                self.say("link", place, *words["settings"], *seen, reason="Looked first", actor="kim")
                for answer in (("link", place, *words["notes"]), ("unlink", place)):
                    told = self.refused(*answer, *seen)
                    self.assertIn("since you looked at it, by kim", told)
                    self.assertIn("Looked first", told)
                    self.assertIn("Nothing was recorded", told)
                links = self.show(place)["links"] if kind == "unclassified" else []
                self.assertEqual([x["place"] for x in links], ["product/settings.toml retention.days"] if links else [])
                again = [w for x in self.show(ident)["seen"] for w in ("--seen", x)]
                self.say("link", place, *words["notes"], *again)  # Whoever has seen the first link can add another one.
                self.say("unlink", place)

    def test_evidence_that_is_known_stops_nobody(self):
        ident = self.of("unclassified")
        self.say("link", ident, "--source", "product", "--path", "settings.toml", "--key", "retention.days")
        seen = self.show(ident)["seen"]
        self.assertTrue(any(x.startswith("binding:") for x in seen), seen)
        with_all, without = ([w for x in seen if every or not x.startswith("binding:") for w in ("--seen", x)] for every in (True, False))
        self.assertIn("evidence was named for claim:", self.refused("classify", ident, "--as", "procedure", *without))
        self.say("classify", ident, "--as", "procedure", *with_all)

    def test_the_same_answer_twice_is_one_answer(self):
        ident = self.of("conflict")
        seen = [w for x in self.show(ident)["seen"] for w in ("--seen", x)]
        self.say("dismiss", ident, *seen)
        self.refused("dismiss", ident, *seen)
        self.assertEqual(len([x for x in self.show(ident)["history"] if x["person"]]), 1)

    def test_a_name_without_its_revision(self):
        ident = self.of("conflict")
        self.assertIn(f"{ident}@1", self.refused("dismiss", ident, "--seen", ident))
        self.refused("dismiss", ident, "--seen", f"{ident}@7")
        self.refused("dismiss", ident, "--seen", "comparison:unknown@1")

    def test_withdrawing_and_removing(self):
        ident = self.of("finding")
        old = self.show(ident)["seen"]
        self.say("decide", self.show(ident)["decision"], "--verdict", "supported", actor="kim")
        self.assertIn("changed since", self.refused("withdraw", ident, "--seen", old[0]))
        self.write("help/en/records.md", "# Records\n")
        self.cli("watch", self.config, code=None)
        self.assertIn("changed since", self.refused("remove", "occ:kept-en-records", "--seen", "occ:kept-en-records@1"))


class SuggestionTests(AssistCase):
    def test_a_suggestion_is_no_answer(self):
        self.permit()
        self.assist(fake=Fake(quoting("supported")))
        found = json.loads(self.cli("review", "search", self.config, "--kind", "undecided", "--json", code=None))["result"]["items"]
        self.assertEqual({(x["suggestions"], x["state"], x["disputed"]) for x in found}, {(1, "waiting", False)})
        shown = json.loads(self.cli("review", "show", self.config, found[0]["id"], "--json", code=None))["result"]
        self.assertEqual([(x["answer"], bool(x["provider"])) for x in shown["suggestions"]], [("supported", True)])
        self.assertEqual((shown["state"], shown["sure"], shown["decided"]), ("waiting", "open", None))


class MarkTests(unittest.TestCase):
    def test_values_and_words(self):
        for text, tag, told, wanted in (("Return it within 30 days, or 30 books.", "en", ["at most 30 days"], ["30 days"]), ("أعده خلال 30 يومًا.", "ar", ["at most 30 days"], ["30 يومًا"]), ("Only staff can do it.", "en", ["only"], ["Only"]),
                                        ("The lonely one.", "en", ["only"], []), ("Within 130 days.", "en", ["30 days"], []), ("It costs 30 EUR.", "en", [""], []), ("Nothing here.", "en", ["at most 30 days"], []), ("Whole text", "en", ["Whole text"], [])):
            with self.subTest(text):
                pieces = marking.pieces(text, marking.spans(text, tag, told))
                self.assertEqual([p["text"] for p in pieces if p["marked"]], wanted)
                self.assertEqual("".join(p["text"] for p in pieces), text)

    def test_words_that_only_one_side_has(self):
        marks = lambda one, other: [[p["text"] for p in marking.pieces(t, m) if p["marked"]] for t, m in zip((one, other), marking.apart(one, other))]  # noqa: E731
        self.assertEqual(marks("Staff may open the door.", "Staff must open the door."), [["may"], ["must"]])
        self.assertEqual(marks("Staff may open the door.", "Books are returned at night."), [[], []])
        self.assertEqual(marks("", "Books"), [[], []])


class NamedTests(DeskCase):
    """The evidence is what a person named, also if the document changed since and other words have its lines or its name now."""

    SAID = "Letters wait for 14 days."

    def setUp(self):
        super().setUp()
        self.place = next(x["occurrence"] for x in self.result("statements", self.config, "--limit", "50")["statements"] if x["text"] == EN)
        self.word = lambda *texts: docx("".join(par(run(x)) for x in texts))
        self.summer = ("Summer", self.SAID, "The desk is open.", "Winter", self.SAID)

    def read(self, name: str, content: str | bytes) -> None:
        self.write(f"product/{name}", content)
        self.cli("snapshot", self.config, code=None)

    def link(self, name: str, *words: str) -> None:
        self.say("link", self.place, "--source", "product", "--path", name, *words)

    def named(self) -> list[tuple[str, str]]:
        """Before and after the next check, which has to come to the same."""
        found = []
        for _ in range(2):
            found.append([(x["side"]["text"], x["side"]["at"].rpartition("/")[2]) if x["side"]["text"] else (x["side"]["read"], "") for x in self.show(self.place)["links"]])
            self.cli("audit", self.config, code=None)
        self.assertEqual(found[0], found[1])
        return found[0]

    def test_a_document_that_changed_before_the_next_check(self):
        self.read("rules.docx", self.word(*self.summer))
        self.link("rules.docx", "--quote", self.SAID, "--at", "word/document.xml /body/p[2]")
        self.read("rules.docx", self.word("News", *self.summer))
        self.assertEqual(self.named(), [(self.SAID, "p[3]")])
        shown = self.show(self.place)
        self.assertEqual([x["place"] for x in shown["links"]], ["product/rules.docx word/document.xml /body/p[3]"])  # Its name of today, or a reader opens another place.
        self.assertIn("/body/p[3]", shown["outlook"][0]["reason"])
        self.say("unlink", self.place)
        self.read("list.md", "# List\n\nKeep 48 hours.\n\nPay 10 hours.\n")
        self.link("list.md", "--lines", "5-5")
        self.read("list.md", "# List\n\nNew.\n\nKeep 48 hours.\n\nPay 10 hours.\n")
        self.assertEqual(self.named(), [("Pay 10 hours.", ":7")])
        self.assertEqual([x["place"] for x in self.show(self.place)["links"]], ["product/list.md:7"])

    def test_two_sections_that_changed_places(self):
        """Both hold the same words. A person has to look then, and no rule guesses."""
        for checked in (False, True):
            with self.subTest(checked=checked):
                self.read("rules.docx", self.word(*self.summer))
                self.link("rules.docx", "--quote", self.SAID, "--at", "word/document.xml /body/p[2]")
                if checked:
                    self.assertEqual(self.named(), [(self.SAID, "p[2]")])
                self.read("rules.docx", self.word("Winter", self.SAID, "Now", "Summer", self.SAID.replace("14", "30")))
                self.assertEqual(self.named(), [("missing", "")])
                self.read("rules.docx", self.word("News", *self.summer))
                self.assertEqual(self.named(), [(self.SAID, "p[3]")])
                self.say("unlink", self.place)

    def test_a_long_name_of_a_file_does_not_cut_the_place(self):
        words = "سياسة الإلغاء والاسترداد "
        name = f"{(words * 4).strip()}/{words * 3}rules.docx"  # In a folder, because Linux allows 255 bytes for one name, and an Arabic letter takes two.
        self.read(name, self.word(*self.summer))
        self.link(name, "--quote", self.SAID, "--at", "word/document.xml /body/p[2]")
        self.read(name, self.word("Only this."))
        shown = self.show(self.place)
        self.assertEqual([x["place"] for x in shown["links"]], [f"product/{name} word/document.xml /body/p[2]"])
        self.assertEqual([x["place"] for x in shown["history"] if x["about"] == "binding"], [f"product/{name} word/document.xml /body/p[2]"])

    def test_the_same_name_for_another_place(self):
        """The evidence that was named first went on with its words. Whoever names the place now means what stands there now."""
        self.read("rules.docx", self.word(*self.summer))
        self.read("list.md", "# List\n\nKeep 48 hours.\n\nPay 10 hours.\n")
        both = (("rules.docx", "--quote", self.SAID, "--at", "word/document.xml /body/p[2]"), ("list.md", "--lines", "3-3"))
        for words in both:
            self.link(*words)
        first = self.show(self.place)["links"]
        self.assertEqual(self.named(), [("Keep 48 hours.", ":3"), (self.SAID, "p[2]")][::1 if first[0]["place"].startswith("product/list") else -1])
        for words in both:
            self.link(*words)  # Twice the same is one.
        self.assertEqual([x["selector"] for x in self.show(self.place)["links"]], [x["selector"] for x in first])
        self.read("rules.docx", self.word("Spring", self.SAID, *self.summer))
        self.read("list.md", "# List\n\nNew 9 hours.\n\nKeep 48 hours.\n\nPay 10 hours.\n")
        for words in both:
            self.link(*words)
        self.assertEqual(sorted(self.named()), sorted([(self.SAID, "p[2]"), (self.SAID, "p[4]"), ("New 9 hours.", ":3"), ("Keep 48 hours.", ":5")]))

    def test_a_file_with_evidence_names_another_place(self):
        self.write("product/list.md", f"# List\n\n{self.SAID}\n\nMore.\n\n{self.SAID}\n")
        for line in (3, 7):
            self.write("more.toml", f'schema = 1\n[[selectors]]\nid = "wait"\nsource = "product"\npath = "list.md"\nquote = "{self.SAID}"\nat = "line {line}"\n[[claims]]\nid = "wait"\ntext = "{NOTED}"\nquestion = "behavior"\nevidence = ["wait"]\n\n[[claims.occurrences]]\nid = "wait-en"\nsource = "help"\npath = "en/records.md"\n')
            self.cli("snapshot", self.config, code=None)
            self.cli("claims", self.config, self.base / "more.toml", code=None)
            self.cli("audit", self.config, code=None)
            self.place = "occ:wait-en"
            self.assertIn((self.SAID, f":{line}"), self.named())


if __name__ == "__main__":
    unittest.main()
