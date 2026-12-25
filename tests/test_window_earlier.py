"""The old findings of an earlier audit in the window: by their numbers, with what became of each, and what every other page says about their sentences."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import ruling
from kazproof.app.earlier import ANSWERS
from kazproof.app.present import BECAME
from kazproof.interfaces.window.server import WEB
from support.browser import CHROME, Browser
from support.old import BESIDE, NOW, SAID, OldCase, rows, write
from support.window import WindowCase

TEXTS = {x: {k: v for area in ("earlier", "review") for k, v in json.loads((WEB / f"texts/{area}.{x}.json").read_text(encoding="utf-8")).items()} for x in ("en", "ar")}

START = {x: json.loads((WEB / f"texts/start.{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar")}


class OldWindowCase(WindowCase, OldCase):
    def setUp(self):
        super().setUp()
        self.shop()
        self.home.set(person="Rana")
        self.project = self.known()


class ActionTests(OldWindowCase):
    def test_the_list_is_that_of_the_console(self):
        self.bring()
        for given, words in (({}, ()), ({"text": "F-2"}, ("--text", "F-2")), ({"became": ["gone", "stands"], "skip": 1, "limit": 1}, ("--became", "gone", "--became", "stands", "--skip", "1", "--limit", "1")), ({"answer": ["wrong", "nobody"]}, ("--answer", "wrong", "--answer", "nobody")), ({"audit": "october"}, ("--audit", "october"))):
            with self.subTest(given):
                self.assertEqual(self.ask("review.earlier", project=self.project, **given)["result"], self.earlier(*words))
        self.ask("review.earlier", ok=False, project=self.project, became=["corrected"])

    TODAY = "A return costs 5 EUR."  # Not what the rules say, so the rules alone cannot tell.

    def says(self, text: str) -> None:
        """What the page of F-2 says today."""
        self.write("help/en/returns.md", f"# Returns\n\n{SAID['F-1'][3]}\n\n{text}\n\nThe shop sends a label.\n")
        self.cli("compare", self.config, code=None)  # As a check in the window does. Only then the sentences of today are known.
        self.check()

    def answers(self) -> dict[str, str]:
        return {x["number"]: x["answer"] for x in self.earlier()["findings"]}

    def test_what_the_judge_says_about_the_sentence_of_today(self):
        """Somebody imported an audit, let the AI judge everything, and the list still said only that a sentence stands there."""
        self.bring()
        self.says(self.TODAY)
        self.assertEqual(set(self.answers().values()), {"nobody"})
        self.judge(SAID["F-1"][3], "contradicted", "A chair can be returned within 21 days.", severity="High", change="page", cause="old return period")
        self.judge(SAID["F-10"][3], "supported", "We deliver every chair within 5 days.")
        self.judge(self.TODAY, "contradicted", "A return costs 4 EUR.", severity="High", change="page", cause="price of a return")
        self.assertEqual(self.answers(), {"F-1": "wrong", "F-2": "wrong", "F-3": "nobody", "F-4": "nobody", "F-5": "nobody", "F-10": "right"})
        found = {x["number"]: x["places"][0]["answer"] for x in self.earlier()["findings"]}
        self.assertEqual({k: found["F-1"][k] for k in ("old", "who", "by", "verdict", "reason")}, {"old": True, "who": "ai", "by": "Claude", "verdict": "contradicted", "reason": "Looked at it: contradicted."})
        self.assertEqual(found["F-1"]["proof"][0]["text"], "A chair can be returned within 21 days.")
        self.assertFalse(found["F-2"]["old"])  # The old sentence is gone, and the answer is about the one of today.
        self.assertIsNone(found["F-5"])  # What only stands at the old line has no answer of its own.
        self.assertEqual([x["number"] for x in self.earlier("--answer", "wrong")["findings"]], ["F-1", "F-2"])
        self.assertEqual(self.earlier("--became", "stands")["answers"], {"wrong": 1, "right": 1})
        self.assertIn("The AI judge says about the sentence of today: contradicted. Looked at it: contradicted.", self.cli("review", "earlier", self.config, code=None).stdout)

    def test_an_answer_about_other_words_does_not_count(self):
        self.bring()
        self.says(self.TODAY)
        self.judge(self.TODAY, "contradicted", "A return costs 4 EUR.", severity="High", change="page", cause="price of a return")
        self.assertEqual(self.answers()["F-2"], "wrong")
        self.says(self.TODAY.replace("5", "6"))
        self.assertEqual(self.answers()["F-2"], "nobody")

    def test_every_state_has_words_in_both_languages(self):
        for language, texts in TEXTS.items():
            for kind in BECAME:
                self.assertIn(f"earlier.became.{kind}", texts, language)
            for kind in ("near", "line", "changed", "gone", "unread", "unmapped", "longer", "corrected", "valued"):
                self.assertIn(f"earlier.today.{kind}", texts, language)
            for kind in (*ANSWERS, "old", "now"):
                self.assertIn(f"earlier.answer.{kind}", texts, language)
            for says, old in ruling.TOLD:
                self.assertIn("earlier.decides.words" if says == ruling.WORDS else f"earlier.decides.{says}.{'old' if old else 'now'}", texts, language)


@unittest.skipUnless(CHROME, "needs a browser")
class PageTests(OldWindowCase):
    def setUp(self):
        super().setUp()
        self.page = Browser()
        self.addCleanup(self.page.__exit__, None, None, None)

    def tearDown(self):
        self.assertEqual(self.page.errors, [])

    def open(self, rest: str, language: str = "en") -> str:
        self.home.set(language=language)
        self.page.open(self.address(f"/project/{self.project}/{rest}"))
        return self.told()

    def told(self, code: str = "true") -> str:
        self.page.wait(f"!!(document.body.dataset.ready && !document.querySelector('#page [aria-busy], #page[aria-busy], .coming') && document.querySelector('.content h1') && ({code}))")
        return self.page.text(".content:not(.coming)")

    def test_the_list_by_old_numbers(self):
        self.bring()
        self.check()
        for language, texts in TEXTS.items():
            with self.subTest(language):
                told = self.open("earlier", language)
                self.assertEqual(self.page.js("[...document.querySelectorAll('.earlier-number')].map(x => x.innerText)"), list(SAID))
                for number, (_, _, _, said, _, became) in SAID.items():
                    self.assertIn(said, told)
                    self.assertIn(NOW.get(number, said), told)
                    self.assertIn(texts[f"earlier.became.{became}"], told)
                self.assertIn(BESIDE, told)
        self.open("earlier")
        self.page.fill("input[type=search]", "f-10")
        self.told("document.querySelectorAll('.earlier-number').length === 1")
        self.assertIn("F-10", self.page.text(".earlier-line"))
        self.page.js("document.querySelector('.earlier-line a').click()")
        self.assertIn("Finding F-10 of the earlier audit", self.told("location.hash.includes('/review/finding/')"))

    def test_the_answer_stands_beside_the_old_finding(self):
        self.bring()
        self.check()
        self.judge(SAID["F-1"][3], "contradicted", "A chair can be returned within 21 days.", severity="High", change="page", cause="old return period")
        for language, texts in TEXTS.items():
            with self.subTest(language):
                self.open("earlier", language)
                line = self.page.js("[...document.querySelectorAll('.earlier-line')].map(x => x.innerText)")
                for words in ("Looked at it: contradicted.", "A chair can be returned within 21 days.", texts["earlier.answer.old"]):
                    self.assertIn(words, line[0])
                    self.assertNotIn(words, "".join(line[1:]).replace(texts["earlier.decides.same.now"], ""))
        self.open("earlier/answer=wrong")
        self.told("document.querySelectorAll('.earlier-number').length === 1")
        self.assertIn("F-1", self.page.text(".earlier-line"))
        self.assertIn("Still wrong (1)", self.page.text("select:has(option[value=wrong])"))

    def test_the_overview_says_why_the_check_is_not_complete(self):
        """An old sentence that is not on its page keeps the check open, so the reason stands there with the number of the report."""
        self.bring()
        self.check()
        lost = self.result("status", self.config, code=None)["standing"]["unfound"]
        self.assertEqual(lost, sum(x[5] != "stands" for x in SAID.values()))
        for language in TEXTS:
            texts = json.loads((WEB / f"texts/results.{language}.json").read_text(encoding="utf-8"))
            self.home.set(language=language)
            self.page.open(self.address(f"/project/{self.project}"))
            self.assertIn(texts["results.incomplete.unfound"].replace("{count}", str(lost)), self.told())

    def test_a_filter_stays_when_somebody_comes_back(self):
        self.bring()
        self.open("earlier/became=gone")
        self.assertEqual(self.page.js("[...document.querySelectorAll('.earlier-number')].map(x => x.innerText)"), ["F-4"])
        self.assertEqual(self.page.js("document.querySelector('.filters select').value"), "gone")

    def test_an_old_sentence_never_stands_in_the_page_of_today(self):
        """What the card of the page shows is in the file, word for word, and the old words only stand in the card of the earlier audit."""
        self.bring()
        self.check()
        for language in TEXTS:
            for number, (path, _, _, said, _, became) in SAID.items():
                with self.subTest(number, language=language):
                    told = self.open(f"review/finding/{self.of(number)}", language)
                    self.assertIn(TEXTS[language]["review.old"].replace("{number}", number), told)
                    self.assertIn(TEXTS[language]["review.why.earlier" if became == "stands" else f"review.why.earlier.{became}"], told)
                    self.assertNotIn(TEXTS[language]["review.type.contradicted"], told.partition(TEXTS[language]["review.history"].partition(":")[0])[0])
                    here = self.page.text(".review-side[data-role=statement]")
                    quoted = self.page.js("[...document.querySelectorAll('.review-side[data-role=statement] blockquote p')].map(x => x.innerText)")
                    page = (self.base / "help" / path).read_text(encoding="utf-8") if became != "gone" else ""
                    for words in quoted:
                        self.assertIn(words, page)
                    self.assertEqual(said in here, became == "stands")
                    if became != "stands":
                        self.assertIn(said, self.page.text(".review-side[data-role=earlier]"))
                        self.assertIn(TEXTS[language][{"F-2": "earlier.today.near", "F-3": "earlier.today.near", "F-4": "earlier.today.gone", "F-5": "earlier.today.line"}[number]].replace("{line}", "3"), here)

    def test_the_way_to_the_end_of_a_corrected_one(self):
        self.bring()
        self.check()
        for language in TEXTS:
            shown = {number: [k for k in ("changed", "gone", "other", "longer") if TEXTS[language][f"review.settle.{k}"] in self.open(f"review/finding/{self.of(number)}", language)] for number in ("F-1", "F-2", "F-4", "F-5")}
            self.assertEqual(shown, {"F-1": [], "F-2": ["changed"], "F-4": ["gone"], "F-5": ["other"]})

    def test_old_words_in_a_longer_sentence(self):
        """Neither side claims that the sentence still stands there, and what was added is marked."""
        now = SAID["F-1"][3].rstrip(".") + " with its box."
        self.write("help/en/returns.md", f"# Returns\n\n{now}\n")
        claims, findings = rows()
        self.archive = write(self.base / "short", [{**claims[0], "claim": SAID["F-1"][3].rstrip(".")}], findings[:1])
        self.check()
        self.bring()
        self.check()
        for language, texts in TEXTS.items():
            with self.subTest(language):
                told = self.open(f"review/finding/{self.of('F-1')}", language)
                for key in ("earlier.today.longer", "review.settle.longer", "review.why.earlier.unread", "earlier.became.unread"):
                    self.assertIn(texts[key], told)
                self.assertIn(now, self.page.text(".review-side[data-role=statement]"))
                self.assertIn("with its box", self.page.js("[...document.querySelectorAll('.review-side[data-role=statement] mark')].map(x => x.innerText).join(' ')"))
                self.assertNotIn(texts["review.why.earlier"], told)

    def test_both_sides_word_for_word_the_same(self):
        self.bring()
        self.check()
        for language in TEXTS:
            self.assertIn(TEXTS[language]["review.equal"], self.open(f"review/finding/{self.of('F-10')}", language))
        self.assertNotIn(TEXTS["en"]["review.equal"], self.open(f"review/finding/{self.of('F-1')}"))

    def test_the_other_pages_say_it_too(self):
        self.bring()
        self.cli("extract", self.config, "--source", "help", code=None)
        self.check()
        cause = {x["title"]: x["id"] for x in self.result("group", "list", self.config)["proposals"]}["Old point 2"]
        lost, now = TEXTS["en"]["earlier.today.near"], NOW["F-2"]
        for rest in ("", f"correct/cause/{cause}", "documents/file/help/en%2Freturns.md", "review/list/text=F-2"):
            with self.subTest(rest):
                told = self.open(rest)
                self.assertIn(now, told)
                self.assertIn(TEXTS["en"]["review.nowthere"] if "list" in rest else lost, told)
        self.assertIn("Old findings: 6", self.open(""))
        self.assertIn(TEXTS["en"]["review.oldlist"], self.open("review"))

    def test_the_documents_page_names_who_said_it(self):
        """The answer stands right below the sentence of today, so it must not read like a verdict about that one."""
        self.bring()
        self.cli("extract", self.config, "--source", "help", code=None)
        self.check()
        for language, texts in TEXTS.items():
            self.open("documents/file/help/en%2Freturns.md", language)
            told = self.page.js("[...document.querySelectorAll('li')].filter(x => x.querySelector('.k-today')).map(x => [...x.querySelectorAll(':scope > p.muted')].map(y => y.innerText).join())")
            self.assertEqual([texts["review.earlieraudit"] in x for x in told], [True], told)

    def test_nothing_was_imported(self):
        self.assertIn(TEXTS["en"]["earlier.none"], self.open("earlier"))
        self.assertNotIn("Old findings", self.open(""))
        self.assertNotIn(TEXTS["en"]["review.oldlist"], self.open("review"))

    def test_an_import_without_a_source_shows_the_way(self):
        self.bring("--name", "x")
        told = self.open("earlier")
        self.assertIn("Findings without a source: 6", told)
        self.assertIn(TEXTS["en"]["earlier.today.unmapped"], told)

    def test_what_a_deciding_document_says_stands_beside_it(self):
        self.bring()
        self.cli("compare", self.config, code=None)
        self.check()
        for language, texts in TEXTS.items():
            with self.subTest(language):
                told = self.open("earlier", language)
                for key in ("earlier.decides.against.old", "earlier.decides.same.old", "earlier.decides.same.now"):
                    self.assertIn(texts[key], told)
                self.assertIn("A chair can be returned within 21 days.", told)
                self.assertIn(texts["earlier.decides.same.old"], self.open(f"review/finding/{self.of('F-10')}", language))
                self.assertNotIn(texts["earlier.decides.same.old"], self.open(f"review/finding/{self.of('F-5')}", language))

    def test_narrow_and_dark(self):
        self.bring()
        for language in TEXTS:
            self.page.size(400)
            self.open("earlier", language)
            self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), 400)


class WholeWindowCase(OldWindowCase):
    """An audit of a whole product, whose folders are three sources here."""

    def shop(self) -> None:
        super().shop()
        self.archive = write(self.base / "audits/whole", *rows("Help/", "Rules/"), name="whole")

    def outcome(self, action: str, **given) -> dict:
        return self.job(action, project=self.project, archive=str(self.archive), **given)["outcome"]["result"]


class ImportTests(WholeWindowCase):
    def test_several_sources_as_on_the_console(self):
        maps = [{"name": "Help/", "source": "help"}, {"name": "Rules/", "source": "policy"}]
        words = [x for m in maps for x in ("--map", f"{m['name']}={m['source']}")]
        self.assertEqual(self.outcome("import.try"), self.result("import", self.config, self.archive, "--dry-run"))
        self.assertEqual(self.outcome("import.try", maps=maps), self.result("import", self.config, self.archive, *words, "--dry-run"))
        self.assertEqual({k: v for k, v in self.outcome("import.run", maps=maps).items() if k == "unique"}["unique"]["findings"], 6)
        self.assertTrue(self.result("import", self.config, self.archive, *words)["already_imported"])
        self.assertIn("begins with it", self.job("import.try", state="failed", project=self.project, archive=str(self.archive), maps=[{"name": "Hlep/", "source": "help"}])["error"])

    def test_the_dialog_knows_an_audit_by_the_names_of_its_files(self):
        seen = self.ask("folders.list", path=str(self.base / "audits"), show="archives")
        self.assertEqual((seen["audit"], [(x["name"], x["audit"]) for x in seen["entries"]]), (False, [("whole", True)]))
        self.assertTrue(self.ask("folders.list", path=str(self.archive), show="archives")["audit"])
        for show in ("folders", "projects"):  # Nobody chooses an audit there.
            self.assertFalse(self.ask("folders.list", path=str(self.archive), show=show)["audit"])
        self.write("flat/claims.jsonl", "")
        self.write("moved/export.json", "no JSON")
        self.write("none/archive.json/x.txt", "a folder with that name")
        self.assertEqual([self.ask("folders.list", path=str(self.base / x), show="archives")["audit"] for x in ("flat", "moved", "none")], [True, True, False])


@unittest.skipUnless(CHROME, "needs a browser")
class ImportPageTests(WholeWindowCase):
    def setUp(self):
        super().setUp()
        self.page = Browser(width=1000)
        self.addCleanup(self.page.__exit__, None, None, None)

    def tearDown(self):
        self.assertEqual(self.page.errors, [])

    def text(self, name: str, language: str, **values: object) -> str:
        found = START[language].get(f"start.{name}") or TEXTS[language][name]
        for key, value in values.items():
            found = found.replace(f"{{{key}}}", str(value))
        return found

    def open(self, language: str) -> None:
        self.home.set(language=language)
        self.page.open("about:blank")
        self.page.open(self.address(f"/import/{self.project}"))
        self.page.wait("document.body.dataset.ready && !!document.querySelector('.foot button.primary')")

    def says(self, text: str, where: str = "#page") -> None:
        self.page.wait(f"!!document.querySelector({json.dumps(where)})?.innerText.includes({json.dumps(text)})")

    def test_from_the_folder_to_the_old_findings(self):
        """A person who chooses nothing sees that it does not fit, takes the proposed sources, imports and finds each old number."""
        for number, language in enumerate(TEXTS):
            with self.subTest(language):
                self.archive = write(self.base / f"audits/{language}", *rows("Help/", "Rules/"), name=f"whole-{language}")
                self.open(language)
                self.page.click("#page button", self.text("choose", language))
                self.page.wait("!!document.querySelector('dialog.picker ul button, dialog.picker [role=status] *')")
                self.page.fill("dialog.picker input", str(self.archive))
                self.page.click("dialog.picker button", self.text("pick.go", language))
                self.says(self.text("pick.fits", language), "dialog.picker")  # An empty list, and still the right folder.
                self.assertNotIn(self.text("pick.nothing", language), self.page.text("dialog.picker"))
                self.page.click("dialog.picker button", self.text("pick.take", language))
                self.page.click(".foot button", self.text("import.look", language))
                self.says(self.text("fit.few", language))
                told = self.page.text("#page")
                self.assertIn(self.text("fit.share", language, part=0, whole=6), told)
                self.assertIn(self.text("import.anyway", language), told)
                self.assertNotIn(self.text("import.run", language), [x.strip() for x in self.page.js("[...document.querySelectorAll('.foot button')].map(x => x.innerText)")])
                self.assertIn(self.text("fit.then", language, share=self.text("fit.share", language, part=2, whole=6)), told)
                self.page.click(".start-better button", self.text("fit.use", language))
                self.says(self.text("fit.share", language, part=2, whole=6), ".facts")
                self.assertEqual(self.page.js("[...document.querySelectorAll('details select')].map(x => x.value)"), ["", "", "help", "policy"])
                self.assertFalse(self.page.js("!!document.querySelector('.start-better')"))
                self.assertEqual(self.result("status", self.config, code=None)["earlier"], 6 * number)  # Nothing was written until now.
                self.assertIn(self.text("fit.why.changed", language), self.page.text("#page"))  # Most sentences were corrected since. That is told, and the way is open.
                self.page.click(".foot button.primary", self.text("import.run", language))
                self.page.click(".foot button", self.text("earlier.show", language))
                self.page.wait(f"document.querySelectorAll('.earlier-number').length === {6 * (number + 1)}")

    def test_documents_that_nobody_read_yet(self):
        """Nobody can tell whether the audit fits, so the page does not lead on to the import."""
        shutil.rmtree(self.base / ".kazproof")
        self.cli("init", self.config)
        for language in TEXTS:
            with self.subTest(language):
                self.open(language)
                self.page.click("#page button", self.text("choose", language))
                self.page.wait("!!document.querySelector('dialog.picker ul button, dialog.picker [role=status] *')")
                self.page.fill("dialog.picker input", str(self.archive))
                self.page.click("dialog.picker button", self.text("pick.go", language))
                self.says(self.text("pick.fits", language), "dialog.picker")
                self.page.click("dialog.picker button", self.text("pick.take", language))
                self.page.click(".foot button", self.text("import.look", language))
                self.says(self.text("fit.never.about", language))
                self.assertIn(self.text("import.early", language), self.page.text("#page"))
                self.assertNotIn(self.text("import.unwritten", language), self.page.text("#page"))
                self.assertEqual(self.page.js("[...document.querySelectorAll('.foot button')].filter(x => x.offsetParent).map(x => x.innerText.trim())")[-1], self.text("import.anyway", language))

    def test_a_folder_above_the_audit(self):
        self.open("en")
        self.page.click("#page button", self.text("choose", "en"))
        self.page.wait("!!document.querySelector('dialog.picker ul button, dialog.picker [role=status] *')")
        self.page.fill("dialog.picker input", str(self.archive.parent))
        self.page.click("dialog.picker button", self.text("pick.go", "en"))
        self.says(self.text("pick.audit", "en"), "dialog.picker li")
        self.assertIn(self.text("pick.unfit", "en"), self.page.text("dialog.picker"))


if __name__ == "__main__":
    unittest.main()
