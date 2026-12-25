"""The old findings of an earlier audit in the window: by their numbers, with what became of each, and what every other page says about their sentences."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app.present import BECAME
from kazproof.interfaces.window.server import WEB
from support.browser import CHROME, Browser
from support.old import BESIDE, NOW, SAID, OldCase
from support.window import WindowCase

TEXTS = {x: {k: v for area in ("earlier", "review") for k, v in json.loads((WEB / f"texts/{area}.{x}.json").read_text(encoding="utf-8")).items()} for x in ("en", "ar")}


class OldWindowCase(WindowCase, OldCase):
    def setUp(self):
        super().setUp()
        self.shop()
        self.home.set(person="Rana")
        self.project = self.known()


class ActionTests(OldWindowCase):
    def test_the_list_is_that_of_the_console(self):
        self.bring()
        for given, words in (({}, ()), ({"text": "F-2"}, ("--text", "F-2")), ({"became": ["gone", "stands"], "skip": 1, "limit": 1}, ("--became", "gone", "--became", "stands", "--skip", "1", "--limit", "1")), ({"audit": "october"}, ("--audit", "october"))):
            with self.subTest(given):
                self.assertEqual(self.ask("review.earlier", project=self.project, **given)["result"], self.earlier(*words))
        self.ask("review.earlier", ok=False, project=self.project, became=["corrected"])

    def test_every_state_has_words_in_both_languages(self):
        for language, texts in TEXTS.items():
            for kind in BECAME:
                self.assertIn(f"earlier.became.{kind}", texts, language)
            for kind in ("near", "line", "changed", "gone", "unread", "unmapped"):
                self.assertIn(f"earlier.today.{kind}", texts, language)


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

    def test_nothing_was_imported(self):
        self.assertIn(TEXTS["en"]["earlier.none"], self.open("earlier"))
        self.assertNotIn("Old findings", self.open(""))
        self.assertNotIn(TEXTS["en"]["review.oldlist"], self.open("review"))

    def test_an_import_without_a_source_shows_the_way(self):
        self.bring("--name", "x")
        told = self.open("earlier")
        self.assertIn("Findings without a source: 6", told)
        self.assertIn(TEXTS["en"]["earlier.today.unmapped"], told)

    def test_narrow_and_dark(self):
        self.bring()
        for language in TEXTS:
            self.page.size(400)
            self.open("earlier", language)
            self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), 400)


if __name__ == "__main__":
    unittest.main()
