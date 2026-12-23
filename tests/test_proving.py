"""How a place is judged after a correction: what counts as a change, who may answer for it, and what the control has to find."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import proving
from kazproof.app.following import evaluated
from kazproof.compare.published import Point
from kazproof.evidence import assess
from kazproof.evidence.points import key
from kazproof.project import load_project
from kazproof.storage.store import Store
from support.causes import DAYS, LIMIT, REST, claim_toml, selector_toml
from support.project import ProjectCase, rule_toml, source_toml
from test_comparing import ComparingCase
from test_earlier import EarlierCase
from test_import import ident
from test_linking import LinkingCase
from test_release import SCENARIOS, ReleaseCase
from test_verifying import NEW, Steps, VerifyCase

PAIRS = '\n[[translations]]\nid = "help"\nsource = "docs"\npages = [{from = "{lang}/{page}.md", to = "{lang}/{page}.md"}]\n'
LOCALES = '[sources.locales]\nen = ["en/**"]\nar = ["ar/**"]'


class PairCase(Steps, ProjectCase):
    """An English page about two settings, and its Arabic version. Only the words of the English one are recorded."""

    def setUp(self):
        super().setUp()
        self.describe()
        self.cli("init", self.config)

    def describe(self, pairs: str = PAIRS, more: str = "", *others: str) -> None:
        self.configure(source_toml("docs", extra=f"{more}\n{LOCALES}"), source_toml("product", role="behavior"), *others, rules=pairs)

    def english(self, days: int, rows: int = 400, more: str = "") -> None:
        self.write("docs/en/keep.md", f"# Storage\n\nRecords are kept for {days} days.\n\nAn export has at most {rows} rows.\n{more}")
        said = [claim_toml("days", f"Records are kept for {days} days.", "days", [("docs", "en/keep.md")], value=days), claim_toml("rows", f"An export has at most {rows} rows.", "rows", [("docs", "en/keep.md")], value=rows, unit=None)]
        self.write("claims.toml", REST + selector_toml("days", "retention.days") + selector_toml("rows", "export.rows") + "".join(said))

    def arabic(self, days: object, rows: int = 400, more: str = "") -> None:
        self.write("docs/ar/keep.md", f"# التخزين\n\nتُحفظ السجلات لمدة {days} يومًا.\n\nيحتوي التصدير على {rows} صف كحد أقصى.\n{more}")

    def product(self, days: int = 14, rows: int = 400) -> None:
        self.write("product/settings.toml", f"[retention]\ndays = {days}\n[export]\nrows = {rows}\n")

    def look(self) -> None:
        self.cli("snapshot", self.config, code=None)
        self.cli("claims", self.config, self.base / "claims.toml", code=None)
        self.cli("watch", self.config, code=None)

    def cause(self, about: str) -> str:
        """Confirm the proposal whose title has these words."""
        rows = self.result("group", "list", self.config)["proposals"]
        (row,) = [p for p in rows if p["title"] == about] or [p for p in rows if about in p["title"]]
        self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        return row["id"]

    def decide(self, fix: dict, verdict: str, actor: str) -> None:
        (place,) = {p["occurrence"] for p in fix["places"]}
        self.cli("review", "decide", self.config, place, "--question", "translation", "--verdict", verdict, "--reason", "Read both pages", "--actor", actor, code=None)


class VersionTests(PairCase):
    """The Arabic version says 30 days and 500 rows. The English page and the product say 14 and 400."""

    def setUp(self):
        super().setUp()
        self.product()
        self.english(14)
        self.arabic(30, 500)
        self.look()
        self.days = self.cause("says 14 days")

    def test_one_of_two_differences_is_corrected(self):
        self.arabic(14, 500)
        self.cli("watch", self.config, code=None)  # The answer of this run is still wrong, but no longer about the days.
        fix = self.fix("applied", self.days)
        self.assertEqual([(p["state"], p["note"]) for p in fix["places"]], [("right", "The page has other differences, but no longer this one.")])
        self.assertEqual(self.fix("verify", self.days)["status"], "verified")
        self.assertEqual(self.record_of(self.cause("says 400 rows")).status, "confirmed", "the other one is open as before")

    def test_a_person_sees_that_the_new_words_are_wrong(self):
        self.arabic(14)
        fix = self.fix("applied", self.days)
        self.assertEqual(fix["states"], {"right": 1})
        self.decide(fix, "contradicted", "kim")
        self.assertEqual(self.fix("verify", self.days, code=1)["states"], {"wrong": 1}, "no rule can say what a person saw")

    def test_another_wrong_number_is_no_correction(self):
        """This is a new difference with a new key. It stands in the same passage."""
        for days, told in ((20, "says 14 days, the Arabic version says 20 days"), ("كافية من ال", "which the Arabic version leaves out")):
            with self.subTest(days):
                self.arabic(days, 500)
                fix = self.fix("applied", self.days, code=1)
                place = next(p for p in fix["places"] if p["state"] == "wrong")
                self.assertIn(told, place["note"])
                self.assertNotIn("500", place["note"], "the limit is another matter")
        self.assertEqual(self.fix("verify", self.days, code=1)["status"], "failed")

    def test_words_that_no_rule_can_read(self):
        """The number is right now, but the new sentence no longer says that this is a duty, or says so in words that no rule knows."""
        self.english(14, more="\nTo add a policy, your organization must verify 3 domains.\n")
        self.arabic(14, more="\nلإضافة سياسة، يجب على مؤسستك التحقق من 5 نطاقات.\n")
        self.look()
        self.days = self.cause("verify 3 domains")
        self.arabic(14, more="\nلإضافة سياسة، تتحقق مؤسستك من 3 نطاقات.\n")
        fix = self.fix("applied", self.days, code=None)
        self.assertEqual(fix["states"], {"review": 1})
        self.fix("verify", self.days, code=3)
        self.decide(fix, "supported", "LEE")
        self.assertEqual({p["note"] for p in self.fix("verify", self.days, code=3)["places"]}, {"LEE made the correction and also decided that it is right."})
        self.decide(fix, "supported", "kim")
        self.assertEqual(self.fix("verify", self.days)["status"], "verified")

    def test_an_answer_without_a_correction(self):
        """Somebody decides that the pages agree. Then the finding was wrong, and nothing was corrected."""
        with self.record() as store:
            fix = {"places": [{"occurrence": store.get(store.get(f).decisions[0]).occurrence.partition("@")[0]} for f in store.get(self.days).members]}
        self.decide(fix, "supported", "kim")
        self.assertIn("use kazproof review withdraw", self.refuses("applied", self.days))

    def record(self) -> Store:
        return Store.open(load_project(self.config).state, readonly=True)

    def test_a_page_that_is_no_longer_compared(self):
        """Without the comparison, nobody sees the difference. The page has it as before."""
        for pairs, more, state in (("", "", "inspect"), (PAIRS, 'exclude = ["en/**"]', "unread"), (PAIRS, 'exclude = ["ar/**"]', "unread")):
            with self.subTest(state, left_out=more):
                self.describe(pairs, more)
                fix = self.fix("applied", self.days, code=None)
                self.assertEqual(fix["states"], {state: 1})
                self.fix("verify", self.days, code=3)
                self.assertEqual(self.record_of(self.days).status, "confirmed")
        self.assertEqual(self.fix("verify", self.days, "--inspected", fix["places"][0]["occurrence"], code=None)["status"], "verified")

    def test_a_page_that_was_deleted_with_its_original(self):
        for tag in ("en", "ar"):
            (self.base / f"docs/{tag}/keep.md").unlink()
        self.write("claims.toml", REST)
        self.look()
        self.assertEqual(self.fix("applied", self.days, code=None)["states"], {"gone": 1})


    def test_only_the_version_was_deleted(self):
        """The wrong sentence is gone. That the page is missing now is another finding, and it stays."""
        (self.base / "docs/ar/keep.md").unlink()
        self.assertEqual(self.fix("applied", self.days, code=None)["states"], {"gone": 1})
        self.assertEqual(self.fix("verify", self.days, code=None)["status"], "verified")
        self.cli("audit", self.config, code=1)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertEqual([f.title.partition(".")[0] for f in store.heads("finding") if f.status == "open"], ["There is no Arabic version of en/keep"])
            self.assertEqual({o.state for o in store.heads("occurrence")}, {"current"})


class LabelTests(PairCase):
    """The Arabic page names a button in another way than the program. Its texts are in a source of their own."""

    MORE = PAIRS.rstrip("\n") + '\nlabels = [{source = "texts", path = "{lang}.json"}]\n'

    def setUp(self):
        super().setUp()
        self.describe(self.MORE, "", source_toml("texts"))
        self.texts("حفظ")
        self.product()
        self.english(14, more="\nClick **Save**.\n")
        self.arabic(14, 500, more="\nانقر على **خزّن**.\n")
        self.look()
        self.save = self.cause("Save")

    def texts(self, save: str) -> None:
        self.write("texts/en.json", '{"save": "Save"}')
        self.write("texts/ar.json", f'{{"save": "{save}"}}')

    def test_the_program_follows_the_page(self):
        """The former state has the former name of the button, although no record names that source."""
        self.texts("خزّن")
        self.fix("applied", self.save, code=None)
        fix = self.fix("verify", self.save)
        self.assertEqual((fix["status"], fix["states"], {p["control"] for p in fix["places"]}), ("verified", {"right": 1}, {"contradicted"}))

    def test_the_project_no_longer_names_the_labels(self):
        """The check still finds that the former state is wrong, but for another reason."""
        self.describe(PAIRS, "", source_toml("texts"))
        self.fix("applied", self.save, code=None)
        fix = self.fix("verify", self.save, code=3)
        self.assertEqual([(p["state"], p["note"]) for p in fix["places"]], [("untested", "The check no longer finds this difference in the former state.")])


class FollowerTests(PairCase):
    def following(self, fix: dict) -> list[str]:
        return [self.record_of(f).title for f in fix["followers"]]

    def test_the_version_has_to_follow(self):
        """It was right until somebody corrected the English page."""
        self.product()
        self.english(30)
        self.arabic(30)
        self.look()
        cause = self.cause(DAYS)
        self.english(14, rows=500)  # The second change has nothing to do with this cause.
        self.look()
        fix = self.fix("applied", cause, code=None)
        self.assertEqual((fix["states"], len(fix["followers"])), ({"right": 1, "waits": 1}, 1))
        self.assertIn("14 days", self.following(fix)[0])
        self.english(14)
        self.arabic(14)
        self.look()
        self.fix("applied", cause, code=None)
        self.assertEqual(self.fix("verify", cause)["states"], {"right": 2})

    def test_the_version_differs_again(self):
        """The Arabic page was wrong before, then the English one was changed in the wrong direction, and now it is as it was."""
        self.product()
        self.english(14)
        self.arabic(30)
        self.look()
        self.english(30)
        self.look()
        cause = self.cause(DAYS)
        self.english(14)
        self.look()
        self.assertEqual(len(self.fix("applied", cause, code=None)["followers"]), 1)

    def test_an_old_difference_is_not_a_part_of_it(self):
        """The version has another number from the start. The product is corrected, and no page has to follow that."""
        self.product()
        self.english(30)
        self.arabic(60)
        self.look()
        cause = self.cause(DAYS)
        self.product(30)
        self.assertEqual(self.fix("applied", cause)["followers"], [])
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_a_version_in_another_cause(self):
        """Somebody works on the translation separately. It has its own owner and its own correction."""
        self.product()
        self.english(30)
        self.arabic(30)
        self.look()
        cause = self.cause(DAYS)
        self.english(14)
        self.look()
        other = self.cause("a version did not follow")
        fix = self.fix("applied", cause)
        self.assertEqual((fix["followers"], fix["unpublished"]), ([], []))
        self.assertEqual(self.fix("verify", cause)["status"], "verified")
        self.assertEqual(self.record_of(other).status, "confirmed")


class JudgedTests(VerifyCase):
    """What counts as a change of a statement."""

    def test_the_record_alone_corrects_nothing(self):
        """The value in the claims file is changed. The page still says 30 days."""
        self.evaluate()
        cause = self.confirm()
        self.write("claims.toml", REST + "".join([*self.selectors, claim_toml("days-30", DAYS, "days", [("help", n) for n in self.names], value=14), *self.claims]))
        self.cli("claims", self.config, self.base / "claims.toml", code=None)
        self.assertIn("no place of", self.refuses("applied", cause))

    def test_other_words_beside_the_sentence_correct_nothing(self):
        self.evaluate()
        cause = self.confirm()
        for name in self.names:
            self.write(f"help/{name}", f"# {name}\n\nAn introduction.\n\n{DAYS}\n")
        self.assertIn("no place of", self.refuses("applied", cause))

    def test_a_heading_can_correct_a_sentence(self):
        """The sentence is right for the trial plan. Now the page says that it means this plan."""
        self.SETTINGS = self.SETTINGS.replace("trial = 14", "trial = 30")
        self.write("product/settings.toml", self.SETTINGS)
        self.evaluate()
        cause = self.confirm()
        for name in self.names:
            self.write(f"help/{name}", f"# {name}\n\n## Trial plan\n\n{DAYS}\n")
        self.write("claims.toml", REST + "".join([*self.selectors, claim_toml("days-trial", DAYS, "trial", [("help", n) for n in self.names], 'scope = { plan = "trial" }\n'), *self.claims]))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml", "--actor", "kim")
        self.assertEqual(self.fix("applied", cause)["states"], {"right": 3})
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_other_evidence_corrects_nothing(self):
        """The record leaves out the setting that contradicts the page, and names one that agrees with it."""
        self.write("product/settings.toml", self.SETTINGS + "[archive]\ndays = 30\n")
        self.evaluate()
        cause = self.confirm()
        self.write("claims.toml", REST + "".join([*self.selectors, selector_toml("archive", "archive.days"), claim_toml("days-30", DAYS, "archive", [("help", n) for n in self.names]), *self.claims]))
        self.cli("claims", self.config, self.base / "claims.toml", "--actor", "kim")
        self.assertIn("no place of", self.refuses("applied", cause))

    def test_an_answer_corrects_nothing(self):
        self.evaluate()
        cause = self.confirm()
        for item in self.occurrences(cause):
            self.cli("review", "decide", self.config, item, "--question", "behavior", "--verdict", "supported", "--reason", "It means the archive", "--actor", "ann")
        self.assertIn("use kazproof review withdraw", self.refuses("applied", cause))

    def occurrences(self, cause: str) -> list[str]:
        with self.store() as store:
            return [store.get(store.get(f).decisions[0]).occurrence.partition("@")[0] for f in store.get(cause).members]

    def test_the_former_sentence_beside_the_new_one(self):
        self.evaluate()
        cause = self.confirm()
        self.corrected("page-00.md", "page-01.md")
        self.write("help/page-02.md", f"# page-02.md\n\n{DAYS}\n\n{NEW}\n")
        self.said["page-02.md"] = 14
        self.record()
        self.assertEqual({p["note"] for p in self.fix("applied", cause)["places"] if p["state"] == "waits"}, {"The page still has the same sentence."})

    def test_one_of_two_equal_sentences(self):
        """The other one stands under another heading and is right there."""
        self.write("product/settings.toml", self.SETTINGS.replace("trial = 14", "trial = 30"))
        self.write("help/page-02.md", f"# page-02.md\n\n{DAYS}\n\n## Trial plan\n\n{DAYS}\n")
        def at(ident: str, line: int) -> str:
            return f'\n[[claims.occurrences]]\nid = "{ident}"\nsource = "help"\npath = "page-02.md"\nline = {line}\n'
        del self.said["page-02.md"]
        self.claims.append(claim_toml("again", DAYS, "trial", [], 'scope = { plan = "trial" }\n') + at("again", 7))
        self.write("claims.toml", REST + "".join([*self.selectors, claim_toml("days-30", DAYS, "days", [("help", n) for n in self.names[:2]]) + at("days-page-02", 3), *self.claims]))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.cli("audit", self.config, code=1)
        cause = self.confirm()
        self.corrected("page-00.md", "page-01.md")
        self.said["page-02.md"] = 14
        self.write("help/page-02.md", f"# page-02.md\n\n{NEW}\n\n## Trial plan\n\n{DAYS}\n")
        self.record()
        self.assertEqual(self.fix("applied", cause)["states"], {"right": 3})
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_a_copy_that_was_always_there(self):
        """Nobody recorded the sentence of the old page. That it is edited elsewhere now moves nothing."""
        self.write("help/old.md", f"# Old\n\n{DAYS}\n")
        self.evaluate()
        cause = self.confirm()
        self.corrected("page-00.md", "page-01.md")
        (self.base / "help/page-02.md").unlink()
        del self.said["page-02.md"]
        self.write("help/old.md", f"# Old\n\n{DAYS}\n\nOne more sentence.\n")
        self.record()
        self.assertEqual(self.fix("applied", cause)["states"], {"right": 2, "gone": 1})

    def test_a_change_of_the_product_that_is_not_the_correction(self):
        """The guide is wrong. That the product has another wrong number now does not mean that somebody failed to correct the guide."""
        self.evaluate()
        cause = self.confirm()
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 15"))
        self.assertIn("no place of", self.refuses("applied", cause))

    def test_a_product_that_is_corrected_in_a_wrong_way(self):
        self.evaluate()
        for found in self.finding_ids(DAYS):
            self.cli("review", "triage", self.config, found, "--owner", "product", "--reason", "We promised it", "--actor", "kim")
        cause = self.confirm()
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 20"))
        self.assertEqual(self.fix("applied", cause, code=1)["states"], {"wrong": 3})

    def finding_ids(self, title: str) -> list[str]:
        with self.store() as store:
            return [f.id for f in store.heads("finding") if f.title == title]

    def test_new_words_without_evidence(self):
        """The new sentence names no number, so nobody can compare it. A person has to read it."""
        self.evaluate()
        cause = self.confirm()
        for name in self.names:
            self.write(f"help/{name}", f"# {name}\n\nRecords are kept for a while.\n")
        places = "".join(f'\n[[claims.occurrences]]\nid = "days-{n.partition(".")[0]}"\nsource = "help"\npath = "{n}"\n' for n in self.names)
        self.write("claims.toml", REST + "".join([*self.selectors, '\n[[claims]]\nid = "while"\ntext = "Records are kept for a while."\n', places, *self.claims]))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml", code=None)
        fix = self.fix("applied", cause, code=None)
        self.assertEqual(fix["states"], {"inspect": 3})
        self.fix("verify", cause, code=3)
        self.assertEqual(self.fix("verify", cause, *(x for p in fix["places"] for x in ("--inspected", p["occurrence"])))["status"], "verified")

    def test_the_record_names_no_evidence_any_more(self):
        """The statement keeps its name, and its new words name no number."""
        self.evaluate()
        cause = self.confirm()
        for name in self.names:
            self.write(f"help/{name}", f"# {name}\n\nRecords are kept for a while.\n")
        places = "".join(f'\n[[claims.occurrences]]\nid = "days-{n.partition(".")[0]}"\nsource = "help"\npath = "{n}"\n' for n in self.names)
        self.write("claims.toml", REST + "".join([*self.selectors, '\n[[claims]]\nid = "days-30"\ntext = "Records are kept for a while."\n', places, *self.claims]))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml", code=None)
        fix = self.fix("applied", cause, code=None)
        self.assertEqual({(p["state"], p["note"]) for p in fix["places"]}, {("inspect", "The statement no longer says anything about the evidence it was linked to.")})
        self.assertEqual(self.fix("verify", cause, *(x for p in fix["places"] for x in ("--inspected", p["occurrence"])))["status"], "verified")

    def test_a_condition_that_nobody_checked(self):
        """The number is right now. The new sentence also names an exception, and no evidence says anything about it."""
        self.evaluate()
        cause = self.confirm()
        text = "Records are kept for 14 days, except for records under a legal hold."
        for name in self.names:
            self.write(f"help/{name}", f"# {name}\n\n{text}\n")
        self.write("claims.toml", REST + "".join([*self.selectors, claim_toml("days-14", text, "days", [("help", n) for n in self.names], 'exceptions = ["records under a legal hold"]\n', value=14), *self.claims]))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml", code=None)
        fix = self.fix("applied", cause, code=None)
        self.assertEqual({(p["state"], p["verdict"]) for p in fix["places"]}, {("review", "partial")})
        self.assertEqual(self.fix("verify", cause, code=3)["states"], {"review": 3})

    def test_evidence_that_nobody_finds(self):
        """The page is corrected, but the setting is gone. Nothing contradicts the page now, and nothing supports it."""
        self.evaluate()
        cause = self.confirm()
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14\n", ""))
        self.corrected()
        self.assertEqual(self.fix("applied", cause, code=None)["states"], {"review": 3})
        self.assertEqual(self.fix("verify", cause, code=3)["states"], {"review": 3})


class EvidenceTests(VerifyCase):
    """Who chose the evidence, and whether the check of today finds the former mistake."""

    def recorded(self, text: str, evidence: str, value: int, actor: str, *selectors: str, name: str = "", code: int | None = 0) -> None:
        said = claim_toml(name or f"days-{value}", text, evidence, [("help", n) for n in self.names], value=value)
        self.write("claims.toml", REST + "".join([*self.selectors, *selectors, said.replace(f'["{evidence}"]', "[" + ", ".join(f'"{e}"' for e in evidence.split()) + "]"), *self.claims]))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml", "--actor", actor, code=code)

    def started(self, text: str = DAYS) -> str:
        self.cli("audit", self.config, code=1)
        return self.confirm(text)

    def left_out(self, who: str, state: str) -> None:
        """Two settings contradict the page. The new record names only the one that agrees with the new words."""
        self.write("product/settings.toml", self.SETTINGS + "[archive]\ndays = 15\n")
        archive = selector_toml("archive", "archive.days")
        self.recorded(DAYS, "days archive", 30, "kim", archive)
        cause = self.started()
        self.correct(*self.names, days=15)
        self.recorded("Records are kept for 15 days.", "archive", 15, who, archive)
        self.assertEqual(self.fix("applied", cause, code=None)["states"], {state: 3})

    def test_the_editor_leaves_evidence_out(self):
        self.left_out("lee", "own")

    def test_somebody_else_leaves_evidence_out(self):
        self.left_out("kim", "right")

    def test_evidence_that_was_chosen_before(self):
        """The same statement stood on another page long before. That lee chose its evidence then says nothing about this correction."""
        self.write("product/settings.toml", self.SETTINGS + "[archive]\ndays = 14\n")
        self.names.append("page-03.md")
        archive, right = selector_toml("archive", "archive.days"), claim_toml("days-14", NEW, "archive", [("help", "page-03.md")], value=14)
        self.correct("page-03.md")
        self.write("claims.toml", REST + "".join([*self.selectors, archive, right, *self.claims]))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml", "--actor", "lee")
        wrong = claim_toml("days-30", DAYS, "days", [("help", n) for n in self.names[:3]])
        self.write("claims.toml", REST + "".join([*self.selectors, archive, right, wrong, *self.claims]))
        self.cli("claims", self.config, self.base / "claims.toml", "--actor", "kim")
        cause = self.started()
        self.correct(*self.names)
        self.recorded(NEW, "archive", 14, "kim", archive)
        self.fix("applied", cause)
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_the_setting_has_a_new_name(self):
        """The statement keeps its ID and gets other evidence. The former state can only be judged with the former link."""
        self.recorded(DAYS, "days", 30, "kim", name="days", code=None)
        cause = self.started()
        self.write("product/settings.toml", "[storage]\ndays = 14\n" + self.SETTINGS.replace("days = 14\n", ""))
        self.correct(*self.names)
        self.selectors[0] = selector_toml("days", "retention.days") + selector_toml("storage", "storage.days")
        self.recorded(NEW, "storage", 14, "kim", name="days")
        self.fix("applied", cause)
        fix = self.fix("verify", cause)
        self.assertEqual((fix["status"], {p["control"] for p in fix["places"]}), ("verified", {"contradicted"}))

    def test_a_check_that_finds_nothing(self):
        """The rule is broken and calls everything right. That it once found the mistake does not help."""
        cause = self.approved()
        self.corrected()
        self.fix("applied", cause)
        with patch.object(assess, "weigh", lambda *args, real=assess.weigh, **more: replace(real(*args, **more), verdict="supported")):
            fix = self.fix("verify", cause, code=3)
        self.assertEqual((fix["states"], {p["note"] for p in fix["places"]}), ({"untested": 3}, {"The check calls the former state supported."}))
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_a_failed_correction_and_a_failed_check(self):
        """One page is wrong again, and the evidence of today does not find the former mistake."""
        self.write("product/settings.toml", self.SETTINGS + "[archive]\ndays = 30\n")
        cause = self.approved()
        self.selectors[0] = selector_toml("days", "archive.days")
        self.corrected("page-02.md", days=41)
        self.fix("applied", cause, code=1)
        fix = self.fix("verify", cause, code=1)
        self.assertEqual((fix["status"], [self.record_of(c).outcome for c in fix["checks"]]), ("failed", ["failed", "failed"]))

    def test_a_source_that_is_away(self):
        """What was captured before does not say how it is now. That holds for the guide and for the product."""
        cause = self.approved()
        self.corrected()
        self.fix("applied", cause)
        for name in ("help", "product"):
            with self.subTest(name):
                shutil.move(self.base / name, self.base / "away")
                fix = self.fix("verify", cause, code=3)
                self.assertEqual((fix["states"], {p["note"] for p in fix["places"]}), ({"unread": 3}, {f"{name} could not be read now."}))
                shutil.move(self.base / "away", self.base / name)
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_a_lost_source_does_not_hide_what_waits(self):
        """Two pages have the former words. That the product cannot be read now changes nothing about them."""
        cause = self.approved()
        self.corrected("page-00.md")
        shutil.move(self.base / "product", self.base / "away")
        self.assertEqual(self.at(self.fix("applied", cause, code=3)), {"help/page-00.md:3": "unread", "help/page-01.md:3": "waits", "help/page-02.md:3": "waits"})


class RuleLinkTests(Steps, LinkingCase):
    def test_a_link_that_a_rule_made(self):
        """The program has a new name. The rule finds its option there while lee records the correction, and lee chose nothing."""
        self.edit("help/export.md", "`--days` defaults to 30 days", "`--days` defaults to 60 days")
        self.cli("extract", self.config)
        self.watch()
        (row,) = [p for p in self.result("group", "list", self.config)["proposals"] if "--days" in p["title"]]
        self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        self.edit("help/export.md", "`--days` defaults to 60 days", "`--days` defaults to 30 days")
        (self.base / "product/cli.py").rename(self.base / "product/main.py")
        self.cli("snapshot", self.config)
        self.cli("extract", self.config, "--actor", "lee")
        self.assertEqual(self.fix("applied", row["id"], code=None)["states"], {"right": 1})
        self.assertEqual(self.fix("verify", row["id"], code=None)["status"], "verified")


class BesideTests(VerifyCase):
    def test_a_mistake_that_nobody_had_recorded(self):
        """The wrong limit was on the page before. Only its record is new."""
        self.write("help/page-00.md", f"# page-00.md\n\n{DAYS}\n\n{LIMIT}\n")
        cause = self.approved()
        self.correct(*self.names)
        self.write("help/page-00.md", f"# page-00.md\n\n{NEW}\n\n{LIMIT}\n")
        self.claims[0] = claim_toml("rows", LIMIT, "rows", [("help", "export.md"), ("help", "page-00.md")], value=500, unit=None)
        self.record()
        self.assertEqual(self.fix("applied", cause)["brought"], [])

    def test_a_mistake_that_was_added_in_between(self):
        """Somebody added the wrong limit after the audit. The correction of the days came later."""
        cause = self.approved()
        self.write("help/page-00.md", f"# page-00.md\n\n{DAYS}\n\n{LIMIT}\n")
        self.claims[0] = claim_toml("rows", LIMIT, "rows", [("help", "export.md"), ("help", "page-00.md")], value=500, unit=None)
        self.record()
        self.correct(*self.names)
        self.write("help/page-00.md", f"# page-00.md\n\n{NEW}\n\n{LIMIT}\n")
        self.record()
        self.assertEqual(self.fix("applied", cause)["brought"], [])

    def test_a_mistake_that_was_corrected_once(self):
        """The limit was wrong, then right. The correction of the days took an old copy of the page."""
        self.write("help/page-00.md", f"# page-00.md\n\n{DAYS}\n\n{LIMIT}\n")
        self.claims[0] = claim_toml("rows", LIMIT, "rows", [("help", "export.md"), ("help", "page-00.md")], value=500, unit=None)
        cause = self.approved()
        good = LIMIT.replace("500", "400")
        self.write("help/page-00.md", f"# page-00.md\n\n{DAYS}\n\n{good}\n")
        wrong, self.claims[0] = self.claims[0], claim_toml("rows", LIMIT, "rows", [("help", "export.md")], value=500, unit=None) + claim_toml("rows-400", good, "rows", [("help", "page-00.md")], value=400, unit=None)
        self.record()
        self.cli("watch", self.config, code=None)
        self.correct(*self.names)
        self.write("help/page-00.md", f"# page-00.md\n\n{NEW}\n\n{LIMIT}\n")
        self.claims[0] = wrong
        self.record()
        self.assertEqual([x["places"] for x in self.fix("applied", cause, code=1)["brought"]], [["help/page-00.md:5"]])

    def test_an_old_mistake_with_other_words(self):
        """The limit was wrong before and has another wrong number now. It has its own finding."""
        self.write("help/page-00.md", f"# page-00.md\n\n{DAYS}\n\n{LIMIT}\n")
        self.claims[0] = claim_toml("rows", LIMIT, "rows", [("help", "export.md"), ("help", "page-00.md")], value=500, unit=None)
        cause = self.approved()
        self.correct(*self.names)
        other = LIMIT.replace("500", "600")
        self.write("help/page-00.md", f"# page-00.md\n\n{NEW}\n\n{other}\n")
        self.claims[0] = claim_toml("rows", LIMIT, "rows", [("help", "export.md")], value=500, unit=None) + claim_toml("rows-600", other, "rows", [("help", "page-00.md")], value=600, unit=None)
        self.record()
        self.assertEqual(self.fix("applied", cause)["brought"], [])

    def page(self, *said: str, copy: bool = False) -> None:
        """What page-00.md states now. The copy under another heading is right there, and nobody recorded it."""
        rows = {DAYS: ("days", 30, "day"), NEW: ("days", 14, "day"), LIMIT: ("rows", 500, None), self.LONG: ("days", 30, "day"), self.LONG.replace("30", "14"): ("days", 14, "day")}
        self.write("help/page-00.md", "\n\n".join(["# page-00.md", *said, *(["## Trial plan", DAYS] if copy else [])]) + "\n")
        records = [claim_toml(f"{'long' if text.startswith('Deleted') else rows[text][0]}-{rows[text][1]}", text, rows[text][0], [], value=rows[text][1], unit=rows[text][2])
                   + f'\n[[claims.occurrences]]\nid = "page-{"long" if text.startswith("Deleted") else rows[text][0]}"\nsource = "help"\npath = "page-00.md"\nline = {2 * n + 3}\n' for n, text in enumerate(said)]
        self.write("claims.toml", REST + "".join([*self.selectors, *records]))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml", code=None)

    LONG = "Deleted records are kept for 30 days."

    def test_what_a_step_of_the_correction_brought(self):
        """In each case the wrong limit came to the page together with a correction, and it was not there before."""
        for name, *steps in (("the second sentence was corrected later", ((DAYS, self.LONG), {}), ((NEW, self.LONG, LIMIT), {}), ((NEW, self.LONG.replace("30", "14"), LIMIT), {})),
                             ("the same words stay right in another part", ((DAYS,), {"copy": True}), ((NEW, LIMIT), {"copy": True}))):
            with self.subTest(name):
                self.restart()
                self.page(*steps[0][0], **steps[0][1])
                self.cli("audit", self.config, code=1)
                (row,) = self.result("group", "list", self.config)["proposals"]
                self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
                for said, more in steps[1:]:
                    self.page(*said, **more)
                fix = self.fix("applied", row["id"], code=1)
                self.assertEqual((set(fix["states"]), [x["places"] for x in fix["brought"]]), ({"right"}, [[f"help/page-00.md:{2 * len(said) + 1}"]]))

    def test_somebody_adds_the_new_mistake_to_the_cause(self):
        """Then it is one of its places, and it is not told a second time."""
        self.page(DAYS)
        self.cli("audit", self.config, code=1)
        (row,) = self.result("group", "list", self.config)["proposals"]
        self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        self.page(NEW, LIMIT)
        self.cli("audit", self.config, code=1)
        with self.store() as store:
            (new,) = [f.id for f in store.heads("finding") if f.title == LIMIT]
        self.cli("group", "join", self.config, row["id"], new, "--reason", "The same edit", "--actor", "sam")
        fix = self.fix("applied", row["id"], code=None)
        self.assertEqual((self.at(fix), fix["brought"]), ({"help/page-00.md:3": "right", "help/page-00.md:5": "waits"}, []))

    def restart(self) -> None:
        """The same project without its state."""
        state = load_project(self.config).state
        if state.exists():
            shutil.rmtree(state)
        self.cli("init", self.config)

    def test_its_own_mistake_is_no_new_one(self):
        cause = self.approved()
        first = self.members(cause)[0].id
        self.cli("review", "triage", self.config, first, "--status", "accepted", "--until", "2028-01-01T00:00:00Z", "--reason", "Old page", "--actor", "kim")
        self.cli("review", "triage", self.config, first, "--status", "triaged", "--reason", "It is not", "--actor", "kim")
        self.corrected(days=41)
        fix = self.fix("applied", cause, code=1)
        self.assertEqual((fix["states"], fix["brought"]), ({"wrong": 3}, []))

    def test_a_higher_severity_hides_nothing(self):
        self.evaluate()
        cause = self.confirm()
        self.cli("review", "triage", self.config, self.members(cause)[0].id, "--severity", "High", "--reason", "It is important", "--actor", "lee")
        self.corrected()
        self.fix("applied", cause)
        self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def test_somebody_deletes_a_page_that_waited(self):
        """Its words did not change, so only the missing place tells that somebody did something."""
        self.evaluate()
        cause = self.confirm()
        self.corrected("page-00.md", "page-01.md")
        self.fix("applied", cause)
        (self.base / "help/page-02.md").unlink()
        del self.said["page-02.md"]
        self.record()
        self.assertIn("changed after the correction was recorded", self.refuses("verify", cause))
        self.assertEqual(self.fix("applied", cause, actor="bob")["editors"], ["bob", "lee"])

    def test_the_time_of_the_last_evaluation_counts(self):
        self.evaluate("--as-of", "2027-09-01T00:00:00Z")
        cause = self.confirm()
        self.corrected()
        self.fix("applied", cause)
        self.fix("verify", cause)
        with self.store() as store:
            self.assertEqual(evaluated(store)["moment"], "2027-09-01T00:00:00Z")

    def test_a_cause_that_nobody_confirmed(self):
        """No command leaves such a cause. Another version of the program could."""
        self.evaluate()
        cause = self.confirm()
        with Store.open(load_project(self.config).state) as store, store.change("test", actor="test") as change:
            change.save(replace(store.get(cause), status="candidate"))
        self.corrected()
        self.assertIn("is candidate, confirm it first", self.refuses("applied", cause))

    def test_a_file_that_is_left_out_ends_no_finding(self):
        self.evaluate()
        cause = self.confirm()
        self.configure(source_toml("help", extra='exclude = ["page-02.md"]'), source_toml("product", role="behavior"))
        del self.said["page-02.md"]
        self.record()
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.statuses(cause), {"triaged"}, "nobody knows what that page says")


def point(text: str = "one", *, view: str = "", cause: str = "", open: bool = False, kind: str = "text", shown: str = "two") -> Point:
    return Point(kind, "Low", text, f"{shown} is there.", shown=shown, view=view, cause=cause, open=open)


class PairRuleTests(unittest.TestCase):
    """Every rule about two compared pages by itself. The finding is about `OLD`."""

    OLD, SAME, OTHER = point(), point(shown="three"), point("other")
    WRITTEN, READ = "file:source:docs a.md", "file:source:site a.html"

    def answered(self, points: list[Point], verdict: str = "contradicted", *, before: tuple[Point, ...] = (), keys: bool = True, method: str = "structured", actor: str = "kazproof", changed: str = READ, kind: str = "") -> tuple[str, str]:
        """The answer about a page after the content of `changed` became another one."""
        spot = SimpleNamespace(old=SimpleNamespace(evidence=["old"], occurrence="occ:1@1"), keys=(key(self.OLD)[:16],) if keys else (), was=SimpleNamespace(extra={"difference": kind}), occurrence="occ:1")
        item = SimpleNamespace(decision=SimpleNamespace(method=method, reason="Reason.", actor=actor, verdict=verdict), state="new", records=["new"], ruling=None)
        files = {"selector:1": {self.WRITTEN: "x", self.READ: "x"}}
        now = {"selector:1": {**files["selector:1"], **({changed: "y"} if changed else {})}}
        points_of = {"old": (self.OLD, *before), "new": points}
        store = SimpleNamespace(get=lambda ref: SimpleNamespace(source="source:docs", path="a.md") if ref == "occ:1" else ref)
        with patch.multiple(proving, _pages=lambda *_: set(), _readers=lambda *_: ("source:site", "a.html"), _shown=lambda store, spot, item=None: files if item is None else now,
                            _points=lambda records: {key(p)[:16]: p for p in points_of[next(iter(records))]}):
            state, note, told = proving._compared(store, SimpleNamespace(now=lambda _: None), spot, item, {"lee"})
        self.assertEqual(told, verdict)
        return state, note

    def test_what_is_there_now(self):
        gone, reason = "The page has other differences, but no longer this one.", "Reason."
        doubt = replace(self.OLD, open=True)
        for told, expected, points, more in (
                ("nothing is wrong", ("right", reason), [], {"verdict": "supported"}),
                ("the same difference", ("wrong", "two is there"), [self.OLD], {}),
                ("another difference in the same words", ("wrong", "three is there"), [self.SAME], {}),
                ("this one was there before, and another finding is about it", ("right", gone), [self.SAME], {"before": (self.SAME,)}),
                ("other words", ("right", gone), [self.OTHER], {}),
                ("both", ("wrong", "two is there"), [self.OLD, self.OTHER], {}),
                ("nobody can tell whether the same words are right", ("review", "two is there"), [doubt], {}),
                ("a new doubt about the same words", ("review", "three is there"), [replace(self.SAME, open=True)], {}),
                ("the same, and other words are wrong for sure", ("review", "two is there"), [doubt, self.OTHER], {}),
                ("too many differences to list them all", ("review", reason), [self.OTHER, point("", kind="more", open=True)], {}),
                ("nothing can be compared", ("review", reason), [], {"verdict": "insufficient"}),
                ("a person cannot tell", ("review", reason), [], {"verdict": "insufficient", "method": "review", "actor": "ann"}),
                ("a finding about the whole page", ("wrong", reason), [self.OTHER], {"keys": False}),
                ("a person says it is wrong", ("wrong", reason), [self.OLD], {"method": "review", "actor": "ann"}),
                ("a person says it is wrong although no rule does", ("wrong", reason), [], {"method": "review", "actor": "ann"}),
                ("a person says it is right although a rule does not", ("right", reason), [self.OLD], {"verdict": "supported", "method": "review", "actor": "ann"}),
                ("the editor says so", ("own", "Lee made the correction and also decided that it is right."), [], {"verdict": "supported", "method": "review", "actor": "Lee"})):
            with self.subTest(told):
                self.assertEqual(self.answered(points, **more), expected)

    def test_who_has_to_change_something(self):
        """The site is wrong as long as nobody publishes it again, whatever happens to the written page."""
        for changed, state in ((self.READ, "wrong"), (self.WRITTEN, "waits"), ("", "waits")):
            self.assertEqual(self.answered([self.OLD], changed=changed)[0], state)
        self.assertEqual(self.answered([], "supported", changed="")[0], "same")

    def test_which_differences_belong_together(self):
        for one, two, expected in ((point(), point(shown="three"), True), (point("a  b"), point("a b"), True), (point(), point("other"), False), (point(view="phone"), point(), False),
                                   (point(""), point("", shown="three"), False), (point(cause="css"), point("other", cause="css"), True), (point(cause="css"), point(cause="menu"), False), (point(cause="css"), point(), False)):
            with self.subTest(one=one, two=two):
                self.assertEqual((proving._alike(one, two), proving._alike(two, one)), (expected, expected))


class AgreementTests(Steps, ComparingCase):
    def test_a_sentence_about_a_date(self):
        """The new words name a day that is long past. That is a matter of this sentence alone, and no other document says something else."""
        said = "Chat messages are deleted after 90 days."
        self.page("data", [said])
        self.write("product/settings.toml", "[retention]\ndays = 30\n")
        self.write("claims.toml", REST + selector_toml("days", "retention.days") + claim_toml("chat", said, "days", [("help", "data.md")], value=90))
        self.configure(source_toml("policy"), source_toml("help"), source_toml("product", role="behavior"), rules="\n[figures]\nmax_age_days = 30\n")
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.compared()
        self.watch()
        (row,) = self.result("group", "list", self.config)["proposals"]
        self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        new = "As of 1 March 2020, chat messages are deleted after 30 days."
        self.page("data", [new])
        self.write("claims.toml", REST + selector_toml("days", "retention.days") + claim_toml("chat", new, "days", [("help", "data.md")], value=30))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        fix = self.fix("applied", row["id"])
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertEqual([c.relation for c in store.heads("comparison") if c.status == "open"], ["stale"])
        self.assertEqual((fix["states"], fix["disagreeing"]), ({"right": 1}, []))

    def test_a_document_that_always_said_something_else(self):
        """The policy says 60 days, the page said 90 and says 30 now, like the product. Neither the page nor its correction agreed with the policy."""
        said = "Chat messages are deleted after 90 days."
        self.policy("retention", [said.replace("90", "60")])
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
        fix = self.fix("applied", row["id"])
        self.assertEqual((fix["states"], fix["disagreeing"]), ({"right": 1}, []))


class ArchiveTests(Steps, EarlierCase):
    def test_nothing_was_wrong_here(self):
        """The product was corrected before kazproof looked at it for the first time. Only the earlier audit had seen the mistake."""
        self.USAGE = self.USAGE.format(30)
        self.start()
        found = self.finding("F-1")
        self.assertEqual(found.status, "awaiting_verification")
        (row,) = [x for x in self.result("group", "list", self.config)["proposals"] if found.id in x["findings"]]
        self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        fix = self.fix("applied", row["id"])
        self.assertEqual((fix["states"], [p["note"] for p in fix["places"]]), ({"inspect": 1}, ["The earlier audit did not say what it had read, so nobody can see here whether something was corrected."]))
        self.fix("verify", row["id"], code=3)
        self.assertEqual(self.fix("verify", row["id"], "--inspected", fix["places"][0]["occurrence"])["status"], "verified")


    def linked(self, what: str, who: str) -> None:
        self.cli("review", "link", self.config, what, "--question", "behavior", "--source", "product", "--option", "tool --days", "--reason", "Its program", "--actor", who)

    def test_only_the_evidence_is_new(self):
        """The earlier audit named its evidence, and somebody adds evidence that agrees with the page. Then the finding was wrong, and nobody corrected anything."""
        self.start(option=False)
        cause = self.confirmed("F-1")
        self.product(30)
        self.linked(ident("claim", "C-1"), "ann")
        fix = self.fix("applied", cause)
        self.assertEqual({p["state"] for p in fix["places"] if p["place"] == "help/guide.md:2"}, {"same"})

    def test_the_editor_adds_evidence(self):
        """The earlier audit had named no evidence. What decides now was chosen by somebody."""
        self.start(option=False, change=lambda rows: {k: v.replace(b'["product:settings.toml:2"]', b"[]") for k, v in rows.items()})
        cause = self.confirmed("F-1")
        page = self.base / "help/guide.md"
        page.write_text(page.read_text(encoding="utf-8").replace("30 days", "14 days"), encoding="utf-8", newline="\n")
        (place,) = [p["occurrence"] for p in self.fix("applied", cause, code=None)["places"] if p["place"] == "help/guide.md:2"]
        for who, state in (("lee", "own"), ("ann", "right")):
            self.linked(place, who)
            self.assertEqual(self.at(self.fix("applied", cause, code=None))["help/guide.md:2"], state)
            self.cli("review", "unlink", self.config, place, "--question", "behavior", "--reason", "Once more", "--actor", who)

    def confirmed(self, name: str) -> str:
        found = self.finding(name).id
        (row,) = [x for x in self.result("group", "list", self.config)["proposals"] if found in x["findings"]]
        self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        return row["id"]


class DecidedSiteTests(Steps, ReleaseCase):
    def test_a_person_says_that_the_late_page_is_right(self):
        """The site belongs to another cause, and somebody decided about it. Then nothing waits for that cause."""
        self.prepare()
        self.step(SCENARIOS["the Arabic version is corrected and the site is not built again"])
        rows = self.result("group", "list", self.config)["proposals"]
        for row in rows:
            self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        text, site = sorted((row["id"] for row in rows), key=lambda c: self.members(c)[0].type.startswith("publication"))
        with Store.open(load_project(self.config).state, readonly=True) as store:
            (place,) = {store.get(d).occurrence.partition("@")[0] for f in store.get(site).members for d in store.get(f).decisions}
        self.cli("review", "decide", self.config, place, "--question", "publication", "--verdict", "supported", "--reason", "It is built every night", "--actor", "kim", code=None)
        self.assertEqual(self.statuses(site), {"awaiting_verification"})
        fix = self.fix("applied", text, code=None)
        self.assertEqual(fix["unpublished"], [])


if __name__ == "__main__":
    unittest.main()
