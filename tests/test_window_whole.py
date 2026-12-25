"""Nothing that a person does in the console is silently missing in the window, and each button does what its kind promises."""
from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace
import json
import os
from pathlib import Path
import random
import shutil
import socket
import subprocess
import sys
import threading
from typing import Any
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

from kazproof.interfaces.window import server
from kazproof.interfaces.window.actions import PROJECT, Action, option, words
from support import prompts, whole
from support.browser import CHROME, Browser
from support.causes import CauseCase
from support.project import source_toml
from support.script import HOLE, Script
from support.whole import Asker, Closed, Pressed, Run, Watch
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
    "inbox": "The overview counts this work. The page of the corrections lists the causes with their next step, and the review lists the rest.",
    "review list": "The list of the review shows the same statements and can search them.",
    "next": "The review shows the same pieces of work one after the other.",
    "explain": "The page of a statement shows its evidence, its history and the possible answers.",
    "uses": "It tells what a change would touch before anybody makes it. After a change, the effects are shown with a button.",
    "access": "The settings show who may read a source, and the care of the project removes the copies.",
    "reference": "It writes tables of a manual out of the code of a program, which is work in an editor.",
    "connector status": "It is for whoever writes a connector to another system.",
    "connector check": "It is for whoever writes a connector to another system.",
    "change check": BUILD, "change comment": BUILD,
    "agent serve": AGENT, "agent projects": AGENT, "judge next": AGENT, "judge record": AGENT,
    **dict.fromkeys(("assist check", "assist show", "assist run", "assist list", "assist accept", "assist dismiss"), SENDS),
    **dict.fromkeys(("example list", "example show", "example run"), RUNS),
    **dict.fromkeys(("trial lock", "trial run", "trial score"), TRIAL),
}
# Actions that are asked and keep something: the name of the person and the list of projects, never anything of a project.
OWN = dict.fromkeys(("person.set", "projects.open", "projects.forget"), "home/window.json")
# Work that the check cannot tell from reading, because it only reads. It is work because it takes long.
SLOW = {
    "approve.compare": "It compares two whole states of the project.",
    "approve.verify": "It reads everything that a frozen state holds.",
    "care.check": "It reads the whole state of the project.",
    "care.look": "It reads a whole backup.",
}
MODEL = """schema = 1
project = "sample-help"

[[assistance]]
name = "nobody"
kind = "stub"
sources = ["help", "product"]
purposes = ["judge"]
until = "2099-12-31"
calls = 1000
input_tokens = 100000000
output_tokens = 100000000
"""
# Buttons that change this computer and not the project, so no test presses them.
COMPUTER = ("needs.install", "windows.add", "windows.remove")
UNTRIED = {**dict.fromkeys(("setup add", "setup remove"), "It changes what starts KazProof on this computer."), "judge run": "Its button first wants the yes of a person to the very model, which this check does not give. `test_window_judge` presses it.", "judge off": "The same button runs `judge on`, which was tried. `test_window_judge` switches both ways."}


def told(problems: list[str]) -> str:
    return "\n" + "\n".join(problems)


class WindowTests(WindowCase, CauseCase):
    """The window as it is, with a project in which something waits on every page."""

    seen: dict[str, Pressed] = {}

    def pressed(self) -> dict[str, Pressed]:
        if not WindowTests.seen:
            WindowTests.seen = whole.pressed(self.window, self.base, self.known(), told=self.told())
        return WindowTests.seen

    def told(self) -> dict[str, Collection[Any]]:
        """What a page makes and no answer tells: a change of the settings, folders that a person chose, a backup, and the model to which a person says yes."""
        return {"edits": ['[{"at": "as_of", "to": "2027-07-03T00:00:00Z"}]'], "path": [str(self.base / "help")], "folder": [str(self.base), str(self.base / "release")], "backup": [str(self.base / "saved")], "model": ["nobody"], "terms": [self.ask("judge.models", project=self.known())["models"][0]["terms"]]}

    def setUp(self):
        super().setUp()
        self.home.set(person="Rana Test")
        # No AI program of this computer is found or started. Python stands in their place, and it only says its version.
        found = patch("kazproof.assist.known.Known.find", lambda one: sys.executable)
        found.start()
        self.addCleanup(found.stop)
        # A model that answers here and reaches nobody. The settings of this window lie beside the project, where no permission counts otherwise.
        apart = patch("kazproof.permissions.apart", lambda path, base: None)
        apart.start()
        self.addCleanup(apart.stop)
        place = self.home.permissions_place(self.config)
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text(MODEL, encoding="utf-8")

    def fill(self) -> None:
        """Something waits for every command. One that finds nothing to do would look like one that only reads."""
        self.evaluate()
        self.cli("baseline", "freeze", self.config, "--reason", "To compare with it", "--actor", "rana", code=None)
        first = json.loads(self.cli("group", "list", self.config, "--json", code=None))["result"]["proposals"][0]["id"]
        cause = json.loads(self.cli("group", "confirm", self.config, first, "--reason", "One setting", "--actor", "rana", "--json", code=None))["result"]["causes"][0]["id"]
        self.cli("fix", "propose", self.config, cause, "--actor", "lee", code=None)
        if "settings change" in whole.known_commands():
            self.cli("settings", "change", self.config, "--with", self.write("new.toml", self.config.read_text(encoding="utf-8") + "# Checked every month\n"))
        self.cli("inbox", self.config, "--as", "lee", code=None)  # leaves a copy for this reader
        self.cli("workspace", "backup", self.config, self.base / "saved")
        prompts.release(self.base / "release")
        if "workspace swap" in whole.known_commands():  # leaves a former state
            former = json.loads(self.cli("init", self.config, "--aside", "--json"))["result"]["aside"]
            self.cli("workspace", "swap", self.config, former)

    def test_each_command_has_a_button_or_a_reason(self):
        problems = whole.commands_missing(whole.known_commands(), self.pressed(), CONSOLE)
        self.assertEqual(problems, [], told(problems))

    def test_what_is_asked_changes_nothing(self):
        seen = self.pressed()
        self.fill()
        tried, harmless = whole.asked(self.window, self.base, self.known(), asker=Asker(self.base, self.told()), seen=seen)
        problems = whole.changes_wrong(self.window.actions, seen, tried, harmless, OWN)
        self.assertEqual(problems, [], told(problems))

    def test_a_prompt_for_folders_changes_nothing(self):
        """The check above gives the project to each action that can take one. This one can also be asked for folders without a project, and that is another way through it."""
        self.assertEqual([a.name for a in self.window.actions.values() if not a.long and "project" in a.properties and {"documents", "place"} & a.properties.keys() and "project" not in a.needs], ["agents.work"])
        self.fill()
        before = whole.photograph(self.base)
        given = {"documents": [str(self.base / "help")], "deciding": [str(self.base / "product")], "languages": ["en"], "place": str(self.base), "name": "fresh"}
        for more in ({"task": "first"}, {"task": "earlier", "earlier": str(self.base / "saved")}):
            with self.subTest(more), Watch(self.base) as watch:
                self.assertIn("fresh", self.window.ask("agents.work", {**given, **more, "language": "en"})["outcome"]["result"]["text"])
            self.assertEqual((watch.written, watch.opened, watch.started, watch.lasting, watch.refused), ([], [], [], [], []))
        self.assertEqual(whole.photograph(self.base), before)

    def test_work_would_be_noticed_if_it_was_asked(self):
        """Whether the check above can be trusted: each action that is work is asked in turn, as if somebody had forgotten to say that it is work."""
        seen, asker, project = self.pressed(), Asker(self.base, self.told()), self.known()
        self.fill()
        tried, harmless = whole.asked(self.window, self.base, project, asker=asker, seen=seen)
        everything, quiet = list(tried.values()), []
        for action in [a for a in self.window.actions.values() if a.long and a.name not in COMPUTER]:
            only = {action.name: replace(action, long=False)}
            with self.subTest(action.name), patch.dict(self.window.actions, only):
                found, more = whole.asked(self.window, self.base, project, tries=32, actions=only, asker=asker, seen=seen, once=True)
                everything += found.values()
                if not whole.changes_wrong(only, seen, found, harmless | more, {}):
                    quiet.append(action.name)
        self.assertEqual(sorted(quiet), sorted(SLOW), "only what takes long and changes nothing can be hidden from the check. Name it in SLOW, or give `fill` something for it to do")
        for action in [a for a in self.window.actions.values() if a.long and a.name not in COMPUTER]:
            reached = {run.command for x in everything for run in x.runs if not run.trial}
            if {run.command for run in seen[action.name].runs if not run.trial} - reached - UNTRIED.keys():  # It was left alone as soon as it was seen at work, and another choice in it runs another command. Which one came first is luck.
                only = {action.name: replace(action, long=False)}
                with patch.dict(self.window.actions, only):
                    everything += whole.asked(self.window, self.base, project, tries=32, actions=only, asker=asker, seen=seen)[0].values()
        problems = whole.guessed(seen, everything, UNTRIED)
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

    def begin(self) -> None:
        for name in ("init", "snapshot", "audit"):
            self.cli(name, self.config, code=None)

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
        self.assertIn(Run("inbox"), seen.runs)
        self.assertIn(Run("review accept", given=frozenset({"id", "--reason", "--actor"})), seen.runs, "it lies behind two answers of another command")
        self.assertIn(Run("import", True), seen.runs)
        self.assertNotIn(Run("import"), seen.runs)

    def test_a_command_is_missing_or_has_a_reason(self):
        known, seen = {"inbox", "import", "gate"}, {"made.look": Pressed(runs={Run("inbox")}), "made.try": Pressed(runs={Run("import", True)})}
        why = "It is only for a build machine."
        self.assertEqual(whole.commands_missing(known, {**seen, "made.take": Pressed(runs={Run("import")})}, {"gate": why}), [])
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

    def test_a_command_that_only_a_made_up_answer_reaches(self):
        def way(context, given):
            if context.run("inbox", PROJECT).result["total"] < 0:
                return context.run("export", PROJECT, "x.zip")
            return {}
        self.cli("init", self.config)
        ident = {"project": words("ID of the project")}
        never, look = Action("made.never", "x", ident, way, ("project",)), Action("made.look", "x", ident, lambda context, given: context.run("inbox", PROJECT), ("project",))
        seen = self.press(never, look)
        self.assertIn(Run("export"), seen["made.never"].runs, "luck leads there")
        tried, _ = whole.asked(self.window, self.base, self.project, actions=self.window.actions)
        self.assertEqual(whole.guessed(seen, tried.values(), {}), ["kazproof export: made.never seems to run it, and no try with the real console came that far"])
        self.assertEqual(whole.guessed(seen, tried.values(), {"export": "x"}), [])
        self.assertEqual(whole.guessed({"made.look": seen["made.look"]}, tried.values(), {}), [])
        self.assertEqual(whole.guessed(seen, tried.values(), {"export": "x", "inbox": "x", "gate": "x"}), ["kazproof inbox: it is said that no try may run it, and one did", "kazproof gate: it is said that no try may run it, and no button runs it"])

    # What is asked only reads

    def problems(self, action: Action, *, press: bool = True, **given: Any) -> list[str]:
        """What the check says about this action if somebody only asks it."""
        self.offer(action)
        seen = self.press(action) if press else {}
        tried, harmless = whole.asked(self.window, self.base, self.project, actions={action.name: action}, seen=seen, **given)
        return whole.changes_wrong({action.name: action}, seen, tried, harmless, {})

    def test_a_command_that_writes_is_found_also_if_it_was_refused_or_had_nothing_to_do(self):
        self.begin()
        ident = {"project": words("ID of the project")}
        writes = {
            "refused": lambda context, given: context.run("review", "dismiss", PROJECT, given["id"], "--reason=x", "--actor=rana"),
            "withdrawn": lambda context, given: context.run("group", "withdraw", PROJECT, given["id"], "--reason=x", "--actor=rana"),
            "idle": lambda context, given: context.run("workspace", "upgrade", PROJECT),
            "same": lambda context, given: context.run("watch", PROJECT, "--no-snapshot"),
        }
        for title, call in writes.items():
            with self.subTest(title):
                action = Action(f"made.{title}", "x", {**ident, "id": words("ID"), "kind": one_of("list", "write")}, lambda context, given, call=call: context.run("inbox", PROJECT) if given["kind"] == "list" else call(context, given), ("project", "id", "kind"))
                before = whole.photograph(self.base)
                problems = self.problems(action)
                self.assertTrue(any("it opened for writing .kazproof/kazproof.sqlite3" in p for p in problems), problems)
                self.assertTrue(any("no try showed that this only reads" in p for p in problems), problems)
                self.assertEqual(whole.photograph(self.base), before, "every try finds the same project")
        look = Action("made.look", "x", {**ident, "kind": one_of("inbox", "statements")}, lambda context, given: context.run(given["kind"], PROJECT), ("project", "kind"))
        self.assertEqual(self.problems(look), [])

    def test_an_option_can_write(self):
        self.begin()
        self.cli("inbox", self.config, "--as", "lee", code=None)
        ident = {"project": words("ID of the project")}
        clear = Action("made.clear", "x", {**ident, "all": {"type": "boolean"}}, lambda context, given: context.run("access", PROJECT, *(["--clear"] if given.get("all") else [])), ("project",))
        problems = self.problems(clear)
        self.assertTrue(any("can run kazproof access --clear, and no try showed" in p for p in problems), problems)
        for name in ("one", "two", "three", "four", "five", "six"):  # The name decides which requests are made.
            report = Action(f"made.{name}", "x", {**ident, "kind": one_of("a", "b", "c", "d", "e", "f", "g", "file")}, lambda context, given: context.run("report", PROJECT, *([option("--output", context.config.parent / "out")] if given.get("kind") == "file" else [])), ("project",))
            problems = self.problems(report)
            self.assertTrue(any("it is asked, and it changed out" in p for p in problems), problems)
            self.assertTrue(any("can run kazproof report --output, and no try showed" in p for p in problems), problems)

        few = frozenset
        for run, harmless, doubt in ((Run("report", given=few({"--format", "--output"})), {Run("report", given=few({"--format"}))}, few({"--output"})), (Run("report", given=few({"--format"})), {Run("report", given=few({"--format"}))}, None),
                                     (Run("import"), {Run("import", True)}, few()), (Run("import", True), {Run("import")}, few()), (Run("import", True), {Run("import", True)}, None),
                                     (Run("impact"), {Run("impact", given=few({"--keep-nothing"}))}, few()), (Run("documents", given=few({"--find", "--now"})), {Run("documents"), Run("documents", given=few({"--find"})), Run("documents", given=few({"--now", "--limit"}))}, None),
                                     (Run("inbox"), set(), None), (Run("inbox", given=few({"--owner"})), set(), few({"--owner"})), (Run("export"), set(), few())):
            with self.subTest(run):
                self.assertEqual(whole.unproven(run, harmless), doubt)

    def test_every_choice_is_tried(self):
        """What an action does for one choice alone is found whatever the action is called."""
        ident = {"project": words("ID of the project")}

        def keep(context, given):
            if given.get("keep") is True or given.get("part") == "four" or "four" in given.get("parts", ()) or given.get("day") == "2035-02-27" or given.get("one") is False and given.get("two") == "c" or given.get("half") == "d" and "rest" not in given:
                (context.config.parent / "note.txt").write_text("x", encoding="utf-8")
            return {}
        for field in ({"keep": {"type": "boolean"}}, {"part": one_of("one", "two", "three", "four")}, {"parts": {"type": "array", "items": one_of("one", "two", "three", "four", "five", "six", "seven")}}, {"day": words("a value that only a page makes")},
                      {"one": {"type": "boolean"}, "two": one_of("a", "b", "c", "d"), "three": one_of("a", "b", "c")}, {"half": one_of("a", "b", "c", "d"), "rest": {"type": "boolean"}}):
            action = Action("", "x", {**ident, **field, "text": words("x")}, keep, ("project",))
            for n in range(8):
                with self.subTest(field=field, n=n):
                    problems = self.problems(replace(action, name=f"made.x{n}"), press=False, asker=Asker(self.base, {"day": [f"2035-02-{day}" for day in range(10, 29)]}))
                    self.assertEqual(["it is asked, and it changed note.txt" in p for p in problems], [True], problems)
                    self.assertFalse((self.base / "note.txt").exists(), "the next try finds the project as it was")

    def test_a_told_value_is_used_beside_others(self):
        action, asker = Action("made.day", "x", {"day": words("x"), "text": words("x")}, lambda context, given: {}, ("day",)), Asker(self.base, {"day": ["2035-02-27"]})
        days = [asker.request(random.Random(n), action, {})["day"] for n in range(40)]
        self.assertTrue(5 < days.count("2035-02-27") < 35, days)

    def test_the_project_is_put_back(self):
        self.write("old/deep/a.txt", "a")
        self.write("old/b.txt", "b")
        before = whole.photograph(self.base)
        self.write("new/deep/c.txt", "c")
        self.write("old/b.txt", "changed")
        (self.base / "old/deep/a.txt").unlink()
        (self.base / "old/deep").rmdir()
        self.assertNotEqual(whole.photograph(self.base), before)
        whole._put_back(self.base, before)
        self.assertEqual(whole.photograph(self.base), before)

    def test_what_goes_on_after_the_answer(self):
        def late(context, given):
            threading.Timer(2.0, lambda: (context.config.parent / "late.txt").write_text("x", encoding="utf-8")).start()
            return {}

        def forever(context, given):
            threading.Thread(target=self.end.wait, name="made-thread", daemon=True).start()
            return {}
        self.end = threading.Event()
        self.addCleanup(self.end.set)
        ident = {"project": words("ID of the project")}
        problems = self.problems(Action("made.late", "x", ident, late, ("project",)), press=False, once=True)
        self.assertEqual(["it is asked, and it changed late.txt" in p for p in problems], [True], problems)
        with patch.object(whole, "LATE", 0.5):
            problems = self.problems(Action("made.forever", "x", ident, forever, ("project",)), press=False)
            self.assertEqual(["it answered before the end of made-thread" in p for p in problems], [True], problems)

    def test_programs_that_an_answer_starts(self):
        ident = {"project": words("ID of the project")}

        def start(*words_: str):
            def call(context, given):
                try:
                    subprocess.run([sys.executable, *words_])
                except OSError:
                    pass
                return {}
            return call
        self.assertEqual(self.problems(Action("made.version", "x", ident, start("--version"), ("project",))), [], "this question changes nothing")
        for given in (("-c", ""), ("--install", "--version"), ("--version", "x"), ()):
            with self.subTest(given):
                problems = self.problems(Action("made.start", "x", ident, start(*given), ("project",)))
                self.assertEqual(["it is asked, and it wanted to start" in p for p in problems], [True], problems)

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
            "made.other": (lambda context, given: (context.home.set(person="Rana"), (context.home.place / "other.json.lock").write_text("x"), {})[2], ident, {"made.other": "home/window.json"}, "it is asked, and it changed home/other.json.lock"),
            "made.never": (quiet, ident, {"made.never": "home/window.json"}, "it is said to keep a setting, and it never did"),
            "made.both": (lambda context, given: (beside(context, given), person(context, given))[1], {**ident, "person": words("Name of the person")}, {"made.both": "home/window.json"}, "it is asked, and it changed note.txt. It has to be started"),
            "made.console": (lambda context, given: context.run("init", PROJECT), ident, {}, "it is asked, and it changed .kazproof"),
            "made.shy": (lambda context, given: context.run("init", PROJECT) if given["id"] == "never" else context.run("inbox", PROJECT), {**ident, "id": one_of("never", "always")}, {}, "can run kazproof init"),
        }
        for title, (call, properties, own, said) in rows.items():
            with self.subTest(title):
                action = Action(title, "x", properties, call, tuple(properties))
                self.config.write_bytes(self.config.read_bytes().replace(b"# x\n", b""))
                seen = self.press(action)
                tried, harmless = whole.asked(self.window, self.base, self.project, tries=40, actions={title: action}, seen=seen)
                if title == "made.shy":  # As if no try had come by.
                    tried, harmless = {title: Pressed(answered=1)}, {Run("inbox")}
                problems = whole.changes_wrong({title: action}, seen, tried, harmless, own)
                self.assertEqual([said in p for p in problems], [True, *([False] if title == "made.console" else [])] if said else [], problems)
                started = Action(title, "x", properties, call, tuple(properties), long=True)
                if not own:
                    self.assertEqual(whole.changes_wrong({title: started}, seen, {}, set(), {}), [], "work may write")
        self.assertEqual(whole.changes_wrong({}, {}, {}, set(), {"made.gone": "home/window.json"}), ["made.gone: it is said to keep a setting, and there is no such action that is asked"])

    def test_nothing_starts_or_leaves_or_is_written_elsewhere(self):
        outside, watch = self.base.parent / f"{self.base.name}-never.txt", Watch(self.base)
        watch.temp = watch.base
        with watch:
            with self.assertRaises(Closed):
                subprocess.run([sys.executable, "-c", ""])
            for call in (lambda: socket.create_connection(("127.0.0.1", self.port), 1), lambda: outside.write_text("x"), lambda: outside.with_name("never").mkdir(), lambda: os.listdir(self.base.anchor)):
                with self.assertRaises(Closed):
                    call()
            (self.base / "inside.txt").write_text("x")
            self.assertEqual(sorted(p.name for p in self.base.iterdir() if p.is_file()), ["inside.txt", "project.toml"])
        self.assertEqual((len(watch.refused), len(watch.started), watch.written), (4, 1, ["inside.txt"]))
        self.assertFalse(outside.exists() or outside.with_name("never").exists())
        self.assertEqual(subprocess.run([sys.executable, "-c", ""]).returncode, 0, "afterwards all is as before")

    def test_a_folder_that_is_removed_whole(self):
        """Linux names what lies in it by the bare name and the open folder. It has to be told where it lies all the same."""
        inside, outside = self.base / "gone", self.base.parent / f"{self.base.name}-stays"
        self.addCleanup(shutil.rmtree, outside, ignore_errors=True)
        for folder in (inside, outside):
            folder.mkdir()
            (folder / "x.txt").write_text("x")
        watch = Watch(self.base)
        watch.temp = watch.base
        with watch:
            shutil.rmtree(inside)
            with self.assertRaises(Closed):
                shutil.rmtree(outside)
        self.assertEqual(watch.written, ["gone/x.txt", "gone"])
        self.assertEqual(watch.refused, [f"write {whole._plain(outside / 'x.txt')}"])
        self.assertTrue((outside / "x.txt").exists())

    # Pages and actions

    def names(self, source: str, *, taken: bool = True) -> list[str]:
        """What is wrong with the names in the one page of a window that offers `made.look` and `made.work`."""
        actions = {n: Action(n, "x", {}, lambda c, g: {}, long=n == "made.work") for n in ("made.look", "made.work")}
        return whole.names_wrong(Script({"app.js": 'import { pages as made } from "./pages/made.js";\nconst PAGES = [...made];\n' if taken else 'import "./pages/made.js";\nconst PAGES = [];\n', "pages/made.js": source + pages(page("/made", "show"))}), actions)

    def test_names_in_the_pages(self):
        good = """
            const MODES = ["look"];
            const run = (app, name, given) => app.start(`made.${name}`, given, { title: app.t(`made.do.${name}`) });
            const show = async (root, app) => { for (const x of MODES) await app.ask(`made.${x}`, {}); root.append(app.parts.button(app.t("made.work"), () => run(app, "work", {}))); };
        """
        self.assertEqual(self.names(good), [])
        self.assertEqual([p.partition(":")[0] for p in self.names(good, taken=False)], ["made.look", "made.work"], "the frame does not know the page")
        for old, new, said in (('run(app, "work", {})', "null", "made.work: no page uses it"), ('["look"]', '["lok"]', "made.look: no page uses it"), ('["look"]', '["lok"]', "there is no action made.lok"), ('app.ask(`made.${x}`, {})', 'app.ask(`old.${x}`, {})', "there is no action old.look"), ('run(app, "work", {})', 'run(app, "wrk", {})', "there is no action made.wrk"),
                               ("app.start(`made.${name}`", "app.ask(`made.${name}`", "made.work is work and has to be started, not asked"), ('run(app, "work", {})', 'app.t("made.work")', "made.work: no page uses it"),
                               ('run(app, "work", {})', '/* run(app, "work", {}) */ null', "made.work: no page uses it"), ('["look"]', '["look", "work"]', "made.work is work and has to be started, not asked"),
                               ('["look"]', '["work"].concat(app.more)', "made.work is work and has to be started, not asked")):
            with self.subTest(new):
                self.assertIn(old, good)
                problems = self.names(good.replace(old, new))
                self.assertTrue(any(said in p for p in problems), problems)

        unread = self.names("const show = (root, app) => app.ask(app.name, {});\n")
        self.assertIn("pages/made.js:1: the name of the action that is asked for cannot be read here. Write it out, or in a list in this file", unread)

        half = 'const PARTS = ["look", "work"];\nconst show = (root, app) => { app.ask(`made.${app.part}`, {}); app.start(`made.${app.part}`, {}); root.append(PARTS.join()); };\n'
        self.assertEqual(self.names(half), [], "it can be the one that may be asked")
        self.assertIn("pages/made.js:2: made.work is work and has to be started, not asked", self.names(half.replace('"look", ', "")))

        table = """
            const ROWS = [{ name: "made.look" }, { name: "made.work" }];
            const show = (root, app) => { for (const x of ROWS) root.append(app.parts.button(app.t("made.work"), () => app.start(x.name, {}))); };
        """
        self.assertEqual(self.names(table), [])
        self.assertEqual([p.partition(". ")[0] for p in self.names(table.replace(', { name: "made.work" }', ""))], ["made.work: no page uses it"], "a text for a person can have the same letters")

        given = """
            const ORDER = ["work"];
            const deed = (x) => x === "look" ? ["made.look", {}] : [`made.${x}`, {}];
            const show = (root, app) => { for (const x of ORDER) root.append(app.parts.button(app.t(`made.${x}`), () => { const [action, rest] = deed(x); app.start(action, rest); })); };
        """
        self.assertEqual(self.names(given), [])
        for changed in (given.replace("[`made.${x}`, {}]", "[]"), given.replace('["work"]', "[]"), given.replace('["work"]', "[]").replace("const deed", 'const REST = ["work"], other = (x) => REST.includes(x) || ["work"].includes(x) || "work" !== x;\n const deed').replace("deed(x);", "deed(other(x));")):
            self.assertEqual([p.partition(". ")[0] for p in self.names(changed)], ["made.work: no page uses it"], "a name that is only compared is no button")

    def test_only_code_counts_to_which_a_page_comes(self):
        """The same page in many forms. In each of them the button is there or it is not."""
        head = "const show = async (root, app) => { await app.ask('made.look', {}); BODY };\n"
        work = "app.start('made.work', {})"
        there = {
            "a function": (f"{{ const go = () => {work}; root.append(button(go)); }}", ""), "a function outside": ("root.append(screen(app))", f"function screen(app) {{ return button(() => {work}); }}\n"),
            "over another": ("root.append(one(app))", f"const one = (app) => two(app);\nconst two = (app) => button(() => {work});\n"), "handed over": ("root.append(...[1, 2].map(line))", f"const line = (x) => button(() => app.start('made.work', {{ x }}));\n"),
            "handed over by its name": ("root.append(...['work'].map(line))", "const line = (x) => button(() => app.start(`made.${x}`, {}));\n"),
            "a table": ("root.append(PARTS[app.rest](app))", f"const PARTS = {{ one: (app) => button(() => {work}), two: () => null }};\n"), "a method": ("new Screen(app).show()", f"class Screen {{ constructor(app) {{ this.app = app; }} show() {{ this.{work}; }} }}\n"),
            "a listener": (f"root.onclick = () => {work}", ""), "a condition": (f"if (app.person) {{ {work}; }}", ""), "without semicolons": ("root.append(first(app))", f"const first = (app) => {{\n return second(app)\n}}\nconst second = (app) => {{\n {work}\n}}\n"),
            "set later": (f"{{ let act; act = () => {work}; root.append(button(() => act())); }}", ""),
        }
        gone = {
            "a function": (f"{{ const go = () => {work}; }}", ""), "a function outside": ("", f"function screen(app) {{ return button(() => {work}); }}\n"), "over another": ("", f"const one = (app) => two(app);\nconst two = (app) => button(() => {work});\n"),
            "handed over": ("", f"const line = (x) => button(() => app.start('made.work', {{ x }}));\n"), "a table": ("root.append(PARTS.two(app))", f"const PARTS = {{ one: (app) => button(() => {work}), two: () => null }};\n"),
            "a method": ("", f"class Screen {{ constructor(app) {{ this.app = app; }} show() {{ this.{work}; }} }}\n"), "never true": (f"if (false) {{ {work}; }}", ""), "never true in one line": (f"if (false) {work};", ""), "only itself": ("", f"const again = (app) => {{ {work}; again(app); }};\n"),
            "another of this name": ("{ const screen = 1; root.append(screen); }", f"function screen(app) {{ return button(() => {work}); }}\n"), "a button that is not shown": (f"{{ const more = button(app.t('x'), () => {work}); }}", ""),
        }
        for forms, wanted in ((there, []), (gone, ["made.work: no page uses it"])):
            for title, (body, more) in forms.items():
                with self.subTest(title, there=not wanted):
                    problems = self.names(more + head.replace("BODY", body))
                    self.assertEqual([p.partition(". ")[0] for p in problems], wanted, problems)
                    if wanted and "never" not in title:
                        self.assertIn("Only code asks for it to which no page comes, pages/made.js:", problems[0])

    def test_a_file_that_nothing_loads(self):
        actions = {"made.look": Action("made.look", "x", {}, lambda c, g: {})}
        rest = {"pages/made.js": "const show = () => 1;\n" + pages(page("/", "show")), "pages/old.js": "document.onclick = () => app.ask('made.look', {});\n"}
        frame = 'import { pages as made } from "./pages/made.js";\nconst PAGES = [...made];\n'
        for first, more, wanted, lost in ((("app.js",), "", ["made.look: no page uses it"], ["pages/old.js: nothing loads this file"]), (("app.js",), 'import "./pages/old.js";\n', [], []), (("app.js", "pages/old.js"), "", [], [])):
            with self.subTest(first=first, more=more):
                script = Script({**rest, "app.js": more + frame}, first)
                self.assertEqual([p.partition(". ")[0] for p in whole.names_wrong(script, actions)], wanted)
                self.assertEqual(whole.ways_wrong(script), lost)
        named = {"pages/made.js": "export const ring = (app) => app.ask('made.look', {});\n" + rest["pages/made.js"], "pages/old.js": "import { ring } from './made.js';\nring(app);\n", "app.js": frame}
        self.assertEqual([p.partition(". ")[0] for p in whole.names_wrong(Script(named), actions)], ["made.look: no page uses it"])
        self.assertEqual(whole.names_wrong(Script(named, ("app.js", "pages/old.js")), actions), [])

    def test_usual_ways_to_write_a_call(self):
        """Another way to write the same is no mistake of the page, and a mistake is found in each of them."""
        forms = {
            "taken out": "const show = (root, app) => { const { ask, start } = app; ask('made.look', {}); root.append(button(() => start('made.work', {}))); };\n",
            "under another name": "const show = (root, app) => { const { ask: tell, start } = app; tell('made.look', {}); root.append(button(() => start('made.work', {}))); };\n",
            "in the list of names": "const show = (root, { ask, start }) => { ask('made.look', {}); root.append(button(() => start('made.work', {}))); };\n",
            "another word for the frame": "const show = (root, frame) => { frame.ask('made.look', {}); run(frame, 'work'); };\nconst run = (win, name) => win.start(`made.${name}`, {});\n",
            "a member": "class Screen { constructor(app) { this.app = app; } show() { this.app.ask('made.look', {}); this.app.start('made.work', {}); } }\nconst show = (root, app) => new Screen(app).show();\n",
            "only if it is there": "const show = (root, app) => { app.ask?.('made.look', {}); app?.start?.('made.work', {}); };\n",
        }
        for title, source in forms.items():
            with self.subTest(title):
                self.assertEqual(self.names(source), [])
                wrong = self.names(source.replace("'made.look'", "'made.lok'"))
                self.assertTrue(any("there is no action made.lok" in p for p in wrong), wrong)
        hidden = "class Screen { constructor(app) { this.app = app; } show() { this.app.ask(this.name, {}); } }\nconst show = (root, app) => new Screen(app).show();\n"
        self.assertTrue(any("cannot be read here" in p for p in self.names(hidden)))
        given = "const line = (x) => button(() => app.start(`made.${x}`, {}));\nconst show = (root, app) => { app.ask('made.look', {}); root.append(...['wrk'].map(line)); };\n"
        self.assertTrue(any("there is no action made.wrk" in p for p in self.names(given)))
        other = "const start = (text) => text;\nconst show = (root, app) => { const { go } = app.steps; app.ask('made.look', {}); app.start('made.work', {}); start('a.b'); list.start('now'); go('on'); };\n"
        self.assertEqual(self.names(other), [], "not everything with this name is the frame")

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
        for more, said in (("const lost = (app) => app.t('x');\n", ["pages/made.js:7: no page comes to lost, so nobody sees what it shows or does"]), ("const LIST = ['x'], used = (app) => { const inner = () => null; };\n", ["pages/made.js:7: no page comes to used, so nobody sees what it shows or does", "pages/made.js:7: no page comes to inner, so nobody sees what it shows or does"])):
            self.assertEqual(sorted(look(pages_made=made + more)), sorted(said))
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
