"""Other systems in whole projects: a program that the operator allowed, and a folder with exported pages."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import capture, connecting
from kazproof.app.capture import current_view
from kazproof.app.waiting import stoppable
from kazproof.domain.errors import Cancelled, InvalidInput, NotPermitted
from kazproof.domain.wire import utc_text
from kazproof.permissions import Connection, load_permissions
from kazproof.project import load_project
from kazproof.sources.connector import Item, Page, Request, write_page
from kazproof.sources.feed import Stopped
from kazproof.storage.blobs import BlobStore
from kazproof.storage.store import Store
from support import connected
from support.project import ProjectCase, rule_toml, source_toml
from support.world import World

DAY = datetime(2027, 7, 2, 8, tzinfo=timezone.utc)


class ConnectedCase(ProjectCase):
    """A help that lies in another system, and a product with its settings."""

    def setUp(self):
        super().setUp()
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        self.outside = Path(outside.name)
        self.allowed = self.outside / "allowed.toml"
        self.state = self.outside / "world.json"
        self.world = World()
        self.world.put("d1", "# Keep\n\nRecords are kept for 30 days.\n", path="keep.md")
        self.world.put("d2", "# Share\n\nA list can be shared with 5 people.\n", path="share.md")
        self.write("product/limits.json", '{"keep_days": 30, "share_people": 5}')
        self.project()
        self.permit()
        self.cli("init", self.config)

    def project(self, extra: str = "", scopes: str = '["help"]') -> None:
        wiki = f'\n[[sources]]\nid = "wiki"\nkind = "feed"\nscopes = {scopes}\nrole = "publication"\nowner = "Docs"\n{extra}\n'
        self.configure(wiki, source_toml("product", role="behavior"), rules=rule_toml("limits", "behavior", "help", ["product"], ["wiki"]))

    def permit(self, scopes: str = '["help"]', until: str = "", extra: str = "", source: str = "wiki") -> None:
        until = until or (datetime.now(timezone.utc) + timedelta(days=9)).strftime("%Y-%m-%d")
        command = json.dumps([sys.executable, "-B", "-P", str(ROOT / "tests" / "support" / "connected.py"), str(self.state)])
        self.allowed.write_text(f'schema = 1\nproject = "sample-help"\n\n[[connection]]\nname = "wiki-reader"\nsource = "{source}"\nscopes = {scopes}\nuntil = "{until}"\ncommand = {command}\n{extra}', encoding="utf-8")

    def sync(self, *args: str, code: int | None = None, **behavior: object) -> dict:
        connected.save(self.world, self.state, **behavior)
        found = self.run_json("snapshot", self.config, "--source", "wiki", "--permissions", self.allowed, *args, code=code)
        return found["result"]["sources"][0]

    def asked(self) -> int:
        path = self.state.with_suffix(".asked")
        return len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0

    @property
    def store(self) -> Store:
        store = Store.open(load_project(self.config).state, readonly=True)
        self.addCleanup(store.close)
        return store

    def texts(self) -> dict[str, str]:
        view = current_view(self.store, "source:wiki")
        return {p: self.store.blobs.get(e.blob).decode() for p, e in view.entries.items() if e.blob}

    def reasons(self, found: dict) -> list[str]:
        return [g["reason"] for g in found["gaps"]]


class ProgramTests(ConnectedCase):
    def test_documents_come_in_and_stay_up_to_date(self):
        first = self.sync(code=0)
        self.assertEqual((first["changed"], first["completeness"], first["artifacts"], self.texts()), (True, "complete", 2, self.world.visible("help")))
        self.world.put("d1", "# Keep\n\nRecords are kept for 14 days.\n")
        self.world.delete("d2")
        second = self.sync(code=0)
        self.assertEqual((second["changed"], self.texts()), (True, self.world.visible("help")))
        third = self.sync(code=0)
        self.assertEqual((third["changed"], third["snapshot"]), (False, second["snapshot"]))
        reason = next(e.reason for e in reversed(list(self.store.events())) if e.operation == "snapshot")
        self.assertIn("with the permissions", reason)

    def test_without_permission_nothing_starts(self):
        for change, said in ((None, "needs a permission file"), ({"source": "other"}, "allows no program"), ({"until": "2020-01-01"}, "ended on 2020-01-01"),
                             ({"scopes": '["sales"]'}, "does not allow wiki-reader to read help"), ({"extra": 'keys = ["KAZPROOF_NO_SUCH_KEY"]'}, "KAZPROOF_NO_SUCH_KEY, which is not set")):
            with self.subTest(said):
                self.permit(**(change or {}))
                found = self.result("snapshot", self.config, "--source", "wiki", *(("--permissions", self.allowed) if change is not None else ()), code=3)["sources"][0]
                self.assertEqual((found["snapshot"], self.asked()), (None, 0))
                self.assertIn(said, found["gaps"][0]["detail"])

    def test_what_was_read_stays_when_the_permission_ends(self):
        first = self.sync(code=0)
        self.permit(until="2020-01-01")
        found = self.sync(code=3)
        self.assertEqual((found["snapshot"], self.reasons(found)), (first["snapshot"], ["not_permitted"]))
        self.assertEqual(self.texts(), self.world.visible("help"))

    def test_the_program_only_gets_named_keys(self):
        with patch.dict(os.environ, {"KAZPROOF_TEST_KEY": "invented"}), patch.object(connecting, "rest"):
            refused = self.sync(code=3, key="KAZPROOF_TEST_KEY")
            self.assertIn("the key is wrong", refused["gaps"][-1]["detail"])
            self.permit(extra='keys = ["KAZPROOF_TEST_KEY"]')
            self.assertEqual(self.sync(code=0, key="KAZPROOF_TEST_KEY")["completeness"], "complete")

    def test_a_moment_without_network(self):
        with patch.object(connecting, "rest") as pause:
            self.assertEqual(self.sync(code=0, fails=[0, 1])["completeness"], "complete")
        self.assertEqual(([x.args[0] for x in pause.call_args_list], self.asked()), ([2, 4], 3))

    def test_nothing_is_lost_when_the_program_fails(self):
        self.sync(code=0)
        self.world.put("d3", "# New\n\nThere is a new page.\n", path="new.md")
        for behavior, said in (({"says": "{"}, "not valid JSON"), ({"says": '{"format": "kazproof.connector-page", "schema": 7}'}, "schema"), ({"says": "Traceback"}, "")):
            with self.subTest(behavior):
                found = self.sync(code=3, **behavior)
                self.assertEqual((found["completeness"], self.reasons(found), sorted(self.texts())), ("partial", ["incomplete_sync", "connector"], ["keep.md", "share.md"]))
                self.assertIn(said, found["gaps"][-1]["detail"])
        self.assertEqual((self.sync(code=0)["completeness"], self.texts()), ("complete", self.world.visible("help")))

    def test_a_stop_ends_the_reading_and_says_nothing_about_the_source(self):
        connected.save(self.world, self.state, sleep=20)
        began, events = time.monotonic(), self.store.last_event()
        with stoppable(lambda: time.monotonic() - began > 1), self.assertRaises(Cancelled):
            capture.snapshot(self.config, ["wiki"], permissions=self.allowed)
        self.assertLess(time.monotonic() - began, 10)  # The program is ended too.
        self.assertEqual(self.store.last_event(), events)
        self.assertEqual(self.sync(code=0)["artifacts"], 2)

    def test_a_stop_between_two_files(self):
        """Also of a folder with very many files."""
        self.write("product/more.json", "{}")
        kept = []
        real = BlobStore.put
        with patch.object(BlobStore, "put", lambda own, data: kept.append(data) or real(own, data)), stoppable(lambda: len(kept) == 1), self.assertRaises(Cancelled):
            capture.snapshot(self.config, ["product"])
        self.assertEqual(len(kept), 1)

    def test_limits_of_one_capture(self):
        for n in range(20):
            self.world.put(f"x{n:02}", f"# Page {n}\n\nPage {n} is here.\n")
        self.permit(extra="requests = 3")
        first = self.sync(code=3)
        self.assertEqual((first["artifacts"], self.reasons(first), self.asked()), (9, ["incomplete_sync"], 3))
        self.assertIn("used up", first["gaps"][0]["detail"])
        for _ in range(3):
            last = self.sync(code=None)
        self.assertEqual((last["completeness"], last["artifacts"], self.texts()), ("complete", 22, self.world.visible("help")))

    def test_everything_again(self):
        self.sync(code=0)
        before = self.asked()
        self.sync(code=0)
        self.assertEqual(self.asked() - before, 1)
        self.world.size = 1
        before = self.asked()
        self.sync("--full", code=0)
        self.assertGreaterEqual(self.asked() - before, 2)
        self.cli("snapshot", self.config, "--source", "product", "--full", code=2)
        self.assertIn("--full only applies", self.stderr)

    def test_a_lost_change_is_found_when_everything_is_listed_again(self):
        self.sync(code=0)
        self.world.names_hidden = True
        self.world.put("d1", path="kept.md")
        connected.save(self.world, self.state, lost=["d2"])
        for days, expected in ((1, ["kept.md", "share.md"]), (31, ["kept.md"])):
            moment = datetime.now(timezone.utc) + timedelta(days=days)
            self.permit(until="2999-01-01")
            project = load_project(self.config, permissions=self.allowed)
            with Store.open(project.state, clock=lambda: moment) as store:
                capture.take(store, project, [project.sources[0]], actor="test")
            self.assertEqual(sorted(self.texts()), expected)

    def test_age_counts_from_the_last_complete_answer(self):
        self.sync(code=0)
        moment = datetime.now(timezone.utc) + timedelta(days=8)
        project = load_project(self.config, permissions=self.allowed)
        with Store.open(project.state, clock=lambda: moment) as store:
            report = capture.take(store, project, [project.sources[0]], actor="test", capture=False)[0]
            self.assertEqual(self.reasons(report), ["too_old"])
            connected.save(self.world, self.state, says="{")
            report = capture.take(store, project, [project.sources[0]], actor="test")[0]
            self.assertEqual(self.reasons(report), ["incomplete_sync", "too_old", "connector"])
            connected.save(self.world, self.state)
            self.assertEqual(self.reasons(capture.take(store, project, [project.sources[0]], actor="test")[0]), [])


class AskingTests(unittest.TestCase):
    """The program itself is replaced by a list of answers, and the clock by a number."""

    def ask(self, answers: list, **limits: object):
        rule = Connection("reader", ("none",), "wiki", ("help",), DAY + timedelta(days=9), **limits)
        self.time, self.slept = 0.0, []

        def sleep(seconds: float) -> None:
            self.time += seconds
            self.slept.append(seconds)
        ask = connecting.Asking(rule, DAY, clock=lambda: self.time, sleep=sleep)
        self.addCleanup(ask.__exit__)

        def once(request):
            self.time += 1
            return answers.pop(0)
        ask._once = once
        return ask

    def test_waiting_as_long_as_the_system_asks(self):
        busy, good, request = Page("help", "full", error="busy", retry_after=20), Page("help", "full", position=1), Request("help", "full")
        self.assertIs(self.ask([busy, busy, good])(request), good)
        self.assertEqual(self.slept, [20, 20])
        silent = Page("help", "full", error="busy")
        self.assertIs(self.ask([silent, silent, silent, good])(request), good)
        self.assertEqual(self.slept, [2, 4, 8])

    def test_a_stop_while_waiting(self):
        """A system may ask to wait for hours."""
        ask = self.ask([Page("help", "full", error="busy", retry_after=600)], minutes=60)
        ask._sleep = connecting.rest
        began = time.monotonic()
        with stoppable(lambda: time.monotonic() - began > 0.3), self.assertRaises(Cancelled):
            ask(Request("help", "full"))
        self.assertLess(time.monotonic() - began, 5)

    def test_waiting_ends(self):
        request = Request("help", "full")
        for page, minutes, until in ((Page("help", "full", error="busy", retry_after=300), 2, DAY + timedelta(seconds=301)), (Page("help", "full", error="busy", retry_after=10 ** 9), 1440, DAY + timedelta(seconds=86_401)),
                                     (Page("help", "full", error="busy", retry_after=0), 2, DAY + timedelta(seconds=6))):
            with self.subTest(page.retry_after), self.assertRaises(Stopped) as stop:
                self.ask([page] * 9, minutes=minutes)(request)
            self.assertEqual((stop.exception.code, stop.exception.until), ("busy", utc_text(until)))

    def test_requests_in_a_minute(self):
        ask = self.ask([Page("help", "full", position=1)] * 9, rate=6)
        for _ in range(3):
            ask(Request("help", "full"))
        self.assertEqual(self.slept, [9, 9])
        with self.assertRaises(Stopped) as stop:
            ask = self.ask([Page("help", "full", position=1)] * 99, rate=6, minutes=1)
            for _ in range(99):
                ask(Request("help", "full"))
        self.assertEqual((stop.exception.code, ask.requests), ("limit", 6))


class FolderTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.project('root = "export"')
        self.folder = self.base / "export"

    def sync(self, *args: str, code: int | None = None) -> dict:
        return self.run_json("snapshot", self.config, "--source", "wiki", *args, code=code)["result"]["sources"][0]

    def test_no_permission_is_needed(self):
        self.world.size = 1
        connected.export(self.world, self.folder, "all")
        found = self.sync(code=0)
        self.assertEqual((found["completeness"], self.texts()), ("complete", self.world.visible("help")))
        self.assertEqual(self.sync(code=0)["changed"], False)

    def test_changes_are_followed_to_the_last_one(self):
        cursor = connected.export(self.world, self.folder, "a")
        for number, name in enumerate(("z", "b", "k")):  # The names tell nothing about the order.
            self.world.put("d1", f"# Keep\n\nRecords are kept for {number} days.\n")
            self.world.put(f"n{number}", "# New\n\nThis is new.\n")
            cursor = connected.export(self.world, self.folder, name, "changes", cursor)
        found = self.sync(code=0)
        self.assertEqual((found["completeness"], self.texts()), ("complete", self.world.visible("help")))
        self.assertIn("2 days", self.texts()["keep.md"])
        connected.export(self.world, self.folder, "empty", "changes", cursor)  # It leads to itself.
        self.assertEqual(self.sync(code=0)["changed"], False)

    def test_a_new_list_replaces_the_changes(self):
        connected.export(self.world, self.folder, "a")
        self.sync(code=0)
        self.world.delete("d2")
        self.world.put("d3", "# New\n\nThis is new.\n")
        for path in self.folder.iterdir():
            path.unlink()
        self.world.names_hidden = True
        connected.export(self.world, self.folder, "b")
        self.assertEqual((self.sync(code=0)["completeness"], self.texts()), ("complete", self.world.visible("help")))

    def test_what_is_missing_is_told(self):
        self.world.size = 1
        connected.export(self.world, self.folder, "a")
        (self.folder / "a-2.json").rename(self.folder / "a-2.part")
        found = self.sync(code=3)
        self.assertEqual((found["artifacts"], self.reasons(found), found["gaps"][0]["subject"]), (1, ["incomplete_sync", "connector"], "*"))
        (self.folder / "a-2.part").rename(self.folder / "a-2.json")
        self.assertEqual(self.sync(code=0)["artifacts"], 2)

    def test_a_damaged_page_is_never_taken_for_no_news(self):
        cursor = connected.export(self.world, self.folder, "a")
        self.sync(code=0)
        self.world.put("d1", "# Keep\n\nRecords are kept for 1 day.\n")
        connected.export(self.world, self.folder, "b", "changes", cursor)
        whole = (self.folder / "b-1.json").read_bytes()
        (self.folder / "b-1.json").write_bytes(whole[:-9])
        found = self.sync(code=3)
        self.assertEqual(self.reasons(found), ["incomplete_sync", "connector"])
        self.assertIn("b-1.json", found["gaps"][-1]["detail"])
        (self.folder / "b-1.json").write_bytes(whole)
        self.write("export/notes.json", '{"made": "by hand"}')
        found = self.sync(code=None)
        self.assertEqual((self.texts(), found["completeness"]), (self.world.visible("help"), "partial"))
        self.assertEqual([g["detail"] for g in found["gaps"]], ["notes.json was left out, because it is no page"])

    def test_a_damaged_page_that_is_newer_than_a_whole_one(self):
        self.world.changes = False  # Each export is a whole list, so the older one still answers the request.
        connected.export(self.world, self.folder, "a")
        self.sync(code=0)
        self.world.hide("d2")
        connected.export(self.world, self.folder, "b")
        whole = (self.folder / "b-1.json").read_bytes()
        (self.folder / "b-1.json").write_bytes(whole[:-9])
        found = self.sync(code=3)  # Nobody knows what it says. The older page alone would look like the present state.
        self.assertEqual((found["completeness"], self.reasons(found)), ("partial", ["incomplete_sync", "connector"]))
        self.assertIn("b-1.json", found["gaps"][-1]["detail"])
        self.assertIn("cannot be used", self.run_json("connector", "status", self.config, code=3)["result"]["sources"][0]["scopes"][0]["detail"])
        (self.folder / "b-1.json").write_bytes(whole)
        self.assertEqual((self.sync(code=None)["artifacts"], self.texts()), (1, self.world.visible("help")))
        self.assertEqual(self.run_json("connector", "status", self.config, code=0)["result"]["sources"][0]["scopes"][0]["state"], "current")

    def test_two_answers_of_the_same_age_count_neither(self):
        connected.export(self.world, self.folder, "a")
        self.sync(code=0)
        page = lambda text, position: write_page(Page("help", "full", position=position, at="2026-01-20T00:00:00Z", items=(Item("d1", version=position, path="one.md", text=text),)))  # noqa: E731
        (self.folder / "x.json").write_bytes(page("One", 20))
        (self.folder / "y.json").write_bytes(page("Two", 20))
        found = self.sync(code=3)
        self.assertEqual((found["artifacts"], self.texts()), (2, self.world.visible("help")))
        self.assertTrue(any("x.json and y.json answer the same request in two ways" in g["detail"] for g in found["gaps"]))
        (self.folder / "z.json").write_bytes(page("Three", 21))
        self.assertIn("Three", self.sync(code=None) and self.texts().values())

    def test_two_answers_to_one_request(self):
        connected.export(self.world, self.folder, "a")
        (self.folder / "copy.json").write_bytes((self.folder / "a-1.json").read_bytes())
        self.sync(code=0)
        for path in self.folder.iterdir():
            path.unlink()
        for name, text in (("x", "One"), ("y", "Two")):
            other = World()
            other.put("d1", text)
            connected.export(other, self.folder, name)
        self.cli("init", self.config, "--state-dir", self.base / "other")
        found = self.run_json("snapshot", self.config, "--source", "wiki", "--state-dir", self.base / "other", code=None)["result"]["sources"][0]
        self.assertEqual(found["completeness"], "partial")

    def test_an_old_export_is_old(self):
        connected.export(self.world, self.folder, "a", at="2026-01-05T00:00:00Z")
        found = self.sync(code=3)
        self.assertEqual((self.reasons(found), self.store.get(found["snapshot"]).retrieved_at), (["too_old"], "2026-01-05T00:00:00Z"))
        self.assertIn("2026-01-05", found["gaps"][0]["detail"])

    def test_a_scope_that_was_closed(self):
        connected.export(self.world, self.folder, "a")
        self.sync(code=0)
        (self.folder / "b.json").write_bytes(write_page(Page("help", "full", position=2, error="denied")))
        self.assertEqual(self.sync(code=None)["artifacts"], 2)  # It is not newer than what is known.
        (self.folder / "b.json").write_bytes(write_page(Page("help", "full", position=9, error="denied")))
        found = self.sync(code=3)
        self.assertEqual((found["artifacts"], sorted(set(self.reasons(found)))), (0, ["denied", "withheld"]))
        self.world.position = 11
        connected.export(self.world, self.folder, "c")
        self.assertEqual((self.sync(code=0)["artifacts"], self.texts()), (2, self.world.visible("help")))

    def test_a_folder_that_is_not_there(self):
        found = self.sync(code=3)
        self.assertEqual((found["snapshot"], self.reasons(found)), (None, ["source_unavailable"]))


class SettingsTests(ConnectedCase):
    def test_settings_of_a_source(self):
        self.project("accept_hidden = true\nrelist_days = 3\nmax_age_days = 4", '["help", "help", "legal"]')
        source = load_project(self.config).sources[0]
        self.assertEqual((source.scopes, source.by_program, source.accept_hidden, source.relist_days, source.max_age_days), (("help", "legal"), True, True, 3, 4))
        for extra, scopes, said in (("accept_hidden = 1", '["help"]', "accept_hidden expected boolean"), ("relist_days = 0", '["help"]', "relist_days expected a number"), ("", "[]", "scopes expected"),
                                    ('address = "https://help.example/"', '["help"]', "unknown key sources[0].address"), ('root = "../x"', '["help"]', "root"), ('root = ".kazproof/x"', '["help"]', "overlap")):
            with self.subTest(said):
                self.project(extra, scopes)
                with self.assertRaisesRegex(InvalidInput, said.replace("[", r"\[")):
                    load_project(self.config)
        self.configure(source_toml("docs", extra='scopes = ["x"]'))
        with self.assertRaisesRegex(InvalidInput, "unknown key"):
            load_project(self.config)

    def test_settings_of_the_permission(self):
        self.permit(extra='keys = ["WIKI_KEY"]\nseconds = 5\nrequests = 6\nminutes = 7\nrate = 8')
        rule = load_permissions(self.allowed, "sample-help", self.base).connections[0]
        self.assertEqual((rule.name, rule.scopes, rule.keys, rule.seconds, rule.requests, rule.minutes, rule.rate), ("wiki-reader", ("help",), ("WIKI_KEY",), 5, 6, 7, 8))
        for extra, said in (('keys = ["abc-123"]', "never a key itself"), ("seconds = 0", "seconds"), ("rate = -1", "rate"), ("minutes = 9999", "minutes"), ("requests = 0", "requests"), ("other = 1", "unknown key")):
            with self.subTest(said):
                self.permit(extra=extra)
                with self.assertRaisesRegex(InvalidInput, said) as error:
                    load_permissions(self.allowed, "sample-help", self.base)
                self.assertNotIn("abc-123", str(error.exception))
        self.permit()
        text = self.allowed.read_text(encoding="utf-8")
        table = text[text.index("[[connection]]"):]
        for again, said in ((table, "repeats the name"), (table.replace("wiki-reader", "second"), "one program has to be responsible"), (table.replace("wiki-reader", "s").replace('"wiki"', '"w"').replace(json.dumps(sys.executable), '"python"'), "whole path")):
            with self.subTest(said):
                self.allowed.write_text(f"{text}\n{again}", encoding="utf-8")
                with self.assertRaisesRegex(InvalidInput, said):
                    load_permissions(self.allowed, "sample-help", self.base)

    def test_a_program_of_the_project_is_refused(self):
        self.write("reader.py", "")
        text = self.allowed.read_text(encoding="utf-8").replace(json.dumps(str(self.state)), json.dumps(str(self.base / "reader.py")))
        self.allowed.write_text(text, encoding="utf-8")
        with self.assertRaisesRegex(InvalidInput, "reads another system must lie"):
            load_permissions(self.allowed, "sample-help", self.base)

    def test_the_end_of_a_permission(self):
        self.permit(until="2027-07-01")
        rules = load_permissions(self.allowed, "sample-help", self.base)
        self.assertEqual(rules.to_connect("wiki", ("help",), DAY - timedelta(days=1)).name, "wiki-reader")
        with self.assertRaisesRegex(NotPermitted, "ended on 2027-07-01"):
            rules.to_connect("wiki", ("help",), DAY)


if __name__ == "__main__":
    unittest.main()
