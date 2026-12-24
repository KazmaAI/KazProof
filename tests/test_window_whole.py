"""Nothing that a person does in the console is silently missing in the window, and each button does what its kind promises."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

from kazproof.interfaces.window import server
from kazproof.interfaces.window.actions import PROJECT, Action, option, words
from support import whole
from support.browser import CHROME, Browser
from support.causes import CauseCase
from support.project import source_toml
from support.script import HOLE, Script
from support.whole import Closed, Pressed, Watch
from support.window import WindowCase

# Commands without a button, each with its reason. Whoever adds a button takes its command out of this list.
BUILD = "It is for a build machine, which has no person who could press a button."
AGENT = "It is for an agent, which works without a window."
OLD = "It reads the folder of an earlier audit without a project. The window imports such a folder and shows it then."
SENDS = "It needs a permission file that is written by hand, and it sends sentences of the documents to a provider."
RUNS = "It needs a permission file that is written by hand, and it runs programs that stand in the documents."
TRIAL = "It measures how good a model is, with cases and labels that are written by hand, before anybody works with it."
CONSOLE = {
    "app": "It opens the window itself.",
    "verify": OLD, "gate": OLD, "find": OLD, "focus": OLD,
    "doctor": "The overview calls the same function and shows what it says about the project file.",
    "snapshot": "Each check reads the documents first, so there is no step for a person in between.",
    "extract": "Each check finds the statements in the documents that it read, so there is no step for a person in between.",
    "sources": "The list of the documents shows what was read of each source and what was not.",
    "claims": "It reads a file that is written by hand in an editor. In the window a person links one piece of evidence to a statement.",
    "review list": "The list of the review shows the same statements and can search them.",
    "next": "The review shows the same pieces of work one after the other.",
    "explain": "The page of a statement shows its evidence, its history and the possible answers.",
    "uses": "It tells what a change would touch before anybody makes it. After a change, the effects are shown with a button.",
    "access": "The settings show who may read a source, and the care of the project removes the copies.",
    "reference": "It writes tables of a manual out of the code of a program, which is work in an editor.",
    "connector status": "It is for whoever writes a connector to another system.",
    "connector check": "It is for whoever writes a connector to another system.",
    "change check": BUILD, "change comment": BUILD,
    "agent serve": AGENT, "agent skill": AGENT,
    **dict.fromkeys(("assist check", "assist show", "assist run", "assist list", "assist accept", "assist dismiss", "assist usage"), SENDS),
    **dict.fromkeys(("example list", "example show", "example run"), RUNS),
    **dict.fromkeys(("trial lock", "trial run", "trial score"), TRIAL),
}
# Actions that are asked and keep something: the name of the person and the list of projects, never anything of a project.
OWN = dict.fromkeys(("person.set", "projects.open", "projects.forget"), "home/window.json")


def told(problems: list[str]) -> str:
    return "\n" + "\n".join(problems)


class WindowTests(WindowCase, CauseCase):
    """The window as it is, with a project in which something waits on every page."""

    seen: dict[str, Pressed] = {}

    def pressed(self) -> dict[str, Pressed]:
        if not WindowTests.seen:
            WindowTests.seen = whole.pressed(self.window, self.base, self.known())
        return WindowTests.seen

    def setUp(self):
        super().setUp()
        self.home.set(person="Rana Test")

    def fill(self) -> None:
        self.evaluate()
        self.cli("baseline", "freeze", self.config, "--reason", "To compare with it", "--actor", "rana", code=None)
        first = json.loads(self.cli("group", "list", self.config, "--json", code=None))["result"]["proposals"][0]["id"]
        cause = json.loads(self.cli("group", "confirm", self.config, first, "--reason", "One setting", "--actor", "rana", "--json", code=None))["result"]["causes"][0]["id"]
        self.cli("fix", "propose", self.config, cause, "--actor", "lee", code=None)
        if "settings change" in whole.known_commands():
            self.cli("settings", "change", self.config, "--with", self.write("new.toml", self.config.read_text(encoding="utf-8") + "# Checked every month\n"))

    def test_each_command_has_a_button_or_a_reason(self):
        problems = whole.commands_missing(whole.known_commands(), self.pressed(), CONSOLE)
        self.assertEqual(problems, [], told(problems))

    def test_what_is_asked_changes_nothing(self):
        seen = self.pressed()
        self.fill()
        tried, harmless = whole.asked(self.window, self.base, self.known())
        problems = whole.changes_wrong(self.window.actions, seen, tried, harmless, OWN)
        self.assertEqual(problems, [], told(problems))

    def test_pages_and_actions_know_each_other(self):
        problems = whole.names_wrong(Script.of(server.WEB), self.window.actions)
        self.assertEqual(problems, [], told(problems))

    def test_each_page_can_be_reached(self):
        problems = whole.ways_wrong(Script.of(server.WEB))
        self.assertEqual(problems, [], told(problems))


def one_of(*values: str) -> dict[str, object]:
    return {"type": "string", "enum": list(values)}


def pages(*rows: str) -> str:
    return "export const pages = [" + ", ".join(rows) + "];\n"


def page(path: str, show: str, *given: str) -> str:
    return "{ " + ", ".join([f'path: "{path}"', 'title: "x"', *(["project: true"] if ":project" in path else []), *given, f"show: {show}"]) + " }"


class MadeUpTests(WindowCase):
    """Each check with small areas that somebody made up, once as they should be and once with a mistake."""

    def setUp(self):
        super().setUp()
        self.configure(source_toml("policy"))
        self.write("policy/a.md", "# A\n\nA book is returned within 21 days.\n")
        self.project = self.known()
        self.home.set(person="Rana Test")

    def offer(self, *actions: Action) -> dict[str, Action]:
        self.window.actions = {a.name: a for a in actions}
        return self.window.actions

    def press(self, *actions: Action) -> dict[str, Pressed]:
        return whole.pressed(self.window, self.base, self.project, self.offer(*actions))

    # Commands

    def test_a_command_is_found_by_pressing_the_button(self):
        def way(context, given):
            if not given.get("kind"):
                return context.run("inbox", PROJECT)
            seen = context.run("statements", PROJECT)
            if given["kind"] == "rare" and seen.result["total"] > 3 and not seen.result["gaps"]:
                return context.run("review", "accept", PROJECT, given["id"], option("--reason", given.get("reason", "x")), option("--actor", context.actor))
            return context.run("import", PROJECT, given["folder"], "--dry-run")
        action = Action("made.way", "x", {"project": words("ID of the project"), "kind": one_of("usual", "rare"), "id": words("ID"), "reason": words("x"), "folder": words("Whole path of a folder")}, way, ("project", "id", "folder"))
        seen = self.press(action)["made.way"]
        self.assertEqual(seen.unknown, set())
        self.assertIn(("inbox", False), seen.runs)
        self.assertIn(("review accept", False), seen.runs, "it lies behind two answers of another command")
        self.assertIn(("import", True), seen.runs)
        self.assertNotIn(("import", False), seen.runs)

    def test_a_command_is_missing_or_has_a_reason(self):
        known, seen = {"inbox", "import", "gate"}, {"made.look": Pressed(runs={("inbox", False)}), "made.try": Pressed(runs={("import", True)})}
        why = "It is only for a build machine."
        self.assertEqual(whole.commands_missing(known, {**seen, "made.take": Pressed(runs={("import", False)})}, {"gate": why}), [])
        for table, said in (({}, "kazproof gate: no button runs it"), ({"gate": why}, "kazproof import: no button runs it"), ({"gate": why, "import": why, "inbox": why}, "made.look runs it"),
                            ({"gate": why, "import": why, "old": why}, "kazproof old: it is said to stay in the console, and there is no such command"), ({"gate": "", "import": why}, "kazproof gate: the reason is no sentence")):
            with self.subTest(said):
                problems = whole.commands_missing(known, seen, table)
                self.assertTrue(any(said in p for p in problems), problems)

    def test_words_that_the_console_refuses(self):
        good = Action("made.good", "x", {"kind": words("x")}, lambda context, given: context.run("statements", PROJECT, *([option("--disposition", given["kind"])] if "kind" in given else [])), ("project",))
        good = Action(good.name, good.about, {"project": words("ID of the project"), **good.properties}, good.call, good.needs)
        for bad in ("statments", "statements --odd"):
            action = Action("made.bad", "x", {"project": words("ID of the project")}, lambda context, given, bad=bad: context.run(*bad.split(), PROJECT), ("project",))
            seen = self.press(good, action)
            self.assertEqual(seen["made.good"].unknown, set(), "an odd value is no odd command")
            problems = whole.commands_missing({"statements"}, seen, {})
            self.assertEqual([p.partition(":")[0] for p in problems], ["made.bad"], problems)

    # What is asked only reads

    def test_what_is_asked_and_writes_is_found(self):
        ident = {"project": words("ID of the project")}

        def quiet(context, given):
            return {"size": context.config.stat().st_size, "id": "claim:0123456789abcdef"}

        def beside(context, given):
            (context.config.parent / "note.txt").write_text("x", encoding="utf-8")
            return {}

        def undone(context, given):
            path = context.config.parent / "short.txt"
            path.write_text("x", encoding="utf-8")
            path.unlink()
            return {}

        def rarely(context, given):
            if given["id"].startswith("claim:0123456789abcdef"):
                context.config.write_bytes(context.config.read_bytes() + b"# x\n")
            return {}

        def person(context, given):
            context.home.set(person=given["person"])
            return {}

        def refused(context, given):
            raise ValueError("never")
        rows = {
            "made.quiet": (quiet, ident, {}, ""), "made.beside": (beside, ident, {}, "it is asked, and it changed note.txt"), "made.undone": (undone, ident, {}, "it is asked, and it changed short.txt"),
            "made.rarely": (rarely, {**ident, "id": words("ID")}, {}, "it is asked, and it changed project.toml"), "made.refused": (refused, ident, {}, "it never gave an answer"),
            "made.person": (person, {"person": words("Name of the person")}, {"made.person": "home/window.json"}, ""), "made.loud": (person, {"person": words("Name of the person")}, {}, "it is asked, and it changed home/window.json"),
            "made.never": (quiet, ident, {"made.never": "home/window.json"}, "it is said to keep a setting, and it never did"),
            "made.console": (lambda context, given: context.run("init", PROJECT), ident, {}, "it is asked, and it changed .kazproof"),
            "made.shy": (lambda context, given: context.run("init", PROJECT) if given["id"] == "never" else context.run("inbox", PROJECT), {**ident, "id": one_of("never", "always")}, {}, "can run kazproof init"),
        }
        for title, (call, properties, own, said) in rows.items():
            with self.subTest(title):
                action = Action(title, "x", properties, call, tuple(properties))
                self.config.write_bytes(self.config.read_bytes().replace(b"# x\n", b""))
                seen = self.press(action)
                tried, harmless = whole.asked(self.window, self.base, self.project, tries=40, actions={title: action})
                if title == "made.shy":  # As if no try had come by.
                    tried, harmless = {title: Pressed(answered=1)}, {("inbox", False)}
                problems = whole.changes_wrong({title: action}, seen, tried, harmless, own)
                self.assertEqual([said in p for p in problems], [True] if said else [], problems)
                started = Action(title, "x", properties, call, tuple(properties), long=True)
                if not own:
                    self.assertEqual(whole.changes_wrong({title: started}, seen, {}, set(), {}), [], "work may write")
        self.assertEqual(whole.changes_wrong({}, {}, {}, set(), {"made.gone": "home/window.json"}), ["made.gone: it is said to keep a setting, and there is no such action that is asked"])

    def test_nothing_starts_or_leaves_or_is_written_elsewhere(self):
        outside, watch = self.base.parent / f"{self.base.name}-never.txt", Watch(self.base)
        watch.temp = watch.base
        with watch:
            for call in (lambda: subprocess.run([sys.executable, "-c", ""]), lambda: socket.create_connection(("127.0.0.1", self.port), 1), lambda: outside.write_text("x"), lambda: outside.with_name("never").mkdir(), lambda: os.listdir(self.base.anchor)):
                with self.assertRaises(Closed):
                    call()
            (self.base / "inside.txt").write_text("x")
            self.assertEqual(sorted(p.name for p in self.base.iterdir() if p.is_file()), ["inside.txt", "project.toml"])
        self.assertEqual((len(watch.refused), watch.written), (5, ["inside.txt"]))
        self.assertFalse(outside.exists() or outside.with_name("never").exists())
        self.assertEqual(subprocess.run([sys.executable, "-c", ""]).returncode, 0, "afterwards all is as before")

    # Pages and actions

    def test_names_in_the_pages(self):
        def look(source: str) -> list[str]:
            actions = {n: Action(n, "x", {}, lambda c, g: {}, long=n == "made.work") for n in ("made.look", "made.work")}
            return whole.names_wrong(Script({"pages/made.js": source}), actions)
        good = """
            const MODES = ["look"];
            const run = (app, name, given) => app.start(`made.${name}`, given, { title: app.t(`made.do.${name}`) });
            const show = async (root, app) => { for (const x of MODES) await app.ask(`made.${x}`, {}); root.append(app.parts.button(app.t("made.work"), () => run(app, "work", {}))); };
        """ + pages(page("/made", "show"))
        self.assertEqual(look(good), [])
        for old, new, said in (('run(app, "work", {})', "null", "made.work: no page uses it"), ('["look"]', '["lok"]', "made.look: no page uses it"), ('app.ask(`made.${x}`, {})', 'app.ask(`old.${x}`, {})', "cannot be read here"), ('run(app, "work", {})', 'run(app, "wrk", {})', "there is no action made.wrk"),
                               ("app.start(`made.${name}`", "app.ask(`made.${name}`", "made.work is work and has to be started, not asked"), ('run(app, "work", {})', 'app.t("made.work")', "made.work: no page uses it"),
                               ('run(app, "work", {})', '/* run(app, "work", {}) */ null', "made.work: no page uses it")):
            with self.subTest(new):
                self.assertIn(old, good)
                problems = look(good.replace(old, new))
                self.assertTrue(any(said in p for p in problems), problems)

        table = """
            const ROWS = [{ name: "made.look" }, { name: "made.work" }];
            const show = (root, app) => { for (const x of ROWS) root.append(app.parts.button(app.t("made.work"), () => app.start(x.name, {}))); };
        """ + pages(page("/made", "show"))
        self.assertEqual(look(table), [])
        self.assertEqual(look(table.replace(', { name: "made.work" }', "")), ["made.work: no page uses it"], "a text for a person can have the same letters")

        given = """
            const ORDER = ["work"];
            const deed = (x) => x === "look" ? ["made.look", {}] : [`made.${x}`, {}];
            const show = (root, app) => { for (const x of ORDER) root.append(app.parts.button(app.t(`made.${x}`), () => { const [action, rest] = deed(x); app.start(action, rest); })); };
        """ + pages(page("/made", "show"))
        self.assertEqual(look(given), [])
        self.assertEqual(look(given.replace("[`made.${x}`, {}]", "[]")), ["made.work: no page uses it"])
        self.assertEqual(look(given.replace('["work"]', "[]")), ["made.work: no page uses it"])

    def test_names_that_stand_in_another_file(self):
        """Pages share functions: one file makes the call, and another one gives the name or the address."""
        shared = """
            export const run = (app, what, given = {}) => app.start(`made.${what}`, given);
            export function choose(app, { then }) { app.go(then); }
            const inner = (app) => app.ask("made.look", {});
            export { inner as look };
        """
        uses = """
            import { choose, look as see, run } from "../shared.js";
            const show = (root, app) => { see(app); run(app, "work"); choose(app, { then: "/made/chosen" }); app.go(app.wide ? `/made/${app.x}` : "/made"); };
        """
        script = Script({"shared.js": shared, "pages/made.js": uses + pages(page("/made", "show"))})
        found = {(u.kind, u.value.replace(HOLE, "?")) for u in script.uses if u.kind in ("ask", "start", "go")}
        self.assertLessEqual({("start", "made.work"), ("ask", "made.look"), ("go", "/made/?"), ("go", "/made")}, found)
        self.assertIn("/made/chosen", {u.value for u in script.uses}, "an address in a table that a function takes is seen where it stands")
        self.assertNotIn(("start", "made.?"), found, "the call is followed to whoever gives the name")

    # Ways

    def test_ways_to_the_pages(self):
        frame = 'import { pages as first } from "./pages/first.js";\nimport { pages as made } from "./pages/made.js";\nimport { pages as other } from "./pages/other.js";\nconst start = (app) => { app.go("/"); };\n'
        first = 'const show = (root, app) => { root.append(app.parts.button("x", () => app.go(`/project/${app.id}`))); };\n' + pages(page("/", "show"))
        made = """
            const at = (app, rest) => `/project/${app.project}/${rest}`;
            const place = { deep: (app, x) => at(app, `deep/${x.id}`) };
            const one = (root, app) => { app.go(place.deep(app, { id: 1 })); };
            const two = (root, app) => { app.go(at(app, "made")); };
        """ + pages(page("/project/:project", "one"), page("/project/:project/made", "one"), page("/project/:project/deep", "two", "hidden: true"))

        def look(**changed: str) -> list[str]:
            return whole.ways_wrong(Script({"app.js": frame, "pages/first.js": first, "pages/made.js": made, **{k.replace("_", "/") + ".js": v for k, v in changed.items()}}))
        self.assertEqual(look(), [])
        self.assertEqual(look(app=frame.replace("made.js", "more.js"), pages_more='export { pages } from "./made.js";\nimport { pages as made } from "./made.js";\n'), [])
        for changed, said in (({"app": frame.replace("./pages/made.js", "./pages/none.js")}, "app.js does not take over the page /project/:project/made"), ({"pages_made": made.replace("app.go(place.deep(app, { id: 1 }))", "null")}, "no click leads to the page /project/:project/deep"),
                              ({"pages_made": made.replace('at(app, "made")', '"/nowhere"')}, "no page has the address /nowhere"),
                              ({"pages_first": first.replace("app.go(`/project/${app.id}`)", "null")}, "no click leads to the page /project/:project"),
                              ({"pages_made": made.replace("app.go(place.deep(app, { id: 1 }))", "null").replace('app.go(at(app, "made"))', 'app.go(at(app, "deep"))')}, "no click leads to the page /project/:project/deep"),
                              ({"pages_first": first.replace('path: "/"', 'path: "/first"')}, "there is no first page"),
                              ({"pages_other": pages(page("/project/:project/made", "null"))}, "two pages have this address"),
                              ({"pages_other": pages(page("/other", "null", "project: true"))}, "/other is a page of no project and does not say so")):
            with self.subTest(said):
                problems = look(**changed)
                self.assertTrue(any(said in p for p in problems), problems)


@unittest.skipUnless(CHROME, "a Chrome or Edge is needed")
class BrowserTests(WindowCase):
    def test_the_pages_are_read_as_a_browser_reads_them(self):
        """`Script` reads the files without a browser. The browser loads the same files and says what the pages are."""
        with Browser() as browser:
            browser.open(self.address())
            browser.wait("document.readyState === 'complete'")
            script = Script.of(server.WEB)
            files = [place for place, what in script.modules["app.js"].imports.values() if what == "pages"]
            loaded = browser.js("(async () => { const found = []; for (const f of %s) for (const p of (await import(`/${f}`)).pages) found.push([p.path, !!p.hidden, !!p.project]); return found; })()" % json.dumps(files))
        self.assertGreater(len(files), 3)
        self.assertEqual(sorted(map(tuple, loaded)), sorted((p.path, p.hidden, p.project) for p in script.pages))


if __name__ == "__main__":
    unittest.main()
