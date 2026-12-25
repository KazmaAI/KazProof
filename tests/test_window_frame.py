"""The frame of the window and its building blocks in a real browser: look, keyboard, questions, long lists, work that is found again, several tabs, and quitting."""
from __future__ import annotations

import http.server
import json
from pathlib import Path
import re
import sys
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof import __version__
from kazproof.interfaces.window import home, server
from kazproof.interfaces.window.actions import Action
from kazproof.storage import store
from support.browser import CHROME, COMING, Browser, free, loaded
from support.project import source_toml
from support.window import WindowCase

STYLE = (server.WEB / "look.css").read_text(encoding="utf-8")
LEAST = 4.5  # contrast of text
SURFACES = ("page", "shell", "field")
PAIRS = [(x, y) for x in ("ink", "muted", "brand", "ok", "warn", "error", "none") for y in SURFACES] + [(x, "soft") for x in ("ink", "muted", "brand")] \
    + [(f"{x}-ink", x) for x in ("critical", "high", "medium", "low", "good", "decide", "info", "off")] + [("#FFFFFF", x) for x in ("accent", "accent-dark", "danger", "danger-dark")]
# Every text that somebody sees, with its color and the colors behind it.
WALK = """(() => {
  const read = (x) => { const [r, g, b, a = 1] = x.match(/[\\d.]+/g).map(Number); return [r, g, b, a]; }, found = {};
  for (const e of document.querySelectorAll('body *')) {
    if (![...e.childNodes].some((n) => n.nodeType === 3 && n.data.trim()) && !(e.matches('input, textarea') && (e.value || e.placeholder))) continue;
    if (e.closest('.unseen, .skip, noscript, option, svg') || !e.checkVisibility({ opacityProperty: true })) continue;
    let back = [0, 0, 0, 0], at = e;
    for (; at && back[3] < 1; at = at.parentElement) { const [r, g, b, a] = read(getComputedStyle(at).backgroundColor), rest = (1 - back[3]) * a; back = [back[0] + r * rest, back[1] + g * rest, back[2] + b * rest, back[3] + rest]; }
    const pair = [read(getComputedStyle(e, e.placeholder && !e.value ? '::placeholder' : null).color).slice(0, 3), back.slice(0, 3)];
    found[JSON.stringify(pair)] ??= `${e.tagName}.${e.className} ${(e.innerText || e.value || '').slice(0, 30)}`;
  }
  return found;
})()"""


def light(color) -> float:
    parts = [x / 255 for x in color]
    return sum(w * (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for w, x in zip((0.2126, 0.7152, 0.0722), parts))


def contrast(one, other) -> float:
    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def number(text: str) -> tuple[int, ...]:
    return tuple(int(text[n:n + 2], 16) for n in (1, 3, 5))


def colors() -> list[dict[str, str]]:
    """The three lists of colors: dark, light because of the system, and light by choice."""
    return [dict(re.findall(r"--([\w-]+): (#[0-9A-F]{6})", part)) for part in re.findall(r":root(?:\[data-look=\"\w+\"\])? \{ color-scheme.*?\}", STYLE, re.S)]


class LookTests(unittest.TestCase):
    def test_every_pair_can_be_read(self):
        dark, system, chosen = colors()
        self.assertEqual(system, chosen)
        self.assertLessEqual(system.keys(), dark.keys())
        for name, look in (("dark", dark), ("light", {**dark, **chosen})):
            for ink, back in PAIRS:
                self.assertGreaterEqual(contrast(number(look.get(ink, ink)), number(look[back])), LEAST, f"{name}: {ink} on {back}")
            for back in ("page", "shell", "field"):  # Without this line nobody with weak eyes sees where a field is.
                self.assertGreaterEqual(contrast(number(look.get("bound", look["edge"])), number(look[back])), 3, f"{name}: the border of a field on {back}")
        self.assertLess(contrast(number(dark["faint"]), number(dark["shell"])), LEAST)  # The calculation finds what is too weak.
        self.assertAlmostEqual(contrast((0, 0, 0), (255, 255, 255)), 21)

    def test_the_border_of_a_button_can_be_seen(self):
        """Without it a button looks like a line of text. The color is the one of a field, and the thinner lines of cards stay calm."""
        self.assertTrue(re.search(r"(?m)^button \{[^}]*border: 1px solid var\(--bound\)", STYLE))
        dark, _, chosen = colors()
        for look in (dark, {**dark, **chosen}):
            self.assertLess(contrast(number(look["edge"]), number(look["shell"])), 3)  # So the border was before.

    def test_the_names_that_areas_use_stay(self):
        """Pages of all areas use these classes. A new one of the frame begins with k-, so that it never meets one of an area, as `steps` once did."""
        given = set("bar below brand busy card cards choose coming command content count danger drop empty end facts field filters foot gap icon link mark more muted note over paged pages panel passages primary row rows scroll "
                    "signs skip small state sticks tag tick turns unseen view waits working".split())
        named = {name for part in re.findall(r"([^{}]+)\{", re.sub(r"/\*.*?\*/", "", STYLE, flags=re.S)) for name in re.findall(r"\.([a-zA-Z][\w-]*)", part)}
        self.assertEqual({x for x in named if not x.startswith("k-")}, given)

    def test_a_name_never_turns_a_title_to_the_other_edge(self):
        """An English name in the Arabic window keeps its own order in `bdi`, and the title stays where every title begins."""
        for path in server.WEB.rglob("*.js"):
            self.assertEqual(re.findall(r'el\("h[1-6]", \{[^{}]*dir: "auto"', path.read_text(encoding="utf-8")), [], path.name)

    def test_no_side_is_named_and_nothing_comes_from_elsewhere(self):
        for path in server.WEB.rglob("*.css"):
            code = path.read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"(?:margin|padding|border)-(?:left|right)|[^-\w](?:left|right):|text-align: (?:left|right)|float:", code), [], path.name)
            self.assertNotRegex(code, r"@import|url\(", path.name)


@unittest.skipUnless(CHROME, "needs Chrome or Edge")
class BrowserCase(WindowCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.browser = Browser()
        cls.addClassCleanup(cls.browser.__exit__)

    def setUp(self):
        super().setUp()
        self.configure(source_toml("policy"))
        self.project = self.known()
        self.home.set(language="en")
        self.page = self.browser.tab()
        self.addCleanup(self.page.close)

    def open(self, path: str = "/") -> None:
        self.page.open(self.address(path))
        self.page.wait("document.body.dataset.ready")

    def seen(self) -> list:
        return self.page.js("seen.splice(0)")

    def focus(self) -> str:
        return self.page.js("document.activeElement.innerText || document.activeElement.id || document.activeElement.tagName")

    def work(self, name: str = "slow", told: str = "Read 5 pages"):
        """An action that waits. Each `step()` stores one step, and `end()` lets it finish."""
        steps, ready = threading.Semaphore(0), threading.Event()
        over = []

        def call(context, given):
            context.tell("Reading b.md", 1, 4)
            ready.set()
            while True:
                steps.acquire(timeout=20)
                if over:
                    return {"found": 3}
                for listen in list(store.LISTENERS):
                    listen(told)
        self.window.actions[name] = Action(name, "", {}, call, long=True)

        def end():
            over.append(1)
            steps.release()
        self.addCleanup(end)
        return ready, steps.release, end

    def begin(self, name: str = "slow", title: str = "Check now") -> None:
        self.page.js(f"app.start({json.dumps(name)}, {{}}, {{ title: {json.dumps(title)} }}).then((x) => seen.push(x.result), (e) => seen.push([e.message, e.code])); 1")

    def quiet(self) -> None:
        self.assertEqual(self.page.errors, [])


class FrameTests(BrowserCase):
    def test_places_and_pages(self):
        self.open()
        self.assertEqual(self.page.js("[...document.querySelectorAll('#side a, #side button')].map((x) => x.innerText.trim())")[-2:], ["Help", "Quit KazProof"])
        self.page.click("#side a", "Help")
        self.page.wait("document.querySelector('h1')?.innerText === 'Help' && !document.querySelector('[aria-busy=true]')")
        self.assertEqual(self.page.js("[document.title, document.activeElement.tagName, document.querySelector('#side [aria-current]').innerText.trim()]"), ["Help · KazProof", "H1", "Help"])
        self.assertIn(__version__, self.page.text("main"))
        self.assertIn(str(self.home.place / home.FILE), self.page.text("main"))
        self.page.js("scrollTo(0, 300)")
        self.page.click("#side a", "Projects")
        self.page.wait("document.querySelector('h1').innerText === 'Projects' && scrollY === 0")
        self.page.js("history.back()")
        self.page.wait("document.querySelector('h1').innerText === 'Help' && scrollY > 250")  # Going back leads to the place where the person was.
        self.quiet()

    def test_a_new_address_does_not_make_the_former_page_the_next_one(self):
        """Between the change of the address and its event the former page is whole, not marked, and under the address of the next one. A test that waited just then read the wrong page."""
        self.open()
        now = f"[location.hash, document.querySelector('#page > [inert]') !== null, document.querySelector('h1').innerText, Boolean({COMING})]"
        self.assertEqual(self.page.js(now), ["#/", False, "Projects", False])
        self.assertEqual(self.page.js(f"(() => {{ location.hash = '/help'; return {now}; }})()"), ["#/help", False, "Projects", True])
        self.assertEqual(self.page.wait(now), ["#/help", False, "Help", False])
        self.page.js("history.back()")
        self.page.wait("document.querySelector('h1').innerText === 'Projects'")
        self.assertEqual(self.page.js(now)[1:], [False, "Projects", False])
        self.page.js("history.replaceState(history.state, '', '/#/help/more')")  # as lists write their filters into the address
        self.assertFalse(self.page.js(now)[3])
        self.quiet()

    def test_pages_that_do_not_exist(self):
        for path, words in (("/nothing", "There is no such page"), ("/project/0123456789abcdef", "not in your list"), ("/help/more", "Help")):
            self.open(path)
            self.assertIn(words, self.page.text("main"), path)
            self.assertEqual(self.page.js("document.querySelectorAll('main h1').length"), 1, path)  # what a screen reader looks for
        self.open("/nothing")
        self.page.click("main button", "Go to the start")
        self.page.wait("location.hash === '#/'")
        self.quiet()

    def test_a_page_that_cannot_be_shown(self):
        self.sample(self.page, "/sample/bad")
        self.assertIn("The file is not there any more", self.page.text("main"))
        self.assertIn("Nothing was changed", self.page.text("main"))
        self.assertNotIn("Check the stored data", self.page.text("main"))
        self.page.click("main button", "Try again")
        self.page.js("app.pages.some((x) => x.path.endsWith('/care')) || app.pages.push({ path: '/project/:project/care', title: 'app.show', project: true, show(root) { root.append(app.parts.title('Care')); } }); app.pages.push({ path: '/project/:project/bad', title: 'app.show', hidden: true, project: true, show() { throw new Error('It cannot be read'); } }); 1")
        self.page.js(f"app.go('/project/{self.project}/bad')")
        self.page.wait("document.querySelector('main').innerText.includes('It cannot be read')")
        self.page.click("main button", "Check the stored data")  # A project that cannot be read has a way out.
        self.page.wait(f"location.hash === '#/project/{self.project}/care'")

    def test_nothing_flickers(self):
        """The former page stays for a moment, and then the bar at the upper edge says that something comes."""
        self.sample(self.page, "/sample/steps")
        self.page.js("app.go('/sample/slow')")
        self.page.wait("document.querySelector('#page[aria-busy=true] > .coming')", early=True)
        self.assertTrue(self.page.js("Boolean(document.querySelector('.k-steps')) && document.querySelector('.content:not(.coming)').inert"))
        self.page.wait("!document.querySelector('.k-steps')", early=True)
        self.assertTrue(self.page.js("Boolean(document.querySelector('#page[aria-busy=true]'))"))
        self.page.wait("document.querySelector('h1')?.innerText === 'Slow' && !document.querySelector('#page[aria-busy=true]')")
        self.page.js("app.go('/sample/slow')")  # Who is faster than a page gets the last one.
        self.page.js("app.go('/help')")
        self.page.wait("document.querySelector('h1')?.innerText === 'Help'")
        time.sleep(1)
        self.assertEqual(self.page.js("[...document.querySelectorAll('h1')].map((x) => x.innerText)"), ["Help"])
        self.quiet()

    def test_the_last_page_that_was_asked_for_wins(self):
        """The answers can come in another order than the questions, and an old one can fail."""
        slow = "globalThis.real ??= app.ask; globalThis.late = %s; app.ask = async (name, given) => { const wait = name === 'projects.list' ? late.shift() : 0; if (wait) await new Promise((x) => setTimeout(x, Math.abs(wait))); if (wait < 0) throw new Error('old'); return real(name, given); }; 1"
        for first in (500, -500):
            self.sample(self.page, "/sample/steps")
            self.page.js(slow % f"[{first}]")
            self.page.js(f"app.go('/project/{self.project}')")
            time.sleep(0.05)
            self.page.js("app.go('/help')")
            self.page.wait("document.querySelector('h1')?.innerText === 'Help' && !document.querySelector('#page[aria-busy=true]')")
            time.sleep(0.7)
            self.assertEqual(self.page.js("[...document.querySelectorAll('h1, #side [aria-current]')].map((x) => x.innerText.trim())"), ["Help", "Help"], first)
            self.assertEqual(self.page.js("app.project + sessionStorage.getItem('project')"), "")
        self.sample(self.page, "/sample/steps")
        self.page.js(slow % "[0, 4000]")  # long enough for both looks below, also on a busy computer
        self.page.js("app.go('/sample/slow')")
        self.page.wait("document.querySelector('.coming')", early=True)
        self.page.js("app.go('/help')")
        time.sleep(0.35)
        self.assertTrue(self.page.js("Boolean(document.querySelector('.k-steps'))"))  # A page that nobody wants any more does not take the place.
        time.sleep(1)
        self.assertTrue(self.page.js("Boolean(document.querySelector('.k-steps') && document.querySelector('#page[aria-busy=true]'))"))  # Also when it is ready.
        self.page.wait("document.querySelector('h1')?.innerText === 'Help'")
        self.quiet()

    def test_projects(self):
        self.write("two/project.toml", (self.base / "project.toml").read_text(encoding="utf-8").replace("sample-help", "second-help"))
        other = self.known(self.base / "two/project.toml")
        self.sample(self.page, f"/project/{self.project}")
        self.assertIn("sample-help", self.page.text("header"))
        self.page.js("document.getElementById('projects').focus()")
        self.page.press("Enter")
        self.assertEqual(self.page.js("document.getElementById('projects').getAttribute('aria-expanded')"), "true")
        self.assertIn("second-help", self.focus())
        self.page.press("ArrowDown")
        self.assertEqual(self.focus(), "All projects")
        self.page.press("Escape")
        self.assertEqual(self.page.js("[document.activeElement.id, document.getElementById('projects').getAttribute('aria-expanded')]"), ["projects", "false"])
        self.page.press("Enter")
        self.page.press("Enter")
        self.page.wait(f"location.hash === '#/project/{other}' && document.querySelector('header').innerText.includes('second-help')")
        self.page.click("#side a", "Projects")
        self.page.wait("document.querySelector('h1')?.innerText === 'Projects'")
        self.assertIn("second-help", self.page.text("#side"))  # It stays open while the person looks elsewhere, also after loading the page again.
        self.page.do("Page.reload")
        self.page.wait("document.body.dataset.ready && document.querySelector('#side').innerText.includes('second-help')")
        self.home.forget(other)
        self.page.click("#side a", "Help")
        self.page.wait("!document.querySelector('#side').innerText.includes('second-help')")

    def test_no_two_places_have_one_name(self):
        for language in ("en", "ar"):
            self.home.set(language=language)
            self.sample(self.page, f"/project/{self.project}")
            names = self.page.js("[...document.querySelectorAll('#side a, #side button, header .drop > button, #menu')].map((x) => (x.querySelector('.count')?.remove(), x.textContent.trim()))")
            self.assertGreater(len(names), 7)
            self.assertEqual(sorted(names), sorted(set(names)), language)

    def test_how_much_waits(self):
        asked = []
        self.window.actions["core.waiting"] = Action("core.waiting", "", {"project": {"type": "string"}}, lambda context, given: asked.append(1) or {"waiting": 1234})
        self.sample(self.page, "/help")
        self.page.js("app.pages.some((x) => x.path === '/project/:project/review') || app.pages.push({ path: '/project/:project/review', title: 'app.show', project: true, show() {} }); app.go('/project/" + self.project + "/review'); 1")
        self.page.wait("document.querySelector('#side .count')")
        self.assertEqual(self.page.js("document.querySelector('#side .count').textContent"), "1,234 Waiting for a decision: 1,234")
        self.page.click("#side a", "Help")
        self.page.wait("document.querySelector('h1')?.innerText === 'Help'")
        self.assertTrue(self.page.js("Boolean(document.querySelector('#side .count'))"))
        self.assertEqual(len(asked), 1)  # Not with every page.

    def test_another_name_counts_on_the_page_that_is_open(self):
        """The page says who acts. It may not go on naming the person before."""
        self.open("/")
        asks = "document.querySelector('#page').innerText.includes('Your name in the history')"
        self.page.wait(asks)
        self.page.click("#own")
        self.page.fill("#person", "Omar")
        self.page.wait(f"!{asks}")
        self.open("/example")
        self.page.fill("#page input", "Mine")
        self.page.click("#own")
        self.page.fill("#person", "Rana")
        self.page.wait("document.querySelector('#said').innerText.includes('Your name is saved')")
        self.page.wait("!document.querySelector('#page[aria-busy=true]')")
        self.assertEqual((home.Home(self.home.place).person, self.page.js("document.querySelector('#page input').value")), ("Rana", "Mine"))  # What somebody typed is never lost for it.

    def test_settings(self):
        self.open("/help")
        self.page.click("#own")
        self.page.js("document.getElementById('person').focus()")
        self.page.do("Input.insertText", text="Omar")
        self.page.press("Escape")  # Whatever closes the list, a name that was typed is kept.
        self.page.wait("document.querySelector('#said').innerText.includes('Your name is saved')")
        self.assertEqual((home.Home(self.home.place).person, self.focus()), ("Omar", "Language and look"))
        self.assertEqual(self.page.js("document.querySelectorAll('header input, header select').length"), 0)  # A page never meets fields that nobody sees.
        self.page.click(".note button", "Close")
        self.page.click("#own")
        self.page.fill("#person", "Rana")
        self.page.wait("document.getElementById('person').value === 'Rana' && document.querySelector('#said').innerText.includes('Your name is saved')")
        self.assertEqual(home.Home(self.home.place).person, "Rana")
        self.page.fill("#person", "a\u0001b")
        self.page.wait("document.querySelector('#said [data-tone=error]')")
        self.page.js("document.getElementById('look').focus()")
        self.page.fill("#look", "light")
        self.page.wait("getComputedStyle(document.body).backgroundColor === 'rgb(255, 255, 255)'")
        self.page.wait("document.activeElement.id === 'look'")  # The list stays open, and the focus stays in it.
        self.page.fill("header select", "ar")
        self.page.wait("document.documentElement.dir === 'rtl' && document.querySelector('h1').innerText === 'المساعدة'")
        self.assertEqual(self.page.js("document.documentElement.lang"), "ar")
        self.open("/help")  # A new start knows it before the first picture.
        self.assertIn("&look=light&language=ar", self.address())
        self.assertEqual(self.page.js("[document.documentElement.dataset.look, document.documentElement.dir, location.hash]"), ["light", "rtl", "#/help"])
        self.quiet()

    def test_help_says_how_kazproof_ends(self):
        for language, told in (("en", ("A few minutes later KazProof ends by itself.", "it does not end by itself")), ("ar", ("ينتهي KazProof من تلقاء نفسه.", "فلا ينتهي من تلقاء نفسه"))):
            self.home.set(language=language)
            self.open("/help")
            for x in told:
                self.assertIn(x, self.page.text("#page"))
        self.quiet()

    def test_settings_that_cannot_be_read(self):
        self.home.problem = "the list of projects could not be read and begins anew"
        self.open()
        self.page.wait("document.querySelector('.note')?.innerText.includes('could not be read')")
        self.page.do("Page.reload")
        self.page.wait("document.body.dataset.ready")
        time.sleep(0.3)
        self.assertFalse(self.page.js("Boolean(document.querySelector('.note'))"))  # Told once.

    def test_a_narrow_window_with_a_project(self):
        ready, step, end = self.work()
        self.page.size(400)
        self.sample(self.page, f"/project/{self.project}")
        self.assertLess(self.page.js("document.querySelector('header').offsetHeight"), 70)  # One row.
        self.assertEqual(self.page.js("[...document.querySelectorAll('header > a, header .drop > button, #menu')].map((x) => x.innerText.trim())"), ["Menu", "KazProof", "sample-help", "Language and look"])
        self.begin()
        self.page.wait("document.querySelector('.working')?.checkVisibility()")
        self.page.click("#menu")
        self.assertEqual(self.page.js("document.getElementById('side').offsetWidth - document.documentElement.clientWidth"), 0)
        self.assertFalse(self.page.js("document.querySelector('.working').checkVisibility()"))  # It would cover the places.
        self.page.press("Escape")
        self.assertTrue(self.page.js("document.querySelector('.working').checkVisibility()"))

    def test_all_sizes_and_settings(self):
        for language in ("en", "ar"):
            self.home.set(language=language)
            for width in (1280, 640, 400, 320):  # 640 is a usual window with letters of 200 %.
                self.page.size(width)
                for path in ("/sample", "/sample/steps", "/help", "/"):
                    self.sample(self.page, path)
                    self.assertLessEqual(self.page.js("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 0, (language, width, path))
        self.page.size(400)
        self.assertFalse(self.page.js("document.getElementById('side').checkVisibility()"))
        self.page.click("#menu")
        self.assertTrue(self.page.js("document.getElementById('side').checkVisibility()"))
        self.page.js("document.querySelector('#side a').focus()")
        self.page.press("Escape")
        self.assertEqual(self.page.js("[document.getElementById('side').checkVisibility(), document.activeElement.id]"), [False, "menu"])
        self.page.click("#menu")
        self.page.click("#side a", "المساعدة")
        self.page.wait("!document.getElementById('side').checkVisibility()")
        self.page.dark(True, forced_colors="active", prefers_reduced_motion="reduce")
        self.sample(self.page)
        self.assertEqual(self.page.js("getComputedStyle(document.querySelector('.bar')).animationName"), "none")
        self.quiet()

    def test_every_text_can_be_read(self):
        """What is really used, on every page, in both looks, also in open lists and questions."""
        for look in ("dark", "light"):
            self.home.set(look=look)
            for path, act in (("/sample", ""), ("/sample", "document.getElementById('own').click(); app.say('Good'); [...document.querySelectorAll('details')].forEach((x) => { x.open = true; })"), ("/sample", "app.say('Bad', 'error')"),
                              ("/sample", "[...document.querySelectorAll('main button')].find((x) => x.innerText === 'Ask about danger').click()"), ("/sample/steps", ""), ("/help", ""), ("/", ""), ("/nothing", "")):
                self.sample(self.page, path)
                self.page.js(act or "1")
                found = self.page.js(WALK)
                self.assertGreater(len(found), 3)
                for pair, where in found.items():
                    self.assertGreaterEqual(round(contrast(*json.loads(pair)), 2), LEAST, f"{look} {path} {where} {pair}")
        self.page.js("document.body.append(Object.assign(document.createElement('p'), { innerText: 'weak', id: 'weak' })); document.getElementById('weak').style.color = '#c4c4c4'")
        self.assertLess(min(contrast(*json.loads(x)) for x in self.page.js(WALK)), LEAST)

    def test_the_first_picture_comes_quickly(self):
        """All parts are asked for together. A chain of requests would grow with every area."""
        best = 10_000
        for _ in range(3):
            self.open()
            best = min(best, self.page.js("performance.getEntriesByName('shown')[0].startTime"))
        self.assertLess(best, 1000)
        self.assertLess(len(self.page.js("performance.getEntriesByType('resource').map((x) => x.name)")), 45)
        last, first = self.page.js("(() => { const all = performance.getEntriesByType('resource').filter((x) => /[.]js$|texts/.test(x.name)); return [Math.max(...all.map((x) => x.startTime)), Math.min(...all.map((x) => x.responseEnd))]; })()")
        self.assertLess(last, first + 500)


class PartTests(BrowserCase):
    def setUp(self):
        super().setUp()
        self.sample(self.page)
        self.press = lambda text: self.page.click("main button, dialog button, dialog summary", text)

    def test_marked_differences(self):
        cases = [("", ""), ("a", ""), ("", "a"), ("same", "same"), ("A book is returned within 21 days.", "A book is returned within 30 days."), ("one two three", "one 2 3 three"), ("a b c d", "a x y d"), ("a b", "a new b"), ("  a  b", "a b  "),
                 ("يُعاد الكتاب خلال 21 يومًا.", "يُعاد الكتاب خلال 30 يومًا."), ("x " * 3000, "y " * 3000), ("line\nline two", "line\n\nline 2"), ("<b>a</b>", "<i>a</i>")]
        for left, right in cases:
            found = self.page.js(f"app.parts.differ({json.dumps(left)}, {json.dumps(right)})")
            with self.subTest(left[:30]):
                self.assertEqual("".join(x for kind, x in found if kind != "new"), left)
                self.assertEqual("".join(x for kind, x in found if kind != "gone"), right)
                self.assertEqual(self.page.js(f"['before', 'after'].map((x) => app.parts.el('p', {{}}, app.parts.marked({json.dumps(found)}, x)).textContent)"), [left, right])
        self.assertEqual(self.page.js("app.parts.el('p', {}, app.parts.marked([['new', ' two  ']])).innerHTML"), " <ins>two</ins>  ")
        self.assertEqual(self.page.js("app.parts.el('p', {}, app.parts.marked([['new', 'a' + ' '.repeat(3e5) + 'b']])).textContent.length"), 300002)  # A strange document does not stop the page.
        self.assertEqual(self.page.js("app.parts.differ('within 21 days', 'within 30 days')"), [["same", "within "], ["gone", "21"], ["new", "30"], ["same", " days"]])
        self.assertEqual(self.page.js("app.parts.differ('a b c d', 'a x y d')"), [["same", "a "], ["gone", "b c"], ["new", "x y"], ["same", " d"]])  # Words that changed together stay together.
        self.assertEqual(self.page.js("[document.querySelector('#both del').innerText, getComputedStyle(document.querySelector('#both del'), '::before').content, getComputedStyle(document.querySelector('#both ins')).textDecorationLine, document.querySelector('#both').textContent.includes('−')]"),
                         ["21", '"−" / ""', "underline", False])
        self.assertEqual(self.page.js("document.querySelectorAll('.passages figure blockquote[dir=auto]').length"), 5)

    def test_questions(self):
        self.press("Ask")
        self.assertEqual(self.focus(), "Accept")
        self.assertFalse(self.page.js("document.querySelector('dialog').innerText.includes('Only librarians')"))
        self.page.press("Enter")
        self.page.wait("!document.querySelector('dialog')")
        self.assertEqual((self.seen(), self.focus()), ([True], "Ask"))  # The focus goes back to the button.
        self.press("Ask about danger")
        self.assertEqual(self.focus(), "Cancel")
        for _ in range(4):
            self.page.press("Tab")
            self.assertTrue(self.page.js("document.activeElement === document.body || Boolean(document.activeElement.closest('dialog'))"))
        self.page.press("Escape")
        self.assertEqual(self.seen(), [False])
        self.press("Ask")
        self.page.js("location.hash = '#/help'")  # A question does not outlive its page.
        self.page.wait("!document.querySelector('dialog') && document.querySelector('h1').innerText === 'Help'")
        self.assertEqual(self.seen(), [False])
        self.quiet()

    def test_a_question_with_fields(self):
        self.press("Ask for a reason")
        self.assertEqual(self.page.js("document.activeElement.tagName"), "TEXTAREA")
        self.press("Dismiss")
        self.assertEqual(self.page.js("[document.querySelector('dialog [role=alert]').innerText.trim(), document.activeElement.getAttribute('aria-invalid')]"), ["✕ Fill in this field: Reason", "true"])
        self.assertEqual(self.seen(), [])
        self.page.fill("dialog textarea", " <b>It is right</b> ")
        self.press("Dismiss")
        self.page.wait("!document.querySelector('dialog')")
        self.assertEqual(self.seen(), [{"reason": "<b>It is right</b>", "until": ""}])
        self.press("Ask for a reason")
        self.press("Cancel")
        self.assertEqual(self.seen(), [None])

    def test_long_lists(self):
        first = "document.querySelector('.paged .rows li').innerText"
        self.page.click(".pages button", "Next")
        self.page.wait(f"{first}.startsWith('Thing 11')")
        self.page.click(".pages button", "Next")
        self.page.wait(f"{first}.startsWith('Thing 21')")
        self.assertEqual(self.focus().strip(), "Previous")  # The button that was pressed cannot be used any more.
        self.assertEqual(self.page.js("[document.querySelector('.pages p').innerText, document.querySelector('.pages').lastChild.disabled, document.querySelectorAll('.rows li').length]"), ["21 to 23 of 23", True, 3])
        self.page.fill(".filters input[type=search]", " book ")
        self.page.wait(f"{first}.startsWith('Thing 1')")
        self.assertEqual(self.seen(), [{"text": "book", "kind": "", "open": False}])
        self.page.fill(".filters select", "b")
        self.page.click(".filters input[type=checkbox]")
        self.assertEqual(self.seen()[-1], {"text": "book", "kind": "b", "open": True})
        self.page.click(".filters button", "Show all")
        self.assertEqual(self.seen(), [{"text": "", "kind": "", "open": False}])
        self.assertEqual(self.page.js("[document.querySelector('.filters button').hidden, document.querySelector('.filters input').value]"), [True, ""])
        self.press("Take all away")
        self.page.wait("document.querySelector('.paged .empty')")
        self.assertTrue(self.page.js("document.querySelector('.pages').hidden"))
        self.press("Check now")
        self.assertEqual(self.seen(), ["check"])

    def test_a_button_of_an_area_keeps_its_own_shape(self):
        self.page.js("document.querySelector('.content').prepend(app.parts.el('div', { id: 'own-list' }, app.parts.button('Short'))); Object.assign(document.querySelector('#own-list button').style, { display: 'flex', width: '100%', textAlign: 'start' })")
        self.assertLess(self.page.js("(() => { const b = document.querySelector('#own-list button'), r = document.createRange(); r.selectNodeContents(b); return r.getBoundingClientRect().left - b.getBoundingClientRect().left; })()"), 30)

    def test_small_things(self):
        self.page.js("navigator.clipboard.writeText = async (x) => { seen.push(x); }; document.querySelector('.command button').click()")
        self.page.wait("document.querySelector('.command button').innerText.trim() === 'Copied'")
        self.assertEqual(self.seen(), ["kazproof app"])
        self.page.js("navigator.clipboard.writeText = async () => { throw new Error('no'); }; document.querySelector('.command button').click()")
        self.page.wait("document.querySelector('.command button').innerText.trim() === 'Not copied'")
        self.page.js("document.querySelector('.content').append(app.parts.button('Slow', app.attempt(async () => { await new Promise((x) => setTimeout(x, 100)); seen.push('slow'); })))")
        self.press("Slow")
        self.page.wait("seen.length && !document.querySelector('main button:disabled:focus') && document.activeElement.innerText === 'Slow'")  # A button that waited has the focus again.
        self.seen()
        self.assertFalse(self.page.js("document.querySelector('.more').innerText.includes('Only asked')"))
        self.page.js("document.querySelector('.more').open = true")
        self.page.wait("document.querySelector('.more').innerText.includes('Only asked')")
        for bad in ("innerHTML", "onclick", "srcdoc", "outerHTML"):
            with self.assertRaises(RuntimeError):
                self.page.js(f"app.parts.el('p', {{ {bad}: 'x' }})")
        self.press("Say good")
        self.page.wait("document.getElementById('told').textContent === 'It is saved'")
        self.press("Say bad")
        self.page.wait("document.getElementById('alarm').textContent === 'It could not be saved' && document.querySelectorAll('.note').length === 1")

    def test_parts_of_a_page_and_the_way_back(self):
        self.page.js("document.querySelector('.content').prepend(app.parts.back('Back to the list', '/help'), app.parts.tabs('Parts of the sample', [['One', '/sample', true], ['Two', '/help', false]]))")
        self.assertEqual(self.page.js("[...document.querySelectorAll('.k-tabs a')].map((x) => [x.innerText, x.getAttribute('href'), x.getAttribute('aria-current')])"), [["One", "#/sample", "page"], ["Two", "#/help", None]])
        self.assertEqual(self.page.js("[document.querySelector('nav.k-tabs').getAttribute('aria-label'), document.querySelectorAll('.k-back .icon').length]"), ["Parts of the sample", 1])
        self.page.click(".k-tabs a", "Two")
        self.page.wait("document.querySelector('h1').innerText === 'Help'")

    def test_a_filter_with_a_long_name_stays_in_the_window(self):
        self.page.js("document.querySelector('.content').prepend(app.parts.el('div', { class: 'filters' }, app.parts.el('label', {}, app.parts.el('span', {}, 'Document'), app.parts.select([['a', 'documents/' + 'a rather long folder name '.repeat(6)]], 'a'))))")
        for language in ("ltr", "rtl"):
            self.page.js(f"document.documentElement.dir = '{language}'")
            for width in (320, 480, 720):
                self.page.size(width)
                self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), width, language)

    def test_a_note_covers_no_button_and_stays_with_its_page(self):
        room = "['said', 'work'].every((x) => { const high = document.getElementById(x).offsetHeight; return (document.documentElement.style.getPropertyValue(`--${x}`) || '0px') === (high ? `${high + 24}px` : '0px'); })"  # It comes with the next picture. Whoever scrolls down before is not at the end.
        for width in (1280, 360):
            self.page.size(width, 700)
            for sticks in ("foot sticks", "foot"):
                self.page.js(f"document.getElementById('own-foot')?.remove(); document.querySelector('.content').append(app.parts.el('div', {{ id: 'own-foot', class: '{sticks}' }}, app.parts.button('Save it')))")
                self.page.js("app.say('It could not be saved. '.repeat(6), 'error'); document.getElementById('work').replaceChildren(app.parts.el('section', { class: 'working' }, app.parts.button('Stop it')))")
                self.page.wait(room)
                self.page.js("window.scrollTo(0, document.body.scrollHeight)")
                hit = "(() => { const all = [...document.querySelectorAll('#own-foot button, .note button, #work button')]; return all.map((x) => { const r = x.getBoundingClientRect(); return x.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); }); })()"
                until = time.monotonic() + 2  # The page can grow once more after it was scrolled. Whatever stays covered fails.
                while self.page.js(hit) != [True] * 3 and time.monotonic() < until:
                    time.sleep(0.05)
                self.assertEqual(self.page.js(hit), [True] * 3, (width, sticks))
                self.page.js("document.getElementById('work').replaceChildren(); document.querySelector('.note button').click()")
                self.page.wait(room)
        self.page.js("app.go('/help'); app.say('It is saved')")  # A page that opens because of it does not take it away.
        self.page.wait("document.querySelector('h1').innerText === 'Help' && document.querySelector('.note')")
        time.sleep(1.6)
        self.assertTrue(self.page.js("Boolean(document.querySelector('.note'))"))
        self.page.js("app.go('/')")
        self.page.wait("!document.querySelector('.note')", 3)

    def test_numbers_and_times(self):
        self.page.do("Emulation.setTimezoneOverride", timezoneId="Asia/Riyadh")
        moment = "2026-12-24T22:05:09Z"
        self.assertEqual(self.page.js(f"[app.number(1234567.5), app.size(999), app.size(1530000), app.lasting(3725), app.lasting(0), app.lasting(59.6), app.time('{moment}').innerText, app.time('{moment}', 'day').innerText, app.time('never').innerText]"),
                         ["1,234,567.5", "999 bytes", "1.5 MB", "1 hr 2 mins", "0 secs", "1 min", "2026-12-25 01:05", "2026-12-25", "never"])
        self.assertRegex(self.page.js(f"app.time('{moment}').title"), r"^Friday,? 25 December 2026 at 01:05:09 .+ \(2026-12-24T22:05:09Z\)$")
        self.page.js("app.language = 'ar'")
        self.assertEqual(self.page.js(f"[app.date('{moment}'), app.date('{moment}', true)]"), ["\u20662026-12-25 01:05\u2069", "\u20662026-12-25\u2069"])
        told = self.page.js(f"[app.number(1234567.5), app.size(1530000), app.lasting(3725), app.time(Date.now() - 7200000, 'ago').innerText, app.time('{moment}').title]")
        self.assertEqual((told[0], told[3]), ("1,234,567.5", "قبل ساعتين"))
        self.assertIn("2026", told[4])  # The calendar of the reports, also where another one is usual.
        self.assertNotRegex("".join(told), "[٠-٩]")

    def test_a_date_inside_of_a_sentence_stays_on_one_line(self):
        self.sample(self.page)
        self.page.js('''globalThis.broken = (own) => {
          let found = 0;
          for (let width = 60; width < 400; width += 7) {
            const p = document.createElement("p"), text = "Accepted until 2099-01-23 by the library, and looked at on 2099-01-24 17:05 again.";
            if (own) p.append(app.parts.el("span", {}, text)); else p.append(text);
            p.style.width = `${width}px`; document.querySelector(".content").prepend(p);
            const walk = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
            for (let n; (n = walk.nextNode());) for (const x of n.data.matchAll(/\\d{4}-\\d\\d-\\d\\d/g)) { const r = document.createRange(); r.setStart(n, x.index); r.setEnd(n, x.index + 10); if (new Set([...r.getClientRects()].map((y) => y.top)).size > 1) found++; }
            if (p.textContent !== text) throw new Error("the text is another one");
            p.remove();
          }
          return found;
        }; 1''')
        self.assertGreater(self.page.js("broken(false)"), 0)  # So the browser breaks it by itself.
        self.assertEqual(self.page.js("broken(true)"), 0)
        self.assertEqual(self.page.js("[app.parts.el('option', {}, 'until 2099-01-23'), app.parts.el('button', {}, '2099-01-23')].map((x) => x.childElementCount)"), [0, 0])
        self.assertEqual(self.page.js("app.parts.el('li', {}, 'a ', '2099-01-23', ' b').childNodes.length"), 3)  # What is one piece stays one piece, or a row would tear it apart.

    def test_dates_do_not_turn_around_between_arabic_words(self):
        """Measured where the browser really puts the first and the last sign."""
        self.home.set(language="ar")
        self.sample(self.page)
        self.page.js('''globalThis.order = (...inside) => {
          const p = app.parts.el("p", {}, ...inside); document.querySelector(".content").prepend(p);
          const walk = document.createTreeWalker(p, NodeFilter.SHOW_TEXT), all = [];
          for (let n; (n = walk.nextNode());) for (let i = 0; i < n.length; i++) if (/[0-9A-Z]/.test(n.data[i])) { const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + 1); all.push([r.getBoundingClientRect().left, n.data[i]]); }
          return all.sort((a, b) => a[0] - b[0]).map((x) => x[1]).join("");
        }; 1''')
        for value in ("2099-01-23", "2099-01-23 17:05", "3-5", "10/12", "1.5 MB"):
            with self.subTest(value):
                seen = re.sub("[^0-9A-Z]", "", value)
                self.assertEqual(self.page.js(f"order(app.t('app.now', {{ step: {json.dumps(value)} }}), ' ثم')"), seen)
        self.assertEqual(self.page.js("order('الآن: 2099-01-23')"), "23012099")  # So it would stand there without this.
        moment = self.page.js("new Date(2099, 0, 23, 17, 5).toISOString()")
        for call, seen in ((f"app.date('{moment}')", "209901231705"), (f"app.date('{moment}', true)", "20990123"), (f"app.time('{moment}')", "209901231705"), (f"app.time('{moment}', 'day')", "20990123")):
            self.assertEqual(self.page.js(f"order('حتى ', {call}, ' ثم')"), seen, call)
        self.assertEqual(self.page.js("[app.t('app.now', { step: '1,234' }), app.t('app.now', { step: app.lasting(3725) }), app.t('app.now', { step: 7 })].some((x) => /[\u2066-\u2069]/.test(x))"), False)  # One number needs nothing.
        self.page.js("app.language = 'en'")
        self.assertEqual(self.page.js("app.t('app.now', { step: '2099-01-23' })"), "Now: 2099-01-23")

    def test_steps(self):
        self.page.js("app.go('/sample/steps')")
        self.page.wait("document.querySelector('.k-steps h1')?.innerText === 'Documents'")
        self.press("Next")
        self.page.wait("document.querySelector('.k-steps [role=alert]').innerText.includes('Choose a folder first.')")
        self.page.fill("#folder", "bad")
        self.press("Next")
        self.page.wait("document.querySelector('.k-steps h1').innerText === 'What decides'")
        self.assertEqual(self.page.js("[document.activeElement.innerText, [...document.querySelectorAll('.k-steps ol button')].map((x) => x.textContent), document.querySelector('.k-steps [role=alert]').innerText]"),
                         ["What decides", ["✓1. Documents (done)", "●2. What decides (current step)", "○3. Name (not reached yet)"], ""])
        self.press("Next")
        self.page.wait("document.querySelector('.k-steps [role=alert]').innerText.includes('This folder cannot be read')")
        self.press("Back")
        self.page.wait("document.querySelector('#folder')?.value === 'bad'")
        self.page.fill("#folder", "good")
        self.page.js("document.querySelectorAll('.k-steps ol button')[1].click()")  # A step that was reached once is one press away.
        self.page.wait("document.querySelector('.k-steps h1').innerText === 'What decides'")
        self.press("Next")
        self.press("Create the project")
        self.page.wait("seen.length")
        self.assertEqual(self.seen(), [{"done": "good"}])
        self.quiet()

    def test_only_the_keyboard(self):
        """Every button that can be seen is reached with Tab, in the order of the page, and shows it."""
        self.open("/help")
        self.page.press("Tab")
        self.assertEqual(self.page.js("[document.activeElement.id, document.activeElement.getBoundingClientRect().top > 0]"), ["skip", True])
        self.page.press("Enter")
        self.page.wait("document.activeElement.id === 'page'")
        self.assertEqual(self.page.js("location.hash"), "#/help")
        self.page.press("Tab")
        self.assertEqual(self.page.js("document.activeElement.innerText.trim()"), "Copy")
        self.assertEqual(self.page.js("getComputedStyle(document.activeElement).outlineStyle"), "solid")
        self.page.press("Shift+Tab")
        self.assertEqual(self.page.js("document.activeElement.id"), "quit")


class WorkTests(BrowserCase):
    def test_what_runs_is_told_and_can_be_stopped(self):
        ready, step, end = self.work()
        self.sample(self.page)
        self.begin()
        self.assertTrue(ready.wait(10))
        self.page.wait("document.querySelector('.working progress')?.value === 1 && document.querySelector('.working').innerText.includes('1 of 4')")
        self.assertIn("Reading b.md", self.page.text(".working"))
        self.begin(title="And then")
        self.page.wait("document.querySelectorAll('.working').length === 2 && document.querySelectorAll('.working')[1].innerText.includes('before it has ended')")
        self.page.js("document.querySelectorAll('.working')[1].querySelector('button').click()")
        self.page.wait("seen.length")
        self.assertEqual(self.seen(), [["stopped before it began", 130]])
        self.page.js("document.querySelector('.working button').focus()")
        step()
        self.page.wait("document.querySelector('.working').innerText.includes('Last stored step: Read 5 pages')")
        self.assertEqual(self.focus(), "Stop")  # The box is changed and not made anew.
        self.page.press("Enter")
        self.page.wait("document.querySelector('.working').innerText.includes('The current step ends first')")
        step()
        self.page.wait("seen.length && !document.querySelector('.working')")
        self.assertEqual(self.seen()[0][1], 130)
        self.quiet()

    def test_the_last_step_is_told_in_arabic(self):
        self.home.set(language="ar")
        ready, step, end = self.work(told="Read 5 pages of help")
        self.sample(self.page)
        self.begin()
        self.assertTrue(ready.wait(10))
        step()
        self.page.wait("document.querySelector('.working').innerText.includes('آخر خطوة محفوظة')")
        self.assertIn("قُرئت صفحات من المصدر", self.page.text(".working"))
        end()
        self.page.wait("seen.length")
        self.quiet()

    def test_the_result_reaches_who_began_it(self):
        ready, step, end = self.work()
        self.sample(self.page)
        self.begin()
        self.assertTrue(ready.wait(10))
        self.page.js("app.go('/help')")  # It goes on beside other pages.
        self.page.wait("document.querySelector('h1').innerText === 'Help' && document.querySelector('.working')")
        end()
        self.page.wait("seen.length")
        self.assertEqual(self.seen(), [{"found": 3}])
        self.assertEqual(self.page.js("[document.querySelectorAll('.note, .working').length, sessionStorage.getItem('jobs')]"), [0, "[]"])

    def test_a_page_that_is_loaded_again_finds_its_work(self):
        ready, step, end = self.work()
        self.sample(self.page, "/help")
        self.begin(title="افحص <b>الآن</b>")
        self.assertTrue(ready.wait(10))
        self.page.do("Page.reload")
        self.page.wait("document.querySelector('.working h2')?.innerText === 'افحص <b>الآن</b>'")
        self.page.js("location.hash = '#/'")
        end()
        self.page.wait("document.querySelector('.note')?.innerText.includes('Finished: افحص')")
        self.page.click(".note button", "Show")
        self.page.wait("location.hash === '#/help' && !document.querySelector('.note')")

    def test_an_old_list_does_not_lose_new_work(self):
        """The page asks for all work, and before the answer is there somebody presses a button. The list does not know that work yet, and this does not mean that it is gone."""
        ready, step, end = self.work()
        self.sample(self.page)
        every, asked, go, late = self.window.jobs.every, threading.Event(), threading.Event(), []

        def slowly():
            found = every()
            if not late:
                late.append(found)
                asked.set()
                go.wait(20)
            return found
        self.addCleanup(go.set)
        with patch.object(self.window.jobs, "every", slowly):
            self.page.js("document.dispatchEvent(new Event('visibilitychange'))")  # Whoever comes back to the page lets it ask at once.
            self.assertTrue(asked.wait(20))
            self.begin()
            self.page.wait("document.querySelector('#work .working')")
            self.assertEqual(late, [[]])
            go.set()
            self.page.wait("document.querySelector('#work').innerText.includes('Reading b.md')")  # What the next list says.
            self.assertEqual(self.seen(), [])
            end()
            self.page.wait("seen.length")
        self.assertEqual(self.seen(), [{"found": 3}])
        self.quiet()

    def test_work_that_ends_while_the_page_is_away(self):
        ready, step, end = self.work()
        self.sample(self.page, "/help")
        self.begin()
        self.assertTrue(ready.wait(10))
        self.page.open("about:blank")
        end()
        while self.window.jobs.busy():
            time.sleep(0.01)
        self.page.open(f"http://127.0.0.1:{self.port}/")
        self.page.wait("document.querySelector('.note')?.innerText.includes('Finished: Check now')")
        self.page.do("Page.reload")
        self.page.wait("document.body.dataset.ready")
        time.sleep(0.5)
        self.assertFalse(self.page.js("Boolean(document.querySelector('.note'))"))  # Told once.

    def test_two_tabs(self):
        """A second tab gets the key from the first one, and sees and stops the same work."""
        ready, step, end = self.work()
        self.sample(self.page)
        self.begin()
        self.assertTrue(ready.wait(10))
        other = self.browser.tab()
        self.addCleanup(other.close)
        for key in ("", "#key=wrong&page=/help"):  # A link in another tab, and an address of an earlier start.
            other.open(f"http://127.0.0.1:{self.port}/{key}")
            other.wait("document.querySelector('.working h2')?.innerText === 'Check now'")
        self.assertEqual(other.js("document.querySelectorAll('.note').length"), 0)
        other.click(".working button", "Stop")
        self.page.wait("document.querySelector('.working').innerText.includes('The current step ends first')")
        step()
        self.page.wait("seen.length")
        other.wait("!document.querySelector('.working')")
        self.page.js("app.quit(); 1")
        self.page.click("dialog button", "Quit KazProof")
        for tab in (self.page, other):
            tab.wait("document.querySelector('h1').innerText === 'KazProof was ended' && !document.querySelector('#side')")
        self.assertTrue(self.window.over.wait(5))

    def test_quitting_while_work_runs(self):
        ready, step, end = self.work()
        self.sample(self.page, "/help")
        self.begin(title="A long check")
        self.assertTrue(ready.wait(10))
        self.page.click("main button", "Quit KazProof")
        self.page.wait("document.querySelector('dialog')?.innerText.includes('A long check')")
        self.assertIn("still running", self.page.text("dialog"))
        self.assertEqual(self.focus(), "Stay here")
        self.page.press("Enter")
        self.page.wait("!document.querySelector('dialog')")
        self.assertFalse(self.window.over.is_set())
        self.page.click("#quit")
        self.page.click("dialog button", "Quit KazProof")
        self.assertTrue(self.window.over.wait(5))
        self.page.wait("document.querySelector('h1').innerText === 'KazProof was ended'")

    def test_the_server_ends_during_work(self):
        ready, step, end = self.work()
        self.sample(self.page)
        self.begin()
        self.assertTrue(ready.wait(10))
        self.server.shutdown()
        self.server.server_close()
        for line in list(self.server.lines):
            self.server.shutdown_request(line)
        self.page.wait("seen.length")
        self.assertIn("KazProof was ended", self.seen()[0][0])
        self.assertIn("KazProof was ended", self.page.text("#gone"))
        self.page.js("app.go('/help')")
        self.page.wait("document.querySelector('main').innerText.includes('Try again')")
        self.server = server.listen(self.window, self.port)  # Started again at the same address: the page goes on by itself.
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()
        self.page.click("#gone button", "Try again")
        self.page.wait("document.getElementById('gone').innerText === '' && document.querySelector('h1').innerText === 'Help'")

    def test_an_address_that_is_pasted_into_an_open_page(self):
        self.open()
        self.page.js(f"location.href = {json.dumps(self.address('/help'))}")
        self.page.wait("document.querySelector('h1')?.innerText === 'Help'")
        self.assertNotIn(self.window.key, self.page.js("location.href"))

    def test_the_address_of_a_terminal(self):
        """It works once, also if it is pasted into a page of an earlier start, and the key gets into no address and no history."""
        address = self.window.address("/help", patient=True)
        self.page.open(f"http://127.0.0.1:{self.port}/#/open")
        self.page.wait("document.querySelector('main').innerText.includes('earlier start')")
        self.page.js(f"location.href = {json.dumps(address)}")
        self.page.wait("document.querySelector('h1')?.innerText === 'Help'")
        kept = [x["url"] for x in self.page.do("Page.getNavigationHistory")["entries"]]
        self.assertFalse(any(self.window.key in x for x in kept), kept)
        self.page.js("sessionStorage.clear()")
        for language, words in (("en", "works only once, and some only for two minutes. Open KazProof again"), ("ar", "وبعضها لمدة دقيقتين فقط. افتح KazProof من جديد")):
            self.page.open("about:blank")
            self.page.open(address.replace("language=en", f"language={language}"))
            self.page.wait(f"document.querySelector('main')?.innerText.includes({json.dumps(words)})")
            self.assertNotIn("earlier start", self.page.text("main"))
            self.assertNotIn(self.window.key, self.page.js("location.href + JSON.stringify(sessionStorage)"))

    def test_what_another_program_left_at_the_same_port(self):
        """Its pages can leave a program in the browser that answers for this address ever after. With a port that a person chose, KazProof removes it before it says the word."""
        left = (b"self.addEventListener('install', () => self.skipWaiting()); self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));"
                b"self.addEventListener('fetch', (e) => { if (e.request.mode === 'navigate') e.respondWith(new Response(`<!doctype html><title>other</title>OTHER PROGRAM`, { headers: { 'Content-Type': 'text/html' } })); });")

        class Other(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                data, kind = (left, "text/javascript") if self.path == "/left.js" else (b"<!doctype html><title>first</title>", "text/html")
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass
        port, address = free(), "http://127.0.0.1:{}/#/help"
        with http.server.ThreadingHTTPServer(("127.0.0.1", port), Other) as other:
            threading.Thread(target=other.serve_forever, args=(0.05,), daemon=True).start()
            self.page.open(f"http://127.0.0.1:{port}/")
            self.page.wait("document.title === 'first'")
            self.page.js("navigator.serviceWorker.register('/left.js').then(() => navigator.serviceWorker.ready).then(() => 1)")
            other.shutdown()
        own = server.listen(self.window, port)
        self.addCleanup(setattr, self.window, "port", self.port)
        self.addCleanup(setattr, self.window, "door", 0)
        first = server.door(self.window)
        for one in (own, first):
            threading.Thread(target=one.serve_forever, args=(0.05,), daemon=True).start()
            self.addCleanup(one.server_close)
            self.addCleanup(one.shutdown)
        self.page.open(address.format(port))
        self.page.wait("document.title === 'other'")  # A control: without the first stop it stands in the way.
        self.page.open(self.window.address("/help"))
        self.page.wait("document.querySelector('h1')?.innerText === 'Help'")
        self.assertTrue(self.page.js("location.href").startswith(f"http://127.0.0.1:{port}/#/help"))
        self.assertEqual(self.page.js("navigator.serviceWorker.getRegistrations().then((x) => x.length)"), 0)
        other = self.browser.tab()  # The window is open. A second start takes nothing from it.
        self.addCleanup(other.close)
        other.open(self.window.address("/new"))
        other.wait("document.body.dataset.ready && location.hash === '#/new'")
        self.page.js("location.reload()")
        self.page.wait("document.querySelector('h1')?.innerText === 'Help' && document.body.dataset.ready")
        kept = [x["url"] for x in self.page.do("Page.getNavigationHistory")["entries"]]
        self.assertFalse(any("once=" in x for x in kept), kept)

    def test_nobody_has_the_key(self):
        self.page.open(f"http://127.0.0.1:{self.port}/#key=wrong&page=/help")
        self.page.wait("document.querySelector('main').innerText.includes('earlier start')")
        self.assertNotIn(str(self.base), self.page.text())

    def test_files(self):
        token = self.window.offer(self.write("report.html", "<!doctype html><style>p{color:rgb(1, 2, 3)}</style><p>A report</p><script>parent.document.title = 'taken'; document.body.append('ran')</script>"), "report.html")
        self.sample(self.page)
        self.page.js(f"(async () => {{ const frame = await app.view('{token}', 'Report'); frame.addEventListener('load', () => seen.push('loaded')); document.querySelector('.content').prepend(frame); }})()")
        self.page.wait("seen.length")
        self.assertEqual(self.page.js("[document.title, document.querySelector('iframe').title, document.querySelector('iframe').contentDocument]"), ["Details · KazProof", "Report", None])
        self.page.do("Browser.setDownloadBehavior", behavior="allow", downloadPath=str(self.base / "got"))
        self.page.js(f"app.save('{token}', 'report-1.html')")
        got = self.base / "got/report-1.html"
        self.assertEqual(loaded(got), (self.base / "report.html").read_bytes())
        with self.assertRaisesRegex(RuntimeError, "not offered any more"):
            self.page.js("app.file('nothing')")


if __name__ == "__main__":
    unittest.main()
