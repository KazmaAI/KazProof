"""The page "Work with an agent": it shows the same prompts as the console, in both languages, and sends them nowhere."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

from kazproof.app import prompting, starting
from kazproof.interfaces import cli
from kazproof.interfaces.window import clouds
from kazproof.interfaces.window.actions import PROJECT, start
from support import prompts
from support.browser import CHROME, Browser
from support.window import WindowCase, judging

WEB = ROOT / "src/kazproof/interfaces/window/web"
TEXTS = {x: json.loads((WEB / f"texts/agents.{x}.json").read_text(encoding="utf-8")) for x in prompting.LANGUAGES}
BOXES = "[...document.querySelectorAll('.told textarea')]"


class AgentsCase(WindowCase):
    def setUp(self):
        super().setUp()
        shutil.copytree(ROOT / "examples/backlog", self.base / "old")
        self.config = self.base / "old/project.toml"
        judging(self.config)
        for words in (["init"], ["audit"]):  # Only a project that was checked can be explained.
            self.home.set(person="Rana")
            cli.pressed(self.home, self.config, [*words, PROJECT])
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
                    if task not in ("explain", "judge"):
                        self.assertEqual(self.ask("agents.work", **self.folders(task=task, language=language, **more))["result"]["text"], self.console(*folders, "--task", task, *asked, language=language))

    def test_the_key_of_the_window_is_in_no_text(self):
        project = self.known(self.config)
        for told in (self.ask("agents.install", language="en", folder=str(self.release)), self.ask("agents.work", project=project, task="first", language="en"), self.ask("agents.work", **self.folders())):
            self.assertNotIn(self.window.key, json.dumps(told))
            self.assertNotIn("127.0.0.1", json.dumps(told))

    def test_a_damaged_package_is_no_wrong_choice(self):
        wheel = next(self.release.glob("*.whl"))
        wheel.write_bytes(wheel.read_bytes() + b"x")
        told = self.ask("agents.install", language="en", folder=str(self.release))
        self.assertEqual((told["problem"], "text" in told), ("damaged", False))
        self.assertIn("Do not install it", told["detail"])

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
            for task in set(prompting.TASKS) - {"judge"}:  # That one has a page of its own, see `test_window_judge`.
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

    def unfold(self) -> None:
        """The installation stands below the work and is closed, because KazProof runs here already."""
        self.page.wait("!!document.querySelector('.agents details.more')")
        self.page.click(".agents details.more summary")
        self.page.wait("!!document.querySelector('.agents details .told')")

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
            self.assertEqual(self.boxes(1), [self.console("work", self.config, language=language)])
            self.unfold()
            self.assertEqual(self.boxes(2), [self.console("work", self.config, language=language), self.console("install", language=language)])
            self.assertEqual(self.page.js("document.querySelectorAll('.told[aria-live], .told [aria-live]').length"), 0)  # No screen reader reads a whole text out by itself.
            self.assertEqual(self.page.js(f"{BOXES}.every((x) => x.readOnly && x.labels.length === 1)"), True)
            self.assertEqual(self.page.js("getComputedStyle(document.querySelector('.told textarea')).direction"), "rtl" if language == "ar" else "ltr")
            said = self.page.text("#page")
            for name in ("lead", "trust", "does", "never", "install.about", "work.never.decide", "border", "paste"):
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
        self.unfold()
        wanted = self.boxes(2)
        self.assertEqual(self.page.js("[...document.querySelectorAll('.told button')].map((x) => x.innerText.trim())"), [texts["agents.work.copy"], texts["agents.install.copy"]])
        self.page.js("globalThis.taken = []; navigator.clipboard.writeText = async (x) => { taken.push(x); }")
        for n in (0, 1):
            self.page.js(f"document.querySelectorAll('.told')[{n}].querySelector('button').click()")
        self.page.wait("taken.length === 2")
        self.assertEqual(self.page.js("taken"), wanted)
        self.page.wait(f"!document.querySelector('.told').innerText.includes({json.dumps(texts['agents.work.copy'])})")

    def test_no_earlier_text_can_be_copied_while_a_new_one_is_made(self):
        self.known(self.config)
        shutil.copytree(self.base / "old", self.base / "other")
        self.known(self.base / "other/project.toml")
        self.show()
        self.boxes(1)
        self.page.js("globalThis.usual = fetch; globalThis.fetch = async (...x) => { await new Promise((go) => setTimeout(go, 700)); return usual(...x); }")
        left = self.page.js("(() => { const s = document.querySelector('.agents select'); s.selectedIndex = 1 - s.selectedIndex; s.dispatchEvent(new Event('change', { bubbles: true })); return document.querySelectorAll('.told textarea, .told button').length; })()")
        self.assertEqual(left, 0)
        self.assertEqual(len(self.boxes(1)), 1)

    def test_only_a_project_that_was_checked_can_be_explained(self):
        shutil.copytree(ROOT / "examples/backlog", self.base / "fresh")
        for config, tasks in ((self.config, ["first", "explain", "earlier"]), (self.base / "fresh/project.toml", ["first", "earlier"])):
            self.show(path=f"/agents/{self.known(config)}")
            self.page.wait(f"{BOXES}.length === 1 && {BOXES}[0].value.includes({json.dumps(config.as_posix())})")
            self.assertEqual(self.page.js("[...document.querySelectorAll('.agents input[type=radio]')].map((x) => x.value)"), tasks)

    def test_the_open_project_is_the_one_that_is_meant(self):
        """Somebody who opens another project does not notice that the text still names the former one."""
        shutil.copytree(self.base / "old", self.base / "other")
        other = self.base / "other/project.toml"
        ids = {x: self.known(x) for x in (other, self.config)}

        def go(path: str) -> None:
            self.page.js(f"location.hash = {json.dumps(path)}")
            self.page.wait(f"location.hash === {json.dumps('#' + path)} && !document.querySelector('#page[aria-busy=true]')")

        def meant(config: Path) -> None:
            go("/agents")
            self.page.wait(f"document.querySelector('.agents select')?.value === {json.dumps(ids[config])} && {BOXES}.length === 1 && {BOXES}[0].value.includes({json.dumps(config.as_posix())})")
        self.show(path=f"/project/{ids[self.config]}")
        meant(self.config)
        go(f"/project/{ids[other]}")
        meant(other)
        self.page.js(f"(() => {{ const s = document.querySelector('.agents select'); s.value = {json.dumps(ids[self.config])}; s.dispatchEvent(new Event('change', {{ bubbles: true }})); }})()")
        go("/help")
        meant(self.config)  # What was chosen here stays until another project is opened.

    def test_a_release_that_is_chosen(self):
        texts = self.show()
        self.unfold()
        self.boxes(1)
        self.page.click(".agents details .path button", texts["agents.choose"])
        self.take(self.release)
        self.page.wait(f"{BOXES}.length === 1 && {BOXES}[0].value.includes('--no-deps') && !{BOXES}[0].value.includes('RELEASE-FOLDER')")
        self.assertEqual(self.boxes(1)[0], self.console("install", self.release, language="en"))
        self.assertIn(texts["agents.sum"], self.page.text("#page"))
        self.page.fill(".agents details .path input", str(self.base / "old"))
        self.page.wait(f"document.querySelector('.agents details .told').innerText.includes({json.dumps(texts['agents.install.refused'])})")
        self.assertEqual(self.page.js("document.querySelector('.agents details .told').querySelectorAll('button, textarea').length"), 0)  # Nothing old is left to copy.
        wheel = next(self.release.glob("*.whl"))
        wheel.write_bytes(wheel.read_bytes() + b"x")
        self.page.fill(".agents details .path input", str(self.release))
        self.page.wait(f"document.querySelector('.agents details .told').innerText.includes({json.dumps(texts['agents.damaged'])})")

    def test_folders_without_a_project_and_an_earlier_audit(self):
        stand = patch.object(start, "_usual", lambda: {"home": self.base / "Kim"})
        stand.start()
        self.addCleanup(stand.stop)
        (self.base / "Kim").mkdir()
        texts = self.show()
        self.page.wait(f"document.querySelector('#page').innerText.includes({json.dumps(texts['agents.missing.folders'])})")
        for path in ("guide", "product"):
            self.page.click("[data-add]")
            self.take(self.base / "old" / path)
        names = self.page.js("[...document.querySelectorAll('.agents ul.rows input[type=checkbox]')].map((x) => x.getAttribute('aria-label'))")
        self.assertEqual([texts["agents.folders.decides"] in x for x in names], [True, True])
        self.assertEqual(["guide" in names[0], "product" in names[1]], [True, True])
        self.page.js("document.querySelectorAll('.agents ul.rows input[type=checkbox]')[1].click()")
        self.page.js("[...document.querySelectorAll('.agents .path input')].at(-1).id = 'place'")
        self.assertEqual(self.page.js("document.querySelector('#place').value"), str(self.base / "Kim/KazProof"))
        self.page.fill("#place", str(self.base / "OneDrive"))
        cloud = json.loads((WEB / "texts/start.en.json").read_text(encoding="utf-8"))["start.place.cloud"].replace("{service}", "OneDrive")
        self.page.wait(f"document.querySelector('.agents').innerText.includes({json.dumps(cloud)})")
        self.page.fill("#place", str(self.base))
        place = self.base / "KazProof-check"
        words = ["work", "--documents", self.base / "old/guide", "--decided-by", self.base / "old/product", "--language", "en", "--place", place, "--permissions", self.home.permissions_place(place / starting.FILE)]
        self.page.wait(f"{BOXES}.at(-1)?.value.includes({json.dumps(place.as_posix())})")
        self.assertEqual(self.boxes(1)[0], self.console(*words, language="en"))
        self.page.js("document.querySelector('.agents input[value=earlier]').click()")
        self.page.wait(f"document.querySelector('#page').innerText.includes({json.dumps(texts['agents.missing.earlier'])})")
        self.page.js("[...document.querySelectorAll('.agents .path button')].at(-1).click()")
        self.take(self.base / "old/audit")
        self.page.wait(f"{BOXES}.length === 1 && {BOXES}[0].value.includes('--dry-run')")
        self.assertEqual(self.boxes(1)[0], self.console(*words, "--task", "earlier", "--earlier", self.base / "old/audit", language="en"))
        self.assertEqual(self.page.errors, [])

    def test_other_folders_bring_another_place_until_somebody_chooses_one(self):
        with patch.object(clouds, "proposed", lambda own, folders, *more: self.base / f"for {len(folders)}"):
            self.show()
            self.page.wait("!!document.querySelector('[data-add]')")
            seen = []
            for path in ("guide", "product", "audit"):
                self.page.click("[data-add]")
                self.take(self.base / "old" / path)
                self.page.wait(f"document.querySelectorAll('.agents ul.rows li').length === {len(seen) + 1}")
                seen.append(Path(self.page.js("[...document.querySelectorAll('.agents .path input')].at(-1).value")).name)
                if len(seen) == 2:
                    self.page.js("[...document.querySelectorAll('.agents .path input')].at(-1).id = 'place'")
                    self.page.fill("#place", str(self.base / "chosen"))
        self.assertEqual(seen, ["for 1", "for 2", "chosen"])

    def test_the_task_with_the_keyboard(self):
        self.known(self.config)
        self.show()
        self.boxes(1)
        self.page.js("document.querySelector('.agents input[value=first]').focus()")
        self.page.press("ArrowDown")
        self.page.wait(f"{BOXES}.length === 1 && {BOXES}[0].value === {json.dumps(self.console('work', self.config, '--task', 'explain', language='en'))}")
        self.page.wait("document.activeElement.value === 'explain'")

    def test_ways_to_the_page(self):
        for language in prompting.LANGUAGES:
            texts = self.show(language, "/")
            self.assertEqual(self.page.js(f"[...document.querySelectorAll('nav a')].filter((x) => x.innerText.trim() === {json.dumps(texts['agents.title'])}).length"), 0)  # The page of the AI judge has this place, and it leads here.
            self.page.click("#page button", texts["agents.title"])
            self.page.wait("location.hash === '#/agents' && !!document.querySelector('.agents .told')")
            self.show(language, f"/project/{self.known(self.config)}/judge")
            self.page.click("#page .judge-texts a")
            self.page.wait("location.hash === '#/agents' && !!document.querySelector('.agents .told')")


if __name__ == "__main__":
    unittest.main()
