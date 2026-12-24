"""The guide to the window, held against the window. Its first check is played in a browser with the names, the sentences and the order of the guide.

If a test says that a name does not exist, somebody changed a text of the window. Then `docs/WINDOW.md` and `docs/WINDOW.ar.md` follow."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

import commands as reference
import release
import setup_file
from kazproof.interfaces.cli import parser
from kazproof.interfaces.window import server
from kazproof.interfaces.window.actions import start
from support.browser import CHROME, Browser
from support.window import WindowCase

PAGES = {"en": ROOT / "docs/WINDOW.md", "ar": ROOT / "docs/WINDOW.ar.md"}
GUIDES = {language: path.read_text(encoding="utf-8") for language, path in PAGES.items()}
TEXTS = {language: {k: v for path in sorted(server.WEB.glob(f"texts/*.{language}.json")) for k, v in json.loads(path.read_text(encoding="utf-8")).items()} for language in PAGES}
READ = {language: [(k, re.compile(re.sub(r"\\\{\w+\\\}", r"[\\w ]+", re.escape(text)))) for k, text in texts.items()] for language, texts in TEXTS.items()}
MARKED = re.compile(r"\*\*(.+?)\*\*")
EXPLAINED = {"en": "bold", "ar": "عريض"}  # The guide says with this word how it marks a name.


def named(guide: str, language: str) -> list[str]:
    return [x for x in MARKED.findall(guide) if x != EXPLAINED[language]]


def keys(name: str, language: str) -> set[str]:
    """Which texts of the window read like this. `Use {name} in a project` also fits with the name of a program in it."""
    return {k for k, text in READ[language] if text.fullmatch(name)}


def steps(guide: str) -> list[list[str]]:
    """The names in each numbered step of the first check."""
    first = guide.split("\n## ")[3]
    return [found for line in re.findall(r"(?m)^\d\. (.+)$", first) if (found := MARKED.findall(line))]


# The first check: what each step of the guide names, in its order. `press` a button or a choice, `see` a title, `place` in the list at the side, `write` into a field, and `told` is only mentioned.
WAY = [
    [("place", "start.projects"), ("press", "start.new.go")],
    [("see", "start.documents.title"), ("add", "start.documents.add", "Rules"), ("press", "start.pick.take"), ("add again", "start.next")],
    [("see", "start.decides.title"), ("tick", "start.next")],
    [("see", "start.languages.title"), ("speak", "start.next")],
    [("see", "start.place.title"), ("call", "start.next")],
    [("see", "start.summary.title"), ("press", "start.summary.go")],
    [("press", "start.done.review"), ("press", "review.start")],
    [("press", "review.say.accept"), ("reason", "review.save.next")],
    [("press", "review.again")],
    [("press", "review.start"), ("press", "review.say.confirm"), ("reason", "review.save.next")],
    [("press", "review.tocorrect"), ("press", "correct.open.cause")],
    [("reason", "correct.agree.one"), ("told", "review.title"), ("told", "correct.agree")],
    [("press", "correct.prepare")],
    [("told", "app.settings"), ("person", "app.person", "Karim")],
    [("reason", "correct.approve.do")],
    [("change", "correct.apply.do")],
    [("reason", "correct.check.do")],
    [("person", "app.settings", "Mona")],
    [("place", "results.title"), ("press", "results.check"), ("see", "results.now.complete")],
    [("place", "approve.title"), ("press", "approve.freeze"), ("press", "approve.freeze.do")],
    [("press", "approve.step.approve.do"), ("write", "approve.who", "Karim"), ("told", "approve.label.clean"), ("last", "approve.approve.do")],
]


class NameTests(unittest.TestCase):
    def test_every_name_stands_in_the_window(self):
        for language, guide in GUIDES.items():
            found = named(guide, language)
            self.assertGreater(len(found), 100, language)
            self.assertEqual(sorted({x for x in found if not keys(x, language)}), [], f"{PAGES[language].name} names what the window does not have in {language}")

    def test_a_name_that_is_wrong_is_noticed(self):
        self.assertEqual(named("Choose **Check now** or **Check soon**, both in **bold**.", "en"), ["Check now", "Check soon"])
        self.assertTrue(keys("Check now", "en"))
        self.assertTrue(keys("Use Docker in a project", "en"))
        for wrong in ("Check soon", "Check Now", "Check now.", "الفحص الآن"):
            self.assertEqual(keys(wrong, "en"), set(), wrong)

    def test_both_languages_name_the_same(self):
        """Not word for word, but nobody misses a button in one of them."""
        found = {language: {x: keys(x, language) for x in named(guide, language)} for language, guide in GUIDES.items()}
        for language, other in (("en", "ar"), ("ar", "en")):
            there = set().union(*found[other].values())
            self.assertEqual([x for x, own in found[language].items() if not own & there], [], f"only in {language}")

    def test_the_first_check_is_the_one_that_is_played(self):
        for language, guide in GUIDES.items():
            self.assertEqual(steps(guide), [[TEXTS[language][x[1]] for x in step] for step in WAY], language)

    def test_the_commands_exist(self):
        known = {name: command for name, _, command in reference.commands(parser())}
        options = {name: {x for a in command._actions for x in a.option_strings} for name, command in known.items()}
        for language, guide in GUIDES.items():
            said = [x.removeprefix("kazproof ").replace(" project.toml", "") for x in re.findall(r"`(kazproof [^`]+)`", guide)]
            self.assertGreater(len(said), 6)
            self.assertEqual([x for x in said if x not in {n.removeprefix("kazproof ") for n in known}], [], language)
            app = next(v for k, v in options.items() if k.removeprefix("kazproof ") == "app")
            audit = next(v for k, v in options.items() if k.removeprefix("kazproof ") == "audit")
            named_ = {x.split()[0] for x in re.findall(r"`(--[^`]+)`", guide)}
            self.assertEqual(named_ - {"--permissions"}, app - {"-h", "--help"}, "every option of kazproof app, and no other")
            self.assertIn("--permissions", named_ & audit)

    def test_links_and_addresses(self):
        links = {language: re.findall(r"\]\(([^)\s]+)\)", guide) for language, guide in GUIDES.items()}
        for language, found in links.items():
            for link in found:
                path, _, anchor = link.partition("#")
                page = PAGES[language].parent / path if path else PAGES[language]
                self.assertTrue(page.is_file(), link)
                self.assertTrue(not anchor or anchor in release.anchors(page.read_text(encoding="utf-8")), link)
            self.assertEqual(set(re.findall(r"\b[\w-]+\.(?:org|com|net|io)\b", GUIDES[language])), {"python.org"})
            self.assertIn(f"`{setup_file.name('VERSION')}`", GUIDES[language])
        self.assertIn("from python.org", setup_file.SCRIPT)
        self.assertEqual(*({x for x in found if not x.startswith(("#", "WINDOW"))} for found in links.values()))

    def test_the_guide_begins_where_people_look(self):
        for page in ("README.md", "docs/README.md", "docs/FIRST-STEPS.md"):
            text = (ROOT / page).read_text(encoding="utf-8")
            for name in ("WINDOW.md", "WINDOW.ar.md"):
                self.assertIn(name, text, page)


@unittest.skipUnless(CHROME, "no Chromium browser")
class PlayedTests(WindowCase):
    """The guide is right if somebody who does exactly what it says gets to its end."""

    def setUp(self):
        super().setUp()
        (self.base / "Mine").mkdir()
        stand = patch.multiple(start, _usual=lambda: {"home": self.base, "documents": self.base / "Mine"}, _drives=lambda: [self.base])
        stand.start()
        self.addCleanup(stand.stop)
        self.page = Browser().__enter__()
        self.addCleanup(self.page.__exit__)

    def element(self, text: str, where: str) -> str:
        return f"[...document.querySelectorAll({json.dumps(where)})].filter(e => (e.offsetParent !== null || e.closest('dialog')) && (e.innerText.trim() === {json.dumps(text)} || e.matches('label, .review-answer') && e.innerText.trim().startsWith({json.dumps(text)})))"

    def press(self, text: str, where: str = "dialog[open] button, #page button, #page a, #page label", *, last: bool = False) -> None:
        found = f"{self.element(text, where)}.at({-1 if last else 0})"
        self.page.wait(f"!!({found}) && !({found}).disabled")
        self.page.js(f"((e) => {{ e.focus(); e.click(); }})({found})")
        self.settle()

    def settle(self) -> None:
        """What a button does can ask several times. It is done when nothing was asked for a moment. A person needs longer than that to read."""
        self.page.wait("!globalThis.asked && performance.now() - globalThis.answered > 100 && document.body.dataset.ready && !document.querySelector('#page[aria-busy=true]') && !document.querySelector('#work .working')", 60)

    def write_(self, label: str, value: str) -> None:
        self.page.wait(f"globalThis.field = {self.element(label, 'label')}.map(x => x.control).find(Boolean)")
        self.page.js(f"((e) => {{ e.focus(); e.value = {json.dumps(value)}; for (const x of ['input', 'change']) e.dispatchEvent(new Event(x, {{ bubbles: true }})); }})(globalThis.field)")

    def folder(self, name: str) -> None:
        entry = f"[...document.querySelectorAll('dialog[open] li button')].find(x => x.querySelector('bdi').textContent === {json.dumps(name)})"
        self.page.wait(f"!!({entry})")
        self.page.js(f"({entry}).click()")
        self.page.wait(f"document.querySelector('dialog[open] input').value.endsWith({json.dumps(name)})")

    def person(self, name: str) -> None:
        self.page.click("#own")
        self.write_(self.t("app.person"), name)
        self.page.wait(f"document.querySelector('#said').innerText.includes({json.dumps(self.t('app.person.saved'))})")
        self.page.press("Escape")
        self.settle()

    def t(self, key: str) -> str:
        return TEXTS[self.language][key]

    def do_(self, kind: str, key: str, *given: str) -> None:
        text = self.t(key)
        if kind == "place":
            self.press(text, "#side a")
        elif kind == "see":
            self.page.wait(f"document.querySelector('#page').innerText.includes({json.dumps(text)})")
        elif kind == "add":
            self.press(text)
            self.folder("Library")
            self.folder(*given)
        elif kind == "add again":
            self.press(self.t("start.documents.add"))
            self.folder("Help")  # The list opens where the folder before was chosen.
            self.press(self.t("start.pick.take"))
            self.press(text)
        elif kind == "tick":
            self.page.js("[...document.querySelectorAll('#page label')].find(x => x.innerText.trim().endsWith('Rules')).click()")
            self.press(text)
        elif kind == "speak":
            if self.language == "ar":
                for tag in ("ar", "en"):
                    self.page.js(f"document.querySelector('#page input[value={tag}]').click()")
            self.assertEqual(self.page.js("[...document.querySelectorAll('#page input:checked')].map(x => x.value)"), [self.language])
            self.press(text)
        elif kind == "call":
            self.write_(self.t("start.place.name"), "Library check")
            self.press(text)
        elif kind == "reason":
            self.write_(self.t("review.reason"), "Because")
            self.press(text)
        elif kind == "person":
            self.person(*given)
        elif kind == "change":
            path = self.base / "Library/Help/loans.txt"
            path.write_text(path.read_text(encoding="utf-8").replace("30", "21"), encoding="utf-8")
            self.press(text)
        elif kind == "write":
            self.write_(text, *given)
        elif kind in ("press", "last"):
            self.press(text, last=kind == "last")

    def play(self, language: str) -> None:
        self.language = language
        self.home.set(language=language, person="Mona")
        rule, help_ = re.findall(r"(?s)```text\n(.+?)\n```", GUIDES[language])
        self.write("Library/Rules/loans.txt", rule)
        self.write("Library/Help/loans.txt", help_)
        self.page.open(self.address("/help"))
        self.page.js("((ask) => { globalThis.asked = 0; globalThis.answered = 0; globalThis.fetch = (...x) => { asked += 1; return ask(...x).finally(() => { asked -= 1; answered = performance.now(); }); }; })(fetch)")
        self.settle()
        for number, step in enumerate(WAY):
            for what in step:
                try:
                    self.do_(*what)
                except AssertionError as problem:  # The first step that fails ends the way, so it is named.
                    raise AssertionError(f"{' '.join(what)} in {steps(GUIDES[language])[number]}: {problem}") from None
        self.settle()
        self.page.wait(f"location.hash.endsWith('/approve') && document.querySelector('#page').innerText.includes({json.dumps(self.t('approve.standing.current'))})")
        shown = self.page.text("#page")
        for expected in (self.t("approve.label.clean"), "Karim"):
            self.assertIn(expected, shown)
        self.assertEqual((self.base / "Library/Rules/loans.txt").read_text(encoding="utf-8"), rule)
        self.assertEqual(self.page.errors, [])

    def test_the_first_check_in_english(self):
        self.play("en")
        self.assert_places("en")

    def test_the_first_check_in_arabic(self):
        self.play("ar")
        self.assert_places("ar")

    def assert_places(self, language: str) -> None:
        """The part about the places has one heading for each place of a project, in the order of the list."""
        listed = self.page.js("[...document.querySelectorAll('#side ul')].map(x => [...x.querySelectorAll('a')].map(y => y.querySelector('span:not(.count)').innerText.trim()))")
        headings = re.findall(r"(?m)^### (.+)$", GUIDES[language].split("\n## ")[4])
        self.assertEqual(headings[:-1], [*listed[0], *listed[1]], "the last heading is about the places outside of a project")
        self.assertEqual([x for x in listed[2] if f"**{x}**" not in GUIDES[language]], [])


if __name__ == "__main__":
    unittest.main()
