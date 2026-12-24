"""Every rule of the connector check notices a connector that breaks it, and none of them blames a sound one."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.project import load_project
from kazproof.sources.conformance import NOBODY, NOWHERE, RULES, Trial
from kazproof.sources.connector import Item, Page, Request
from kazproof.sources.feed import Stopped
from support import connected
from support.world import World
from test_connecting import ConnectedCase


def world(**options: object) -> World:
    found = World(**options)
    for n in range(11):
        found.put(f"d{n}", f"Text {n}")
    found.delete("d4")
    found.hide("d5")
    return found


class RuleTests(unittest.TestCase):
    def tried(self, ask: Callable[[Request], Page | None], **more: object) -> dict[str, tuple[str, str]]:
        self.trial = Trial(ask, **more)
        found = self.trial(("help",))
        self.assertEqual([x.rule for x in found], list(RULES))
        return {x.rule: (x.result, x.detail) for x in found}

    def failed(self, ask: Callable[[Request], Page | None], **more: object) -> dict[str, str]:
        return {k: detail for k, (result, detail) in self.tried(ask, **more).items() if result == "failed"}

    def changed(self, change: Callable[[Request, Page], Page], **options: object) -> dict[str, str]:
        """What is said about a connector whose pages are changed on their way."""
        inner = world(**options)
        return self.failed(lambda request: change(request, inner(request)))

    def test_sound_connectors_pass(self):
        for options in ({}, {"names_hidden": True}, {"full_content": False}, {"stable": False}, {"size": 1}, {"size": 100}):
            with self.subTest(options):
                self.assertEqual({k: v for k, v in self.tried(world(**options)).items() if v[0] != "ok"}, {})
        for seed in range(40):
            noisy = world(names_hidden=seed % 2 > 0)
            noisy.noise = random.Random(seed)
            noisy.between = lambda noisy=noisy: noisy.put("d2", "Other words") if len(noisy.asked) == 2 else None
            self.assertEqual(self.failed(noisy), {}, "repeated and late news are allowed")

    def test_a_connector_without_changes_is_no_fault(self):
        found = self.tried(world(changes=False))
        self.assertEqual({k for k, v in found.items() if v[0] == "not tested"}, {"changes", "cursor"})
        self.assertIn("every capture lists everything", found["changes"][1])
        self.assertEqual({k for k, v in self.tried(World()).items() if v[0] != "ok"}, {"path", "again", "content"})  # Nothing is in it.
        self.assertEqual(self.trial.unable, {})

    def test_a_busy_system_is_no_fault(self):
        moving = world()
        moving.between = lambda: moving.put(f"n{moving.position}", "More")
        found = self.tried(moving, pages=400)
        self.assertEqual({k: v for k, v in found.items() if v[0] == "failed"}, {})
        self.assertEqual(found["again"], ("not tested", "the system changed in the meantime"))

    def test_the_list(self):
        self.assertIn("answers another request", self.changed(lambda q, p: replace(p, cursor=None) if q.ask == "full" else p)["list"])
        rounds = self.failed(lambda q: Page(q.scope, q.ask, q.cursor, 1, next={None: "a", "a": "b", "b": "a"}[q.cursor]))
        self.assertIn("round in a circle", rounds["list"])
        self.assertIn("failed: no route", self.failed(lambda q: Page(q.scope, q.ask, q.cursor, error="failed", detail="no route"))["list"])
        self.assertIn("no usable answer", self.failed(self.stop("failed"))["list"])

    def stop(self, code: str) -> Callable[[Request], Page]:
        def ask(_: Request) -> Page:
            raise Stopped(code)
        return ask

    def test_what_cannot_be_tried_is_not_called_a_fault(self):
        shut = world()
        shut.denied.add("help")
        for ask, why in ((shut, "may not read this scope"), (self.stop("limit"), "used up"), (self.stop("busy"), "asked to wait"), (world(size=1), "more than 3 pages")):
            with self.subTest(why):
                found = self.tried(ask, pages=3)
                self.assertEqual({v[0] for v in found.values()}, {"not tested"})
                self.assertIn(why, self.trial.unable["help"])

    def test_the_limit(self):
        def greedy(request: Request) -> Page:
            return inner(replace(request, limit=500))
        inner = world(size=100)
        self.assertEqual(self.failed(greedy), {"limit": "9 documents came where 1 were asked for"})

    def test_the_position(self):
        self.assertIn("it was", self.changed(lambda q, p: replace(p, position=1) if q.ask == "content" and q.ids != (NOBODY,) else p)["position"])

    def test_documents_are_told_as_they_are_now(self):
        self.assertIn("d1 is told as it was at position 2, although the list began at 13", self.changed(lambda q, p: replace(p, items=tuple(replace(x, position=2) if x.id == "d1" else x for x in p.items)) if q.ask == "full" else p)["now"])
        self.assertIn("although the list ended at 13", self.changed(lambda q, p: replace(p, items=tuple(replace(x, position=2) for x in p.items)) if q.ask == "content" else p)["now"])

    def test_one_version_with_two_contents(self):
        def other(request: Request, page: Page) -> Page:
            return replace(page, items=tuple(replace(x, text="Other words") if x.id == "d2" else x for x in page.items)) if request.ask == "content" else page
        self.assertEqual(self.changed(other), {"version": "version 1 of d2 came with two contents"})

    def test_two_documents_at_one_path(self):
        double = world()
        double.put("d9", path="d1.md")
        self.assertEqual(self.failed(double), {"path": "d1.md belongs to d1 and to d9"})

    def test_a_list_that_depends_on_the_size_of_its_pages(self):
        def loses(request: Request, page: Page) -> Page:
            return replace(page, items=page.items[:-1]) if request.ask == "full" and page.next and request.limit < 5 else page
        self.assertIn("documents, or say something else", self.changed(loses, size=100)["again"])

    def test_content(self):
        def without(request: Request, page: Page) -> Page:
            return replace(page, items=tuple(replace(x, text=None) for x in page.items)) if request.ask == "content" else page
        self.assertIn("came without content", self.changed(without)["content"])
        self.assertIn("cannot be asked for", self.changed(lambda q, p: replace(p, items=()) if q.ask == "content" else p)["content"])
        self.assertIn("no base64", self.changed(lambda q, p: replace(p, items=tuple(replace(x, text=None, base64="?") if x.state == "present" else x for x in p.items)))["content"])

    def test_a_document_that_does_not_exist(self):
        invented = Item(NOBODY, 1, path="new.md", text="Anything")
        self.assertIn("does not exist", self.changed(lambda q, p: replace(p, items=(invented,)) if q.ids == (NOBODY,) else p)["unknown"])
        self.assertIn("the answer was failed", self.changed(lambda q, p: Page(q.scope, q.ask, error="failed") if q.ids == (NOBODY,) else p)["unknown"])
        self.assertEqual(self.changed(lambda q, p: replace(p, items=(Item(NOBODY, 0, "deleted"),)) if q.ids == (NOBODY,) else p), {})

    def test_changes(self):
        # Somebody asks for the changes twice, and the second time a document is missing or the pages do not end.
        late = world()
        late.between = lambda: late.put("d1", "New words") if len(late.asked) == 1 else None
        asked = []

        def forgets(request: Request) -> Page:
            page = late(request)
            asked.append(request.ask)
            return replace(page, items=()) if asked.count("changes") > 1 else page
        self.assertIn("two answers", self.failed(forgets)["changes"])
        endless = self.changed(lambda q, p: Page(q.scope, q.ask, q.cursor, 99, next={"a": "b"}.get(q.cursor, "a")) if q.ask == "changes" else p)
        self.assertIn("round in a circle", endless["changes"])
        falling = self.changed(lambda q, p: Page(q.scope, q.ask, q.cursor, 50, next="a") if q.cursor and q.cursor[0] == "c" else Page(q.scope, q.ask, q.cursor, 49, resume="c1") if q.cursor == "a" else p)
        self.assertEqual(falling["position"], "it was 50 and then 49")

    def test_a_lost_cursor(self):
        self.assertIn("lost without a word", self.changed(lambda q, p: Page(q.scope, q.ask, q.cursor, 99, resume="c99") if q.cursor == NOWHERE else p)["cursor"])
        self.assertIn("the answer was failed", self.changed(lambda q, p: Page(q.scope, q.ask, q.cursor, error="failed") if q.cursor == NOWHERE else p)["cursor"])


class CommandTests(ConnectedCase):
    def check(self, *args: str, code: int | None = None) -> dict:
        return self.result("connector", "check", self.config, "wiki", *args, code=code)

    def test_a_program_is_tried_and_nothing_is_kept(self):
        connected.save(self.world, self.state)
        found = self.check("--permissions", self.allowed, code=0)
        self.assertEqual((found["failed"], {x["result"] for x in found["rules"]}, found["requests"]), (0, {"ok"}, self.asked()))
        self.assertEqual([x.operation for x in self.store.events()], ["init"])
        self.assertIn("Nothing was recorded", self.cli("connector", "check", self.config, "wiki", "--permissions", self.allowed))
        connected.save(self.world, self.state, says="no page")
        broken = self.check("--permissions", self.allowed, code=1)
        self.assertEqual((broken["failed"], broken["requests"]), (1, 1))
        self.assertIn("not valid JSON", broken["told"][0])
        self.world.denied.add("help")
        connected.save(self.world, self.state)
        self.check("--permissions", self.allowed, code=3)

    def test_it_needs_the_permission_of_a_capture(self):
        connected.save(self.world, self.state)
        self.cli("connector", "check", self.config, "wiki", code=2)
        self.assertIn("needs a permission file", self.stderr)
        for args, said in ((("product",), "belongs to a source of the kind feed"), (("none",), "none"), (("wiki", "--scope", "sales"), "no scope sales"), (("wiki", "--limit", "0"), "--limit expects")):
            self.cli("connector", "check", self.config, *args, "--permissions", self.allowed, code=2)
            self.assertIn(said, self.stderr)
        self.assertEqual(self.asked(), 0)

    def test_a_folder_with_pages(self):
        self.project('root = "pages"')
        resume = connected.export(self.world, self.base / "pages", "a")
        found = {x["rule"]: x["result"] for x in self.check(code=0)["rules"]}
        self.assertEqual(found, {**dict.fromkeys(RULES, "not tested"), "list": "ok", "now": "ok", "position": "ok", "version": "ok", "path": "ok"})
        self.world.put("d1", "New words")
        connected.export(self.world, self.base / "pages", "b", "changes", resume)
        self.assertEqual({x["rule"]: x["result"] for x in self.check(code=0)["rules"]}["changes"], "ok")
        self.write("pages/c.json", "{")
        self.assertEqual(len(self.check(code=1)["no_pages"]), 1)

    def test_status_tells_how_far_everything_is_known(self):
        said = lambda code: self.result("connector", "status", self.config, code=code)["sources"][0]  # noqa: E731
        self.assertEqual([(x["scope"], x["state"], x["known_until"]) for x in said(3)["scopes"]], [("help", "unread", None)])
        self.sync(code=0)
        now = said(0)
        self.assertEqual((now["by"], now["documents"], now["withheld"], now["scopes"][0]["state"]), ("program", 2, False, "current"))
        self.assertTrue(now["scopes"][0]["known_until"] >= now["scopes"][0]["listed_at"])
        self.world.hide("d2")
        self.sync()
        hidden = said(0)
        self.assertEqual((hidden["documents"], hidden["withheld"]), (1, True))
        self.sync(says="no page")
        self.assertEqual((said(3)["scopes"][0]["state"], said(3)["documents"]), ("incomplete", 1))
        self.assertIn("because the connector gave no usable answer", self.cli("connector", "status", self.config, code=3))
        self.world.denied.add("help")
        self.sync()
        shut = said(3)
        self.assertEqual((shut["scopes"][0]["state"], shut["documents"], shut["withheld"]), ("denied", 0, True))
        self.assertNotIn("share", self.cli("connector", "status", self.config, code=3))
        self.assertEqual(load_project(self.config).sources[0].kind, "feed")


if __name__ == "__main__":
    unittest.main()
