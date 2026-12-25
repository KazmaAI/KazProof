"""Reports and settings of the window: the same as in the console, nothing lost, and nothing of a document ever runs."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import unittest
from unittest.mock import patch
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import reporting, settings
from kazproof.assist import shape
from kazproof.domain.errors import Conflict, InvalidInput, KazProofError
from kazproof.extract import rewrite
from kazproof.extract.rewrite import edited
from kazproof.interfaces.window import server
from kazproof.interfaces.window.actions import Action, reports
from kazproof.permissions import DETAILS
from kazproof.project import LIMIT
from kazproof.report import fonts
from kazproof.storage import leftover
from support.browser import CHROME, Browser
from support.project import ProjectCase, rule_toml, source_toml
from support.typeface import font
from support.window import WindowCase
from test_release import SCENARIOS, ReleaseCase

WEB = server.WEB
NASTY = ('say "yes"', "a [list]", "back\\slash", "C:\\new\\table", "طرد، طرود", "it's # no note", "{ brace }", "'''", '"""', "<img src=x onerror=alert(1)>", "tab\there", "\x7f")
FILE = """# Checked every Monday
schema = 1
project = "sample-help"   # do not rename
languages = ["en", "ar"]
as_of = "2027-07-02T00:00:00Z"

# Our words
[[terms]]
id = "parcel"  # the box
names = { en = ["parcel"], ar = ["طرد"] }

# Written by Rana
[[terms]]
id = "refund"
names.en = ["refund"]
names.ar = ["رد المبلغ"]

[[sources]]
id = "help"
kind = "files"
root = "help"
role = "publication"
include = [
  "returns/**",
  "tracking/**",
]
exclude = [
  "old/**",  # until 2028
]

[sources.locales]
ar = ["ar/**"]  # the team in Amman

[[sources]]
id = "policy"
kind = "files"
root = "policy"
role = "obligation"
approval = "approved"

[[rules]]
id = "returns"
question = "obligation"
within = "all"
authority = ["policy"]
targets = ["help"]
require_approval = true
# the end"""


def notes(text: str) -> list[str]:
    return re.findall(r"#[^\r\n]*", text)


def values(text: str) -> dict:
    return tomllib.loads(text)


class RewriteTests(unittest.TestCase):
    """One value changes, and everything else stays letter by letter."""

    def test_only_the_named_value_changes(self):
        for name, now, before, after in (("terms[0].names.en", ["parcel", "box"], 'en = ["parcel"]', 'en = ["parcel", "box"]'), ("terms[1].names.ar", ["مال"], 'names.ar = ["رد المبلغ"]', 'names.ar = ["مال"]'),
                                         ("sources[1].approval", "draft", 'approval = "approved"', 'approval = "draft"'), ("rules[0].require_approval", False, "require_approval = true", "require_approval = false"),
                                         ("sources[0].locales.ar", ["ar/**", "x/**"], 'ar = ["ar/**"]  #', 'ar = ["ar/**", "x/**"]  #'), ("sources[0].include", ["a/**"], '  "returns/**",\n  "tracking/**",\n', '  "a/**",\n')):
            for ends in ("\n", "\r\n"):
                with self.subTest(name, ends=ends):
                    text = FILE.replace("\n", ends)
                    self.assertEqual(edited(text, [{"at": name, "to": now}]), text.replace(before.replace("\n", ends), after.replace("\n", ends)))

    def test_any_text_comes_back_as_it_was_typed(self):
        for word in NASTY:
            for change in ({"at": "terms[0].names", "to": {"en": [word]}}, {"at": "terms", "add": {"id": "new", "names": {"en": [word], "ar": [word]}}}, {"at": "terms[1].names.en", "to": [word, "x"]}):
                with self.subTest(word, at=change["at"]):
                    found = edited(FILE, [change])
                    self.assertIn(word, json.dumps(values(found)["terms"], ensure_ascii=False).encode().decode("utf-8") if '"' not in word and "\\" not in word and word.isprintable() else word)
                    self.assertIn([word] if "to" not in change or isinstance(change["to"], dict) else [word, "x"], [v for t in values(found)["terms"] for v in t["names"].values()])
                    self.assertEqual(notes(found.replace(json.dumps(word, ensure_ascii=False), "")), notes(FILE))

    def test_a_row_goes_with_what_belongs_to_it(self):
        found = edited(FILE, [{"at": "terms[0]", "remove": True}])
        self.assertEqual([x["id"] for x in values(found)["terms"]], ["refund"])
        self.assertIn("# Written by Rana", found)
        found = edited(FILE, [{"at": "terms[0]", "remove": True}, {"at": "terms[1]", "remove": True}])
        self.assertNotIn("terms", values(found))
        found = edited(FILE, [{"at": "sources[0]", "remove": True}, {"at": "rules[0]", "remove": True}])
        self.assertEqual([x["id"] for x in values(found)["sources"]], ["policy"])
        self.assertNotIn("Amman", found)

    def test_a_new_row_follows_the_last_one_of_its_list(self):
        found = edited(FILE, [{"at": "terms", "add": {"id": "a", "names": {"en": ["a"]}}}, {"at": "terms", "add": {"id": "b", "names": {"en": ["b"]}}}])
        self.assertEqual([x["id"] for x in values(found)["terms"]], ["parcel", "refund", "a", "b"])
        self.assertLess(found.index('id = "b"'), found.index("[[sources]]"))
        self.assertEqual(found.replace(found[found.index('\n[[terms]]\nid = "a"'):found.index("\n[[sources]]")], ""), FILE)

    def test_the_end_of_a_file_without_a_last_line_break(self):
        found = edited(FILE, [{"at": "gate.new.High", "to": 0}, {"at": "figures.max_age_days", "to": 30}])
        self.assertTrue(found.startswith(FILE + "\n"))
        self.assertEqual((values(found)["gate"], values(found)["figures"]), ({"new": {"High": 0}}, {"max_age_days": 30}))

    def test_a_note_inside_of_a_value_is_never_lost(self):
        with self.assertRaisesRegex(Conflict, "holds notes"):
            edited(FILE, [{"at": "sources[0].exclude", "to": ["x/**"]}])

    def test_a_text_that_says_something_else_than_asked_never_leaves(self):
        """The last net: whatever goes wrong while writing, the values are compared."""
        for wrong in (lambda text, path, value: text, lambda text, path, value: text + "\nmore = 1", lambda text, path, value: text + "\n[["):
            with patch.object(rewrite, "_put", wrong), self.assertRaisesRegex(Conflict, "a form cannot change"):
                edited(FILE, [{"at": "as_of", "to": "2027-07-03T00:00:00Z"}])

    def test_what_is_no_change_is_refused(self):
        for change in ({}, {"at": "terms"}, {"at": "terms", "to": 1, "add": 2}, {"at": "terms[9]", "remove": True}, {"at": "terms[9].id", "to": "x"}, {"at": "nothing.here", "remove": True}, {"at": "terms[0]", "remove": 1}, {"at": "", "to": 1}, {"at": "schema", "to": 1.5}, {"at": "schema", "to": None}, 7):
            with self.subTest(change), self.assertRaises(InvalidInput):
                edited(FILE, [change])

    def test_many_changes_at_once_say_what_they_were_asked_to(self):
        """Whatever is asked for, the result holds it with every note, or nothing is changed."""
        chance, done = random.Random(20261224), 0
        for turn in range(1500):
            ends = chance.choice(("\n", "\r\n"))
            text = (FILE + chance.choice(("", "\n"))).replace("\n", ends)
            some = lambda: chance.sample(NASTY, chance.randint(1, 3))
            changes = [chance.choice(({"at": f"terms[{chance.randint(0, 1)}].names", "to": {"en": some(), "ar": some()}}, {"at": f"terms[{chance.randint(0, 1)}].names.en", "to": some()}, {"at": "terms", "add": {"id": f"n{turn}", "names": {"ar": some()}}},
                                      {"at": f"terms[{chance.randint(0, 1)}]", "remove": True}, {"at": "sources[0].include", "to": some()}, {"at": "sources[0].locales", "to": {"en": some()}}, {"at": "sources[1].owner", "to": some()[0]}, {"at": "rules[0]", "remove": True},
                                      {"at": "gate.questions", "to": turn}, {"at": "gate.new", "to": {"Low": 1}}, {"at": "languages", "to": some()})) for _ in range(chance.randint(1, 4))]
            try:
                found = edited(text, changes)
            except InvalidInput:  # The same row is removed and changed.
                self.assertTrue(any("remove" in x for x in changes), changes)
                continue
            done += 1
            self.assertEqual(found.replace("\r\n", "") if ends == "\r\n" else found, (found.replace("\r\n", "") if ends == "\r\n" else found).replace("\n" if ends == "\r\n" else "\r", ""), "one kind of line break")
            for note in ("# Checked every Monday", "# do not rename", "# Our words", "# Written by Rana", "# until 2028", "# the end"):
                self.assertIn(note, found, changes)
        self.assertGreater(done, 1000)


class SettingsCase(ProjectCase):
    """A project in a folder of its own, so that the settings of the person lie outside of it."""

    def setUp(self):
        super().setUp()
        self.place = self.base / "check"
        self.config = self.place / "project.toml"
        self.save(FILE)
        self.write("check/help/returns/a.md", "# Returns\n")
        self.write("check/policy/a.md", "# Returns\n")

    def save(self, text: str | bytes) -> None:
        self.write("check/project.toml", text)

    def text(self) -> str:
        return self.config.read_bytes().decode("utf-8")

    def change(self, *edits: dict, code: int = 0, more: tuple = ()) -> dict:
        return self.result("settings", "change", self.config, "--edit", json.dumps(list(edits)), *more, code=code)

    def refused(self, *args: object) -> str:
        before = self.config.read_bytes()
        self.cli("settings", "change", self.config, *args, code=2)
        self.assertEqual(self.config.read_bytes(), before)
        return self.stderr


class ConsoleTests(SettingsCase):
    def test_a_change_keeps_the_version_before(self):
        self.config.write_bytes(settings.BOM + FILE.replace("\n", "\r\n").encode("utf-8"))
        before = self.config.read_bytes()
        done = self.change({"at": "terms[0].names.en", "to": ["parcel", "box"]})
        self.assertEqual(self.config.read_bytes(), before.replace(b'en = ["parcel"]', b'en = ["parcel", "box"]'))
        self.assertEqual((self.place / done["kept"]).read_bytes(), before)
        self.assertEqual((self.place / "project.earlier/.gitignore").read_bytes().splitlines()[-1], b"*")
        self.assertEqual([x["name"] for x in self.result("settings", "show", self.config)["earlier"]], [Path(done["kept"]).name])
        old = self.result("settings", "show", self.config, "--earlier", Path(done["kept"]).name)
        self.assertEqual(old["text"], before.decode("utf-8-sig"))
        self.cli("settings", "show", self.config, "--earlier", "../project.toml", code=2)

    def test_a_change_that_does_not_load_is_never_written(self):
        for change, told in (({"at": "terms[0].names", "remove": True}, "missing terms"), ({"at": "sources[1]", "remove": True}, "unknown source"), ({"at": "as_of", "to": "tomorrow"}, "as_of"), ({"at": "languages", "to": ["en"]}, "unknown key"),
                             ({"at": "access.network", "to": True}, "only false is permitted"), ({"at": "permissions", "to": {"network": True}}, "unknown key"), ({"at": "sources[0].root", "to": "../elsewhere"}, "")):
            with self.subTest(change):
                self.assertIn(told, self.refused("--edit", json.dumps([change])))
        new = self.write("new.toml", FILE.replace("schema = 1", "schema = 1\nx = ["))
        self.assertIn("line", self.refused("--with", new))
        self.assertIn("UTF-8", self.refused("--with", self.write("new.toml", FILE.encode("cp1256", "replace"))))
        self.assertIn("256 KiB", self.refused("--with", self.write("new.toml", FILE + "\n#" + "x" * LIMIT)))
        self.assertIn("--with", self.refused())
        self.assertIn("list", self.refused("--edit", "{"))
        self.assertFalse((self.place / "project.earlier").exists())

    def test_a_test_writes_nothing(self):
        done = self.change({"at": "terms[0]", "remove": True}, more=("--dry-run",))
        self.assertEqual((done["written"], done["effects"], self.text()), (False, ["words"], FILE))
        self.assertFalse((self.place / "project.earlier").exists())
        self.assertFalse(self.change({"at": "terms[0].names.en", "to": ["parcel"]})["changed"])
        self.assertFalse((self.place / "project.earlier").exists())

    def test_somebody_else_changed_the_file(self):
        was = self.result("settings", "show", self.config)["digest"]
        self.save(FILE + "\n# mine\n")
        self.assertIn("changed since you opened it", self.refused("--edit", json.dumps([{"at": "terms[0]", "remove": True}]), "--was", was))
        self.assertIn("changed since you opened it", self.refused("--with", self.write("new.toml", FILE), "--was", was))
        self.change({"at": "terms[0]", "remove": True}, more=("--was", self.result("settings", "show", self.config)["digest"]))

    @unittest.skipIf(os.name == "nt", "Windows has no such rights")
    def test_the_rights_of_the_file_stay(self):
        self.config.chmod(0o640)
        self.change({"at": "terms[0]", "remove": True})
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o640)

    def test_of_two_at_once_one_wins_and_the_other_is_told(self):
        was, start, told = self.result("settings", "show", self.config)["digest"], threading.Barrier(6), []

        def one(number: int) -> None:
            start.wait()
            try:
                settings.change(self.config, edits=json.dumps([{"at": "terms", "add": {"id": f"n{number}", "names": {"en": [f"n{number}"]}}}]), was=was)
                told.append(number)
            except KazProofError as error:
                told.append(str(error))
        threads = [threading.Thread(target=one, args=(n,)) for n in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        won = [x for x in told if isinstance(x, int)]
        self.assertEqual(len(won), 1, told)
        self.assertTrue(all("Nothing was written" in x for x in told if isinstance(x, str)), told)
        self.assertEqual([x["id"] for x in values(self.text())["terms"]], ["parcel", "refund", f"n{won[0]}"])

    def test_a_change_during_the_check_is_seen(self):
        real = settings._same_history

        def slow(project):
            self.config.write_text(FILE + "\n# from an editor\n", encoding="utf-8", newline="\n")
            real(project)
        with patch.object(settings, "_same_history", slow), self.assertRaisesRegex(Conflict, "at the same time"):
            settings.change(self.config, edits=json.dumps([{"at": "terms[0]", "remove": True}]))
        self.assertIn("# from an editor", self.text())

    def test_an_editor_that_knows_one_kind_of_line_break(self):
        mixed = FILE.replace("\n", "\r\n").replace("# Our words\r\n", "# Our words\n") + "\r\n"
        self.config.write_bytes(mixed.encode("utf-8"))
        typed = mixed.replace("\r\n", "\n").replace('id = "refund"\n', 'id = "refund"\n# new line\n')
        self.cli("settings", "change", self.config, "--with", self.write("new.toml", typed))
        self.assertEqual(self.text(), mixed.replace('id = "refund"\r\n', 'id = "refund"\r\n# new line\r\n'))
        self.config.write_bytes(settings.BOM + FILE.encode("utf-8"))
        self.cli("settings", "change", self.config, "--with", self.write("new.toml", FILE + "\n# x"))
        self.assertEqual(self.config.read_bytes(), settings.BOM + FILE.encode("utf-8") + b"\n# x", "the sign at the front stays, although no editor shows it")
        self.save(FILE)
        self.cli("settings", "change", self.config, "--with", self.write("new.toml", FILE + "\n# x"))
        self.assertEqual(self.text(), FILE + "\n# x")

    def test_a_damaged_file_is_shown_and_can_be_corrected(self):
        self.save(FILE.replace('names = { en', 'names = { en = ', 1))
        shown = self.result("settings", "show", self.config, code=1)
        self.assertEqual((shown["data"], shown["text"]), (None, self.text()))
        self.assertRegex(shown["problem"], r"\(at line 10, column \d+\)")
        self.assertIn("damaged", self.refused("--edit", '[{"at": "terms[0]", "remove": true}]'))
        done = self.result("settings", "change", self.config, "--with", self.write("new.toml", FILE))
        self.assertEqual((done["effects"], self.text()), (["repaired"], FILE))
        self.save(FILE.encode("utf-16"))
        self.assertIsNone(self.result("settings", "show", self.config, code=1)["text"])

    def test_what_the_next_check_does_differently(self):
        for part, change in (("words", {"at": "terms[0]", "remove": True}), ("sources", {"at": "sources[0].exclude", "remove": True}), ("languages", {"at": "languages", "to": ["en", "ar", "fr"]}), ("rules", {"at": "rules[0].within", "to": "returns"}),
                             ("moment", {"at": "as_of", "to": "2027-07-03T00:00:00Z"}), ("age", {"at": "figures.max_age_days", "to": 3}), ("gate", {"at": "gate.questions", "to": 3}), ("places", {"at": "reports", "to": "out"}),
                             ("comparisons", {"at": "internal", "add": {"id": "x", "names": ["a.b"], "reason": "Not for readers"}})):
            with self.subTest(part):
                self.assertEqual(self.change(change, more=("--dry-run",))["effects"], [part])
        self.assertEqual(settings.EFFECTS.keys(), {"repaired", *settings.PARTS})
        self.assertIn("The next check does the same", self.cli("settings", "change", self.config, "--with", self.write("new.toml", FILE + "\n# x\n")))

    def test_a_new_word_gets_a_name(self):
        self.change({"at": "terms", "add": {"names": {"ar": ["سعر"], "en": ["Unit price!"]}}}, {"at": "terms", "add": {"names": {"en": ["unit price"]}, "avoid": {"en": ["cost"]}}}, {"at": "terms", "add": {"names": {"ar": ["وزن"]}}}, {"at": "terms", "add": {"names": {"ar": ["حجم"]}}}, code=0)
        self.assertEqual([x["id"] for x in values(self.text())["terms"]], ["parcel", "refund", "unit-price", "unit-price-2", "term", "term-2"])

    def test_the_history_keeps_its_project(self):
        self.change({"at": "project", "to": "other"}, more=("--dry-run",))
        self.cli("init", self.config)
        self.assertIn("belongs to the project sample-help", self.refused("--edit", '[{"at": "project", "to": "other"}]'))

    def test_earlier_versions_never_leave_the_folder_of_the_project(self):
        target = self.base / "outside"
        target.mkdir()
        link = self.place / "project.earlier"
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, check=True)
        else:
            link.symlink_to(target, target_is_directory=True)
        self.assertIn("is a link", self.refused("--edit", '[{"at": "terms[0]", "remove": true}]'))
        self.assertEqual(list(target.iterdir()), [])


class SettingsActionTests(SettingsCase, WindowCase):
    def setUp(self):
        super().setUp()
        self.ident = self.known(self.config)

    def keep(self, **given) -> dict:
        return self.job("settings.save", project=self.ident, was=self.ask("settings.look", project=self.ident)["digest"], **given)

    def test_the_page_shows_what_the_console_shows(self):
        shown = self.ask("settings.look", project=self.ident)
        self.assertEqual({k: v for k, v in shown.items() if k not in ("path", "place", "permission")}, self.result("settings", "show", self.config))
        self.assertEqual((shown["path"], shown["permission"]), (str(self.config), ""))
        self.assertFalse(Path(shown["place"]).is_relative_to(self.place))

    def test_the_page_changes_what_the_console_changes(self):
        edits = json.dumps([{"at": "terms", "add": {"names": {"en": list(NASTY)}}}, {"at": "terms[0]", "remove": True}, {"at": "sources[0].owner", "to": "Rana"}])
        tried = self.ask("settings.try", project=self.ident, was=self.ask("settings.look", project=self.ident)["digest"], edits=edits)["result"]
        self.assertEqual(self.text(), FILE)
        done = self.keep(edits=edits)["outcome"]["result"]
        self.assertEqual((tried["digest"], tried["effects"]), (done["digest"], ["words", "sources"]))
        page, _ = self.text(), self.save(FILE)
        self.cli("settings", "change", self.config, "--edit", edits)
        self.assertEqual(self.text(), page)
        self.assertEqual(self.ask("settings.earlier", project=self.ident, name=Path(done["kept"]).name), {"text": FILE, "problem": ""})

    def test_a_long_file_is_no_long_word(self):
        long = FILE + "\n" + "# طويل\n" * 9000
        self.keep(text=long)
        self.assertEqual(self.text(), long)
        self.assertIn("longer than", self.call("/api/start/settings.save", project=self.ident, was="x", text="x" * (LIMIT + 1))["error"])
        self.assertIn("longer than 4000", self.call("/api/start/settings.save", project=self.ident, was="x" * 4001, text="x")["error"])
        self.assertEqual([x for x in reports.SHELF.folders if any(x.glob("project.toml"))], [], "the text of a file is not left among the temporary files")

    def test_an_old_page_overwrites_nothing(self):
        was = self.ask("settings.look", project=self.ident)["digest"]
        self.save(FILE + "\n# other\n")
        for given in ({"text": FILE}, {"edits": '[{"at": "terms[0]", "remove": true}]'}):
            self.assertIn("changed since", self.job("settings.save", state="failed", project=self.ident, was=was, **given)["error"])
        self.assertEqual(self.text(), FILE + "\n# other\n")
        self.assertFalse(self.call("/api/ask/settings.look", project=self.ident, path="x")["ok"])

    def permit(self, more: str, project: str = "sample-help") -> Path:
        place = self.home.permissions_place(self.config)
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text(f'schema = 1\nproject = "{project}"\n{more}', encoding="utf-8")
        return place

    def test_only_the_file_of_this_person_allows_something(self):
        self.save(FILE + '\n\n[[sources]]\nid = "site"\nkind = "live"\naddress = "https://help.example.invalid/"\nrole = "publication"\n\n[[sources]]\nid = "far"\nkind = "files"\nelsewhere = true\nrole = "publication"\n')
        self.write("check/permissions.toml", 'schema = 1\nproject = "sample-help"\n')
        shown = self.ask("settings.look", project=self.ident)
        self.assertEqual((shown["permission"], shown.get("allowed")), ("", None))
        self.assertEqual((shown["asks"]["network"], shown["asks"]["folders"]), ([{"source": "site", "address": "https://help.example.invalid/"}], ["far"]))
        far = self.base.parent / f"{self.base.name}-far"
        far.mkdir()
        self.addCleanup(far.rmdir)
        place = self.permit(f'[[network]]\nsource = "site"\norigins = ["https://help.example.invalid"]\nuntil = "2020-01-01"\n\n[[folder]]\nsource = "far"\npath = {json.dumps(str(far))}\n')
        shown = self.ask("settings.look", project=self.ident)
        self.assertEqual(shown["permission"], str(place))
        self.assertTrue(shown["allowed"]["network"][0]["ended"])
        self.assertEqual((shown["allowed"]["folders"][0]["sources"], shown["allowed"]["folders"][0]["places"], shown["allowed"]["folders"][0]["ended"]), (["far"], [str(far)], False))
        self.assertEqual(shown["allowed"], self.result("settings", "show", self.config, "--permissions", place)["allowed"])

    def test_a_permission_file_with_a_mistake_allows_nothing_and_closes_no_page(self):
        self.permit("", "other")
        shown = self.ask("settings.look", project=self.ident)
        self.assertEqual(shown["allowed"], {})
        self.assertIn("project", shown["refused"])
        self.assertEqual(shown["project"], "sample-help")
        self.keep(edits='[{"at": "terms[0]", "remove": true}]')


class ShelfTests(ProjectCase):
    def test_only_the_newest_files_are_kept(self):
        old, new = self.base / "kazproof-window-0000_old", self.base / "kazproof-window-0000_new"
        for x in (old, new):
            (x / "in").mkdir(parents=True)
        os.utime(old, (time.time() - leftover.LONG - 60,) * 2)
        shelf = reports.Shelf()
        leftover.begins("window")  # From here on it is known that this program is there.
        with patch.object(reports.tempfile, "tempdir", str(self.base)), patch.object(reports.atexit, "register") as ends:
            made = [shelf.folder() for _ in range(reports.KEPT + 3)]
        self.assertEqual([x.is_dir() for x in made], [False] * 3 + [True] * reports.KEPT)
        self.assertEqual((old.exists(), new.exists()), (False, True), "another window can still be open")
        ends.assert_called_once()


class ReportCase(ReleaseCase, WindowCase):
    """The release after its product changed, with one frozen state before that."""

    def setUp(self):
        super().setUp()
        self.prepare()
        self.frozen = self.result("baseline", "freeze", self.config, "--reason", "Before the change")["baseline"]["id"]
        self.step(SCENARIOS["the Regulated plan gets 14 days as well"])
        self.ident = self.known(self.config)

    def taken(self, file: dict) -> bytes:
        status, _, data = self.send("GET", f"/api/files/{file['token']}")
        self.assertEqual((status, len(data)), (200, file["bytes"]))
        return data

    def make(self, kind: str, **given) -> tuple[dict, dict[str, bytes]]:
        done = self.job("reports.make", project=self.ident, kind=kind, **given)["result"]
        return done, {x["name"]: self.taken(x) for x in done["files"]}

    def console(self, *args: object) -> dict[str, bytes]:
        out = self.base / "out"
        self.cli(*args, "--output", out)
        found = {x.name: x.read_bytes() for x in out.iterdir() if x.name != "manifest.json"}
        for x in out.iterdir():
            x.unlink()
        return found


@unittest.skipUnless(CHROME, "needs Chrome or Edge")
class FontTests(ReportCase):
    """A computer without a font for the letters of a report. The program asks for an option of the terminal, which nobody has in the window."""

    def test_the_page_leads_to_the_part_that_is_missing(self):
        with patch.object(fonts, "folders", lambda: []), Browser(width=1000) as page:
            self.assertIn("--font", self.job("reports.make", state="failed", project=self.ident, kind="pdf", languages=["ar"])["error"])
            for language in ("en", "ar"):
                own = json.loads((WEB / f"texts/reports.{language}.json").read_text(encoding="utf-8"))
                self.ask("person.set", person="Rana", language=language)
                page.open(self.address(f"/project/{self.ident}/reports"))
                page.click("input[value=pdf]")
                page.click(".foot .primary")
                page.wait("!!document.querySelector('.refused')")
                said = page.text(".refused")
                self.assertIn(own["reports.nofont"], said)
                self.assertNotIn("--font", said)
                self.assertNotIn(own["reports.failed"], said)
                page.click(".refused button", own["reports.nofont.go"])
                page.wait("location.hash === '#/needs/font'")
            self.assertEqual(page.errors, [])


class ReportActionTests(ReportCase):
    def test_every_kind_is_the_report_of_the_console(self):
        project = {x: x.read_bytes() for x in self.root.rglob("*") if x.is_file() and ".kazproof" not in x.parts}
        letters = self.base / "letters"  # A computer can have no font at all, and what is compared here does not depend on one.
        letters.mkdir()
        (letters / "DejaVuSans.ttf").write_bytes(font())
        change = patch.object(fonts, "folders", lambda: [letters])
        change.start()
        self.addCleanup(change.stop)
        for kind in reports.FORMATS:
            with self.subTest(kind):
                done, files = self.make(kind, languages=["en", "ar"])
                self.assertEqual(files, self.console("report", self.config, "--format", kind, "--in", "en", "--in", "ar"))
                with zipfile.ZipFile(io.BytesIO(self.taken(done["whole"]))) as whole:
                    self.assertEqual({x: whole.read(x) for x in whole.namelist() if x != "manifest.json"}, files)
                    self.assertEqual(json.loads(whole.read("manifest.json")), done["report"]["result"]["manifest"])
        done, files = self.make("dashboard", languages=["ar"])
        console = self.console("dashboard", self.config, "--in", "ar")
        self.assertEqual(files.keys(), console.keys())
        self.assertEqual(files["report.ar.html"], console["report.ar.html"])
        self.assertEqual({x: x.read_bytes() for x in self.root.rglob("*") if x.is_file() and ".kazproof" not in x.parts}, project, "the project stays as it was")

    def test_a_part_and_an_earlier_state(self):
        done, files = self.make("json", severity=["High", "Medium"], owner=["docs"], question=["behavior"], source=["guide"], language=["ar"], since=["new"], compared=self.frozen)
        self.assertEqual(files, self.console("report", self.config, "--format", "json", "--severity", "High", "--severity", "Medium", "--owner", "docs", "--question", "behavior", "--source", "guide", "--language", "ar", "--since", "new", "--compared-with", self.frozen))
        left = done["report"]["result"]["left_out"]
        self.assertTrue(left["findings"] and left["places"])
        self.assertEqual(left, json.loads(files["report.json"])["left_out"])
        _, files = self.make("json", baseline=self.frozen, compared="none")
        self.assertEqual(files, self.console("report", self.config, "--format", "json", "--baseline", self.frozen, "--compared-with", "none"))
        self.assertIn("baseline", self.job("reports.make", state="failed", **{"project": self.ident, "kind": "json", "compared": "baseline:none"})["error"])
        for wrong in ({"kind": "exe"}, {"kind": "json", "baseline": "--output=x"}, {"kind": "json", "severity": ["--as=x"]}, {"kind": "json", "output": "x"}):
            told = self.call("/api/start/reports.make", project=self.ident, **wrong)
            if told["ok"]:
                told = self.job("reports.make", state="failed", project=self.ident, **wrong)
            self.assertTrue(told["error"], wrong)

    def test_what_can_be_chosen(self):
        about, shown = self.ask("reports.about", project=self.ident), self.result("report", self.config)["report"]
        self.assertTrue(about["ready"])
        self.assertEqual((about["complete"], about["open"], about["since"]["id"]), (shown["complete"], len(shown["open"]), self.frozen))
        self.assertEqual(about["outstanding"], sum(x["status"] == "open" for x in shown["findings"]))
        self.assertEqual((about["languages"], [x["id"] for x in about["states"]]), (["ar", "en", "fr"], [self.frozen]))
        self.config.write_text(edited(self.config.read_text(encoding="utf-8"), [{"at": "rules[0]", "remove": True}]), encoding="utf-8", newline="\n")
        about = self.ask("reports.about", project=self.ident)
        self.assertEqual((about["ready"], "audit" in about["reason"]), (False, True))

    def test_the_page_makes_the_whole_report_only_once(self):
        """With tens of thousands of differences that takes long, and nothing has changed when somebody comes back to the page."""
        about = lambda: self.ask("reports.about", project=self.ident)
        with patch.object(reporting, "project_view", side_effect=reporting.project_view) as made:
            first = about()
            self.assertEqual((about(), made.call_count), (first, 1))
            frozen = self.result("baseline", "freeze", self.config, "--reason", "Once more")["baseline"]["id"]
            self.assertIn(frozen, [x["id"] for x in about()["states"]])
            self.assertEqual(made.call_count, 2)
            self.config.write_text(edited(self.config.read_text(encoding="utf-8"), [{"at": "sources[2].readers", "to": ["legal"]}]), encoding="utf-8", newline="\n")
            self.assertFalse(about()["ready"])  # The rules changed, so nothing that was known holds.

    def test_the_files_can_stay_in_the_project(self):
        self.write("release/reports/own.txt", "mine")
        done, files = self.make("markdown", keep=True)
        self.assertEqual(done["folder"], str(self.root / "reports"))
        self.assertEqual({x.name: x.read_bytes() for x in (self.root / "reports").iterdir() if x.name not in ("manifest.json", "own.txt")}, files)
        self.assertTrue((self.root / "reports/own.txt").is_file())
        self.assertEqual(self.make("dashboard", keep=True)[0]["folder"], str(self.root / "reports/dashboard"))

    def test_a_report_for_others(self):
        self.assertIn("permission", self.job("reports.make", state="failed", project=self.ident, kind="json", audience="customers")["error"])
        place = self.home.permissions_place(self.config)
        place.parent.mkdir(parents=True)
        rule = '\n[[sharing]]\naudience = "{}"\ntitle = "Help"\nsources = ["guide"]\nuntil = "{}"\nshow = ["owners"]\n'
        place.write_text('schema = 1\nproject = "one-release"\n' + rule.format("customers", "2099-12-31") + rule.format("former", "2020-12-31"), encoding="utf-8")
        self.assertEqual(self.ask("reports.about", project=self.ident)["audiences"], ["customers"])
        self.assertTrue(self.make("json")[1], "a permission that a report does not need is not in its way")
        done, files = self.make("json", audience="customers")
        self.assertEqual(files, self.console("report", self.config, "--format", "json", "--for", "customers", "--permissions", place))
        self.assertEqual(set(done["report"]["result"]["hidden"]), set(DETAILS) - {"owners"})
        for title, called in (("Partners: 2027/Q1?", "Partners-2027-Q1"), ("..\\\\..\\\\out", "out"), ("مركز المساعدة", "مركز-المساعدة"), ("???", "report"), ("x" * 200, "x" * 80)):  # Any text can be a title, and not every one a name.
            with self.subTest(title):
                place.write_text('schema = 1\nproject = "one-release"\n' + rule.format("customers", "2099-12-31").replace('"Help"', f'"{title}"'), encoding="utf-8")
                offered = self.make("json", audience="customers")[0]["whole"]
                self.assertEqual(offered["name"], f"{called}-json.zip")
                self.assertTrue(self.window.files.get(offered["token"]).path.resolve().is_relative_to(reports.SHELF.place.resolve()))
        place.write_text('schema = 1\nproject = "one-release"\n' + rule.format("customers", "2099-12-31"), encoding="utf-8")
        self.assertTrue(self.job("reports.make", state="failed", project=self.ident, kind="json", audience="customers", keep=True)["error"])
        self.assertFalse((self.root / "reports").exists())

    def test_all_files_are_called_like_the_folder(self):
        """The ID of this project is only what is left of the name of its folder. Others do not get to know that name."""
        config = self.base / "عملاء 2026" / "project.toml"
        shutil.copytree(self.config.parent, config.parent, ignore=shutil.ignore_patterns(".kazproof", "reports"))
        config.write_text(re.sub("(?m)^project = .*$", 'project = "2026"', config.read_text(encoding="utf-8")), encoding="utf-8")
        for command in ("init", "snapshot", "audit"):
            self.cli(command, config, code=None)
        self.ident = self.known(config)
        self.assertEqual(self.make("json")[0]["whole"]["name"], "عملاء-2026-json.zip")
        place = self.home.permissions_place(config)
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text('schema = 1\nproject = "2026"\n[[sharing]]\naudience = "customers"\ntitle = "2026"\nsources = ["guide"]\nuntil = "2099-12-31"\nshow = []\n', encoding="utf-8")
        done, files = self.make("json", audience="customers")
        self.assertEqual(done["whole"]["name"], "2026-json.zip")
        self.assertNotIn("عملاء", files["report.json"].decode("utf-8"))

    def test_only_what_these_people_may_read(self):
        self.config.write_text(edited(self.config.read_text(encoding="utf-8"), [{"at": "sources[2].readers", "to": ["legal"]}]), encoding="utf-8", newline="\n")
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.ask("reports.about", project=self.ident)["readers"], ["legal"])
        done, files = self.make("json", readers=["writers"])
        self.assertEqual(files, self.console("report", self.config, "--format", "json", "--as", "writers"))
        self.assertEqual(done["report"]["shown_to"], ["writers"])
        named = lambda data: {x["name"] for x in json.loads(data["report.json"])["sources"]}
        self.assertEqual(named(self.make("json")[1]) - named(files), {"policy"})


class FrameTests(WindowCase):
    def test_the_word_for_styles_belongs_to_one_window(self):
        policy = self.send("GET", "/mark.svg")[1]["Content-Security-Policy"]
        nonce = re.search(r"style-src 'self' 'nonce-([\w-]{20,})';", policy)[1]
        self.assertEqual(policy.count("nonce-"), 1)
        self.assertIn("script-src 'self';", policy)
        self.assertNotIn(nonce, server.Window(self.home, lambda *_: None).safe["Content-Security-Policy"])
        self.assertNotIn("{", policy)

    def test_a_text_can_have_its_own_limit(self):
        rule = {"type": "object", "properties": {"a": {"type": "string", "maxLength": 5000}, "b": {"type": "string"}}, "required": [], "additionalProperties": False}
        self.assertEqual(shape.problem({"a": "x" * 5000, "b": "x" * 4000}, rule), "")
        for wrong in ({"a": "x" * 5001}, {"b": "x" * 4001}):
            self.assertIn("longer than", shape.problem(wrong, rule))

    def test_a_pattern_keeps_its_order_inside_of_arabic_words(self):
        """Without these marks `ar/**` is drawn from right to left, and somebody would type what they see."""
        found = 0
        for name, text in json.loads((WEB / "texts/reports.ar.json").read_text(encoding="utf-8")).items():
            for pattern in re.findall(r"[\w.*/-]*[*/][\w.*/-]*[\w*]", re.sub("\u2066[^\u2066\u2069]*\u2069", lambda m: "" if "/" in m[0] else m[0], text)):
                self.fail(f"{name}: {pattern}")
            found += len(re.findall("\u2066[^\u2069]*/[^\u2069]*\u2069", text))
        self.assertGreater(found, 4)

    def test_every_word_that_the_page_puts_together(self):
        known = json.loads((WEB / "texts/reports.en.json").read_text(encoding="utf-8")).keys()
        parts = {"reports.kind": reports.KINDS, "reports.for": reports.KINDS, "reports.effect": settings.EFFECTS, "reports.detail": DETAILS, "reports.table": ("findings", "statements", "evidence", "causes", "open", "sources", "totals"),
                 "reports.left": ("findings", "places", "answers", "open"), "reports.state": ("audit", "provisional", "exceptions", "clean"), "reports.in": ("en", "ar", "both"), "reports.role": reports.r.QUESTIONS, "reports.approval": ("approved", "draft", "unstated"), **{f"reports.{k}": v for k, v in reports.CHOICES.items()}}
        for start, names in parts.items():
            self.assertLessEqual({f"{start}.{x}" for x in names}, known)
        code = "".join((WEB / "pages" / x).read_text(encoding="utf-8") for x in ("reports.js", "settings.js"))
        own, may = (set(re.findall(rf'(?<![\w.]){x}\("([\w.]+)"', code)) for x in ("its", "may"))
        fields = set(re.findall(r'field\(app, "(\w+)"', code))
        self.assertTrue(own and may and len(fields) > 10)
        self.assertLessEqual({f"reports.set.{x}" for x in own | fields | {f"{x}.hint" for x in fields}} | {f"reports.may.{x}" for x in may}, known)
        used = {f"{x}" for x in re.findall(r"reports\.[\w.]+\w", code)}
        used |= {f"reports.{x}" for x in re.findall(r'chooser\("(\w+)"', code)}
        dynamic = tuple(f"{x}." for x in (*parts, "reports.set", "reports.may", "reports.only", "reports.group", "reports.file"))
        self.assertEqual({x for x in known if x not in used and not x.startswith(dynamic)}, set(), "a text that nothing shows")


@unittest.skipUnless(CHROME, "needs Chrome or Edge")
class SettingsPageTests(SettingsCase, WindowCase):
    def setUp(self):
        super().setUp()
        self.ident = self.known(self.config)

    def go(self, page: Browser, part: str, *, first: bool = False) -> None:
        """`first` loads the page. Without it only the place changes, as with a link, and what was typed stays."""
        if first:
            page.open(self.address(f"/project/{self.ident}/settings{part}"))
        else:
            page.js(f"delete document.body.dataset.ready; location.hash = '#/project/{self.ident}/settings{part}'; 1")
        page.wait("document.body.dataset.ready")
        page.wait("document.querySelectorAll('#page > *').length === 1")

    def type(self, page: Browser, where: str, value: str) -> None:
        page.js(f"(() => {{ const e = {where}; e.value = {json.dumps(value)}; e.dispatchEvent(new Event('input', {{bubbles: true}})); }})()")

    def saved(self, page: Browser) -> str:
        page.js("document.querySelector('.card.done')?.remove()")
        page.click(".foot .primary")
        page.wait("!!document.querySelector('.card.done') || !!document.querySelector('.refused p')")
        self.assertEqual(page.text(".refused p"), "")
        return page.text(".card.done")

    def test_words_are_added_changed_and_removed(self):
        with Browser() as page:
            self.go(page, "/words", first=True)
            self.type(page, "document.querySelectorAll('fieldset.entry textarea[lang=en]')[1]", "\n".join(x for x in NASTY if "\t" not in x) + "\n\n  refund \n")
            page.click(".form > button")
            self.assertEqual(page.js("document.activeElement.lang"), "en")
            self.type(page, "[...document.querySelectorAll('fieldset.entry textarea[lang=ar]')].pop()", "سعر\nأسعار")
            page.js("document.querySelector('fieldset.entry .row button').click()")
            told = self.saved(page)
            self.assertIn("project.earlier/", told)
            self.assertIn("compared again, with the new words", told)
            self.assertIn("Check now", told)
            terms = values(self.text())["terms"]
            self.assertEqual([(x["id"], x["names"]) for x in terms], [("refund", {"en": [*(x for x in NASTY if "\t" not in x), "refund"], "ar": ["رد المبلغ"]}), ("term", {"ar": ["سعر", "أسعار"]})])
            for note in ("# Checked every Monday", "# do not rename", "# Our words", "# Written by Rana", "# until 2028", "# the team in Amman", "# the end"):
                self.assertIn(note, self.text())
            self.assertEqual(page.js("document.querySelectorAll('main img').length"), 0)
            page.click(".card.done .primary")
            page.wait(f"location.hash === '#/project/{self.ident}'")
            self.assertEqual(page.errors, [])

    def test_check_now_begins_the_check_once(self):
        checks = lambda: len([x for x in self.window.jobs.jobs.values() if x.title == "results.check"])
        with Browser() as page:
            self.go(page, "/words", first=True)
            self.type(page, "document.querySelectorAll('fieldset.entry textarea[lang=en]')[1]", "refund\nmy money")
            self.saved(page)
            page.click(".card.done .primary", "Check now")
            page.wait("document.querySelector('main').innerText.includes('The check has ended')", 60)
            self.assertEqual((page.js("location.hash"), checks()), (f"#/project/{self.ident}", 1))
            self.go(page, "/words")
            page.js(f"delete document.body.dataset.ready; location.hash = '#/project/{self.ident}'; 1")
            page.wait("document.body.dataset.ready")
            page.wait("!!document.querySelector('.results-standing')")
            self.assertEqual(checks(), 1)  # The address alone never begins anything.
            page.js(f"(async () => {{ const {{ app }} = await import('/app.js'); app.check(); location.hash = '#/project/{self.ident}/settings/words'; }})()")  # Somebody went on before the overview was there.
            page.wait("!!document.querySelector('fieldset.entry')")
            page.js(f"delete document.body.dataset.ready; location.hash = '#/project/{self.ident}'; 1")
            page.wait("document.body.dataset.ready && !!document.querySelector('.results-standing')")
            time.sleep(1)
            self.assertEqual(checks(), 1)
            self.assertEqual(page.errors, [])

    def test_an_entry_without_a_word_is_not_sent(self):
        with Browser() as page:
            self.go(page, "/words", first=True)
            page.click(".form > button")
            page.click(".foot .primary")
            page.wait("!!document.querySelector('.refused .state')")
            self.assertIn("Write one, or remove the entry", page.text(".refused"))
            self.assertEqual(self.text(), FILE)

    def test_the_other_forms(self):
        with Browser() as page:
            self.go(page, "/sources", first=True)
            self.assertIn("help", page.text("fieldset.entry legend"))
            page.js("document.querySelector('details.more').open = true")
            self.type(page, "[...document.querySelectorAll('fieldset.entry')][1].querySelector('select')", "behavior")
            self.type(page, "[...document.querySelectorAll('.field')].find(x => x.innerText.includes('Owner of the source')).querySelector('input')", "help-team")
            self.type(page, "[...document.querySelectorAll('.field')].find(x => x.innerText.includes('Largest file')).querySelector('input')", "1.5")
            self.saved(page)
            found = values(self.text())["sources"]
            self.assertEqual((found[1]["role"], found[0]["owner"], found[0]["max_file_bytes"]), ("behavior", "help-team", 1572864))
            self.assertEqual({k: v for k, v in found[0].items() if k not in ("owner", "max_file_bytes")}, values(FILE)["sources"][0])
            self.assertEqual(notes(self.text()), notes(FILE))
            self.go(page, "/rules")
            page.js("document.querySelector('.tick input').click()")
            page.click(".form > button")
            page.js("(() => { const e = [...document.querySelectorAll('fieldset.entry')].pop(); const [a, b] = e.querySelectorAll('.checks'); a.querySelector('[value=policy]').click(); b.querySelector('[value=help]').click(); })()")
            self.type(page, "[...document.querySelectorAll('fieldset.entry')].pop().querySelector('input[type=text]')", "refunds")
            self.saved(page)
            self.assertEqual(values(self.text())["rules"], [{**values(FILE)["rules"][0], "require_approval": False}, {"id": "rule", "question": "obligation", "within": "refunds", "authority": ["policy"], "targets": ["help"], "require_approval": True}])
            before = values(self.text())["sources"]
            self.go(page, "/limits")
            of = lambda name: f"[...document.querySelectorAll('.field')].find(x => x.querySelector('label').innerText === '{name}').querySelector('input, textarea')"
            for name, value in (("Critical", "0"), ("Open questions", "5"), ("A figure is old after days", "90"), ("Languages of the documents", "en\nar\nfr")):
                self.type(page, of(name), value)
            self.saved(page)
            now = values(self.text())
            self.assertEqual((now["gate"], now["figures"], now["languages"], now["as_of"]), ({"new": {"Critical": 0}, "questions": 5}, {"max_age_days": 90}, ["en", "ar", "fr"], "2027-07-02T00:00:00Z"))
            # A language counts only where a source names its pages, so the new one gets the same names as in a new project.
            self.assertEqual([x.get("locales", {}).get("fr") for x in now["sources"]], [["**/fr/**", "**/*.fr.*"]] * len(now["sources"]))
            self.assertEqual([{**x, "locales": {k: v for k, v in x.get("locales", {}).items() if k != "fr"}} for x in now["sources"]], [{"locales": {}, **x} for x in before])
            for name in ("Critical", "Open questions", "A figure is old after days"):
                self.type(page, of(name), "")
            page.click(".form .row button")
            self.saved(page)
            now = values(self.text())
            self.assertNotIn("gate", now)
            self.assertLess(abs(datetime.now(timezone.utc) - datetime.fromisoformat(now["as_of"])).total_seconds(), 120)
            self.assertEqual(page.errors, [])

    def test_two_windows_at_once(self):
        with Browser() as page:
            self.go(page, "/words", first=True)
            self.type(page, "document.querySelector('fieldset.entry textarea[lang=en]')", "parcel\nbox")
            other = edited(FILE, [{"at": "terms[1].names.en", "to": ["refund", "money back"]}, {"at": "terms", "add": {"id": "price", "names": {"en": ["price"]}}}])
            self.save(other)
            page.click(".foot .primary")
            page.wait("!!document.querySelector('.card.changed')")
            self.assertEqual(self.text(), other)
            self.assertEqual(page.js("document.querySelector('fieldset.entry textarea[lang=en]').value"), "parcel\nbox")
            self.assertTrue(page.js("document.querySelector('.foot .primary').hidden"))
            page.click(".card.changed .primary")
            page.wait("!document.querySelector('.card.changed') && !document.querySelector('.foot .primary').hidden")
            self.saved(page)
            self.assertEqual([x["names"]["en"] for x in values(self.text())["terms"]], [["parcel", "box"], ["refund", "money back"], ["price"]])
            self.go(page, "/text")
            self.type(page, "document.querySelector('textarea.source')", FILE)
            self.save(other)
            page.click(".foot .primary")
            page.wait("!!document.querySelector('.card.changed')")
            self.assertEqual(self.text(), other)
            page.click(".card.changed .row button:not(.primary)")
            page.wait("!document.querySelector('.card.changed')")
            self.assertEqual(page.js("document.querySelector('textarea.source').value"), other)

    def test_what_was_typed_outlives_another_part_and_another_language(self):
        with Browser() as page:
            self.go(page, "/words", first=True)
            self.type(page, "document.querySelector('fieldset.entry textarea[lang=en]')", "parcel\nbox")
            page.click("#own")
            page.fill("#language", "ar")
            page.wait("document.documentElement.dir === 'rtl'")
            page.wait("document.querySelector('fieldset.entry textarea[lang=en]')?.value === 'parcel\\nbox'")
            self.go(page, "/limits")
            self.assertIn("غير محفوظة", page.text(".tabs"))
            self.type(page, "document.querySelector('input[type=number]')", "9")
            self.saved(page)
            self.go(page, "/words")
            self.assertFalse(page.js("!!document.querySelector('.card.changed')"), "the change came from this page")
            self.saved(page)
            now = values(self.text())
            self.assertEqual((now["terms"][0]["names"]["en"], now["figures"]), (["parcel", "box"], {"max_age_days": 9}))

    def test_a_damaged_file_and_the_way_back(self):
        with Browser() as page:
            self.job("settings.save", project=self.ident, was=self.ask("settings.look", project=self.ident)["digest"], edits='[{"at": "terms[0]", "remove": true}]')
            half = FILE[:FILE.index("[sources.locales]") + 9]
            self.save(half)
            self.go(page, "/words", first=True)
            self.assertIn("cannot be read", page.text(".card"))
            page.click(".card .primary")
            page.wait("!!document.querySelector('textarea.source')")
            self.assertEqual(page.js("document.querySelector('textarea.source').value"), half)
            page.click(".foot button", "Check the text")
            page.wait("!!document.querySelector('.refused button')")
            page.click(".refused button")
            self.assertEqual(page.js("(() => { const e = document.querySelector('textarea.source'); return e.value.slice(e.selectionStart, e.selectionEnd); })()"), "[sources.")
            page.click(".foot .primary")
            page.wait("!!document.querySelector('.refused p')")
            self.assertEqual(self.text(), half)
            page.click(".versions button")
            page.click(".looked button")
            self.assertEqual(page.js("document.querySelector('textarea.source').value"), FILE)
            self.assertIn("can be read again", self.saved(page))
            self.assertEqual(self.text(), FILE)

    def test_permissions_in_plain_words(self):
        self.save(FILE + '\n\n[[sources]]\nid = "far"\nkind = "files"\nelsewhere = true\nrole = "publication"\n')
        far = self.base.parent / f"{self.base.name}-far"
        far.mkdir()
        (far / "a.md").write_text("# A\n", encoding="utf-8")
        self.addCleanup(lambda: ((far / "a.md").unlink(), far.rmdir()))
        with Browser() as page:
            self.go(page, "/permissions", first=True)
            told = page.text("main")
            self.assertIn("There is no permission file", told)
            self.assertIn("Needed and not allowed: far", told)
            self.assertEqual(told.count("Not needed and not allowed"), 4)
            before = self.text()
            page.fill(".name-folder input", str(far))
            page.click(".name-folder button", "Allow this folder")
            page.wait("document.querySelector('main').innerText.includes('A permission file counts')")
            self.assertNotIn("Needed and not allowed: far", page.text("main"))
            self.assertIn(str(far), page.text("main"))
            self.assertEqual(self.text(), before, "the project file never allows something")

    def test_a_folder_that_cannot_be_allowed_and_one_from_the_dialog(self):
        self.save(FILE + '\n\n[[sources]]\nid = "far"\nkind = "files"\nelsewhere = true\nrole = "publication"\n')
        self.home.set(language="ar")
        with Browser() as page:
            page.open(self.address(f"/project/{self.ident}/settings/permissions"))
            page.wait("document.body.dataset.ready")
            page.js("import('/app.js').then(({ app }) => { app.pick = async (given) => { window.picked = given; return 'C:/nowhere/at all'; }; app.go(location.hash.slice(1)); })")
            page.click(".name-folder button", "السماح بهذا المجلد")
            page.wait("!!document.querySelector('.card [role=alert] p')")
            self.assertIn("مجلد المصدر far", page.text(".card [role=alert]"))
            self.assertFalse(page.js("!!document.querySelector('.card [role=alert] [lang=en]')"), "no words of the console for an empty field")
            page.click(".name-folder button", "اختيار مجلد…")
            page.wait("document.querySelector('.name-folder input').value === 'C:/nowhere/at all'")
            self.assertEqual(page.js("[picked.show, picked.title]"), ["folders", "مجلد المصدر far"])
            page.click(".name-folder button", "السماح بهذا المجلد")
            page.wait("!!document.querySelector('.card [role=alert] [lang=en]')")
            self.assertIn("تعذّر السماح بهذا المجلد", page.text(".card [role=alert]"))
            self.assertEqual(page.js("(() => { const e = document.querySelector('.card [role=alert] [lang=en]'); return [e.dir, e.innerText.length > 10]; })()"), ["ltr", True])
            self.assertFalse(self.home.permissions_place(self.config).exists())

    def test_every_part_in_both_languages_and_on_a_small_screen(self):
        with Browser(width=400) as page:
            for number, language in enumerate(("en", "ar")):
                self.home.set(language=language)
                for part in ("", "/pairs", "/words", "/sources", "/rules", "/limits", "/permissions", "/text"):
                    with self.subTest(part, language=language):
                        page.open("about:blank")
                        self.go(page, part, first=True)
                        self.assertLessEqual(page.js("document.documentElement.scrollWidth"), 400)
                        self.assertEqual(page.js("[...document.querySelectorAll('main input, main select, main textarea')].filter(e => !e.labels?.length && !e.getAttribute('aria-label')).length"), 0, "every field has a name")
                        self.assertNotIn("reports.", page.text("main").replace("reports.toml", ""))
            self.assertEqual(page.errors, [])


HOSTILE = """<!doctype html><html><head><meta charset="utf-8"><title>x</title><style>body { background: rgb(1, 200, 3); }</style></head><body>
<img src="HERE/pictured" onerror="fetch('HERE/onerror')"><iframe src="HERE/framed"></iframe><script>fetch('HERE/scripted'); document.body.style.background = 'red'; try { top.document.title = 'taken'; } catch {} try { top.location = 'HERE/taken'; } catch {}</script>
<form action="HERE/sent" id="f"></form><script>document.getElementById('f').submit()</script></body></html>"""


def pixel(page: Browser, where: str) -> tuple[int, ...]:
    """The color at the upper left corner of something, also of a frame that nobody can look into."""
    x, y = page.js(f"(() => {{ const e = document.querySelector('{where}'); e.scrollIntoView(); const r = e.getBoundingClientRect(); return [r.x + scrollX + 6, r.y + scrollY + 6]; }})()")
    data = base64.b64decode(page.do("Page.captureScreenshot", format="png", captureBeyondViewport=True, clip={"x": x, "y": y, "width": 1, "height": 1, "scale": 1})["data"])
    at, found = 8, b""
    while at < len(data):
        size = int.from_bytes(data[at:at + 4], "big")
        found += data[at + 8:at + 8 + size] if data[at + 4:at + 8] == b"IDAT" else b""
        at += size + 12
    return tuple(zlib.decompress(found)[1:4])


@unittest.skipUnless(CHROME, "needs Chrome or Edge")
class ReportPageTests(WindowCase):
    """The pages with a stand-in for the command, so that a file can hold what no report ever holds."""

    def setUp(self):
        super().setUp()
        self.configure(source_toml("policy"))
        self.ident = self.known(self.config)
        self.about = {"ready": True, "moment": "2027-07-02T00:00:00Z", "complete": False, "outstanding": 2, "open": 3, "since": None, "not_read": {"withheld": 1, "too_large": 4}, "sources": [{"name": "help", "role": "publication", "readers": []}, {"name": "legal", "role": "obligation", "readers": ["lawyers"]}],
                      "languages": ["ar", "en"], "readers": ["lawyers"], "states": [], "audiences": ["customers"]}
        self.files = {"brief.en.html": HOSTILE.replace("HERE", f"http://127.0.0.1:{self.port}"), "report.en.html": "<!doctype html><style>p { color: green; }</style><p>fine</p>", "findings.csv": '\ufeffa,b\r\n"<img src=x onerror=alert(1)>","say ""yes"", twice\nand more"\r\n', "report.en.pdf": "%PDF-1.7", "report.sarif": "{}\n" * 300}
        self.given: list[dict] = []

        def make(context, given):
            self.given.append(given)
            files = []
            for name, text in self.files.items():
                path = self.write(f"made/{name}", text)
                files.append({"name": name, "bytes": path.stat().st_size, "token": context.offer(path, name)})
            return {"kind": given["kind"], "report": {"result": {"left_out": {"findings": 7}, "hidden": ["people"], "not_read": {"withheld": 1, "too_large": 4}}, **({"shown_to": given["readers"]} if given.get("readers") else {})}, "files": files, "whole": files[0], "folder": "C:/project/reports" if given.get("keep") else ""}
        self.window.actions["reports.about"] = Action("reports.about", "stand-in", self.window.actions["reports.about"].properties, lambda context, given: self.about, ("project",))
        self.window.actions["reports.make"] = Action("reports.make", "stand-in", self.window.actions["reports.make"].properties, make, ("project", "kind"), long=True)

    def open(self, page: Browser) -> None:
        page.open(self.address(f"/project/{self.ident}/reports"))
        page.wait("document.body.dataset.ready")

    def made(self, page: Browser) -> str:
        page.js("document.querySelector('.ready')?.remove()")
        page.click(".foot .primary")
        page.wait("!!document.querySelector('.ready')")
        return page.text(".result")

    def test_nothing_in_a_preview_does_anything(self):
        asked, real = [], server.Handler.do_GET

        def seen(handler):
            asked.append(handler.path)
            if handler.path != "/control":
                return real(handler)
            data = self.files["brief.en.html"].replace("top.location", "window.x").replace(".submit()", "").encode("utf-8")  # It stays on its page.
            handler.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: %d\r\n\r\n%s" % (len(data), data))
        ways = lambda: {x for x in asked if x.strip("/") in ("scripted", "taken", "onerror", "pictured", "sent", "framed")}
        with patch.object(server.Handler, "do_GET", seen), Browser() as page:
            self.open(page)
            told = self.made(page)
            self.assertIn("“Save in the project” replaces the one that is there, also if it is of another kind.", told)
            page.wait("!!document.querySelector('iframe')")
            self.assertEqual(page.js("(() => { const e = document.querySelector('iframe'); return [e.getAttribute('sandbox'), e.src.slice(0, 5), e.srcdoc]; })()"), ["", "blob:", ""])
            time.sleep(1.5)
            self.assertEqual(ways(), set())
            self.assertEqual(page.js("[document.title, location.hash]"), ["Reports · KazProof", f"#/project/{self.ident}/reports"])
            self.assertEqual(pixel(page, "iframe"), (1, 200, 3), "the styles of the report get through, and no script changes them")
            self.assertIn("Findings outside of your choice: 7", told)
            page.open(f"http://127.0.0.1:{self.port}/control")
            until = time.monotonic() + 20
            while not {"/scripted", "/framed", "/pictured"} <= ways() and time.monotonic() < until:
                time.sleep(0.1)
            self.assertLessEqual({"/scripted", "/framed", "/pictured"}, ways(), "outside of the frame the stand-in really does something")

    def test_text_and_tables_stay_text(self):
        with Browser() as page:
            self.open(page)
            self.made(page)
            rows = page.js("[...document.querySelectorAll('.result tbody tr')].map(r => [r.cells[0].innerText, r.cells[3].innerText])")
            self.assertEqual([(x[0], x[1].split()[0]) for x in rows], [("Findings", "Show"), ("Summary, English", "Show"), ("Detailed report, English", "Show"), ("Detailed report, English", "Open"), ("The whole result", "Show")])
            page.js("[...document.querySelectorAll('.result tbody tr')].find(r => r.cells[0].innerText === 'Findings').querySelector('button').click()")
            page.wait("document.querySelector('.shown tbody td')?.innerText === '<img src=x onerror=alert(1)>'")
            self.assertEqual(page.js("document.querySelectorAll('.shown tbody td')[1].innerText"), 'say "yes", twice\nand more'.replace("\n", " "))
            page.js("[...document.querySelectorAll('.result tbody tr')].find(r => r.cells[0].innerText === 'The whole result').querySelector('button').click()")
            page.wait("!!document.querySelector('.shown pre')")
            self.assertEqual(page.js("document.querySelector('.shown pre').textContent.split('\\n').length"), 200)
            self.assertIn("Only the beginning", page.text(".shown"))
            self.assertEqual(page.js("document.querySelectorAll('main img').length"), 0)

    def test_the_last_choice_is_shown(self):
        """The first preview comes by itself. If it takes longer than the one that a person chose, it must not replace that one."""
        with Browser() as page:
            self.open(page)
            page.js("import('/app.js').then(({ app }) => { const file = app.file; window.held = 0; app.file = async (token) => { const blob = await file(token); if (!window.go) { held++; await new Promise((r) => { window.go = r; }); held--; } return blob; }; })")
            page.js("document.querySelector('.foot .primary, main button.primary').click()")
            page.wait("window.held === 1")
            page.js("[...document.querySelectorAll('.result tbody tr')].find(r => r.cells[0].innerText === 'The whole result').querySelector('button').click()")
            page.wait("!!document.querySelector('.shown pre')")
            page.js("window.go()")
            page.wait("window.held === 0")
            page.js("new Promise((r) => setTimeout(r, 200))")
            self.assertTrue(page.js("!!document.querySelector('.shown pre') && !document.querySelector('.shown iframe')"))

    def test_what_was_chosen_is_what_is_made(self):
        with Browser() as page:
            self.open(page)
            told = self.made(page)
            for part in ("A permission holds some documents back", "were not examined: 4", "The check is incomplete", "Only lawyers may read these sources: legal", "The summary names only"):
                self.assertIn(part, told)
            page.js("document.querySelector('details.more').open = true")
            page.js("['High', 'docs', 'help', 'ar'].forEach(x => document.querySelector(`.columns input[value=${x}]`).click())")
            page.fill("select:has(option[value=both])", "both")
            page.js("document.querySelector('input[value=pdf]').click()")
            page.js("[...document.querySelectorAll('.checks input')].pop().click()")
            told = self.made(page)
            self.assertIn("closed to lawyers was left out", told)
            self.assertNotIn("Save in the project", told)
            page.js("document.querySelector('input[value=csv]').click()")
            self.assertTrue(page.js("[...document.querySelectorAll('.field')].find(x => x.innerText.includes('Language of the report') || x.hidden).hidden"))
            self.made(page)
            page.js("document.querySelector('input[value=dashboard]').click()")
            self.assertTrue(page.js("document.querySelector('fieldset.plain').disabled"))
            self.made(page)
            project = {"project": self.ident}
            chosen = {"readers": ["lawyers"], "severity": ["High"], "owner": ["docs"], "source": ["help"], "language": ["ar"]}
            self.assertEqual(self.given, [{**project, "kind": "html", "languages": ["en"]}, {**project, "kind": "pdf", "languages": ["en", "ar"], **chosen}, {**project, "kind": "csv", **chosen}, {**project, "kind": "dashboard", "languages": ["en", "ar"], "readers": ["lawyers"]}])

    def test_a_report_that_fails_leaves_no_former_one_behind(self):
        with Browser() as page:
            self.open(page)
            self.made(page)
            good = self.window.actions["reports.make"]

            def fails(context, given):
                raise InvalidInput("the permission ended")
            self.window.actions["reports.make"] = Action("reports.make", "stand-in", good.properties, fails, ("project", "kind"), long=True)
            page.click(".result button", "Save in the project")
            page.wait("!!document.querySelector('.result .refused')")
            told = page.text(".result")
            self.assertIn("could not be saved in the project", told)
            self.assertIn("Ready: Web page", told)
            page.click(".foot .primary")
            page.wait("!document.querySelector('.ready')")
            told = page.text(".result")
            self.assertIn("The report could not be made. Nothing was changed.", told)
            self.assertIn("the permission ended", told)
            self.window.actions["reports.make"] = good
            self.assertNotIn("could not", self.made(page))

    def test_without_a_result_the_page_says_what_to_do(self):
        self.about = {"ready": False, "reason": "nothing was evaluated yet"}
        with Browser(width=400) as page:
            for language, words in (("en", ("no result", "Check now")), ("ar", ("لا توجد نتيجة", "الفحص الآن"))):
                self.home.set(language=language)
                page.open("about:blank")
                self.open(page)
                for word in words:
                    self.assertIn(word, page.text("main"))
                self.assertLessEqual(page.js("document.documentElement.scrollWidth"), 400)
            page.click(".foot .primary")
            page.wait(f"location.hash === '#/project/{self.ident}'")

    def test_the_real_report_is_shown_with_its_styles(self):
        self.window.actions["reports.about"], self.window.actions["reports.make"] = (next(x for x in reports.ACTIONS if x.name == n) for n in ("reports.about", "reports.make"))
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("help"), rules=rule_toml("r", "obligation", "all", ["policy"], ["help"]))
        self.write("policy/a.md", "# Returns\n\nCustomers can return a parcel within 30 days.\n")
        self.write("help/a.md", "# Returns\n\nCustomers can return a parcel within 14 days. <script>top.document.title = 'taken'</script>\n")
        for command in ("init", "snapshot", "compare", "audit"):
            self.cli(command, self.config, code=None)
        with Browser(width=400) as page:
            for language in ("en", "ar"):
                self.home.set(language=language)
                page.open("about:blank")
                self.open(page)
                page.js("document.querySelector('input[value=dashboard]').click()")
                self.made(page)
                page.wait("!!document.querySelector('iframe')")
                time.sleep(0.5)
                self.assertLessEqual(page.js("document.documentElement.scrollWidth"), 400)
                self.assertNotIn(pixel(page, "iframe"), ((255, 255, 255), (18, 18, 18)), "with its own colors")
                self.assertEqual(page.js("document.activeElement.className"), "ready")
            self.assertEqual(page.errors, [])


if __name__ == "__main__":
    unittest.main()
