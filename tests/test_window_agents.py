"""The page "Work with an agent": it shows the same prompts as the console, in both languages, and sends them nowhere."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

from kazproof.app import prompting, starting
from kazproof.interfaces import cli
from support import prompts
from support.browser import CHROME, Browser
from support.window import WindowCase

WEB = ROOT / "src/kazproof/interfaces/window/web"
TEXTS = {x: json.loads((WEB / f"texts/agents.{x}.json").read_text(encoding="utf-8")) for x in prompting.LANGUAGES}
BOXES = "[...document.querySelectorAll('.told textarea')]"


class AgentsCase(WindowCase):
    def setUp(self):
        super().setUp()
        shutil.copytree(ROOT / "examples/backlog", self.base / "old")
        self.config = self.base / "old/project.toml"
        self.release = prompts.release(self.base / "release")

    def console(self, *words: object, language: str) -> str:
        """What the command prints for a person whose settings are those of this window."""
        told = cli.pressed(self.home, None, ["agent", "prompt", *map(str, words), "--in", language])
        return "\n".join(told.lines)


class ActionTests(AgentsCase):
    def folders(self, **more: object) -> dict[str, object]:
        return {"task": "first", "language": "en", "documents": [str(self.base / "old/guide")], "deciding": [str(self.base / "old/product")], "languages": ["en", "ar"], "place": str(self.base), "name": "new check", **more}

    def test_the_window_and_the_console_say_the_same(self):
        project = self.known(self.config)
        place = self.base / "new check"
        own = ["--permissions", self.home.permissions_place(place / starting.FILE)]
        folders = ["work", "--documents", self.base / "old/guide", "--decided-by", self.base / "old/product", "--language", "en", "--language", "ar", "--place", place, *own]
        for language in prompting.LANGUAGES:
            for given, words in (({}, ["install"]), ({"folder": str(self.release)}, ["install", self.release])):
                with self.subTest(language=language, words=words):
                    self.assertEqual(self.ask("agents.install", language=language, **given)["result"]["text"], self.console(*words, language=language))
            for task in prompting.TASKS:
                more, asked = ({"earlier": str(self.base / "old/audit")}, ["--earlier", self.base / "old/audit"]) if task == "earlier" else ({}, [])
                with self.subTest(language=language, task=task):
                    self.assertEqual(self.ask("agents.work", project=project, task=task, language=language, **more)["result"]["text"], self.console("work", self.config, "--task", task, *asked, language=language))
                    if task != "explain":
                        self.assertEqual(self.ask("agents.work", **self.folders(task=task, language=language, **more))["result"]["text"], self.console(*folders, "--task", task, *asked, language=language))

    def test_the_key_of_the_window_is_in_no_text(self):
        project = self.known(self.config)
        for told in (self.ask("agents.install", language="en", folder=str(self.release)), self.ask("agents.work", project=project, task="first", language="en"), self.ask("agents.work", **self.folders())):
            self.assertNotIn(self.window.key, json.dumps(told))
            self.assertNotIn("127.0.0.1", json.dumps(told))

    def test_what_a_person_may_have_chosen_wrongly(self):
        refused = [("agents.install", {"language": "en", "folder": "release"}), ("agents.install", {"language": "fr"}), ("agents.install", {"language": "en", "folder": str(self.base / "old")}),
                   ("agents.work", {"language": "en", "task": "first"}), ("agents.work", {"language": "en", "task": "approve", "project": self.known(self.config)})]
        refused += [("agents.work", self.folders(**{k: v})) for k, v in (("documents", ["old/guide"]), ("deciding", ["old/product"]), ("place", "here"), ("name", ".."), ("name", ""), ("name", "a/b"), ("name", "a\u202eb"), ("name", "a$(calc)"),
                    ("languages", ["--help"]), ("documents", ["--help"]), ("task", "explain"), ("name", "old"))]
        for name, given in refused:
            with self.subTest(name=name, given=ascii(given)):
                self.assertFalse(self.ask(name, ok=False, **given)["ok"])

    def test_nothing_is_written_and_nothing_is_started(self):
        project = self.known(self.config)
        before = {p for p in self.base.rglob("*")}
        self.ask("agents.work", **self.folders())
        self.ask("agents.work", project=project, task="first", language="ar")
        self.ask("agents.install", language="en", folder=str(self.release))
        self.assertEqual({p for p in self.base.rglob("*")}, before)

    def test_the_page_names_every_task_in_both_languages(self):
        self.assertEqual(set(TEXTS["en"]), set(TEXTS["ar"]))
        for language in prompting.LANGUAGES:
            for task in prompting.TASKS:
                self.assertIn(f"agents.task.{task}.about", TEXTS[language])
            self.assertIn(TEXTS[language]["agents.title"], self.console("install", language=language))  # The prompt sends the person to this page.


@unittest.skipUnless(CHROME, "no Chromium browser")
class PageTests(AgentsCase):
    def setUp(self):
        super().setUp()
        self.page = Browser(width=1280)
        self.addCleanup(self.page.__exit__)

    def show(self, language: str = "en", path: str = "/agents") -> dict[str, str]:
        self.ask("person.set", person="Rana", language=language)
        self.page.open("about:blank")
        self.page.open(self.address(path))
        self.page.wait("document.body.dataset.ready")
        return TEXTS[language]

    def boxes(self, count: int) -> list[str]:
        self.page.wait(f"{BOXES}.length === {count} && !document.querySelector('.told[aria-busy=true]')")
        return self.page.js(f"{BOXES}.map((x) => x.value)")

    def take(self, path: object) -> None:
        self.page.wait("!!document.querySelector('dialog.picker ul button, dialog.picker [role=status] *')")
        self.page.fill("dialog.picker input", str(path))
        self.page.wait("!!document.querySelector('dialog.picker button.primary:not(:disabled)')")
        self.page.click("dialog.picker button.primary")
        self.page.wait("!document.querySelector('dialog.picker')")

    def test_both_languages_and_a_narrow_screen(self):
        self.known(self.config)
        for language in prompting.LANGUAGES:
            texts = self.show(language)
            self.assertEqual(self.boxes(2), [self.console("install", language=language), self.console("work", self.config, language=language)])
            self.assertEqual(self.page.js(f"{BOXES}.every((x) => x.readOnly && x.labels.length === 1)"), True)
            self.assertEqual(self.page.js("getComputedStyle(document.querySelector('.told textarea')).direction"), "rtl" if language == "ar" else "ltr")
            said = self.page.text("#page")
            for name in ("lead", "trust", "does", "never", "install.about", "work.never.decide", "paste"):
                self.assertIn(texts[f"agents.{name}"], said)
            for width in (400, 320):
                self.page.size(width)
                self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), width)
            self.page.size(1280)
        self.assertEqual(self.page.errors, [])
        self.assertEqual([x for x in self.page.asked if not x.startswith((f"http://127.0.0.1:{self.port}/", "about:", "data:"))], [])

    def test_the_copy_button_takes_the_whole_text(self):
        self.known(self.config)
        texts = self.show()
        wanted = self.boxes(2)
        self.page.js("globalThis.taken = []; navigator.clipboard.writeText = async (x) => { taken.push(x); }")
        for n in (0, 1):
            self.page.js(f"document.querySelectorAll('.told')[{n}].querySelector('button').click()")
        self.page.wait("taken.length === 2")
        self.assertEqual(self.page.js("taken"), wanted)
        self.page.wait(f"!document.querySelector('.told').innerText.includes({json.dumps(texts['agents.copy'])})")

    def test_a_release_that_is_chosen(self):
        texts = self.show()
        self.boxes(1)
        self.page.click("#page .path button", texts["agents.choose"])
        self.take(self.release)
        self.page.wait(f"{BOXES}[0].value.includes('--no-deps') && !{BOXES}[0].value.includes('RELEASE-FOLDER')")
        self.assertEqual(self.boxes(1)[0], self.console("install", self.release, language="en"))
        self.page.fill("#page .path input", str(self.base / "old"))
        self.page.wait(f"document.querySelector('.told').innerText.includes({json.dumps(texts['agents.refused'])})")
        self.assertEqual(self.page.js("document.querySelector('.told').querySelectorAll('button, textarea').length"), 0)  # Nothing old is left to copy.

    def test_folders_without_a_project_and_an_earlier_audit(self):
        texts = self.show()
        self.page.wait(f"document.querySelector('#page').innerText.includes({json.dumps(texts['agents.missing.folders'])})")
        for path in ("guide", "product"):
            self.page.click("[data-add]")
            self.take(self.base / "old" / path)
        self.page.js("document.querySelectorAll('.agents ul.rows input[type=checkbox]')[1].click()")
        self.page.js("[...document.querySelectorAll('.agents .path input')].at(-1).id = 'place'")
        self.page.fill("#place", str(self.base))
        place = self.base / texts["agents.place.default"]
        words = ["work", "--documents", self.base / "old/guide", "--decided-by", self.base / "old/product", "--language", "en", "--place", place, "--permissions", self.home.permissions_place(place / starting.FILE)]
        self.page.wait(f"{BOXES}.at(-1).value.includes({json.dumps(place.as_posix())})")
        self.assertEqual(self.boxes(2)[1], self.console(*words, language="en"))
        self.page.js("document.querySelector('.agents input[value=earlier]').click()")
        self.page.wait(f"document.querySelector('#page').innerText.includes({json.dumps(texts['agents.missing.earlier'])})")
        self.page.js("[...document.querySelectorAll('.agents .path button')].at(-1).click()")
        self.take(self.base / "old/audit")
        self.page.wait(f"{BOXES}.length === 2 && {BOXES}[1].value.includes('--dry-run')")
        self.assertEqual(self.boxes(2)[1], self.console(*words, "--task", "earlier", "--earlier", self.base / "old/audit", language="en"))
        self.assertEqual(self.page.errors, [])

    def test_the_task_with_the_keyboard(self):
        self.known(self.config)
        self.show()
        self.boxes(2)
        self.page.js("document.querySelector('.agents input[value=first]').focus()")
        self.page.press("ArrowDown")
        self.page.wait(f"{BOXES}.length === 2 && {BOXES}[1].value === {json.dumps(self.console('work', self.config, '--task', 'explain', language='en'))}")
        self.assertEqual(self.page.js("document.activeElement.value"), "explain")

    def test_ways_to_the_page(self):
        for language in prompting.LANGUAGES:
            texts = self.show(language, "/")
            self.assertEqual(self.page.js(f"[...document.querySelectorAll('nav a')].filter((x) => x.innerText.trim() === {json.dumps(texts['agents.title'])}).length"), 1)
            self.page.click("#page button", texts["agents.title"])
            self.page.wait("location.hash === '#/agents' && !!document.querySelector('.told textarea')")


if __name__ == "__main__":
    unittest.main()
