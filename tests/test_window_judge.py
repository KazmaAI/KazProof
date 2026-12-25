"""The page of the AI judge: what it says in each state, in both languages."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.interfaces.window import server
from support import judged
from support.browser import CHROME, Browser
from support.window import WindowCase
from support.project import source_toml

TEXTS = {x: json.loads((server.WEB / "texts" / f"judge.{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar")}
PICTURES = os.environ.get("KAZPROOF_PICTURES")  # a folder for pictures of every state, for whoever wants to look at them


def say(name: str, language: str = "en", **values: object) -> str:
    text = TEXTS[language][f"judge.{name}"]
    for key, value in values.items():
        text = text.replace(f"{{{key}}}", str(value))
    return text


@unittest.skipUnless(CHROME, "no Chromium browser")
class StateTests(WindowCase):
    """Each state of the work has its own words and its own next step."""

    def setUp(self):
        super().setUp()
        self.write("help/a.md", "# A\n\nReturn a book within 30 days.\n")
        self.configure(source_toml("help"))
        self.home.set(person="Rana")
        self.project = self.known()
        self.page = Browser(width=1280).__enter__()
        self.addCleanup(self.page.__exit__)

    def show(self, state: str, language: str = "en", rest: str = "", **more: object) -> str:
        self.home.set(language=language)
        self.told = judged.stand_in(self.window, state, **more)
        self.page.open(self.address(f"/project/{self.project}/judge{rest}"))
        self.page.wait("document.body.dataset.ready && !document.querySelector('#page[aria-busy=true]')")
        if PICTURES:
            self.page.picture(Path(PICTURES, f"{state}{rest.replace('/', '-')}{len(more)}.{language}.png"))
        return self.page.text("#page")

    def test_every_state_in_both_languages(self):
        for language in TEXTS:
            for state in judged.STATES:
                with self.subTest(state, language=language):
                    key = {"two": "working", "refused": "working", "changed": "halted"}.get(state, state)
                    said = self.show(state, language)
                    self.assertIn(say(f"now.{key}", language), said)
                    self.assertIn(say(f"now.{key}.about", language), said)
                    self.assertEqual(say("own.copy", language) in said, self.told["on"] and self.told["left"] > 0)
                    self.page.size(400)
                    self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), 400)
                    self.page.size(1280)
        self.assertEqual(self.page.errors, [])

    def test_the_other_pages_of_the_judge(self):
        for language in TEXTS:
            for rest, more in (("/answers/wrong", {}), ("/answers/overruled", {}), ("/answers/nothing", {}), ("/model", {}), ("/model", {"models": [judged.MODEL]})):
                with self.subTest(rest, language=language, **more):
                    said = self.show("done", language, rest, **more)
                    self.assertIn(say(f"which.{rest.split('/')[-1]}" if "answers" in rest else "send.title" if more else "permit.title", language), said)
                    self.page.size(400)
                    self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), 400)
                    self.page.size(1280)
        self.assertEqual(self.page.errors, [])


if __name__ == "__main__":
    unittest.main()
