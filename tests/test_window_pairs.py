"""Documents in two languages in the settings: what the names tell, a yes, a no, and an entry that somebody writes."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.interfaces.window import server
from kazproof.project import load_project
from support.browser import CHROME, Browser
from support.window import WindowCase

TEXTS = {k: {n: v for x in ("reports", "pairs", "results", "app") for n, v in json.loads((server.WEB / f"texts/{x}.{k}.json").read_text(encoding="utf-8")).items()} for k in ("en", "ar")}
EN, AR = "# Loans\n\nA book is kept for 30 days.\n", "# الإعارة\n\nيُحتفظ بالكتاب لمدة 14 يومًا.\n"
FILE = 'schema = 1\nproject = "p"\nlanguages = ["en", "ar"]\nas_of = "2027-07-01T00:00:00Z"\n\n[[sources]]\nid = "docs"\nkind = "files"\nroot = "docs"\nrole = "publication"\nlocales = { ar = ["**/ar/**"] }\n'


class PairCase(WindowCase):
    def setUp(self):
        super().setUp()
        self.config = self.write("project/project.toml", FILE)
        for path, text in (("en/a.md", EN), ("ar/a.md", AR), ("en/b.md", EN)):
            self.write(f"project/docs/{path}", text)
        self.ident = self.home.remember(self.config)["id"]
        self.home.set(person="Rana")


class ActionTests(PairCase):
    def test_the_same_as_the_console(self):
        found = self.ask("settings.pairs", project=self.ident)
        self.assertEqual(found, self.result("settings", "pairs", self.config))
        self.assertEqual(found["found"]["languages"][0]["paired"], 1)
        edits = json.dumps(found["found"]["edits"])
        self.assertEqual(self.ask("settings.pairs", project=self.ident, edits=edits)["tried"]["languages"][0]["paired"], 1)
        self.assertEqual(self.config.read_text(encoding="utf-8"), FILE)
        self.job("settings.save", project=self.ident, was=found["digest"], edits=edits)
        self.assertEqual(len(load_project(self.config).translations), 1)
        self.assertIn("changed since", self.job("settings.apart", state="failed", project=self.ident, was=found["digest"])["error"])
        self.job("settings.apart", project=self.ident, was=self.ask("settings.pairs", project=self.ident)["digest"])
        self.assertEqual((load_project(self.config).translations, load_project(self.config).apart), ((), True))

    def test_another_order_of_languages_and_the_language_of_one_document(self):
        """The page shows and sends what the console does. A form that puts another language first gets the signs of the former one from the program."""
        tried = self.ask("settings.languages", project=self.ident, main="ar", languages=["ar", "en", "fr"])["result"]
        self.assertEqual(self.config.read_text(encoding="utf-8"), FILE)
        self.assertEqual({x["at"]: x["to"] for x in tried["edits"]}, {"languages": ["ar", "en", "fr"], "sources[0].locales.en": ["**/en/**", "**/*.en.*"], "sources[0].locales.fr": ["**/fr/**", "**/*.fr.*"]})
        self.assertEqual(self.ask("settings.languages", project=self.ident, main="en", languages=["en"])["result"]["edits"], [{"at": "languages", "to": ["en"]}, {"at": "sources[0].locales.ar", "remove": True}])
        self.job("settings.read", project=self.ident, was=tried["was"], read=[{"source": "docs", "path": "en/b.md", "language": "ar"}])
        self.assertEqual(load_project(self.config).sources[0].locales, {"ar": ("**/ar/**", "en/b.md")})
        self.assertIn("changed since", self.job("settings.read", state="failed", project=self.ident, was=tried["was"], main="ar")["error"])


@unittest.skipUnless(CHROME, "needs Chrome or Edge")
class PageTests(PairCase):
    def setUp(self):
        super().setUp()
        self.page = Browser(width=1200)
        self.addCleanup(self.page.__exit__)

    def go(self, language: str = "en") -> dict[str, str]:
        self.home.set(language=language)
        self.page.open("about:blank")
        self.page.open(self.address(f"/project/{self.ident}/settings/pairs"))
        self.page.wait("document.body.dataset.ready && !document.querySelector('main .busy')")
        return TEXTS[language]

    def press(self, where: str, text: str | None = None) -> None:
        """What an earlier press said is taken away first."""
        self.page.js("document.querySelector('.card.done')?.remove()")
        self.page.click(where, text)
        self.done()

    def done(self) -> None:
        self.page.wait("!!document.querySelector('.card.done') || !!document.querySelector('.refused p')")
        self.assertEqual(self.page.text(".refused p"), "")
        self.page.wait("!document.querySelector('main .busy')")

    def test_yes_and_no(self):
        for language in ("en", "ar"):
            self.config.write_text(FILE, encoding="utf-8")
            t = self.go(language)
            shown = self.page.text("main")
            for name in ("none", "found", "take", "no"):
                self.assertIn(t[f"reports.set.pairs.{name}"], shown)
            self.assertIn("docs/ar/a.md", shown)
            self.press("main button", t["reports.set.pairs.take"])
            self.assertEqual([x.id for x in load_project(self.config).translations], ["docs"])
            self.assertNotIn(t["reports.set.pairs.none"], self.page.text("main"))
            self.config.write_text(FILE, encoding="utf-8")
            t = self.go(language)
            self.press("main button", t["reports.set.pairs.no"])
            self.assertTrue(load_project(self.config).apart)
            self.assertIn(t["reports.set.pairs.apart"], self.page.text("main"))
            self.press("main button", t["reports.set.pairs.take"])
            self.assertFalse(load_project(self.config).apart)
        self.assertEqual(self.page.errors, [])

    def test_an_entry_of_a_person(self):
        """Also with a name of the language that nobody here knows, and documents that are missing on purpose."""
        (self.base / "project/docs/ar").rename(self.base / "project/docs/arabisch")
        (self.base / "project/docs/arabisch/a.md").rename(self.base / "project/docs/arabisch/a.markdown")
        t = self.go()
        self.assertIn(t["reports.set.pairs.nothing"], self.page.text("main"))
        self.page.click("main button", t["reports.set.pairs.add"])
        fields = self.page.js("[...document.querySelectorAll('fieldset.entry input[type=text]')].map((x) => x.value)")
        self.assertEqual(fields[:2], ["{lang}/{page}.docx"] * 2)

        def fill(number: int, value: str) -> None:
            self.page.js(f"(() => {{ const e = document.querySelectorAll('fieldset.entry input[type=text]')[{number}]; e.value = {json.dumps(value)}; e.dispatchEvent(new Event('input', {{ bubbles: true }})); }})()")
        fill(0, "")
        self.page.click("main button", t["reports.set.pairs.look"])
        self.page.wait(f"document.querySelector('main').innerText.includes({json.dumps(t['reports.set.pairs.empty'])})")
        for number, value in ((0, "{lang}/{page}.md"), (1, "{lang}/{page}.markdown"), (3, "arabisch")):
            fill(number, value)
        self.page.click("main button", t["reports.set.pairs.look"])
        self.page.wait("document.querySelector('main table')?.innerText.includes('docs/arabisch/a.markdown')")
        self.page.js("document.querySelector('fieldset.entry input[type=checkbox]').click()")
        self.press(".foot .primary")
        spec, = load_project(self.config).translations
        self.assertEqual((spec.id, spec.pages[0].written, spec.pages[0].version, dict(spec.names), dict(spec.fallback)), ("translation", "{lang}/{page}.md", "{lang}/{page}.markdown", {"ar": "arabisch"}, {"ar": "en"}))
        self.assertIn("arabisch/**/*.markdown", load_project(self.config).sources[0].locales["ar"])
        fill(3, "")
        self.press(".foot .primary")
        self.page.wait("!document.querySelector('.unsaved')")
        self.assertEqual(self.page.errors, [])

    def test_a_narrow_window(self):
        self.page.size(400)
        for language in ("en", "ar"):
            t = self.go(language)
            self.page.click("main button", t["reports.set.pairs.add"])
            self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), 400)
            self.assertNotIn("reports.", self.page.text("main"))
            self.page.click(".foot button", t["reports.set.undo"])  # Or the browser asks before it leaves the page.
            self.page.wait("!document.querySelector('fieldset.entry')")
        self.assertEqual(self.page.errors, [])


if __name__ == "__main__":
    unittest.main()
